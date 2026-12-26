defmodule Morphogen.ServiceTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{LiveMap, Placement, TestEngine}
  alias Morphogen.Cell.Service

  @image %{"Image" => "tiny", "Env" => ["KEY=not-to-be-shown"], "HostConfig" => %{"Memory" => 1_000_000}}

  defp cell(engine, name, more) do
    spec = %{intent: "a server", kpis: %{}, url: engine.url <> name, every_ms: 10, fail_after: 3}
    on_exit(fn -> Placement.stop({:service, name}) end)
    Service.start(name, Map.merge(spec, more))
  end

  defp is(name, status), do: eventually(fn -> (s = Service.status(name)).status == status && s end)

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
    assert Service.status("b").status == :starting
    TestEngine.set(e, "b", well: true)
    is("b", :up)
  end

  test "a description needs an image and a memory limit, and is either one's own or somebody else's" do
    e = TestEngine.start()
    assert {:error, :say_create_or_existing_or_program} = cell(e, "a", %{})
    assert {:error, :say_create_or_existing_or_program} = cell(e, "a", %{create: @image, existing: true})
    assert {:error, :no_memory_limit} = cell(e, "a", %{create: %{"Image" => "tiny"}})
    assert {:error, :no_image} = cell(e, "a", %{create: %{}})
  end

  test "what is not trusted keeps its wall, and what is may do without" do
    e = TestEngine.start()

    for {more, hole} <- [
          {%{"Privileged" => true}, "Privileged"},
          {%{"CapAdd" => ["NET_BIND_SERVICE", "SYS_ADMIN"]}, "CapAdd"},
          {%{"CapAdd" => ["CAP_NET_RAW"]}, "CapAdd"},
          {%{"CapDrop" => []}, "CapDrop"},
          {%{"SecurityOpt" => []}, "SecurityOpt"},
          {%{"SecurityOpt" => ["no-new-privileges", "seccomp=unconfined"]}, "SecurityOpt"},
          {%{"NetworkMode" => "host"}, "NetworkMode"},
          {%{"PidMode" => "host"}, "PidMode"},
          {%{"Binds" => ["/run/user/1000/podman/podman.sock:/engine.sock"]}, "Binds"},
          {%{"Binds" => ["/:/host:ro"]}, "Binds"},
          {%{"Mounts" => [%{"Type" => "bind", "Source" => "/run/../", "Target" => "/host"}]}, "Binds"}
        ] do
      create = Map.update!(@image, "HostConfig", &Map.merge(&1, more))
      assert {:error, {:not_for_untrusted, [^hole]}} = cell(e, "a", %{create: create})
    end

    usual = put_in(@image, ["HostConfig", "CapAdd"], ["NET_BIND_SERVICE"])
    {:ok, _} = cell(e, "b", %{create: usual})
    is("b", :up)
    host = Map.merge(@image["HostConfig"], %{"NetworkMode" => "host", "Binds" => ["/srv/models:/models:ro"]})
    {:ok, _} = cell(e, "a", %{create: %{@image | "HostConfig" => host}, trust: :trusted})
    is("a", :up)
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

    label = %{"kind" => "service.failed", "service" => "a", "was" => "up"}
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
    for name <- ["a", "b"], do: eventually(fn -> Service.status(name).error end)
    assert Service.status("a").error =~ "something else made it"
    for name <- ["a", "b"], do: Placement.stop({:service, name})
    assert TestEngine.asked(e, "a") == []
    assert TestEngine.asked(e, "b") == []
    assert TestEngine.get(e, "a").running
  end

  test "an existing one is started, never made or removed, and left as it is" do
    e = TestEngine.start(%{"a" => %{}})
    {:ok, _} = cell(e, "a", %{existing: true})
    is("a", :up)
    Placement.stop({:service, "a"})
    assert TestEngine.asked(e, "a") == [:start]
    assert TestEngine.get(e, "a").running
    {:ok, _} = cell(e, "none", %{existing: true})
    eventually(fn -> Service.status("none").error == "there is no container none" end)
    assert TestEngine.get(e, "none") == nil
  end

  test "its own stops with it" do
    e = TestEngine.start()
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    Placement.stop({:service, "a"})
    assert TestEngine.asked(e, "a") == [:create, :start, :stop]
  end

  test "a cell that dies finds its container again, which never noticed; one with another description is made anew" do
    e = TestEngine.start()
    {:ok, old} = cell(e, "a", %{create: @image})
    is("a", :up)
    Process.exit(old, :kill)
    eventually(fn -> (p = Placement.whereis({:service, "a"})) && p != old end)
    is("a", :up)
    assert TestEngine.asked(e, "a") == [:create, :start]

    Placement.stop({:service, "a"})
    {:ok, _} = cell(e, "a", %{create: @image})
    is("a", :up)
    assert TestEngine.asked(e, "a") == [:create, :start, :stop, :start]

    Placement.stop({:service, "a"})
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
    eventually(fn -> Service.status("a").error == "500: down" end)
    assert Service.status("a").status == :up
    TestEngine.down(e, false)
    eventually(fn -> Service.status("a").error == nil end)
    assert TestEngine.asked(e, "a") == [:create, :start]
  end

  test "it is on the live map, and what it is made from is not in a report of a crash" do
    e = TestEngine.start()
    {:ok, pid} = cell(e, "a", %{create: fn -> @image end})
    is("a", :up)

    assert %{"kind" => "service", "runs_as" => "container", "status" => "up", "intent" => "a server"} =
             Enum.find(LiveMap.read(), &(&1["name"] == "a"))

    refute inspect(:sys.get_status(pid), limit: :infinity, printable_limit: :infinity) =~ "not-to-be-shown"
  end
end
