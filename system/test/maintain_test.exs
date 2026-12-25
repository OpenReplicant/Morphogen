defmodule Morphogen.MaintainTest do
  @moduledoc "`morphogen maintain` on a timer, with a script in its place: what it says, how it fails, and that nothing of it stays."
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{LiveMap, Maintain, Observe, Placement}

  @moduletag :capture_log

  setup do
    {:ok, _} = Application.ensure_all_started(:morphogen)
    dir = Path.join(System.tmp_dir!(), "morphogen-maintain-#{System.unique_integer([:positive])}")
    File.mkdir_p!(dir)

    on_exit(fn ->
      Placement.stop("maintain")
      File.rm_rf!(dir)
    end)

    # Observe keeps the events of earlier tests
    Process.put(:since, System.os_time(:millisecond))
    %{dir: dir}
  end

  # one that hangs, with a child and a grandchild that do not listen to TERM; their numbers go into the file `pids`
  @hangs "trap '' TERM; echo $$ >> pids; sh -c 'echo $$ >> pids; sleep 600 & echo $! >> pids; wait' & echo busy; wait; sleep 600"

  defp opts(dir, script, more),
    do: Keyword.merge([root: dir, every_min: 0.005, command: ["sh", "-c", script]], more)

  defp start(dir, script, more \\ []), do: {:ok, _} = Maintain.start(opts(dir, script, more))
  defp steps, do: for(%{"kind" => "maintain.step"} = e <- Observe.recent(), e["at_ms"] >= Process.get(:since), do: e)
  defp drawn, do: Enum.find(LiveMap.read(), &(&1["name"] == "maintain"))

  defp read(dir, name) do
    case File.read(Path.join(dir, name)) do
      {:ok, text} -> text
      _ -> ""
    end
  end

  defp pids(dir, n \\ 3) do
    eventually(
      fn ->
        pids = dir |> read("pids") |> String.split()
        length(pids) >= n && pids
      end,
      5_000
    )
  end

  defp gone?(pids), do: not Enum.any?(pids, &File.exists?("/proc/#{&1}"))

  test "each turn is a step; what it says is an event and on the map, and a failure is followed by the next turn", %{
    dir: dir
  } do
    start(dir, "echo x >> n; echo first; echo \"$(wc -l < n) in $(pwd)\"; [ $(wc -l < n) != 1 ] || exit 2")

    # the first two, oldest first; on a slow machine more may have run by now
    [first, second] =
      eventually(fn -> length(steps()) >= 2 && steps() |> Enum.reverse() |> Enum.take(2) end, 10_000)

    assert %{"cell" => "maintain", "status" => "failed", "says" => says, "duration_us" => us} = first
    assert says == "1 in #{dir}"
    assert is_integer(us) and us > 0
    assert %{"status" => "done", "says" => "2 in" <> _} = second
    assert %{"kind" => "cell", "module" => "Morphogen.Maintain", "privacy" => "any_provider"} = drawn()
    eventually(fn -> drawn()["status"] == "done" end)
  end

  test "it gets only the variables that are named", %{dir: dir} do
    System.put_env(%{"MAINTAIN_GIVEN" => "yes", "MAINTAIN_SECRET" => "no"})
    on_exit(fn -> Enum.each(["MAINTAIN_GIVEN", "MAINTAIN_SECRET"], &System.delete_env/1) end)
    start(dir, "env > env.new; mv env.new env", env: ["MAINTAIN_GIVEN"], every_min: 60)
    env = eventually(fn -> (e = read(dir, "env")) != "" && e end)
    assert env =~ "MAINTAIN_GIVEN=yes"
    assert env =~ "PATH="
    refute env =~ "MAINTAIN_SECRET"
  end

  test "in a release, the release's own `morphogen` is not the one that is run", %{dir: dir} do
    path = System.get_env("PATH")

    on_exit(fn ->
      System.put_env("PATH", path)
      System.delete_env("RELEASE_ROOT")
    end)

    for {folder, says} <- [{"release/bin", "the release"}, {"kit/bin", "the kit"}] do
      File.mkdir_p!(Path.join(dir, folder))
      file = Path.join([dir, folder, "morphogen"])
      File.write!(file, "#!/bin/sh\necho \"#{says}: $* $PATH\"\n")
      File.chmod!(file, 0o755)
    end

    System.put_env("RELEASE_ROOT", Path.join(dir, "release"))
    System.put_env("PATH", "#{dir}/release/bin:#{dir}/kit/bin:#{path}")
    {:ok, _} = Maintain.start(root: dir)
    says = eventually(fn -> drawn()["status"] == "done" && drawn()["says"] end)
    assert says == "the kit: maintain #{dir}/kit/bin:#{path}"
  end

  test "a step over its limit is ended with all that it started, and its temporary files", %{dir: dir} do
    start(dir, "echo $TMPDIR > tmp; " <> @hangs, limit_min: 0.01, every_min: 60)
    pids = pids(dir)
    assert drawn()["status"] == "running"
    eventually(fn -> drawn()["status"] == "ended" end, 6_000)
    assert gone?(pids)
    assert [%{"status" => "ended", "says" => "busy"} | _] = steps()
    tmp = dir |> read("tmp") |> String.trim()
    assert tmp != ""
    refute File.exists?(tmp)
  end

  test "what a step leaves running when it ends goes too", %{dir: dir} do
    start(dir, "sleep 600 & echo $! > pids; exit 0", every_min: 60)
    eventually(fn -> drawn()["status"] == "done" end)
    assert gone?(dir |> read("pids") |> String.split())
  end

  test "nothing stays when it is stopped, and when its process is killed it takes up the work again", %{dir: dir} do
    start(dir, @hangs, every_min: 60)
    first = pids(dir)
    Process.exit(Placement.whereis("maintain"), :kill)
    eventually(fn -> gone?(first) end, 5_000)
    all = pids(dir, 6)
    :ok = Placement.stop("maintain")
    assert gone?(all)
  end

  test "nothing stays when the BEAM is killed", %{dir: dir} do
    script = Path.join(dir, "node.exs")

    File.write!(script, """
    {:ok, _} = Application.ensure_all_started(:morphogen)
    {:ok, _} = Morphogen.Maintain.start(#{inspect(opts(dir, @hangs, every_min: 60))})
    File.write!(#{inspect(Path.join(dir, "beam"))}, System.pid())
    Process.sleep(:infinity)
    """)

    config = Path.join(dir, "config.exs")

    File.write!(config, """
    import Config
    config :morphogen, placement: Morphogen.Placement.Local, restart_intensity: {3, 5}
    """)

    paths = Enum.flat_map(:code.get_path(), &["-pa", to_string(&1)])
    env = [{~c"MORPHOGEN_CONFIG", String.to_charlist(config)}]
    args = paths ++ [script]

    port =
      Port.open({:spawn_executable, System.find_executable("elixir")}, [:binary, :exit_status, args: args, env: env])

    beam = eventually(fn -> (p = read(dir, "beam")) != "" && p end, 30_000)
    pids = pids(dir)
    refute gone?(pids)
    {_, 0} = System.cmd("kill", ["-KILL", beam])
    assert_receive {^port, {:exit_status, _}}, 5_000
    eventually(fn -> gone?(pids) end, 5_000)
  end

  test "a wrong setting stops the start, with the reason", %{dir: dir} do
    assert {:error, {:no_such_root, "/nowhere"}} = Maintain.start(root: "/nowhere")
    assert {:error, {:no_such_program, "no-such"}} = Maintain.start(root: dir, command: ["no-such"])
    assert {:error, {:bad_every_min, 0}} = Maintain.start(root: dir, every_min: 0, command: ["sh"])
    assert {:error, [:evry]} = Maintain.start(root: dir, evry: 1)
    assert drawn() == nil
  end
end
