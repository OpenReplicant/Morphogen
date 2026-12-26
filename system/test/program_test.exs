defmodule Morphogen.ProgramTest do
  @moduledoc "A program of this machine as a service: started, watched, stopped with all of it, and only when it is trusted."
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Lease, LiveMap, Placement, TestEngine}
  alias Morphogen.Cell.Service
  alias Morphogen.Proxy.Templates.Tcp

  @moduletag :capture_log
  # writes its number down and stays
  @stays "echo $$ >> pids; exec sleep 600"

  setup do
    dir = Path.join(System.tmp_dir!(), "morphogen-program-#{System.unique_integer([:positive])}")
    File.mkdir_p!(dir)

    on_exit(fn ->
      Placement.stop({:service, "p"})
      Placement.stop({:resource, "gpu"})
      :ets.delete_all_objects(:morphogen_lease_book)
      File.rm_rf!(dir)
    end)

    %{dir: dir}
  end

  defp start(dir, script, more \\ %{}) do
    spec = %{intent: "a program", kpis: %{}, trust: :trusted, memory: :no_limit, cd: dir, every_ms: 10, stop_s: 1}
    Service.start("p", spec |> Map.put(:program, ["sh", "-c", script]) |> Map.merge(more))
  end

  defp is(status), do: eventually(fn -> (s = Service.status("p")).status == status && s end, 5_000)

  defp pids(dir, n) do
    eventually(
      fn ->
        with {:ok, text} <- File.read(Path.join(dir, "pids")),
             pids when length(pids) >= n <- String.split(text),
             do: pids,
             else: (_ -> false)
      end,
      5_000
    )
  end

  defp gone?(pids), do: not Enum.any?(pids, &File.exists?("/proc/#{&1}"))

  test "it runs, is on the live map, and ends with its cell, with what it started and what does not listen", %{dir: dir} do
    {:ok, _} = start(dir, "trap '' TERM; echo $$ >> pids; sh -c 'echo $$ >> pids; sleep 600' & wait; sleep 600")
    is(:up)
    pids = pids(dir, 2)
    refute gone?(pids)
    drawn = Enum.find(LiveMap.read(), &(&1["kind"] == "service" and &1["name"] == "p"))
    assert %{"runs_as" => "program", "trust" => "trusted", "status" => "up"} = drawn
    Placement.stop({:service, "p"})
    eventually(fn -> gone?(pids) end, 5_000)
  end

  test "only what is trusted runs as a program, and it must say what memory it may have", %{dir: dir} do
    assert {:error, :a_program_must_be_trusted} = start(dir, @stays, %{trust: :untrusted})
    assert {:error, {:bad_trust, :rather}} = start(dir, @stays, %{trust: :rather})
    assert {:error, :no_memory_limit} = start(dir, @stays, %{memory: nil})
    assert {:error, {:no_such_program, "no-such-program"}} = start(dir, @stays, %{program: ["no-such-program"]})
    assert {:error, {:no_such_folder, _}} = start(dir, @stays, %{cd: "/no/such/folder"})
    assert {:error, :bad_env} = start(dir, @stays, %{env: %{"A" => 1}})
    assert {:error, :say_create_or_existing_or_program} = start(dir, @stays, %{existing: true})
    assert {:error, {:bad_health, "health"}} = start(dir, @stays, %{url: "http://127.0.0.1:1", health: "health"})
    refute File.exists?(Path.join(dir, "pids"))
  end

  test "one that ends is started again after a second, and one that can't start says its last words", %{dir: dir} do
    {:ok, _} = start(dir, @stays)
    is(:up)
    [first] = pids(dir, 1)
    System.cmd("kill", ["-KILL", first])
    assert is(:off).error == "it ended, exit code 137, killed"
    assert [^first, second] = pids(dir, 2)
    is(:up)
    refute gone?([second])
    Placement.stop({:service, "p"})

    {:ok, _} = start(dir, "echo no such model; exit 3", %{health: {Tcp, %{host: "127.0.0.1", port: free_port()}}})
    eventually(fn -> Service.status("p").error == "it ended while starting, exit code 3. no such model" end, 5_000)
  end

  test "a cell that dies finds its program again, which never noticed", %{dir: dir} do
    {:ok, old} = start(dir, @stays)
    is(:up)
    [pid] = pids(dir, 1)
    Process.exit(old, :kill)
    eventually(fn -> (p = Placement.whereis({:service, "p"})) && p != old end)
    is(:up)
    Process.sleep(50)
    assert pids(dir, 1) == [pid]
    refute gone?([pid])
  end

  test "when what holds the programs dies, they end, and are started again", %{dir: dir} do
    {:ok, _} = start(dir, @stays)
    is(:up)
    [first] = pids(dir, 1)

    for {part, n} <- [{Morphogen.Driver.Program.Names, 2}, {Morphogen.Driver.Program, 3}] do
      Process.exit(Process.whereis(part), :kill)
      pids = pids(dir, n)
      is(:up)
      eventually(fn -> gone?(Enum.drop(pids, -1)) end, 5_000)
      refute gone?([List.last(pids)])
    end

    assert hd(pids(dir, 3)) == first
  end

  test "it gets its own variables and none of ours, and they are in no report of a crash", %{dir: dir} do
    System.put_env("MORPHOGEN_TEST_SECRET", "ours")
    on_exit(fn -> System.delete_env("MORPHOGEN_TEST_SECRET") end)

    {:ok, cell} =
      start(dir, "env > env.new; mv env.new env; exec sleep 600", %{env: fn -> %{"KEY" => "not-to-be-shown"} end})

    is(:up)
    env = eventually(fn -> with({:ok, text} <- File.read(Path.join(dir, "env")), do: text, else: (_ -> false)) end)
    assert env =~ "KEY=not-to-be-shown"
    assert env =~ "PATH="
    refute env =~ "MORPHOGEN_TEST_SECRET"

    [{_, holder, _, _}] = DynamicSupervisor.which_children(Morphogen.Driver.Program.Held)
    for pid <- [cell, holder], do: refute(inspect(:sys.get_status(pid), limit: :infinity) =~ "not-to-be-shown")
    Placement.stop({:service, "p"})
    assert DynamicSupervisor.which_children(Morphogen.Driver.Program.Held) == []
  end

  test "it is well by a port that it listens on, and stopped and started when it is not", %{dir: dir} do
    {:ok, listener} = :gen_tcp.listen(0, ip: {127, 0, 0, 1})
    {:ok, port} = :inet.port(listener)
    {:ok, _} = start(dir, @stays, %{health: {Tcp, %{host: "127.0.0.1", port: port}}, fail_after: 2})
    is(:up)
    [first] = pids(dir, 1)
    :gen_tcp.close(listener)
    eventually(fn -> gone?([first]) end, 5_000)
    assert Service.status("p").error == "it runs but was not well 2 times"
  end

  test "it takes its share of a resource by turns, and a request is passed on to it", %{dir: dir} do
    e = TestEngine.start(%{"p" => %{running: true}})
    {:ok, _} = Lease.start("gpu", %{intent: "memory", kpis: %{}, size: 8, unit: "GB"})
    {:ok, _} = start(dir, @stays, %{url: e.url <> "p", needs: {"gpu", 5}, idle_s: 0.2})
    is(:off)
    refute File.exists?(Path.join(dir, "pids"))
    assert {:ok, %{status: 200}} = Service.call("p", %{method: :get, path: "/health"})
    [pid] = pids(dir, 1)
    is(:off)
    eventually(fn -> gone?([pid]) end)
    assert {:error, {:unknown, _}} = Lease.run("q", & &1)
  end

  test "a request to one that is not up says how it is", %{dir: dir} do
    {:ok, _} = start(dir, @stays)
    is(:up)
    assert {:error, :no_protocol} = Service.call("p", %{method: :get, path: "/"})
    Placement.stop({:service, "p"})
    {:ok, _} = start(dir, @stays, %{url: "http://127.0.0.1:#{free_port()}"})
    is(:starting)
    assert {:error, {:starting, nil}} = Service.call("p", %{method: :get, path: "/"})
  end

  @tag :systemd
  test "over its memory limit it is killed, and we are not", %{dir: dir} do
    {:ok, _} = start(dir, "x=$(head -c 200000000 /dev/zero | tr '\\0' a); sleep 600", %{memory: 30_000_000})
    assert eventually(fn -> Service.status("p").error end, 10_000) == "it ended, exit code 137, killed"
  end
end
