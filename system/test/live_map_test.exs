defmodule Morphogen.LiveMapTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Cell, LiveMap, Placement, Proxy, TestRemote}

  # the tree as the processes themselves know it: each was started by the first of its ancestors
  defp running do
    top = Process.whereis(Morphogen.Supervisor)

    for pid <- Process.list(),
        {:dictionary, dict} <- [Process.info(pid, :dictionary)],
        [first | _] = ancestors <- [Keyword.get(dict, :"$ancestors", [])],
        pid == top or Enum.any?(ancestors, &(to_pid(&1) == top)),
        into: %{},
        do: {inspect(pid), if(pid != top, do: inspect(to_pid(first)))}
  end

  defp to_pid(p) when is_pid(p), do: p
  defp to_pid(name), do: Process.whereis(name)

  defp drawn, do: Map.new(LiveMap.read(), &{&1["id"], &1["parent"]})
  defp drawn(name), do: Enum.find(LiveMap.read(), &(&1["name"] == name))

  setup do
    {:ok, r} = TestRemote.start()
    {:ok, _} = Cell.start("map cell", Morphogen.TestCell, 0)
    spec = %{intent: "a store", kpis: %{}, role: :health_check, probe_every_ms: 20, endpoint: %{remote: r}}
    {:ok, _} = Proxy.start({:proxy, "store"}, Morphogen.TestTemplate, spec)
    on_exit(fn -> Enum.each(["map cell", {:proxy, "store"}], &Placement.stop/1) end)
    %{remote: r}
  end

  test "the map is the running tree, before and after its parts are killed and stopped" do
    assert map_size(running()) >= 8
    assert drawn() == running()

    old = Placement.whereis("map cell")
    Process.exit(old, :kill)
    eventually(fn -> (p = Placement.whereis("map cell")) && p != old end)
    eventually(fn -> drawn() == running() end)
    refute Map.has_key?(drawn(), inspect(old))
    assert drawn("map cell")["id"] == inspect(Placement.whereis("map cell"))

    kill_and_wait(Morphogen.CellSupervisor)
    eventually(fn -> drawn("map cell") && drawn(~s({:proxy, "store"})) end)
    eventually(fn -> drawn() == running() end)

    Placement.stop("map cell")
    assert drawn("map cell") == nil
    assert drawn() == running()
  end

  test "a cell and a proxy say what they are for, and the proxy how its component is", %{remote: r} do
    assert %{"kind" => "cell", "module" => "Morphogen.TestCell", "privacy" => "local_only", "risk" => "high"} =
             cell = drawn("map cell")

    assert cell["intent"] =~ "echo"
    assert cell["kpis"] == %{"p95_ms" => 5}
    proxy = fn -> drawn(~s({:proxy, "store"})) end
    eventually(fn -> proxy.()["status"] == "up" end)
    assert %{"kind" => "proxy", "role" => "health_check", "template" => "Morphogen.TestTemplate"} = proxy.()
    TestRemote.set_healthy(r, false)
    eventually(fn -> proxy.()["status"] == "down" end)
  end

  test "a cell that is busy still shows up" do
    pid = Placement.whereis("map cell")
    :sys.suspend(pid)
    assert drawn("map cell")["intent"] =~ "echo"
    :sys.resume(pid)
  end
end
