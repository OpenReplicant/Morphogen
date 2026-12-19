defmodule Morphogen.Observe do
  @moduledoc """
  The Monitor step: what cells, proxies and evaluators report, and the spans `Morphogen.Otlp` receives, come in here
  and go on to the KPI evaluators (`Morphogen.Kpi`). The last few are kept in memory for inspection.

  An event is a JSON-shaped map with a `"kind"` and a time, `"at_ms"` (Unix time in ms; now, unless the event has one).
  """
  use GenServer

  @keep 200

  def start_link(opts \\ []), do: GenServer.start_link(__MODULE__, opts, name: __MODULE__)

  @doc "Reports an event. Never blocks or fails the caller, even while this process restarts."
  def emit(event) when is_map(event), do: GenServer.cast(__MODULE__, {:emit, stamp(event)})

  @doc "Takes in many events and returns once they are on their way; exits if this process is down or too busy."
  def take(events) when is_list(events), do: GenServer.call(__MODULE__, {:take, Enum.map(events, &stamp/1)})

  defp stamp(event), do: Map.put_new_lazy(event, "at_ms", fn -> System.os_time(:millisecond) end)

  @doc "The most recent events, newest first."
  def recent, do: GenServer.call(__MODULE__, :recent)

  @impl true
  def init(_opts), do: {:ok, []}

  @impl true
  def handle_cast({:emit, event}, kept), do: {:noreply, pass_on([event], kept)}

  @impl true
  def handle_call({:take, events}, _from, kept), do: {:reply, :ok, pass_on(events, kept)}
  def handle_call(:recent, _from, kept), do: {:reply, kept, kept}

  defp pass_on(events, kept) do
    Morphogen.Kpi.feed(events)
    events |> Enum.reverse(kept) |> Enum.take(@keep)
  end
end
