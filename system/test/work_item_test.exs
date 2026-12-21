defmodule Morphogen.WorkItemTest do
  @moduledoc "A breach becomes a file that somebody can pick up."
  use ExUnit.Case, async: false
  import ExUnit.CaptureLog
  import Morphogen.TestHelpers
  alias Morphogen.{Kpi, LiveMap, Observe, Placement}
  alias Morphogen.Cell.Loop
  alias Morphogen.Kpi.WorkItem

  @t0 1_766_000_000_000

  setup do
    dir = Path.join(System.tmp_dir!(), "morphogen-work-#{System.unique_integer([:positive])}")
    work = Path.join(dir, "work")
    cell = "triage #{dir}"
    File.mkdir_p!(dir)

    on_exit(fn ->
      Placement.stop(cell)
      Application.put_env(:morphogen, :kpi_file, nil)
      Application.put_env(:morphogen, :work_dir, nil)
      :ok = Kpi.reload()
      File.rm_rf!(dir)
    end)

    pattern = %{
      "name" => "slow",
      "select" => %{"field" => "from", "eq" => dir},
      "aggregate" => %{"op" => "max", "field" => "ms"},
      "window_s" => 3,
      "threshold" => %{"gt" => 2000},
      "hold_s" => 1,
      "late_s" => 0,
      "about" => cell
    }

    %{dir: dir, work: work, cell: cell, pattern: pattern}
  end

  defp start_cell(ctx) do
    spec = %{intent: "route a message", kpis: %{"ms" => "under 2 s"}}
    {:ok, _} = Loop.start(ctx.cell, spec, ledger_path: Path.join(ctx.dir, "ledger.jsonl"))
  end

  defp watch(ctx, pattern, work) do
    path = Path.join(ctx.dir, "kpis.json")
    File.write!(path, JSON.encode!(%{"patterns" => [pattern]}))
    Application.put_env(:morphogen, :kpi_file, path)
    Application.put_env(:morphogen, :work_dir, work)
    :ok = Kpi.reload()
  end

  defp report(ctx, ms), do: Observe.emit(%{"kind" => "x", "from" => ctx.dir, "ms" => ms, "text" => "a private word"})
  defp item(ctx, name \\ "slow"), do: ctx.work |> WorkItem.path(name) |> File.read!() |> JSON.decode!()
  defp status(ctx), do: File.exists?(WorkItem.path(ctx.work, "slow")) && item(ctx)["status"]
  defp watching?, do: Enum.any?(LiveMap.read(), &(&1["kind"] == "kpi"))
  defp breached?, do: Enum.any?(LiveMap.read(), &(&1["kind"] == "kpi" and &1["status"] == "breach"))

  defp breach(since_s, at_s, value \\ 3000),
    do: %{
      "kind" => "kpi.breach",
      "since_ms" => @t0 + since_s * 1000,
      "at_ms" => @t0 + at_s * 1000,
      "value" => value,
      "events" => 4
    }

  defp cleared(at_s, value), do: %{"kind" => "kpi.cleared", "at_ms" => @t0 + at_s * 1000, "value" => value}
  defp iso(s), do: DateTime.to_iso8601(DateTime.from_unix!(@t0 + s * 1000, :millisecond))

  test "an item has what the work needs, and is the same one when the KPI recovers and is breached again", ctx do
    start_cell(ctx)
    {:ok, path} = WorkItem.record(ctx.work, ctx.pattern, breach(10, 11))

    first = item(ctx)
    assert %{"kind" => "kpi.breach", "status" => "breach", "breaches" => 1, "ended" => nil} = first
    assert first["began"] == iso(10)
    assert first["kpi"] == Map.drop(ctx.pattern, ["late_s", "about"])
    assert first["observed"] == %{"value" => 3000, "events" => 4, "since" => iso(10), "at" => iso(11)}
    assert first["cell"] == %{"name" => ctx.cell, "intent" => "route a message", "kpis" => %{"ms" => "under 2 s"}}
    assert %{"from" => from, "to" => to, "ledger" => ledger} = first["evidence"]
    assert {from, to} == {iso(7), iso(11)}
    assert ledger == Path.join(ctx.dir, "ledger.jsonl") and File.exists?(ledger)

    {:ok, ^path} = WorkItem.record(ctx.work, ctx.pattern, cleared(20, 100))
    assert %{"status" => "recovered", "breaches" => 1, "ended" => ended} = item(ctx)
    assert ended == %{"value" => 100, "at" => iso(20)}

    # the cell is gone by now; what was known of it stays
    Placement.stop(ctx.cell)
    {:ok, ^path} = WorkItem.record(ctx.work, ctx.pattern, breach(30, 31, 5000))
    again = item(ctx)
    assert %{"status" => "breach", "breaches" => 2, "observed" => %{"value" => 5000}, "ended" => ^ended} = again
    assert {again["began"], again["cell"]} == {first["began"], first["cell"]}
    assert %{"from" => ^from, "ledger" => ^ledger} = again["evidence"]

    {:ok, ^path} = WorkItem.record(ctx.work, ctx.pattern, cleared(40, nil))
    assert %{"status" => "no events", "ended" => %{"value" => nil}} = item(ctx)
    assert File.ls!(ctx.work) == ["slow.json"]
  end

  test "an item is open while its file is there", ctx do
    assert {:ok, nil} = WorkItem.record(ctx.work, ctx.pattern, cleared(5, 1))
    {:ok, path} = WorkItem.record(ctx.work, ctx.pattern, breach(10, 11))
    File.rm!(path)
    assert {:ok, nil} = WorkItem.record(ctx.work, ctx.pattern, cleared(20, 1))
    refute File.exists?(path)
    {:ok, ^path} = WorkItem.record(ctx.work, ctx.pattern, breach(30, 31))
    assert %{"breaches" => 1, "began" => began} = item(ctx)
    assert began == iso(30)
  end

  test "a name with a path in it stays in the folder; a file that is not an item is left as it is", ctx do
    for name <- ["../out", "a/b", "a b", "a%2Fb"] do
      {:ok, path} = WorkItem.record(ctx.work, %{ctx.pattern | "name" => name}, breach(1, 2))
      assert Path.expand(path) |> Path.dirname() == ctx.work
      assert item(ctx, name)["kpi"]["name"] == name
    end

    assert length(File.ls!(ctx.work)) == 4
    path = WorkItem.path(ctx.work, "slow")

    for text <- ["{", "[]"] do
      File.write!(path, text)
      assert {:error, _} = WorkItem.record(ctx.work, ctx.pattern, breach(1, 2))
      assert File.read!(path) == text
    end
  end

  test "a reader never sees half an item", ctx do
    {:ok, path} = WorkItem.record(ctx.work, ctx.pattern, breach(0, 1))
    big = put_in(ctx.pattern, ["select", "eq"], String.duplicate("x", 200_000))

    writer =
      Task.async(fn -> for n <- 1..60, do: {:ok, _} = WorkItem.record(ctx.work, big, breach(n, n + 1)) end)

    reads =
      Stream.repeatedly(fn -> {:ok, %{"status" => "breach"}} = path |> File.read!() |> JSON.decode() end)
      |> Enum.take_while(fn _ -> Process.alive?(writer.pid) end)

    Task.await(writer)
    assert length(reads) > 5
    assert File.ls!(ctx.work) == ["slow.json"]
  end

  test "a sustained breach is filed, nothing private with it, and its recovery after that", ctx do
    start_cell(ctx)
    watch(ctx, ctx.pattern, ctx.work)
    report(ctx, 100)
    Process.sleep(1_500)
    refute File.exists?(ctx.work)

    log =
      capture_log(fn ->
        report(ctx, 3000)
        assert eventually(fn -> status(ctx) == "breach" end, 8_000)
        report(ctx, 3000)
        assert eventually(fn -> report(ctx, 100) && status(ctx) == "recovered" end, 10_000)
      end)

    assert log =~ "kpi.work"
    refute File.read!(WorkItem.path(ctx.work, "slow")) =~ "private"
    assert File.ls!(ctx.work) == ["slow.json"]
  end

  test "a restart in a breach goes on with its item, and one that ended meanwhile is recorded", ctx do
    watch(ctx, ctx.pattern, ctx.work)
    report(ctx, 3000)
    assert eventually(fn -> status(ctx) == "breach" end, 8_000)
    began = item(ctx)["began"]

    Process.exit(hd(Kpi.evaluators()), :kill)
    assert eventually(&watching?/0)
    report(ctx, 4000)
    assert eventually(fn -> item(ctx)["observed"]["value"] == 4000 end, 8_000)
    assert %{"status" => "breach", "breaches" => 1, "began" => ^began} = item(ctx)

    # nothing comes after this restart, so no breach is found that could end
    :ok = Kpi.reload()
    assert item(ctx)["status"] == "breach"
    assert eventually(fn -> status(ctx) == "no events" end, 10_000)
    assert File.ls!(ctx.work) == ["slow.json"]
  end

  test "a write that fails is in the log, the watching goes on, and it is tried again", ctx do
    # a file where the folder should be
    File.write!(ctx.work, "")

    log =
      capture_log(fn ->
        watch(ctx, ctx.pattern, ctx.work)
        report(ctx, 3000)
        assert eventually(fn -> Enum.any?(Observe.recent(), &(&1["kind"] == "kpi.unfiled")) end, 8_000)
      end)

    assert log =~ ~r/\[warning\] kpi.unfiled \{.*"pattern":"slow"/
    [evaluator] = Kpi.evaluators()
    assert eventually(fn -> not breached?() end, 10_000)
    assert hd(Kpi.evaluators()) == evaluator

    # thirty seconds on: the breach and its end are both recorded
    File.rm!(ctx.work)
    :sys.replace_state(evaluator, &%{&1 | file_at: 0})
    assert eventually(fn -> status(ctx) == "no events" end, 8_000)
    assert item(ctx)["observed"]["value"] == 3000
  end

  test "with no folder named nothing is written", ctx do
    watch(ctx, ctx.pattern, nil)
    report(ctx, 3000)
    assert eventually(&breached?/0, 8_000)
    assert %{unfiled: [], filing: nil} = :sys.get_state(hd(Kpi.evaluators()))
    assert File.ls!(ctx.dir) == ["kpis.json"]
  end
end
