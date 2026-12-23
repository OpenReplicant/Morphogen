defmodule Morphogen.PodmanTest do
  @moduledoc """
  The same with the real engine, since the other tests only believe what `Morphogen.TestEngine` says of it:

      ENGINE_SOCKET=$XDG_RUNTIME_DIR/podman/podman.sock mix test --only podman

  It needs the image below, and the ports 8170 to 8172 of 127.0.0.1, and removes what it made.
  """
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Door, Engine, Lease, Placement}
  alias Morphogen.Cell.Container

  @moduletag :podman
  @image "docker.io/library/caddy:2.11.9-alpine"

  # two servers that say their name, of a pretended size: only one has room at a time
  setup do
    Application.put_env(:morphogen, :engine, System.fetch_env!("ENGINE_SOCKET"))
    {:ok, _} = Lease.start("gpu", %{intent: "a pretended card", kpis: %{}, size: 7.5, unit: "GB"})

    for {name, port, size} <- [{"morphogen-test-a", 8171, 5}, {"morphogen-test-b", 8172, 4}] do
      create = %{
        "Image" => @image,
        "Cmd" => ["caddy", "respond", "--listen", ":8080", "I am #{name}"],
        "ExposedPorts" => %{"8080/tcp" => %{}},
        "HostConfig" => %{
          "Memory" => 100_000_000,
          "ReadonlyRootfs" => true,
          # caddy's file asks for it, and would not run without
          "CapAdd" => ["NET_BIND_SERVICE"],
          "PortBindings" => %{"8080/tcp" => [%{"HostIp" => "127.0.0.1", "HostPort" => "#{port}"}]}
        }
      }

      spec = %{intent: name, kpis: %{}, create: create, url: "http://127.0.0.1:#{port}", needs: {"gpu", size}}
      {:ok, _} = Container.start(name, Map.merge(spec, %{idle_s: 1, every_ms: 200, stop_s: 1}))
    end

    start_supervised!({Door, port: 8170})

    on_exit(fn ->
      for name <- ["morphogen-test-a", "morphogen-test-b"] do
        Placement.stop({:container, name})
        Engine.stop(name, 0)
        Engine.remove(name)
      end

      Placement.stop({:resource, "gpu"})
    end)
  end

  defp say(name) do
    post = {"http://127.0.0.1:8170/use/#{name}/hello", [], ~c"application/json", "{}"}
    {:ok, {{_, code, _}, _, body}} = :httpc.request(:post, post, [], body_format: :binary)
    {code, body}
  end

  defp person(what) do
    post = {"http://127.0.0.1:8170/resources/gpu/#{what}", [], ~c"application/json", ~s({"by": "pete"})}
    {:ok, {{_, code, _}, _, _}} = :httpc.request(:post, post, [], [])
    code
  end

  defp running do
    for name <- ["morphogen-test-a", "morphogen-test-b"],
        match?({:ok, %{running: true}}, Engine.look(name)),
        do: String.last(name)
  end

  test "two containers take turns, a person has it released and takes it, and one that is killed is started again" do
    assert running() == []
    assert say("morphogen-test-a") == {200, "I am morphogen-test-a"}
    assert running() == ["a"]
    assert say("morphogen-test-b") == {200, "I am morphogen-test-b"}
    assert running() == ["b"]
    # both at once, many times: each is answered
    names = for n <- 1..6, do: Enum.at(["morphogen-test-a", "morphogen-test-b"], rem(n, 2))
    answers = Task.async_stream(names, &say/1, timeout: 60_000, max_concurrency: 6)
    assert Enum.map(answers, &elem(&1, 1)) == Enum.map(names, &{200, "I am #{&1}"})

    assert person("release") == 200
    assert running() == []
    assert say("morphogen-test-a") == {200, "I am morphogen-test-a"}
    assert person("mine") == 200
    assert running() == []
    assert {503, why} = say("morphogen-test-a")
    assert why =~ "taken by pete"
    assert person("open") == 200

    assert say("morphogen-test-a") == {200, "I am morphogen-test-a"}
    {_, 0} = System.cmd("podman", ["kill", "morphogen-test-a"], stderr_to_stdout: true)
    eventually(fn -> Container.status("morphogen-test-a").error == "it ended, exit code 137" end, 5_000)
    assert say("morphogen-test-a") == {200, "I am morphogen-test-a"}
    eventually(fn -> running() == [] end, 10_000)
  end

  test "one that can't start says why, with the last words it wrote" do
    create = %{"Image" => @image, "Cmd" => ["caddy", "no-such-command"], "HostConfig" => %{"Memory" => 100_000_000}}
    create = put_in(create["HostConfig"]["CapAdd"], ["NET_BIND_SERVICE"])
    spec = %{intent: "fails", kpis: %{}, create: create, url: "http://127.0.0.1:8173", needs: {"gpu", 1}, every_ms: 200}
    {:ok, _} = Container.start("morphogen-test-c", spec)

    on_exit(fn ->
      Placement.stop({:container, "morphogen-test-c"})
      Engine.remove("morphogen-test-c")
    end)

    assert {:error, {:failed, why}} = Lease.run("morphogen-test-c", fn _ -> :ok end)
    assert why =~ "exit code 1"
    assert why =~ "unknown command"
  end
end
