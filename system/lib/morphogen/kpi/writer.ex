defmodule Morphogen.Kpi.Writer do
  @moduledoc """
  The one writer of work items (`Morphogen.Kpi.WorkItem`), for all KPIs.

  An evaluator says what it found, and says its latest again each second. For each item the writer keeps what the file
  does not say yet, folded into a few events however many there were, so a disk that is stuck for a day costs no more
  memory than one that is stuck for a second, and the file is right once it works again. Said again, the same event
  changes nothing; a writer that was restarted hears from it where the KPI stands.

  Files are touched only in one process beside this one, so this one always answers. That process is linked: whatever
  ends the writer ends it too, and if a call to the disk was stuck, it ends when the call returns, before the next.
  The writer does not belong to `Morphogen.Kpi`, so reading the KPI file again neither waits for it nor starts a second.

  It reports as the evaluators do: `kpi.work`, the file written, and `kpi.unfiled`, why one could not be, or that the
  disk has not answered for 30 seconds. A write that failed is tried again after 30 seconds; other items don't wait.
  """
  use GenServer
  alias Morphogen.Kpi.{Evaluator, WorkItem}

  @retry 30_000

  def start_link(opts \\ []), do: GenServer.start_link(__MODULE__, opts, name: __MODULE__)

  @doc "A `kpi.breach` or `kpi.cleared` of `pattern`, for its item in the folder `dir`. Never blocks or fails the caller."
  def want(dir, pattern, event), do: GenServer.cast(__MODULE__, {:want, dir, pattern, event})

  @impl true
  def init(_opts) do
    Process.flag(:trap_exit, true)
    {:ok, %{wanted: %{}, seen: %{}, held: MapSet.new(), work: nil}}
  end

  @impl true
  def handle_cast({:want, dir, pattern, event}, s) do
    key = {dir, pattern["name"]}

    if s.seen[key] == event,
      do: {:noreply, s},
      else: {:noreply, %{s | seen: Map.put(s.seen, key, event)} |> fold(key, pattern, [event]) |> next()}
  end

  @impl true
  def handle_info({:DOWN, ref, :process, _, result}, %{work: %{ref: ref} = work} = s) do
    s = %{s | work: nil}

    case result do
      {:filed, {:ok, path}} ->
        if path, do: report("kpi.work", work.key, %{"file" => path})
        {:noreply, next(s)}

      reason ->
        reason = with {:filed, {:error, why}} <- reason, do: why
        report("kpi.unfiled", work.key, %{"reason" => inspect(reason, limit: 5)})
        Process.send_after(self(), {:retry, work.key}, @retry)
        # what came meanwhile goes on from what was not written
        {pattern, later} = Map.get(s.wanted, work.key, {work.pattern, []})
        s = %{s | wanted: Map.put(s.wanted, work.key, {pattern, work.events}), held: MapSet.put(s.held, work.key)}
        {:noreply, s |> fold(work.key, pattern, later) |> next()}
    end
  end

  def handle_info({:retry, key}, s), do: {:noreply, next(%{s | held: MapSet.delete(s.held, key)})}

  def handle_info({:slow, ref}, %{work: %{ref: ref, key: key}} = s) do
    report("kpi.unfiled", key, %{"reason" => "the disk has not answered for #{div(@retry, 1000)} s"})
    {:noreply, s}
  end

  def handle_info(_, s), do: {:noreply, s}

  defp fold(s, key, pattern, events) do
    {_, before} = Map.get(s.wanted, key, {pattern, []})
    put_in(s.wanted[key], {pattern, Enum.reduce(events, before, &WorkItem.add(&2, &1))})
  end

  defp next(%{work: nil} = s) do
    case Enum.find(s.wanted, fn {key, _} -> key not in s.held end) do
      nil ->
        s

      {{dir, _} = key, {pattern, events}} ->
        write = fn -> exit({:filed, WorkItem.record(dir, pattern, events)}) end
        {_pid, ref} = Process.spawn(write, [:link, :monitor])
        Process.send_after(self(), {:slow, ref}, @retry)
        %{s | wanted: Map.delete(s.wanted, key), work: %{ref: ref, key: key, pattern: pattern, events: events}}
    end
  end

  defp next(s), do: s

  defp report(kind, {_, name}, fields), do: Evaluator.report(Map.merge(fields, %{"kind" => kind, "pattern" => name}))
end
