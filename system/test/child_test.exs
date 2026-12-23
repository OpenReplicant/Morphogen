defmodule Morphogen.ChildTest do
  @moduledoc "A child of the configuration that fails over and over takes nothing else with it."
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{LiveMap, Observe}

  @moduletag :capture_log

  # a part that will not start while it is told so, as one whose database is away
  defmodule Part do
    use GenServer
    def start_link(gate), do: GenServer.start_link(__MODULE__, gate, name: __MODULE__)
    @impl true
    def init(gate), do: if(Agent.get(gate, & &1), do: {:ok, gate}, else: {:stop, :away})
  end

  setup do
    {:ok, _} = Application.ensure_all_started(:morphogen)
    before = Application.get_env(:morphogen, :restart_intensity)
    Application.put_env(:morphogen, :restart_intensity, {3, 5})
    on_exit(fn -> Application.put_env(:morphogen, :restart_intensity, before) end)
    %{gate: start_supervised!({Agent, fn -> true end})}
  end

  test "one that keeps failing is down on the map, its neighbour runs on, and it comes back", %{gate: gate} do
    neighbour = {Morphogen.Child, Supervisor.child_spec({Agent, fn -> :there end}, id: :neighbour)}

    {:ok, top} =
      Supervisor.start_link([{Morphogen.Child, {Part, gate}}, neighbour], strategy: :one_for_one, max_restarts: 0)

    status = fn ->
      Enum.find_value(LiveMap.read(top), &(&1["kind"] == "child" and &1["name"] =~ "Part" and &1["status"]))
    end

    others = fn -> for {id, pid, _, _} <- Supervisor.which_children(top), do: {id, pid} end
    before = others.()
    assert eventually(fn -> status.() == "up" end)

    Agent.update(gate, fn _ -> false end)
    Process.exit(Process.whereis(Part), :kill)
    assert eventually(fn -> status.() == "down" end)
    # it is tried again, in vain
    Process.sleep(1_500)
    assert status.() == "down"
    assert others.() == before

    Agent.update(gate, fn _ -> true end)
    assert eventually(fn -> Process.whereis(Part) end, 5_000)
    assert eventually(fn -> status.() == "up" end)
    assert others.() == before

    assert ["up", "down" | _] =
             for(%{"kind" => "child.status", "child" => c, "status" => s} <- Observe.recent(), c =~ "Part", do: s)

    Supervisor.stop(top)
  end

  test "one that cannot start with the system stops it, with the reason", %{gate: gate} do
    Process.flag(:trap_exit, true)
    Agent.update(gate, fn _ -> false end)
    assert {:error, reason} = Supervisor.start_link([{Morphogen.Child, {Part, gate}}], strategy: :one_for_one)
    assert inspect(reason, limit: :infinity) =~ ":away"
  end
end
