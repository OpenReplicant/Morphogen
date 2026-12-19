defmodule Morphogen.WatchingTest do
  @moduledoc "From a span sent over HTTP to a plan in a cell's ledger."
  use ExUnit.Case, async: false
  import ExUnit.CaptureLog
  import Morphogen.TestHelpers
  alias Morphogen.{Kpi, LiveMap, Observe, Otlp, Placement}
  alias Morphogen.Cell.Loop

  defmodule Planner do
    # a tier that plans by the pattern breached, when the test lets it
    @behaviour Cascode.Tier
    def init(test, _taught), do: {:ok, test}

    def decide(%{"kind" => "kpi.breach", "pattern" => pattern} = input, test) do
      send(test, {:deciding, self(), input})
      receive(do: (:go -> {:answer, "roll back #{pattern}", 0.9}))
    end
  end

  setup do
    dir = Path.join(System.tmp_dir!(), "morphogen-watching-#{System.unique_integer([:positive])}")
    File.mkdir_p!(dir)
    cell = "repair #{dir}"

    on_exit(fn ->
      Placement.stop(cell)
      Application.put_env(:morphogen, :kpi_file, nil)
      :ok = Kpi.reload()
      File.rm_rf!(dir)
    end)

    pattern = %{
      "name" => "slow",
      "select" => %{"field" => "resource.service.name", "eq" => dir},
      "aggregate" => %{"op" => "max", "field" => "duration_ms"},
      "window_s" => 3600,
      "threshold" => %{"gt" => 2000},
      "hold_s" => 1,
      "late_s" => 0,
      "cell" => cell
    }

    watch(dir, [pattern])
    port = free_port()
    start_supervised!({Otlp.Receiver, port: port})
    %{dir: dir, cell: cell, url: "http://127.0.0.1:#{port}/v1/traces", pattern: pattern}
  end

  defp watch(dir, patterns) do
    path = Path.join(dir, "kpis.json")
    File.write!(path, JSON.encode!(%{"patterns" => patterns}))
    Application.put_env(:morphogen, :kpi_file, path)
    Kpi.reload()
  end

  defp start_cell(ctx) do
    spec = %{intent: "plan a repair", kpis: %{}}
    {:ok, pid} = Loop.start(ctx.cell, spec, ledger_path: Path.join(ctx.dir, "ledger.jsonl"), tiers: [{Planner, self()}])
    pid
  end

  defp send_span(ctx, ms) do
    stop = System.os_time(:nanosecond)
    span = %{"name" => "reply", "startTimeUnixNano" => "#{stop - ms * 1_000_000}", "endTimeUnixNano" => "#{stop}"}
    resource = %{"attributes" => [%{"key" => "service.name", "value" => %{"stringValue" => ctx.dir}}]}
    body = JSON.encode!(%{"resourceSpans" => [%{"resource" => resource, "scopeSpans" => [%{"spans" => [span]}]}]})
    request = {to_charlist(ctx.url), [], ~c"application/json", body}
    {:ok, {{_, 200, _}, _, _}} = :httpc.request(:post, request, [], [])
  end

  defp reported(kind, ctx), do: Enum.filter(Observe.recent(), &(&1["kind"] == kind and &1["cell"] == ctx.cell))
  defp evaluator, do: Enum.find(LiveMap.read(), &(&1["kind"] == "kpi"))

  test "a breach is planned by the pattern's cell, once, and the plan is reported", ctx do
    start_cell(ctx)
    send_span(ctx, 100)
    assert eventually(fn -> evaluator()["status"] == "ok" end)
    refute_receive {:deciding, _, _}, 2_500

    send_span(ctx, 3000)
    assert_receive {:deciding, decider, breach}, 5_000
    assert %{"pattern" => "slow", "value" => 3000.0, "events" => 2, "private" => true} = breach
    assert breach["at_ms"] - breach["since_ms"] == 1000
    # the evaluator goes on while the cell decides
    assert eventually(fn -> evaluator()["status"] == "breach" end)
    send(decider, :go)

    [plan] = eventually(fn -> (found = reported("kpi.plan", ctx)) != [] && found end)
    assert %{"pattern" => "slow", "action" => "roll back slow", "seq" => 1} = plan
    refute_receive {:deciding, _, _}, 2_500
    assert {:ok, 1} = Cascode.Ledger.verify(Path.join(ctx.dir, "ledger.jsonl"))
  end

  test "a breach is a line in the log, also without a cell to plan for it", ctx do
    :ok = watch(ctx.dir, [Map.delete(ctx.pattern, "cell")])

    log =
      capture_log(fn ->
        send_span(ctx, 3000)
        assert eventually(fn -> evaluator()["status"] == "breach" end)
      end)

    assert log =~ ~r/\[warning\] kpi.breach \{.*"pattern":"slow"/
  end

  test "a cell killed while deciding is reported, and the breach is handed over again", ctx do
    cell = start_cell(ctx)
    send_span(ctx, 3000)
    assert_receive {:deciding, ^cell, breach}, 5_000
    Process.exit(cell, :kill)
    assert [%{"reason" => ":killed"}] = eventually(fn -> (found = reported("kpi.unplanned", ctx)) != [] && found end)
    refute_receive {:deciding, _, _}, 1_500

    # thirty seconds on
    [evaluator] = Kpi.evaluators()
    :sys.replace_state(evaluator, &%{&1 | retry_at: 0})
    assert_receive {:deciding, again, ^breach}, 5_000
    send(again, :go)
    assert eventually(fn -> reported("kpi.plan", ctx) != [] end)
  end

  test "a killed evaluator comes back and is fed; a KPI file that can't be used leaves the old one watching", ctx do
    old = evaluator()["id"]
    Process.exit(hd(Kpi.evaluators()), :kill)
    assert eventually(fn -> (e = evaluator()) && e["id"] != old end)
    assert {:error, why} = watch(ctx.dir, [Map.put(ctx.pattern, "hold", 5)])
    assert why =~ "unknown field"

    start_cell(ctx)
    send_span(ctx, 3000)
    assert_receive {:deciding, cell, _}, 5_000
    send(cell, :go)
  end

  test "what the pattern's own cell does is not watched", ctx do
    :ok = watch(ctx.dir, [Map.merge(ctx.pattern, %{"select" => %{"field" => "kind", "eq" => "cell.request"}})])
    [evaluator] = Kpi.evaluators()
    Observe.take([%{"kind" => "cell.request", "cell" => ctx.cell, "duration_ms" => 1}])
    assert :sys.get_state(evaluator).window.events == []
    Observe.take([%{"kind" => "cell.request", "cell" => "another", "duration_ms" => 1}])
    assert [{_, 1}] = :sys.get_state(evaluator).window.events
  end
end
