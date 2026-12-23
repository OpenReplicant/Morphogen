defmodule Morphogen.ContainerTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{LiveMap, Placement, TestEngine}
  alias Morphogen.Cell.Container

  @image %{"Image" => "tiny", "Env" => ["KEY=not-to-be-shown"], "HostConfig" => %{"Memory" => 1_000_000}}

  defp cell(engine, name, more) do
    spec = %{intent: "a server", kpis: %{}, url: engine.url <> name, every_ms: 10, fail_after: 3}
    on_exit(fn -> Placement.stop({:container, name}) end)
    Container.start(name, Map.merge(spec, more))
  end

  defp is(name, status), do: eventually(fn -> (s = Container.status(name)).status == status && s end)

  test "it makes its container, with limits, and is up once it is well" do
    e = TestEngine.start()
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    assert TestEngine.asked(e, "a") == [:create, :start]
    c = TestEngine.get(e, "a")
    assert c.labels["morphogen.cell"] == "a"

    assert c.body["HostConfig"] == %{
             "Memory" => 1_000_000,
             "CapDrop" => ["ALL"],
             "SecurityOpt" => ["no-new-privileges"],
             "PidsLimit" => 512
           }

    TestEngine.set(e, "a", well: false)
    TestEngine.set(e, "b", well: false, labels: %{"morphogen.cell" => "b"})
    {:ok, _} = cell(e, "b", %{existing: true})
    is("b", :starting)
    Process.sleep(50)
    assert Container.status("b").status == :starting
    TestEngine.set(e, "b", well: true)
    is("b", :up)
  end

  test "a description needs an image and a memory limit, and is either one's own or somebody else's" do
    e = TestEngine.start()
    assert {:error, :say_create_or_existing} = cell(e, "a", %{})
    assert {:error, :say_create_or_existing} = cell(e, "a", %{create: @image, existing: true})
    assert {:error, :no_memory_limit} = cell(e, "a", %{create: %{"Image" => "tiny"}})
    assert {:error, :no_image} = cell(e, "a", %{create: %{}})
  end

  test "one that ends is started again, later each time" do
    e = TestEngine.start()
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    TestEngine.set(e, "a", running: false, exit: 137)
    assert is("a", :off).error == "it ended, exit code 137"
    # the first time after a second
    assert TestEngine.asked(e, "a") == [:create, :start]
    eventually(fn -> TestEngine.asked(e, "a") == [:create, :start, :start] end, 3_000)
    is("a", :up)

    label = %{"kind" => "container.failed", "container" => "a", "was" => "up"}
    assert Enum.any?(Morphogen.Observe.recent(), &(Map.take(&1, Map.keys(label)) == label))
  end

  test "one that runs but is not well is stopped and started" do
    e = TestEngine.start()
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    TestEngine.set(e, "a", well: false)
    eventually(fn -> TestEngine.asked(e, "a") == [:create, :start, :stop] end)
    TestEngine.set(e, "a", well: true)
    eventually(fn -> TestEngine.asked(e, "a") == [:create, :start, :stop, :start] end, 3_000)
    is("a", :up)
  end

  test "somebody else's container is never touched" do
    e = TestEngine.start(%{"a" => %{running: true}, "b" => %{labels: %{"morphogen.cell" => "another"}}})
    for name <- ["a", "b"], do: {:ok, _} = cell(e, name, %{create: @image})
    for name <- ["a", "b"], do: eventually(fn -> Container.status(name).error end)
    assert Container.status("a").error =~ "something else made it"
    for name <- ["a", "b"], do: Placement.stop({:container, name})
    assert TestEngine.asked(e, "a") == []
    assert TestEngine.asked(e, "b") == []
    assert TestEngine.get(e, "a").running
  end

  test "an existing one is started, never made or removed, and left as it is" do
    e = TestEngine.start(%{"a" => %{}})
    {:ok, _} = cell(e, "a", %{existing: true})
    is("a", :up)
    Placement.stop({:container, "a"})
    assert TestEngine.asked(e, "a") == [:start]
    assert TestEngine.get(e, "a").running
    {:ok, _} = cell(e, "none", %{existing: true})
    eventually(fn -> Container.status("none").error == "there is no container none" end)
    assert TestEngine.get(e, "none") == nil
  end

  test "its own stops with it" do
    e = TestEngine.start()
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    Placement.stop({:container, "a"})
    assert TestEngine.asked(e, "a") == [:create, :start, :stop]
  end

  test "a cell that dies finds its container again, which never noticed; one with another description is made anew" do
    e = TestEngine.start()
    {:ok, old} = cell(e, "a", %{create: @image})
    is("a", :up)
    Process.exit(old, :kill)
    eventually(fn -> (p = Placement.whereis({:container, "a"})) && p != old end)
    is("a", :up)
    assert TestEngine.asked(e, "a") == [:create, :start]

    Placement.stop({:container, "a"})
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    assert TestEngine.asked(e, "a") == [:create, :start, :stop, :start]

    Placement.stop({:container, "a"})
    {:ok, _} = cell(e, "a", %{create: Map.put(@image, "Image", "newer")})
    is("a", :up)
    assert TestEngine.asked(e, "a") == [:create, :start]
    assert TestEngine.get(e, "a").body["Image"] == "newer"
  end

  test "an engine that does not answer changes nothing, and is said" do
    e = TestEngine.start()
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    TestEngine.down(e, true)
    eventually(fn -> Container.status("a").error == "500: down" end)
    assert Container.status("a").status == :up
    TestEngine.down(e, false)
    eventually(fn -> Container.status("a").error == nil end)
    assert TestEngine.asked(e, "a") == [:create, :start]
  end

  test "it is on the live map, and what it is made from is not in a report of a crash" do
    e = TestEngine.start()
    {:ok, pid} = cell(e, "a", %{create: fn -> @image end})
    is("a", :up)

    assert %{"kind" => "container", "status" => "up", "intent" => "a server"} =
             Enum.find(LiveMap.read(), &(&1["name"] == "a"))

    refute inspect(:sys.get_status(pid), limit: :infinity, printable_limit: :infinity) =~ "not-to-be-shown"
  end
end
