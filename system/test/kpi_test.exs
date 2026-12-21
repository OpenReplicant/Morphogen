defmodule Morphogen.KpiTest do
  use ExUnit.Case, async: true
  alias Morphogen.{Kpi, Otlp}
  alias Morphogen.Kpi.Window

  @fixtures Path.join(__DIR__, "fixtures")
  @t0 1_766_000_000_000

  # each export taken in when it arrived, as the live evaluator would; what was found, in seconds from the start
  defp replay(file) do
    {:ok, patterns} = Kpi.read(Path.join(@fixtures, "kpis.json"))
    lines = for line <- File.stream!(Path.join(@fixtures, file)), do: JSON.decode!(line)

    for p <- patterns, into: %{} do
      {found, w} =
        Enum.reduce(lines, {[], Window.new(p, @t0)}, fn %{"arrived_s" => s, "request" => request}, {found, w} ->
          now = @t0 + s * 1000
          {:ok, events, 0} = Otlp.traces(JSON.encode!(request))
          {new, w} = Window.advance(w, now)
          {found ++ new, Enum.reduce(events, w, &Window.observe(&2, &1, now))}
        end)

      {last, w} = Window.advance(w, @t0 + 310_000)
      assert w.skipped == 0
      {p["name"], for(f <- found ++ last, do: {f["kind"], seconds(f["since_ms"]), seconds(f["at_ms"])})}
    end
  end

  defp seconds(nil), do: nil
  defp seconds(ms), do: div(ms - @t0, 1000)

  test "the incidents give exactly the expected breaches" do
    # worked out by hand from fixtures/make.exs, not from what the code printed
    assert replay("traces-incidents.jsonl") == %{
             # p95 of 15 replies is the slowest: over from the first slow one (100) to 30 s after the last (158);
             # the one slow reply at 240 is over for 30 s, short of the hold
             "reply-p95" => [{"kpi.breach", 100, 140}, {"kpi.cleared", nil, 188}],
             # over 5% of 60 is 4 errors: the fourth (200, 203, 206, 209), until the seventh (218) leaves
             "gateway-errors" => [{"kpi.breach", 209, 209}, {"kpi.cleared", nil, 278}],
             # 30 s after the last sign of life (150), until the next (215)
             "memory-silent" => [{"kpi.breach", 180, 180}, {"kpi.cleared", nil, 215}]
           }
  end

  test "the clean traces give none" do
    assert replay("traces-clean.jsonl") == %{"reply-p95" => [], "gateway-errors" => [], "memory-silent" => []}
  end

  # Recorded on 2026-12-19: Bifrost v2.3.2 through an OpenTelemetry Collector 0.167.0 (its file exporter), 221 embedding
  # requests, with the model stopped for a while; only the host's name is changed. Times are from the second the
  # client started in.
  defp recorded(select) do
    t0 = 1797698997_000

    p =
      pattern(%{
        "select" => %{"all" => [%{"field" => "resource.service.name", "eq" => "gateway"} | select]},
        "aggregate" => %{"op" => "share", "of" => %{"field" => "status", "eq" => "error"}},
        "window_s" => 10,
        "threshold" => %{"gt" => 0.2},
        "hold_s" => 3
      })

    # each export taken in as its last span ended, as the live evaluator did
    {found, w, n} =
      for line <- File.stream!(Path.join(@fixtures, "traces-recorded.jsonl.gz"), [:compressed]),
          reduce: {[], Window.new(p, t0 - 10_000), 0} do
        {found, w, n} ->
          {:ok, events, 0} = Otlp.traces(line)
          now = events |> Enum.map(& &1["at_ms"]) |> Enum.max()
          {new, w} = Window.advance(w, now)
          {found ++ new, Enum.reduce(events, w, &Window.observe(&2, &1, now)), n + length(events)}
      end

    {last, w} = Window.advance(w, t0 + 70_000)
    assert w.skipped == 0
    seconds = fn ms -> ms && div(ms - t0, 1000) end
    {n, for(f <- found ++ last, do: {f["kind"], seconds.(f["since_ms"]), seconds.(f["at_ms"])})}
  end

  test "a recorded outage gives the breach that the client's own log says" do
    # worked out from the statuses and times the client wrote down, not from the traces
    expected = [{"kpi.breach", 18, 21}, {"kpi.cleared", nil, 40}]
    assert {5083, ^expected} = recorded([%{"field" => "span_kind", "eq" => "server"}])
  end

  test "the same outage is lost among the gateway's spans of its own steps, so a pattern selects the server's" do
    assert {5083, []} = recorded([])
  end

  defp pattern(changes \\ %{}) do
    Kpi.check!(
      Map.merge(
        %{
          "name" => "p",
          "select" => %{"field" => "kind", "eq" => "x"},
          "aggregate" => %{"op" => "mean", "field" => "v"},
          "window_s" => 5,
          "threshold" => %{"gt" => 10},
          "hold_s" => 2,
          "late_s" => 3
        },
        changes
      )
    )
  end

  # the definition, with every event at hand: {since, at} of each breach
  defp by_definition(p, events, seconds) do
    met =
      for t <- seconds do
        in_window = for {at, v} <- events, at > (t - p["window_s"]) * 1000, at <= t * 1000, do: v
        {t, in_window != [] and Enum.sum(in_window) / length(in_window) > 10}
      end

    met
    |> Enum.chunk_by(&elem(&1, 1))
    |> Enum.filter(fn [{_, over} | _] -> over end)
    |> Enum.filter(&(length(&1) > p["hold_s"]))
    |> Enum.map(fn [{since, _} | _] -> {since, since + p["hold_s"]} end)
  end

  test "events in any order within the allowed lateness give what the definition gives" do
    :rand.seed(:exsss, {1, 2, 3})

    total =
      for _ <- 1..200, reduce: 0 do
        total ->
          p = pattern(%{"window_s" => :rand.uniform(8), "hold_s" => :rand.uniform(4) - 1})
          events = for _ <- 1..60, do: {:rand.uniform(60_000), :rand.uniform(20)}
          arrivals = Enum.sort(for {at, v} <- events, do: {at + :rand.uniform(3_000) - 1, at, v})

          {found, w} =
            Enum.reduce(arrivals, {[], Window.new(p, 0)}, fn {now, at, v}, {found, w} ->
              {new, w} = Window.advance(w, now - 1)
              {found ++ new, Window.observe(w, %{"kind" => "x", "at_ms" => at, "v" => v}, now)}
            end)

          {last, w} = Window.advance(w, 63_000)
          assert w.skipped == 0

          breaches =
            for %{"kind" => "kpi.breach"} = b <- found ++ last, do: {div(b["since_ms"], 1000), div(b["at_ms"], 1000)}

          assert breaches == by_definition(p, events, -2..60)
          total + length(breaches)
      end

    assert total > 200
  end

  test "an event too late, ahead of the clock or without its number is left out and counted" do
    w = Window.new(pattern(), 100_000)
    event = %{"kind" => "x", "at_ms" => 100_000, "v" => 1}

    left_out = [
      %{event | "at_ms" => 92_000},
      %{event | "at_ms" => 103_001},
      Map.delete(event, "v"),
      %{event | "v" => "1"}
    ]

    for e <- left_out, do: assert(%{events: [], skipped: 1} = Window.observe(w, e, 100_000))
    assert %{events: [_], skipped: 0} = Window.observe(w, event, 100_000)
    assert %{events: [], skipped: 0} = Window.observe(w, %{event | "kind" => "y"}, 100_000)
  end

  test "each aggregate" do
    events = for v <- 1..20, do: %{"kind" => "x", "at_ms" => 1000, "v" => v}

    for {aggregate, expected} <- [
          {%{"op" => "count"}, 20},
          {%{"op" => "sum", "field" => "v"}, 210},
          {%{"op" => "mean", "field" => "v"}, 10.5},
          {%{"op" => "max", "field" => "v"}, 20},
          {%{"op" => "p50", "field" => "v"}, 10},
          {%{"op" => "p95", "field" => "v"}, 19},
          {%{"op" => "p96", "field" => "v"}, 20},
          {%{"op" => "share", "of" => %{"field" => "v", "gt" => 15}}, 0.25}
        ] do
      p = pattern(%{"aggregate" => aggregate, "threshold" => %{"gt" => 0}, "hold_s" => 0, "late_s" => 0})
      w = Enum.reduce(events, Window.new(p, 0), &Window.observe(&2, &1, 1000))
      assert {[%{"kind" => "kpi.breach", "value" => ^expected, "events" => 20}], _} = Window.advance(w, 1000)
    end
  end

  test "a file that is not wholly right is refused" do
    path = Path.join(System.tmp_dir!(), "morphogen-kpi-#{System.unique_integer([:positive])}.json")
    on_exit(fn -> File.rm(path) end)

    read = fn patterns ->
      File.write!(path, JSON.encode!(%{"patterns" => patterns}))
      Kpi.read(path)
    end

    good = pattern()
    assert {:ok, [^good]} = read.([good])
    assert {:ok, [%{"late_s" => 10}]} = read.([Map.delete(good, "late_s")])
    assert {:error, _} = read.([good, good])
    for k <- Map.keys(good) -- ["late_s"], do: assert({:error, _} = read.([Map.delete(good, k)]))

    for {k, v} <- [
          {"hold", 1},
          {"window_s", 0},
          {"window_s", 1.5},
          {"hold_s", -1},
          {"late_s", "1"},
          {"threshold", %{"gte" => 1}},
          {"threshold", %{"gt" => 1, "lt" => 2}},
          {"aggregate", %{"op" => "p0", "field" => "v"}},
          {"aggregate", %{"op" => "mean"}},
          {"aggregate", %{"op" => "share", "of" => %{}}},
          {"select", %{"field" => "kind", "is" => "x"}},
          {"cell", 1},
          {"about", 1}
        ],
        do: assert({:error, _} = read.([Map.put(good, k, v)]), "#{k}: #{inspect(v)}")

    File.write!(path, "{")
    assert {:error, _} = Kpi.read(path)
    assert {:error, _} = Kpi.read(path <> ".missing")
  end
end
