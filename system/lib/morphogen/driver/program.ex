defmodule Morphogen.Driver.Program do
  @moduledoc """
  A program of this machine. It runs with the rights of whoever runs Morphogen, so it needs `trust: :trusted`; what is not trusted belongs
  in a container.

  - `program: ["llama-server", "--port", "8080"]`: the program, found in the `PATH`, and its arguments. Everybody on the machine can read
    the arguments of a running program, so a key goes into `env:`.
  - `memory:` how many bytes it and its children may have, or `:no_limit`. One of the two has to be said. A limit is kept by systemd
    (`systemd-run --user --scope`, with at most 512 processes and no swap), so it needs a user's systemd on this machine, which a
    container has not.
  - `env:` its variables, `%{"NAME" => "value"}`, or a function that returns them, when one is a key. It gets `PATH`, `HOME`, `LANG` and `TZ`
    beside them, and none of Morphogen's.
  - `cd:` (`/`) the folder it starts in.
  - `log: true` puts what it prints into Morphogen's log. Without it only the last lines are kept, in memory, to say why one did not start.

  Each program is held by a process of its own, beside the cells, so a cell that dies and comes back finds it running. When Morphogen
  ends, however it ends, the program and its children do too (`Morphogen.Command`); only one that begins a session of its own gets away.
  """
  @behaviour Morphogen.Driver
  use Supervisor
  alias Morphogen.{Command, Restart}

  @names Morphogen.Driver.Program.Names
  @held Morphogen.Driver.Program.Held

  # killed outright, it is started again before the old ones have let go of their names
  def start_link(_) do
    Enum.each([@held | registry_names()], &Restart.await_free/1)
    Supervisor.start_link(__MODULE__, nil, name: __MODULE__)
  end

  defp registry_names, do: [@names, Module.concat(@names, "PIDPartition0")]

  @impl Supervisor
  def init(_) do
    {max_restarts, max_seconds} = Application.fetch_env!(:morphogen, :restart_intensity)
    names = Restart.wrap(Supervisor.child_spec({Registry, keys: :unique, name: @names}, []), registry_names())
    children = [names, {DynamicSupervisor, name: @held}]
    Supervisor.init(children, strategy: :one_for_all, max_restarts: max_restarts, max_seconds: max_seconds)
  end

  @impl Morphogen.Driver
  def check(_name, spec) do
    {env, spec} = %{memory: nil, cd: "/", log: false} |> Map.merge(spec) |> Map.pop(:env, %{})
    env = if is_function(env, 0), do: env.(), else: env

    cond do
      spec[:create] || spec[:existing] ->
        {:error, :say_create_or_existing_or_program}

      spec.trust != :trusted ->
        {:error, :a_program_must_be_trusted}

      not (match?([_ | _], spec.program) and Enum.all?(spec.program, &is_binary/1)) ->
        {:error, {:bad_program, spec.program}}

      Command.find(hd(spec.program)) == false ->
        {:error, {:no_such_program, hd(spec.program)}}

      not File.dir?(spec.cd) ->
        {:error, {:no_such_folder, spec.cd}}

      not (is_map(env) and Enum.all?(env, fn {k, v} -> is_binary(k) and is_binary(v) end)) ->
        {:error, :bad_env}

      spec.memory == :no_limit ->
        {:ok, spec, %{command: spec.program, env: env}}

      not (is_integer(spec.memory) and spec.memory > 0) ->
        {:error, :no_memory_limit}

      Command.find("systemd-run") == false ->
        {:error, :a_memory_limit_needs_systemd}

      true ->
        {:ok, spec, %{command: limited(spec), env: env}}
    end
  end

  # it becomes the program itself, in a group of its own, so the program stays a child of ours
  defp limited(spec) do
    limits = ["MemoryMax=#{spec.memory}", "MemorySwapMax=0", "TasksMax=512"]
    ~w(systemd-run --user --scope --quiet --collect) ++ Enum.flat_map(limits, &["-p", &1]) ++ ["--" | spec.program]
  end

  @impl Morphogen.Driver
  def look(name, _spec) do
    case ask(name, :look) do
      :absent -> {:ok, :absent}
      seen -> {:ok, Map.merge(seen, %{well: true, mine: true})}
    end
  end

  @impl Morphogen.Driver
  def start(name, spec, made) do
    case ask(name, {:same, made}) do
      true ->
        :ok

      _ ->
        with :ok <- stop(name, spec, 10) do
          case DynamicSupervisor.start_child(@held, {__MODULE__.Holder, {via(name), name, spec, made}}) do
            {:ok, _} -> :ok
            {:error, reason} -> {:error, "it could not be started: #{inspect(reason)}"}
          end
        end
    end
  end

  @impl Morphogen.Driver
  def stop(name, _spec, seconds) do
    ask(name, {:stop, seconds}, seconds * 1_000 + 10_000)
    # nothing is kept of it, its keys least of all
    if pid = whereis(name), do: DynamicSupervisor.terminate_child(@held, pid)
    :ok
  end

  @impl Morphogen.Driver
  def last_words(name, _spec), do: with(:absent <- ask(name, :last_words), do: "")

  @impl Morphogen.Driver
  def about(_spec), do: %{"runs_as" => "program"}

  defp via(name), do: {:via, Registry, {@names, name}}
  defp whereis(name), do: GenServer.whereis(via(name))

  defp ask(name, what, timeout \\ 5_000) do
    GenServer.call(via(name), what, timeout)
  catch
    :exit, {reason, _} when reason in [:noproc, :normal, :shutdown] -> :absent
  end

  defmodule Holder do
    @moduledoc false
    # one program: its port, how it ended and the last it said. It stays when the program has ended, to say so
    use GenServer, restart: :temporary, shutdown: 15_000
    require Logger
    alias Morphogen.Command

    def start_link({via, name, spec, made}), do: GenServer.start_link(__MODULE__, {name, spec, made}, name: via)

    @impl true
    def init({name, spec, made}) do
      Process.flag(:trap_exit, true)
      port = Command.open(made.command, cd: spec.cd, env: made.env, keep: ["XDG_RUNTIME_DIR"])
      {:ok, %{name: name, made: made, log: spec.log, port: port, exit: "", lines: [], waiting: []}}
    rescue
      # the machine has no process or file to spare
      e in [ErlangError, ArgumentError] -> {:stop, Exception.message(e)}
    end

    @impl true
    def handle_call(:look, _, s), do: {:reply, %{running: s.port != nil, exit: s.exit}, s}
    def handle_call({:same, made}, _, s), do: {:reply, s.port != nil and s.made == made, s}

    def handle_call(:last_words, _, s),
      do: {:reply, s.lines |> Enum.reverse() |> Enum.join("\n") |> String.trim() |> String.slice(0, 500), s}

    def handle_call({:stop, _}, _, %{port: nil} = s), do: {:reply, :ok, s}

    def handle_call({:stop, seconds}, from, s) do
      Command.finish(s.port, seconds)
      # its output may be held open by something that got away
      Process.send_after(self(), {:gone, s.port}, seconds * 1_000 + 3_000)
      {:noreply, %{s | waiting: [from | s.waiting]}}
    end

    @impl true
    def handle_info({port, {:data, {_, line}}}, %{port: port} = s) do
      line = String.replace_invalid(line)
      if s.log, do: Logger.info("#{s.name}: #{line}")
      {:noreply, %{s | lines: Enum.take([line | s.lines], 3)}}
    end

    def handle_info({port, {:exit_status, code}}, %{port: port} = s), do: {:noreply, ended(s, words(code))}
    def handle_info({:EXIT, port, why}, %{port: port} = s), do: {:noreply, ended(s, inspect(why))}

    def handle_info({:gone, port}, %{port: port} = s) do
      Command.close(port)
      {:noreply, ended(s, "it was stopped, and something of it holds its output")}
    end

    def handle_info(_, s), do: {:noreply, s}

    defp ended(s, how) do
      for from <- s.waiting, do: GenServer.reply(from, :ok)
      %{s | port: nil, exit: how, waiting: []}
    end

    # what is over its memory limit is killed too
    defp words(137), do: "exit code 137, killed"
    defp words(code), do: "exit code #{code}"

    # with Morphogen, or before another takes its place
    @impl true
    def terminate(_, %{port: nil}), do: :ok

    def terminate(_, %{port: port}) do
      Command.finish(port)
      receive(do: ({^port, {:exit_status, _}} -> :ok), after: (4_000 -> :ok))
    end

    # its variables can hold a key
    @impl true
    def format_status(status),
      do: Map.new(status, fn {k, v} -> {k, if(k == :state and is_map(v), do: Map.delete(v, :made), else: v)} end)
  end
end
