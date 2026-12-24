defmodule Morphogen.Maintain do
  @moduledoc """
  Runs `morphogen maintain`, the kit's program that turns work items into pull requests, one step at a time on a timer. It is off
  unless it is configured:

      config :morphogen, maintain: [root: "/system", every_min: 30, env: ["GH_TOKEN"]]

  - `root:` the checkout of the system that is maintained; the program is run in it.
  - `every_min:` (30) from the end of a step to the next. The first is at the start.
  - `limit_min:` (360) how long a step may take. It is then ended with all that it started. A trial that runs here is part of a
    step, so this has to be more than the longest one takes.
  - `env:` the names of the variables it gets, beside `PATH`, `HOME`, `LANG`, `TZ`, `TMPDIR` and `MORPHOGEN_LOCAL`. It gets no
    other, so that the author it runs is not handed them; as the same user, it could still look for them.
  - `command:` (`["morphogen", "maintain"]`) the program, found in the `PATH`, and its arguments.

  What the program itself is told, such as who the author is, is in morphogen.local.yaml (`morphogen/maintain.py`). Its `work:` has to be the
  folder that `:work_dir` names here.

  A wrong setting stops the start, with the reason. After that a step that fails is said, and the next turn tries again. What it prints is
  in the log. Each step is an event, too, so a KPI can watch it:

      {"kind": "maintain.step", "cell": "maintain", "status": "done", "says": "its last line", "duration_us": 2100000}

  `status` is `failed` when the program said so by its exit code, and `ended` when it was over the limit. On the live map it is the cell
  `maintain`, with the `status` of the latest step (`running` during one) and what that said.

  The program runs under `priv/step.sh`, which ends it and its children when this process or the whole BEAM goes, even when killed.
  """
  use GenServer
  alias Morphogen.{Cell, LiveMap, Observe, Placement}
  require Logger

  @name "maintain"
  @defaults [root: nil, every_min: 30, limit_min: 360, env: [], command: ["morphogen", "maintain"]]
  @always ["PATH", "HOME", "LANG", "TZ", "TMPDIR", "MORPHOGEN_LOCAL"]
  # step.sh needs two seconds at most; a supervisor waits five
  @grace 4_000

  @doc "Starts it as the cell `maintain`, with the settings above."
  def start(opts) do
    with {:ok, opts} <- Keyword.validate(opts, @defaults),
         o = Map.new(opts),
         :ok <- check(o) do
      for name <- o.env, System.get_env(name) == nil, do: Logger.warning("maintain: #{name} is not set")
      Placement.start(@name, __MODULE__, o)
    end
  end

  defp check(o) do
    cond do
      not (is_binary(o.root) and File.dir?(o.root)) -> {:error, {:no_such_root, o.root}}
      not (is_number(o.every_min) and o.every_min > 0) -> {:error, {:bad_every_min, o.every_min}}
      not (is_number(o.limit_min) and o.limit_min > 0) -> {:error, {:bad_limit_min, o.limit_min}}
      not (is_list(o.env) and Enum.all?(o.env, &is_binary/1)) -> {:error, {:bad_env, o.env}}
      not match?([_ | _], o.command) -> {:error, {:bad_command, o.command}}
      find(hd(o.command)) == false -> {:error, {:no_such_program, hd(o.command)}}
      true -> :ok
    end
  end

  @doc false
  def start_link(via, o), do: GenServer.start_link(__MODULE__, o, name: via)

  @impl true
  def init(o) do
    Process.flag(:trap_exit, true)

    {:ok, spec} =
      Cell.check_spec(%{
        intent: "carries each missed target to a pull request, one question at a time",
        kpis: %{"steps" => "none fails"},
        # the system's files go to its author and to where its repository is
        privacy: :any_provider
      })

    send(self(), :step)
    {:ok, label(%{o: o, spec: spec, port: nil, began: 0, says: nil, over: false}, "waiting")}
  end

  @impl true
  def handle_info(:step, %{port: nil} = s) do
    s = label(%{s | began: now(), says: nil, over: false}, "running")

    try do
      port = open(s.o)
      Process.send_after(self(), {:limit, port}, ms(s.o.limit_min))
      {:noreply, %{s | port: port}}
    rescue
      # the machine has no process or file to spare
      e in [ErlangError, ArgumentError] -> {:noreply, done(s, "failed", Exception.message(e))}
    end
  end

  def handle_info({port, {:data, {_, line}}}, %{port: port} = s) do
    line = String.replace_invalid(line)
    if line != "", do: Logger.info("maintain: #{line}")
    {:noreply, if(line == "", do: s, else: %{s | says: line})}
  end

  def handle_info({port, {:exit_status, _}}, %{port: port, over: true} = s), do: {:noreply, over(s)}
  def handle_info({port, {:exit_status, 0}}, %{port: port} = s), do: {:noreply, done(s, "done", nil)}
  def handle_info({port, {:exit_status, n}}, %{port: port} = s), do: {:noreply, done(s, "failed", "exit #{n}")}
  def handle_info({:EXIT, port, why}, %{port: port} = s), do: {:noreply, done(s, "failed", inspect(why))}

  def handle_info({:limit, port}, %{port: port} = s) do
    finish(port)
    Process.send_after(self(), {:gone, port}, @grace)
    {:noreply, %{s | over: true}}
  end

  # its output is still held open by something that got away
  def handle_info({:gone, port}, %{port: port} = s) do
    close(port)
    {:noreply, over(s)}
  end

  def handle_info(_, s), do: {:noreply, s}

  @impl true
  def terminate(_reason, %{port: nil}), do: :ok

  def terminate(_reason, %{port: port}) do
    finish(port)

    receive do
      {^port, {:exit_status, _}} -> :ok
    after
      @grace -> :ok
    end
  end

  defp open(o) do
    keep = @always ++ o.env
    cleared = for {name, _} <- System.get_env(), name not in keep, do: {String.to_charlist(name), false}

    Port.open({:spawn_executable, find("sh")}, [
      :binary,
      :exit_status,
      :stderr_to_stdout,
      {:line, 4_096},
      args: [Application.app_dir(:morphogen, "priv/step.sh") | o.command],
      cd: o.root,
      env: [{~c"PATH", path()} | cleared]
    ])
  end

  defp find(program), do: :os.find_executable(String.to_charlist(program), path())

  # a release puts its own folders first, and its own `morphogen`, which starts this system, is not the one meant
  defp path do
    own = System.get_env("RELEASE_ROOT")
    folders = String.split(System.get_env("PATH", ""), ":")
    folders |> Enum.reject(&(own && String.starts_with?(&1, own <> "/"))) |> Enum.join(":") |> String.to_charlist()
  end

  # a line on its input, or the end of it, tells step.sh to end what it runs
  defp finish(port) do
    Port.command(port, "\n")
  rescue
    # it has just ended by itself
    ArgumentError -> :ok
  end

  defp close(port) do
    Port.close(port)
  rescue
    ArgumentError -> :ok
  end

  defp over(s), do: done(s, "ended", "it took more than #{s.o.limit_min} min")

  defp done(s, status, why) do
    if why, do: Logger.error("maintain: a step #{status}: #{why}; the next is in #{s.o.every_min} min")

    Observe.emit(%{
      "kind" => "maintain.step",
      "cell" => @name,
      "status" => status,
      "says" => s.says || why,
      "duration_us" => now() - s.began
    })

    Process.send_after(self(), :step, ms(s.o.every_min))
    label(%{s | port: nil, says: s.says || why}, status)
  end

  defp label(s, status) do
    LiveMap.describe("cell", @name, s.spec, %{"module" => inspect(__MODULE__), "status" => status, "says" => s.says})
    s
  end

  defp ms(min), do: max(1, round(min * 60_000))
  defp now, do: System.monotonic_time(:microsecond)
end
