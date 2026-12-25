defmodule Morphogen.SessionCellTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Cascode.Session
  alias Morphogen.{Cell, Kpi, LiveMap, Observe, Placement}

  defmodule Says do
    @behaviour Cascode.Tier
    def init(test, _taught), do: {:ok, test}

    def decide(input, test) do
      send(test, {:asked, input})
      if input["text"] == "say nothing", do: :abstain, else: {:answer, "ok", 0.5}
    end
  end

  setup do
    {:ok, _} = Application.ensure_all_started(:morphogen)
    dir = Path.join(System.tmp_dir!(), "morphogen-session-#{System.unique_integer([:positive])}")
    name = "talk-#{System.unique_integer([:positive])}"
    test = self()
    loop = fn -> [ledger_path: Path.join(dir, "l.jsonl"), tiers: [{Says, test}]] end

    on_exit(fn ->
      Placement.stop(name)
      File.rm_rf!(dir)
    end)

    %{name: name, loop: loop, spec: %{intent: "talk", kpis: %{}}}
  end

  test "a conversation is a cell: named, on the map, reported, private, and back after a crash", ctx do
    {:ok, _} = Cell.Session.start(ctx.name, ctx.spec, loop: ctx.loop, input: %{"class" => "c", "private" => false})
    session = Placement.via(ctx.name)
    {:ok, id} = Session.say(session, "hello")
    assert %{state: :answered, reply: "ok"} = Session.await(session, id)
    assert_received {:asked, %{"text" => "hello", "class" => "c", "private" => true}}
    assert %{"kind" => "cell", "intent" => "talk"} = Enum.find(LiveMap.read(), &(&1["name"] == ctx.name))

    eventually(fn ->
      Enum.any?(
        Observe.recent(),
        &match?(%{"kind" => "cell.request", "duration_us" => _}, Map.take(&1, ~w(kind duration_us cell)))
      )
    end)

    log =
      ExUnit.CaptureLog.capture_log(fn ->
        pid = Placement.whereis(ctx.name)
        Process.exit(pid, :kill)
        eventually(fn -> Placement.whereis(ctx.name) not in [nil, pid] end)
      end)

    refute log =~ "hello"
    assert [%{text: "hello", reply: "ok"}] = Session.view(session).turns
  end

  test "what is said of an answer is told, and that of before once more when it first starts", ctx do
    path = ctx.loop.()[:ledger_path]

    outcomes = fn ->
      for %{"kind" => "cell.outcome", "cell" => c} = e <- Observe.recent(),
          c == ctx.name,
          do: {e["decision"], e["result"], e["at_ms"]}
    end

    told = fn days, seq, outcome ->
      at = DateTime.utc_now() |> DateTime.add(-days, :day) |> DateTime.to_iso8601()

      JSON.encode!(%{
        "at" => at,
        "seq" => 0,
        "entry" => %{"kind" => "outcome", "decision" => seq, "outcome" => outcome}
      })
    end

    good = %{"result" => "good", "source" => "person"}

    lines = [
      told.(40, 1, good),
      told.(3, 2, good),
      told.(2, 2, %{good | "result" => "bad"}),
      told.(1, 3, %{"ended" => "answered"}),
      "{\"outcome\": broken"
    ]

    start = fn loop -> Cell.Session.start(ctx.name, ctx.spec, loop: loop) end

    # a ledger with those lines is not one that a loop takes, so it has its own
    File.mkdir_p!(Path.dirname(path))
    File.write!(path, Enum.join(lines, "\n"))
    {:error, _} = start.(ctx.loop)
    assert [{2, "bad", at}] = eventually(fn -> outcomes.() != [] && outcomes.() end)
    assert_in_delta at, System.os_time(:millisecond) - 2 * 86_400_000, 60_000

    File.rm!(path)
    {:ok, _} = start.(ctx.loop)
    session = Placement.via(ctx.name)
    {:ok, id} = Session.say(session, "hello")
    Session.await(session, id)
    :ok = Session.rate(session, id, false)
    eventually(fn -> length(outcomes.()) == 2 end)
    assert [{_, "bad", _}, {2, "bad", _}] = outcomes.()
  end

  test "a pattern measures the time to an answer from the cell's own reports", ctx do
    {:ok, _} = Cell.Session.start(ctx.name, ctx.spec, loop: ctx.loop)
    session = Placement.via(ctx.name)

    for text <- ["hello", "say nothing"] do
      {:ok, id} = Session.say(session, text)
      Session.await(session, id)
    end

    reports = fn -> for %{"kind" => "cell.request", "cell" => c} = e <- Observe.recent(), c == ctx.name, do: e end
    [nothing, answer] = eventually(fn -> length(reports.()) == 2 && reports.() end)
    assert %{"answered" => true, "duration_us" => us} = answer
    assert %{"answered" => false} = nothing
    assert is_integer(us)

    # ten answers as the cell reports them, 1 to 10 s, and ten messages stopped at once
    now = 1_000_000

    events =
      for s <- 1..10,
          e <- [%{answer | "duration_us" => s * 1_000_000}, %{nothing | "duration_us" => 1}],
          do: %{e | "at_ms" => now}

    for {op, over, value} <- [{"p50", 4, 5_000_000}, {"p95", 9, 10_000_000}], {limit, found} <- [{over, 1}, {10, 0}] do
      select =
        for {k, v} <- [{"kind", "cell.request"}, {"cell", ctx.name}, {"answered", true}], do: %{"field" => k, "eq" => v}

      p =
        Kpi.check!(%{
          "name" => "slow answers",
          "select" => %{"all" => select},
          "aggregate" => %{"op" => op, "field" => "duration_us"},
          "window_s" => 600,
          "threshold" => %{"gt" => limit * 1_000_000},
          "hold_s" => 0,
          "late_s" => 0,
          "about" => ctx.name
        })

      w = Enum.reduce(events, Kpi.Window.new(p, now - 1000), &Kpi.Window.observe(&2, &1, now))
      {breaches, %{value: ^value}} = Kpi.Window.advance(w, now)
      assert length(breaches) == found
    end
  end

  test "one open to any provider has the input's own mark; a spec that says nothing is refused", ctx do
    {:ok, _} =
      Cell.Session.start(ctx.name, Map.put(ctx.spec, :privacy, :any_provider),
        loop: ctx.loop,
        input: %{"private" => false}
      )

    {:ok, _} = Session.say(Placement.via(ctx.name), "hi")
    assert_receive {:asked, %{"private" => false}}, 1000
    assert {:error, _} = Cell.Session.start("no", %{}, loop: ctx.loop)
  end
end
