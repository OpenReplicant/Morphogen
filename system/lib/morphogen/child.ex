defmodule Morphogen.Child do
  @moduledoc """
  One of the `:children` of the configuration (`Morphogen.Application`), kept apart from the rest. OTP starts a child that
  fails again at once, and a few failures in a row (`:restart_intensity`) take its supervisor down with everything else
  under it: right for parts that need each other, wrong for a page and a conversation that only share a node. So each has a
  supervisor of its own; when that gives up, the child is started again after a wait, 1 s, then twice as long each time and at
  most 30 s, and nothing else notices.

  The first start is not tried again: a child that cannot start with the system stops it, with the reason.

  On the live map its keeper has the `"kind"` `"child"`, the child's name, and `"up"` or `"down"` as its `"status"`; a change of it is also in
  the log and an event for the KPIs (`child.status`).
  """
  use Supervisor

  def child_spec(spec) do
    %{id: id} = spec = Supervisor.child_spec(spec, [])
    %{id: id, type: :supervisor, start: {__MODULE__, :start_link, [spec]}}
  end

  def start_link(spec), do: Supervisor.start_link(__MODULE__, spec)

  @impl true
  def init(spec) do
    {max_restarts, max_seconds} = Application.fetch_env!(:morphogen, :restart_intensity)
    options = [strategy: :one_for_one, max_restarts: max_restarts, max_seconds: max_seconds]
    # `:temporary`: this supervisor leaves it to the keeper to start it again
    part = %{id: :part, type: :supervisor, restart: :temporary, start: {Supervisor, :start_link, [[spec], options]}}
    Supervisor.init([part, {Morphogen.Child.Keeper, {self(), inspect(spec.id), part}}], strategy: :one_for_one)
  end
end

defmodule Morphogen.Child.Keeper do
  @moduledoc false
  use GenServer
  require Logger

  @first 1_000
  @most 30_000

  def start_link(arg), do: GenServer.start_link(__MODULE__, arg)

  # which part there is can be asked only once the supervisor has finished starting
  @impl true
  def init({supervisor, name, part}),
    do: {:ok, %{supervisor: supervisor, name: name, part: part, wait: @first, since: 0}, {:continue, :look}}

  @impl true
  def handle_continue(:look, s) do
    case List.keyfind(Supervisor.which_children(s.supervisor), :part, 0) do
      {_, pid, _, _} when is_pid(pid) -> {:noreply, up(s, pid)}
      nil -> {:noreply, start(s)}
    end
  end

  @impl true
  def handle_info({:DOWN, _, :process, _, _}, s) do
    # one that ran for a while begins with the short wait again
    s = if now() - s.since > @most, do: %{s | wait: @first}, else: s
    {:noreply, again(s, "it failed too often")}
  end

  def handle_info(:start, s), do: {:noreply, start(s)}

  defp start(s) do
    case Supervisor.start_child(s.supervisor, s.part) do
      {:ok, pid} -> up(s, pid)
      {:error, _} -> again(s, "it did not start")
    end
  end

  defp up(s, pid) do
    Process.monitor(pid)
    status(s, "up")
    %{s | since: now()}
  end

  # why is in the log already, from the process that failed
  defp again(s, why) do
    Logger.error("child #{s.name}: #{why}; it is started again in #{s.wait} ms")
    status(s, "down")
    Process.send_after(self(), :start, s.wait)
    %{s | wait: min(s.wait * 2, @most)}
  end

  defp status(s, status) do
    Process.set_label({:morphogen, %{"kind" => "child", "name" => s.name, "status" => status}})
    Morphogen.Observe.emit(%{"kind" => "child.status", "child" => s.name, "status" => status})
  end

  defp now, do: System.monotonic_time(:millisecond)
end
