defmodule Morphogen.LeaseTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Lease, Placement, TestEngine}
  alias Morphogen.Cell.Container

  # a resource of 7.5 with containers of these sizes, which something else made
  defp setup_(sizes, more \\ %{}, resource \\ %{}) do
    e = TestEngine.start(Map.new(sizes, fn {name, _} -> {name, %{}} end))
    TestEngine.sizes(e, sizes)
    {:ok, _} = Lease.start("gpu", Map.merge(%{intent: "memory", kpis: %{}, size: 7.5, unit: "GB"}, resource))

    for {name, size} <- sizes do
      spec = %{intent: name, kpis: %{}, existing: true, url: e.url <> name, needs: {"gpu", size}, every_ms: 10}
      {:ok, _} = Container.start(name, Map.merge(spec, more))
    end

    on_exit(fn ->
      for {name, _} <- sizes, do: Placement.stop({:container, name})
      Placement.stop({:resource, "gpu"})
      # what was left running is not there for the next test
      :ets.delete_all_objects(:morphogen_lease_book)
    end)

    e
  end

  # uses the container in a process of its own until told `:done`, or the test ends
  defp use_(name, opts \\ []) do
    test = self()

    pid =
      spawn_link(fn ->
        result = Lease.run(name, fn url -> send(test, {:using, name, url}) && receive(do: (:done -> :used)) end, opts)
        send(test, {:result, name, result})
      end)

    pid
  end

  defp asked(e, name), do: TestEngine.asked(e, name)
  defp of(name), do: Enum.find(Lease.status("gpu").containers, &(&1.name == name))
  defp is(name, status), do: eventually(fn -> of(name).status == status end)

  test "it is started for whoever asks, who waits until it is well, and nothing runs before" do
    e = setup_(%{"a" => 5})
    is("a", :off)
    assert asked(e, "a") == []
    TestEngine.set(e, "a", well: false)
    use_("a")
    is("a", :starting)
    refute_receive {:using, _, _}, 50
    TestEngine.set(e, "a", well: true)
    assert_receive {:using, "a", url}, 1_000
    assert url == e.url <> "a"
    # one more has room in the same container
    other = use_("a")
    assert_receive {:using, "a", _}, 1_000
    assert of("a").users == 2
    assert asked(e, "a") == [:start]
    send(other, :done)
    assert_receive {:result, "a", {:ok, :used}}, 1_000
    assert %{free: 2.5, waiting: 0} = Lease.status("gpu")
  end

  test "what has room beside the others runs beside them, to the last tenth" do
    setup_(%{"a" => 5.4, "b" => 2.1})
    use_("a")
    use_("b")
    assert_receive {:using, "a", _}, 1_000
    assert_receive {:using, "b", _}, 1_000
    assert Lease.status("gpu").free == 0
  end

  test "an idle one makes room, the one used longest ago first, and one in use never does" do
    e = setup_(%{"a" => 3, "b" => 3, "c" => 3, "d" => 6})
    for name <- ["a", "b"], do: {:ok, :ok} = Lease.run(name, fn _ -> :ok end)
    {:ok, :ok} = Lease.run("a", fn _ -> :ok end)
    {:ok, :ok} = Lease.run("c", fn _ -> :ok end)
    assert asked(e, "b") == [:start, :stop]
    assert asked(e, "a") == [:start]

    user = use_("a")
    assert_receive {:using, "a", _}, 1_000
    assert {:error, :no_room} = Lease.run("d", fn _ -> :ok end, wait_s: 0.1)
    assert TestEngine.get(e, "a").running
    use_("d")
    send(user, :done)
    assert_receive {:using, "d", _}, 1_000
    assert TestEngine.peak(e) <= 7.5
  end

  test "requests that wait for room are served in the order they came" do
    setup_(%{"a" => 5, "b" => 5})
    first = use_("a")
    assert_receive {:using, "a", _}, 1_000
    second = use_("b")
    eventually(fn -> Lease.status("gpu").waiting == 1 end)
    # a is up and could take one more, but b has waited longer
    use_("a")
    refute_receive {:using, _, _}, 50
    send(first, :done)
    assert_receive {:using, "b", _}, 1_000
    refute_receive {:using, _, _}, 50
    send(second, :done)
    assert_receive {:using, "a", _}, 1_000
  end

  test "it is let go after its idle time, which begins with the last user's end" do
    e = setup_(%{"a" => 5}, %{idle_s: 0.1})
    user = use_("a")
    assert_receive {:using, "a", _}, 1_000
    Process.sleep(200)
    assert TestEngine.get(e, "a").running
    send(user, :done)
    is("a", :off)
    assert asked(e, "a") == [:start, :stop]
  end

  test "one whose user dies is given back" do
    setup_(%{"a" => 5, "b" => 5})
    user = use_("a")
    assert_receive {:using, "a", _}, 1_000
    use_("b")
    Process.unlink(user)
    Process.exit(user, :kill)
    assert_receive {:using, "b", _}, 1_000
  end

  test "all who wait for one that can't start are told why, and its room is free again" do
    e = setup_(%{"a" => 5, "b" => 5})
    TestEngine.set(e, "a", dies: 1)
    # it is still the engine's to say that it ended
    for _ <- 1..3, do: use_("a")
    for _ <- 1..3, do: assert_receive({:result, "a", {:error, {:failed, why}}} when is_binary(why), 1_000)
    assert of("a").error == "it ended while starting, exit code 1. no room"
    assert {:ok, :ok} = Lease.run("b", fn _ -> :ok end)
    TestEngine.set(e, "a", dies: nil)
    assert {:ok, :ok} = Lease.run("a", fn _ -> :ok end)
  end

  test "one that is not well in time is stopped, and one that dies in use is started by the next request" do
    e = setup_(%{"a" => 5}, %{start_s: 0.1})
    TestEngine.set(e, "a", well: false)
    assert {:error, {:failed, "it was not well after 0.1 s"}} = Lease.run("a", fn _ -> :ok end)
    is("a", :off)
    refute TestEngine.get(e, "a").running
    TestEngine.set(e, "a", well: true)

    user = use_("a")
    assert_receive {:using, "a", _}, 1_000
    TestEngine.set(e, "a", running: false, exit: 139)
    is("a", :off)
    Process.sleep(50)
    refute TestEngine.get(e, "a").running
    use_("a")
    assert_receive {:using, "a", _}, 1_000
    send(user, :done)
    assert_receive {:result, "a", {:ok, :used}}, 1_000
    assert of("a").users == 1
  end

  describe "a person" do
    test "has it released: what is idle stops, what is in use may finish, and the next request starts again" do
      e = setup_(%{"a" => 3, "b" => 3})
      user = use_("a")
      assert_receive {:using, "a", _}, 1_000
      {:ok, :ok} = Lease.run("b", fn _ -> :ok end)
      released = Task.async(fn -> Lease.release("gpu") end)
      is("b", :off)
      assert TestEngine.get(e, "a").running
      # nobody gets in any more
      use_("a")
      refute_receive {:using, _, _}, 50
      send(user, :done)
      assert Task.await(released) == :ok
      assert_receive {:using, "a", _}, 1_000
      assert asked(e, "a") == [:start, :stop, :start]
    end

    test "waits no longer than the time it has to finish" do
      e = setup_(%{"a" => 3})
      use_("a")
      assert_receive {:using, "a", _}, 1_000
      assert :ok = Lease.release("gpu", grace_s: 0.05)
      refute TestEngine.get(e, "a").running
      assert :ok = Lease.release("gpu")
    end

    test "takes it until they say so, also over a restart" do
      file = Path.join(System.tmp_dir!(), "morphogen-held-#{System.unique_integer([:positive])}/gpu.json")
      on_exit(fn -> File.rm_rf!(Path.dirname(file)) end)
      e = setup_(%{"a" => 3}, %{}, %{file: file})
      {:ok, :ok} = Lease.run("a", fn _ -> :ok end)
      assert :ok = Lease.mine("gpu", by: "pete")
      refute TestEngine.get(e, "a").running
      assert {:error, {:held, [%{by: "pete", size: 7.5}]}} = Lease.run("a", fn _ -> :ok end)

      old = Placement.whereis({:resource, "gpu"})
      Process.exit(old, :kill)
      eventually(fn -> (p = Placement.whereis({:resource, "gpu"})) && p != old end)
      assert {:error, {:held, [%{by: "pete"}]}} = Lease.run("a", fn _ -> :ok end)
      # somebody else does not open it by the way
      :ok = Lease.open("gpu", by: "batch")
      assert {:error, {:held, _}} = Lease.run("a", fn _ -> :ok end)
      :ok = Lease.open("gpu", by: "pete")
      assert {:ok, :ok} = Lease.run("a", fn _ -> :ok end)
      assert asked(e, "a") == [:start, :stop, :start]
    end

    test "takes a part, and what still has room runs on" do
      e = setup_(%{"a" => 3, "b" => 4})
      for name <- ["b", "a"], do: {:ok, :ok} = Lease.run(name, fn _ -> :ok end)
      assert :ok = Lease.mine("gpu", by: "batch", size: 4)
      assert %{free: 0.5, held: [%{by: "batch", size: 4}]} = Lease.status("gpu")
      assert TestEngine.get(e, "a").running
      assert {:error, {:held, _}} = Lease.run("b", fn _ -> :ok end)
      assert {:error, {:held, [%{by: "batch"}]}} = Lease.mine("gpu", by: "pete", size: 5)
      assert {:error, :bad_size} = Lease.mine("gpu", by: "batch", size: 9)
      assert :ok = Lease.mine("gpu", by: "pete")
      assert Lease.status("gpu").free == 0
    end
  end

  test "its own restart, or that of a container's cell, interrupts nobody and gives no room away" do
    e = setup_(%{"a" => 5, "b" => 5})
    user = use_("a")
    assert_receive {:using, "a", _}, 1_000

    for name <- [{:resource, "gpu"}, {:container, "a"}] do
      old = Placement.whereis(name)
      Process.exit(old, :kill)
      eventually(fn -> (p = Placement.whereis(name)) && p != old end)
      is("a", :up)
      assert {:error, :no_room} = Lease.run("b", fn _ -> :ok end, wait_s: 0.1)
      assert of("a").users == 1
    end

    assert asked(e, "a") == [:start]
    send(user, :done)
    assert_receive {:result, "a", {:ok, :used}}, 1_000
    assert {:ok, :ok} = Lease.run("b", fn _ -> :ok end)
  end

  test "one that is running already when Morphogen starts counts, and is let go when idle" do
    e = TestEngine.start(%{"a" => %{running: true}})
    {:ok, _} = Lease.start("gpu", %{intent: "memory", kpis: %{}, size: 7.5})
    spec = %{intent: "a", kpis: %{}, existing: true, url: e.url <> "a", needs: {"gpu", 5}, every_ms: 10, idle_s: 0.2}
    {:ok, _} = Container.start("a", spec)

    on_exit(fn ->
      for n <- [{:container, "a"}, {:resource, "gpu"}], do: Placement.stop(n)
      :ets.delete_all_objects(:morphogen_lease_book)
    end)

    is("a", :up)
    assert Lease.status("gpu").free == 2.5
    is("a", :off)
    assert asked(e, "a") == [:stop]
  end

  test "an unknown container, one that is too big and a resource without a size are errors" do
    setup_(%{"a" => 9})
    assert {:error, {:unknown, "x"}} = Lease.run("x", fn _ -> :ok end)
    assert {:error, {:failed, "it needs 9 of 7.5"}} = Lease.run("a", fn _ -> :ok end)
    assert {:error, :no_size} = Lease.start("ram", %{intent: "x", kpis: %{}})
  end

  test "whatever is asked, by many at once, never does more run than there is room for" do
    names = %{"a" => 5, "b" => 3, "c" => 4, "d" => 2.5}
    e = setup_(names, %{idle_s: 0.02})
    for name <- Map.keys(names), do: TestEngine.set(e, name, stop_ms: 5)

    1..12
    |> Task.async_stream(
      fn n ->
        for i <- 1..15 do
          case rem(n * 7 + i * 5, 23) do
            0 -> Lease.release("gpu", grace_s: 0.01)
            1 -> Lease.mine("gpu", by: "p#{n}", size: 2) && Lease.open("gpu", by: "p#{n}")
            2 -> (pid = Placement.whereis({:resource, "gpu"})) && Process.exit(pid, :kill)
            3 -> (pid = Placement.whereis({:container, "b"})) && Process.exit(pid, :kill)
            k -> Lease.run(Enum.at(Map.keys(names), rem(k, 4)), fn _ -> Process.sleep(rem(k, 5)) end)
          end
        end
      end,
      max_concurrency: 12,
      timeout: 60_000
    )
    |> Stream.run()

    assert TestEngine.peak(e) <= 7.5
    assert TestEngine.peak(e) > 5
    # and it all still works
    for name <- Map.keys(names), do: eventually(fn -> Lease.run(name, fn _ -> :ok end) == {:ok, :ok} end)
  end
end
