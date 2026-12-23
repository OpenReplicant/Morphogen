defmodule Morphogen.DoorTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Door, Lease, Placement, TestEngine}
  alias Morphogen.Cell.Container

  setup do
    e = TestEngine.start(%{"a" => %{}, "b" => %{}})
    {:ok, _} = Lease.start("gpu", %{intent: "memory", kpis: %{}, size: 7.5})

    for name <- ["a", "b"] do
      spec = %{intent: name, kpis: %{}, existing: true, url: e.url <> name, needs: {"gpu", 5}, every_ms: 10}
      {:ok, _} = Container.start(name, spec)
    end

    port = free_port()
    start_supervised!({Door, port: port})

    on_exit(fn ->
      for name <- [{:container, "a"}, {:container, "b"}, {:resource, "gpu"}], do: Placement.stop(name)
      :ets.delete_all_objects(:morphogen_lease_book)
    end)

    Map.put(e, :door, "http://127.0.0.1:#{port}")
  end

  defp get(e, path), do: ask(:get, {e.door <> path, []})
  defp post(e, path, body \\ "{}", headers \\ []), do: ask(:post, {e.door <> path, headers, ~c"application/json", body})

  defp ask(method, request) do
    {:ok, {{_, code, _}, _, body}} = :httpc.request(method, request, [timeout: 10_000], body_format: :binary)

    case JSON.decode(body) do
      {:ok, body} -> {code, body}
      _ -> {code, body}
    end
  end

  defp eventually_up(name), do: eventually(fn -> Container.status(name).status == :up end)

  test "a request waits until the container is up, and is passed on as it is", e do
    TestEngine.set(e, "a", well: false)
    request = Task.async(fn -> post(e, "/use/a/echo?x=1&y=%2F", ~s({"q": 1})) end)
    eventually(fn -> Container.status("a").status == :starting end)
    assert Task.yield(request, 50) == nil
    TestEngine.set(e, "a", well: true)
    assert Task.await(request) == {201, ~s(POST x=1&y=%2F {"q": 1})}
    assert Lease.status("gpu").containers |> hd() |> Map.get(:users) == 0
  end

  test "an answer comes piece by piece, and holds the container until its end", e do
    {:ok, ref} =
      :httpc.request(:post, {e.door <> "/use/a/hold/one", [], ~c"application/json", "{}"}, [],
        sync: false,
        stream: :self
      )

    assert_receive {:http, {^ref, :stream_start, _}}, 2_000
    assert_receive {:http, {^ref, :stream, "first "}}, 1_000
    assert [%{name: "a", users: 1}, _] = Lease.status("gpu").containers
    assert {:error, :no_room} = Lease.run("b", fn _ -> :ok end, wait_s: 0.1)
    TestEngine.let_go(e, "one")
    assert_receive {:http, {^ref, :stream, "last"}}, 1_000
    assert_receive {:http, {^ref, :stream_end, _}}, 1_000
    assert {:ok, :ok} = Lease.run("b", fn _ -> :ok end)
  end

  test "one long answer does not hold up another", e do
    long = Task.async(fn -> post(e, "/use/a/hold/one") end)
    eventually(fn -> hd(Lease.status("gpu").containers).users == 1 end)
    for _ <- 1..3, do: assert({201, _} = post(e, "/use/a/echo"))
    TestEngine.let_go(e, "one")
    assert Task.await(long) == {200, "first last"}
  end

  test "an answer that breaks off does not look like a whole one, and gives the container back", e do
    assert {:error, _} = :httpc.request(:post, {e.door <> "/use/a/breaks", [], ~c"application/json", "{}"}, [], [])
    eventually(fn -> hd(Lease.status("gpu").containers).users == 0 end)
    assert {201, _} = post(e, "/use/a/echo")
  end

  test "a client that goes away gives the container back", e do
    %URI{port: port} = URI.parse(e.door)
    {:ok, s} = :gen_tcp.connect({127, 0, 0, 1}, port, [:binary, active: false])
    :ok = :gen_tcp.send(s, "POST /use/a/hold/gone HTTP/1.1\r\nhost: x\r\ncontent-length: 0\r\n\r\n")
    eventually(fn -> hd(Lease.status("gpu").containers).users == 1 end)
    {:ok, _} = :gen_tcp.recv(s, 0, 2_000)
    :gen_tcp.close(s)
    TestEngine.let_go(e, "gone")
    eventually(fn -> hd(Lease.status("gpu").containers).users == 0 end)
  end

  test "a GET starts nothing, and is passed on to one that is up", e do
    assert {503, %{"error" => %{"type" => "off"}}} = get(e, "/use/a/echo")
    assert TestEngine.asked(e, "a") == []
    {:ok, :ok} = Lease.run("a", fn _ -> :ok end)
    eventually_up("a")
    assert {201, "GET x=1 "} = get(e, "/use/a/echo?x=1")
  end

  test "a person takes it, is told when it is free, and gives it back; requests are told who has it", e do
    {:ok, :ok} = Lease.run("a", fn _ -> :ok end)
    assert {200, %{"held" => [%{"by" => "pete", "size" => 7.5}]}} = post(e, "/resources/gpu/mine", ~s({"by": "pete"}))
    refute TestEngine.get(e, "a").running
    assert {503, %{"error" => %{"type" => "held", "message" => why}}} = post(e, "/use/a/echo")
    assert why =~ "taken by pete (7.5, since 20"
    assert {200, %{"gpu" => %{"free" => +0.0}}} = get(e, "/resources")
    assert {200, %{"held" => []}} = post(e, "/resources/gpu/open", ~s({"by": "pete"}))
    assert {201, _} = post(e, "/use/a/echo")
    assert {200, %{"free" => 7.5}} = post(e, "/resources/gpu/release", "")
    refute TestEngine.get(e, "a").running
  end

  test "what makes no sense is refused, and so is a web page", e do
    assert {404, _} = post(e, "/use/none/echo")
    assert {404, _} = post(e, "/resources/ram/release")
    assert {404, _} = post(e, "/resources/gpu/burn")
    assert {404, _} = get(e, "/")
    for body <- ["[]", "{", ~s({"by": 1}), ~s({"sise": 3})], do: assert({400, _} = post(e, "/resources/gpu/mine", body))
    assert {503, %{"error" => %{"type" => "bad_size"}}} = post(e, "/resources/gpu/mine", ~s({"size": 99}))
    assert {403, _} = post(e, "/resources/gpu/release", "{}", [{~c"origin", ~c"http://evil.example"}])
    assert Lease.status("gpu").held == []
  end

  test "it can listen on a socket, also where one was left behind", _e do
    path = Path.join(System.tmp_dir!(), "morphogen-door-#{System.unique_integer([:positive])}.sock")
    on_exit(fn -> File.rm(path) end)
    stop_supervised!(Door)
    {:ok, l} = :gen_tcp.listen(0, ip: {:local, path})
    :gen_tcp.close(l)
    assert File.exists?(path)
    start_supervised!({Door, socket: path})
    {:ok, s} = :gen_tcp.connect({:local, path}, 0, [:binary, active: false])
    :ok = :gen_tcp.send(s, "GET /health HTTP/1.1\r\nhost: x\r\nconnection: close\r\n\r\n")
    assert {:ok, "HTTP/1.1 200 OK" <> _} = :gen_tcp.recv(s, 0, 2_000)
  end
end
