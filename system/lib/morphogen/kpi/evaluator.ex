defmodule Morphogen.Kpi.Evaluator do
  @moduledoc """
  The process that watches one KPI pattern: it feeds a `Morphogen.Kpi.Window`, and each second judges what is due.

  It reports to `Morphogen.Observe`: `kpi.breach`, `kpi.cleared`, and for a pattern with a `cell`, `kpi.plan` (that
  cell's decision on the breach: `"seq"` in its ledger, `"tier"` and `"action"`) or `kpi.unplanned` (why there is
  none). The plan is only reported; carrying one out is for the judge to allow. Each is a line in the log too, where a
  person finds it.

  A breach is handed over once. If the cell is down, or dies while deciding, it is handed over again every 30 seconds
  for as long as the breach lasts. One is decided at a time, outside this process. Events about the cell itself are
  not watched, or its own slow answer to a breach could be the next breach.

  With a `:work_dir` configured, a breach and its end are also recorded in the KPI's work item
  (`Morphogen.Kpi.WorkItem`). This process only says so to `Morphogen.Kpi.Writer`, so a disk that fails or hangs never
  stops the watching.

  The window is in memory, so a restarted evaluator starts from an empty one, and reports a breach that is still
  going on again. One that ended meanwhile is recorded as ended once a whole window has been seen without it.
  """
  use GenServer
  alias Morphogen.Kpi.{Window, Writer}
  alias Morphogen.Observe
  require Logger

  @tick 1_000
  @retry 30_000

  def start_link(pattern), do: GenServer.start_link(__MODULE__, pattern)

  @impl true
  def init(pattern) do
    Process.send_after(self(), :tick, @tick)
    s = %{pattern: pattern, window: Window.new(pattern, now()), todo: nil, task: nil, retry_at: 0}
    dir = Application.get_env(:morphogen, :work_dir)
    {:ok, label(Map.merge(s, %{work_dir: dir, latest: nil}))}
  end

  @impl true
  def handle_cast({:events, events}, s) do
    now = now()
    cell = s.pattern["cell"]
    events = if cell, do: Enum.reject(events, &(&1["cell"] == cell)), else: events
    {:noreply, %{s | window: Enum.reduce(events, s.window, &Window.observe(&2, &1, now))}}
  end

  @impl true
  def handle_info(:tick, s) do
    Process.send_after(self(), :tick, @tick)
    {found, window} = Window.advance(s.window, now())
    s = Enum.reduce(found, %{s | window: window}, &found/2)
    {:noreply, s |> hand_over() |> settle() |> file() |> label()}
  end

  def handle_info({:DOWN, ref, :process, _, result}, %{task: {ref, breach}} = s),
    do: {:noreply, done(result, breach, s)}

  def handle_info(_, s), do: {:noreply, s}

  defp found(event, s) do
    report(event)
    file(%{s | todo: if(event["kind"] == "kpi.breach", do: event), retry_at: 0, latest: event})
  end

  defp hand_over(%{todo: %{} = breach, task: nil, pattern: %{"cell" => cell}} = s) when is_binary(cell) do
    if now() >= s.retry_at do
      {_pid, ref} = spawn_monitor(fn -> decide(cell, breach) end)
      %{s | task: {ref, breach}}
    else
      s
    end
  end

  defp hand_over(s), do: s

  defp decide(cell, breach) do
    exit({:decided, Morphogen.Cell.Loop.decide(cell, breach)})
  catch
    # the call's own arguments are the rest of the reason
    :exit, {reason, {GenServer, :call, _}} -> exit(reason)
  end

  defp done({:decided, decision}, breach, s) do
    plan = Map.merge(about(s), Map.take(decision, ["seq", "tier", "action"]))
    report(Map.put(plan, "kind", "kpi.plan"))
    %{s | task: nil, todo: if(s.todo != breach, do: s.todo)}
  end

  defp done(reason, _breach, s) do
    report(Map.merge(about(s), %{"kind" => "kpi.unplanned", "reason" => inspect(reason, limit: 5)}))
    %{s | task: nil, retry_at: now() + @retry}
  end

  # nothing found in the first whole window: an item from before a restart that still says breach is out of date
  defp settle(%{latest: nil, window: %{since: nil, next: next, full: full} = w} = s) when next > full,
    do: %{s | latest: %{"kind" => "kpi.cleared", "at_ms" => next - 1000, "value" => w.value}}

  defp settle(s), do: s

  # the latest is said again each second, for a writer that was restarted
  defp file(s) do
    if s.work_dir && s.latest, do: Writer.want(s.work_dir, s.pattern, s.latest)
    s
  end

  @doc false
  # an event of this step, for `Morphogen.Observe` and the log; also the writer's
  def report(event) do
    level = if event["kind"] in ["kpi.breach", "kpi.unplanned", "kpi.unfiled"], do: :warning, else: :notice
    Logger.log(level, fn -> event["kind"] <> " " <> JSON.encode!(Map.delete(event, "kind")) end)
    Observe.emit(event)
  end

  defp about(s), do: %{"pattern" => s.pattern["name"], "cell" => s.pattern["cell"]}

  # for Morphogen.LiveMap
  defp label(s) do
    status = if s.window.breached, do: "breach", else: "ok"
    fields = Map.take(s.pattern, ["name", "aggregate", "window_s", "threshold", "hold_s", "cell"])

    Process.set_label(
      {:morphogen, Map.merge(fields, %{"kind" => "kpi", "status" => status, "skipped" => s.window.skipped})}
    )

    s
  end

  defp now, do: System.os_time(:millisecond)
end
