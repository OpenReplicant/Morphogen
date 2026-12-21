defmodule Morphogen.WorkItemTest do
  @moduledoc "A breach becomes a file that somebody can pick up."
  use ExUnit.Case, async: false
  import ExUnit.CaptureLog
  import Morphogen.TestHelpers
  alias Morphogen.{Kpi, LiveMap, Observe, Placement}
  alias Morphogen.Cell.Loop
  alias Morphogen.Kpi.{Window, WorkItem, Writer}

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
      # with what it still wants to write
      kill_and_wait(Writer)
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

  defp record(dir, pattern, event), do: WorkItem.record(dir, pattern, [event])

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
    {:ok, path} = record(ctx.work, ctx.pattern, breach(10, 11))

    first = item(ctx)
    assert %{"kind" => "kpi.breach", "status" => "breach", "breaches" => 1, "ended" => nil} = first
    assert first["began"] == iso(10)
    assert first["kpi"] == Map.drop(ctx.pattern, ["late_s", "about"])
    assert first["observed"] == %{"value" => 3000, "events" => 4, "since" => iso(10), "at" => iso(11)}
    assert first["cell"] == %{"name" => ctx.cell, "intent" => "route a message", "kpis" => %{"ms" => "under 2 s"}}
    assert %{"from" => from, "to" => to, "ledger" => ledger} = first["evidence"]
    assert {from, to} == {iso(7), iso(11)}
    assert ledger == Path.join(ctx.dir, "ledger.jsonl") and File.exists?(ledger)

    {:ok, ^path} = record(ctx.work, ctx.pattern, cleared(20, 100))
    assert %{"status" => "recovered", "breaches" => 1, "ended" => ended} = item(ctx)
    assert ended == %{"value" => 100, "at" => iso(20)}

    # the cell is gone by now; what was known of it stays
    Placement.stop(ctx.cell)
    {:ok, ^path} = record(ctx.work, ctx.pattern, breach(30, 31, 5000))
    again = item(ctx)
    assert %{"status" => "breach", "breaches" => 2, "observed" => %{"value" => 5000}, "ended" => ^ended} = again
    assert {again["began"], again["cell"]} == {first["began"], first["cell"]}
    assert %{"from" => ^from, "ledger" => ^ledger} = again["evidence"]

    {:ok, ^path} = record(ctx.work, ctx.pattern, cleared(40, nil))
    assert %{"status" => "no events", "ended" => %{"value" => nil}} = item(ctx)
    assert File.ls!(ctx.work) == ["slow.json"]
  end

  test "an item is open while its file is there", ctx do
    assert {:ok, nil} = record(ctx.work, ctx.pattern, cleared(5, 1))
    {:ok, path} = record(ctx.work, ctx.pattern, breach(10, 11))
    File.rm!(path)
    assert {:ok, nil} = record(ctx.work, ctx.pattern, cleared(20, 1))
    refute File.exists?(path)
    {:ok, ^path} = record(ctx.work, ctx.pattern, breach(30, 31))
    assert %{"breaches" => 1, "began" => began} = item(ctx)
    assert began == iso(30)
  end

  test "a name with a path in it stays in the folder; a file that is not an item is left as it is", ctx do
    for name <- ["../out", "a/b", "a b", "a%2Fb"] do
      {:ok, path} = record(ctx.work, %{ctx.pattern | "name" => name}, breach(1, 2))
      assert Path.expand(path) |> Path.dirname() == ctx.work
      assert item(ctx, name)["kpi"]["name"] == name
    end

    assert length(File.ls!(ctx.work)) == 4
    path = WorkItem.path(ctx.work, "slow")

    for text <- ["{", "[]"] do
      File.write!(path, text)
      assert {:error, _} = record(ctx.work, ctx.pattern, breach(1, 2))
      assert File.read!(path) == text
    end
  end

  test "a folder is made with its parents; under a link to nothing it is an error", ctx do
    deep = Path.join(ctx.dir, "a/b/c")
    assert {:ok, path} = record(deep, ctx.pattern, breach(1, 2))
    assert File.exists?(path)

    link = Path.join(ctx.dir, "unmounted")
    File.ln_s!(Path.join(ctx.dir, "nowhere"), link)

    for dir <- [Path.join(link, "work"), Path.join(link, "a/work")],
        do: assert({:error, :enoent} = within(1_000, fn -> record(dir, ctx.pattern, breach(1, 2)) end))
  end

  test "a reader never sees half an item", ctx do
    {:ok, path} = record(ctx.work, ctx.pattern, breach(0, 1))
    big = put_in(ctx.pattern, ["select", "eq"], String.duplicate("x", 200_000))

    writer =
      Task.async(fn -> for n <- 1..60, do: {:ok, _} = record(ctx.work, big, breach(n, n + 1)) end)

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
    start = System.os_time(:millisecond)
    File.write!(ctx.work, "")

    log =
      capture_log(fn ->
        watch(ctx, ctx.pattern, ctx.work)
        report(ctx, 3000)

        assert eventually(
                 fn -> Enum.any?(Observe.recent(), &(&1["kind"] == "kpi.unfiled" and &1["at_ms"] >= start)) end,
                 8_000
               )
      end)

    assert log =~ ~r/\[warning\] kpi.unfiled \{.*"pattern":"slow"/
    [evaluator] = Kpi.evaluators()
    assert eventually(fn -> not breached?() end, 10_000)
    assert hd(Kpi.evaluators()) == evaluator

    # thirty seconds on: the breach and its end are both recorded
    File.rm!(ctx.work)
    retry()
    assert eventually(fn -> status(ctx) == "no events" end, 8_000)
    assert item(ctx)["observed"]["value"] == 3000
  end

  test "with no folder named nothing is written", ctx do
    watch(ctx, ctx.pattern, nil)
    report(ctx, 3000)
    assert eventually(&breached?/0, 8_000)
    assert File.ls!(ctx.dir) == ["kpis.json"]
  end

  ## A disk that does not answer: a FIFO in the item's place, which nobody writes to

  defp hang(ctx) do
    File.mkdir_p!(ctx.work)
    fifo = WorkItem.path(ctx.work, "slow")
    {_, 0} = System.cmd("mkfifo", [fifo])
    # not with File, which may be what is stuck
    on_exit(fn -> :os.cmd(~c"if [ -p '#{fifo}' ]; then : <> '#{fifo}'; fi") end)
    fifo
  end

  # it works again, and there was no item
  defp unhang(fifo), do: :os.cmd(~c"mv '#{fifo}' '#{fifo}.fifo'; : <> '#{fifo}.fifo'; rm '#{fifo}.fifo'")

  # thirty seconds on
  defp retry do
    for {key, _} <- :sys.get_state(Writer).wanted, do: send(Writer, {:retry, key})
  end

  defp disk_worker do
    {:monitors, monitors} = Process.info(Process.whereis(Writer), :monitors)
    List.first(for {:process, pid} <- monitors, do: pid)
  end

  defp within(ms, f) do
    task = Task.async(f)
    result = Task.yield(task, ms) || Task.shutdown(task, :brutal_kill)
    assert {:ok, value} = result, "not done in #{ms} ms"
    value
  end

  test "a disk that hangs holds up nothing but its own write", ctx do
    fifo = hang(ctx)
    watch(ctx, ctx.pattern, ctx.work)
    report(ctx, 3000)
    assert eventually(&breached?/0, 8_000)
    Process.sleep(200)

    # files elsewhere, a ledger, the KPI file read again, and an evaluator killed
    within(1_000, fn -> File.write!(Path.join(ctx.dir, "other"), "x") end)
    within(1_000, fn -> start_cell(ctx) end)
    assert :ok = within(1_000, fn -> Kpi.reload() end)
    Process.exit(hd(Kpi.evaluators()), :kill)
    assert eventually(&watching?/0)

    # said once in the log, not a second writer
    worker = disk_worker()
    ref = :sys.get_state(Writer).work.ref
    log = capture_log(fn -> send(Writer, {:slow, ref}) && :sys.get_state(Writer) end)
    assert log =~ "the disk has not answered"
    assert disk_worker() == worker

    report(ctx, 4000)
    assert eventually(&breached?/0, 8_000)
    unhang(fifo)
    assert eventually(fn -> retry() && status(ctx) != false end, 8_000)
    assert %{"breaches" => 1, "observed" => %{"value" => 4000}} = item(ctx)
  end

  # an hour and more of a KPI that flaps every ten seconds and is in breach at the end, found in one tick
  defp burst(ctx) do
    now = System.os_time(:millisecond)
    p = Kpi.check!(ctx.pattern)
    w = Window.new(p, now - 4_000_000)
    at = Enum.to_list((now - 3_900_000)..(now - 20_000)//10_000) ++ Enum.to_list((now - 10_000)..now//500)
    events = for ms <- at, do: %{"from" => ctx.dir, "ms" => 3000, "at_ms" => ms}
    w = Enum.reduce(events, w, &Window.observe(&2, &1, now))
    {found, _} = Window.advance(w, now)
    breaches = for %{"kind" => "kpi.breach"} = b <- found, do: b
    assert length(breaches) > 300 and List.last(found)["kind"] == "kpi.breach"
    :sys.replace_state(hd(Kpi.evaluators()), &%{&1 | window: w})
    keep = spawn_link(fn -> for _ <- Stream.cycle([1]), do: report(ctx, 3000) && Process.sleep(200) end)
    {length(breaches), hd(breaches)["since_ms"], keep}
  end

  for how <- [:hangs, :fails] do
    test "hundreds of breaches and recoveries while the disk #{how} leave the item right", ctx do
      fifo = if unquote(how) == :hangs, do: hang(ctx), else: File.write!(ctx.work, "")
      watch(ctx, ctx.pattern, ctx.work)

      {count, began, keep} = burst(ctx)
      assert eventually(&breached?/0, 8_000)
      Process.sleep(300)
      assert Enum.all?(:sys.get_state(Writer).wanted, fn {_, {_, events}} -> length(events) <= 4 end)

      if unquote(how) == :hangs, do: unhang(fifo), else: File.rm!(ctx.work)
      assert eventually(fn -> retry() && status(ctx) == "breach" && item(ctx)["breaches"] == count end, 8_000)
      Process.sleep(1_500)
      assert %{"status" => "breach", "breaches" => ^count} = item = item(ctx)
      assert item["began"] == DateTime.to_iso8601(DateTime.from_unix!(began, :millisecond))
      Process.unlink(keep)
      Process.exit(keep, :kill)
    end
  end

  test "an evaluator killed in the middle of a write: the old write does not undo the new", ctx do
    {:ok, path} = record(ctx.work, ctx.pattern, breach(1, 2, 1))
    {:ok, ^path} = record(ctx.work, ctx.pattern, cleared(3, 1))
    before = Path.join(ctx.dir, "before")
    File.rename!(path, before)
    fifo = hang(ctx)
    watch(ctx, ctx.pattern, ctx.work)
    report(ctx, 3000)
    worker = eventually(&disk_worker/0, 8_000)
    :erlang.suspend_process(worker, [:asynchronous])

    # it has read the item, and stops there
    :os.cmd(
      ~c"mv '#{fifo}' '#{fifo}.fifo'; cp '#{before}' '#{fifo}'; cat '#{before}' > '#{fifo}.fifo'; rm '#{fifo}.fifo'"
    )

    Process.exit(hd(Kpi.evaluators()), :kill)
    assert eventually(&watching?/0)
    report(ctx, 4000)
    assert eventually(&breached?/0, 8_000)
    Process.sleep(500)
    :erlang.resume_process(worker)

    assert eventually(fn -> item(ctx)["observed"]["value"] == 4000 end, 8_000)
    Process.sleep(500)
    assert %{"breaches" => 2, "observed" => %{"value" => 4000}} = item(ctx)
  end

  test "a writer killed in the middle of a write takes the write with it, and hears again where the KPI stands", ctx do
    fifo = hang(ctx)
    watch(ctx, %{ctx.pattern | "window_s" => 60}, ctx.work)
    report(ctx, 3000)
    worker = eventually(&disk_worker/0, 8_000)
    [evaluator] = Kpi.evaluators()
    ref = Process.monitor(worker)
    kill_and_wait(Writer)
    unhang(fifo)
    # not by having gone on to the end of its write
    assert_receive {:DOWN, ^ref, :process, ^worker, :killed}, 2_000
    assert eventually(fn -> retry() && status(ctx) == "breach" end, 8_000)
    assert item(ctx)["breaches"] == 1
    assert Kpi.evaluators() == [evaluator]
  end

  test "a long name is cut and still its own", ctx do
    long = String.duplicate("é", 100)
    names = [long <> "a", long <> "b", String.duplicate("x", 300)]

    for name <- names do
      assert {:ok, path} = record(ctx.work, %{ctx.pattern | "name" => name}, breach(1, 2))
      assert byte_size(Path.basename(path)) <= 255
      assert item(ctx, name)["kpi"]["name"] == name
    end

    assert length(File.ls!(ctx.work)) == 3
  end

  test "events folded into a few leave the item that each in turn would have", ctx do
    :rand.seed(:exsss, {1, 2, 3})
    each = Path.join(ctx.dir, "each")

    for n <- 1..150 do
      events =
        for t <- 1..:rand.uniform(12),
            do: if(:rand.uniform(2) == 1, do: breach(t * 10, t * 10 + 1, t), else: cleared(t * 10, t))

      # from nothing, from an item in breach, and from one that has recovered
      before = Enum.take([breach(1, 2), cleared(3, 4)], rem(n, 3))
      for dir <- [ctx.work, each], do: File.rm_rf!(dir)
      for dir <- [ctx.work, each], e <- before, do: {:ok, _} = record(dir, ctx.pattern, e)
      for e <- events, do: {:ok, _} = record(each, ctx.pattern, e)

      # some written, the rest folded onto what could not be
      {first, later} = Enum.split(events, :rand.uniform(length(events)))
      fold = fn events, onto -> Enum.reduce(events, onto, &WorkItem.add(&2, &1)) end
      folded = fold.(fold.(later, []), fold.(first, []))
      assert length(folded) <= 4
      {:ok, _} = WorkItem.record(ctx.work, ctx.pattern, folded)
      read = fn dir -> with {:ok, text} <- File.read(WorkItem.path(dir, "slow")), do: JSON.decode!(text) end
      assert read.(ctx.work) == read.(each), inspect(events)
    end
  end
end
