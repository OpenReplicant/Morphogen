defmodule Morphogen.Match do
  @moduledoc """
  The Analyze step: matches each observed event against the triggers and keeps the recent matches.

  A trigger is data, not code: `%{"id" => id, "when" => %{field => value}}` matches an event whose fields equal every
  pair in `"when"`. Triggers come from `config :morphogen, :triggers` and are read again on every start, so a restart
  loses none. Skill triggers (build step 4) and windowed KPI patterns with dispatch to a skill or System 2 (step 6)
  replace this stub; dispatching a match to Cascode's loop comes with them.
  """
  use GenServer

  def start_link(opts \\ []), do: GenServer.start_link(__MODULE__, opts, name: __MODULE__)

  @doc "Feeds one event (from `Morphogen.Observe`)."
  def feed(event), do: GenServer.cast(__MODULE__, {:feed, event})

  @doc "The triggers in force."
  def triggers, do: GenServer.call(__MODULE__, :triggers)

  @doc "Reads the triggers from the application environment again."
  def reload, do: GenServer.call(__MODULE__, :reload)

  @doc "Whether `event` meets `trigger`."
  def matches?(%{"when" => w}, event) when is_map(w), do: Enum.all?(w, fn {k, v} -> Map.get(event, k) == v end)
  def matches?(_, _), do: false

  @doc "The most recent matches, newest first: `%{\"trigger\" => id, \"event\" => event}`."
  def recent, do: GenServer.call(__MODULE__, :recent)

  @keep 200

  @impl true
  def init(_opts), do: {:ok, %{triggers: load(), matches: []}}

  @impl true
  def handle_cast({:feed, event}, s) do
    new = for t <- s.triggers, matches?(t, event), do: %{"trigger" => t["id"], "event" => event}
    {:noreply, %{s | matches: Enum.take(Enum.reverse(new) ++ s.matches, @keep)}}
  end

  @impl true
  def handle_call(:triggers, _from, s), do: {:reply, s.triggers, s}
  def handle_call(:recent, _from, s), do: {:reply, s.matches, s}
  def handle_call(:reload, _from, s), do: {:reply, :ok, %{s | triggers: load()}}

  defp load, do: Application.get_env(:morphogen, :triggers, [])
end
