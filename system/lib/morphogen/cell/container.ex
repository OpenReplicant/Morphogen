defmodule Morphogen.Cell.Container do
  @moduledoc """
  A container as a cell: started, watched, stopped and restarted through the container engine (`Morphogen.Engine`).

      Morphogen.Cell.Container.start("search", %{
        intent: "searches the web", kpis: %{},
        container: "my-search",                          # its name at the engine; the cell's by default
        create: %{"Image" => "docker.io/searxng/searxng:2026.12.19", "HostConfig" => %{"Memory" => 1_000_000_000}},
        url: "http://127.0.0.1:8099", health: "/healthz"
      })

  **Which container.** One of these two is said, and no other container is ever touched:

  - `create:` is a description in the engine API's own words (or a function that returns one, when it holds a key).
    The cell makes the container and labels it. One of that name without the label is somebody else's: the cell refuses. If the
    description changed, the container is made anew. A memory limit is required; no capabilities, no new privileges and
    at most 512 processes are the defaults. It goes when the cell is stopped, as it does with Morphogen.
  - `existing: true` is one that something else made, such as compose. It is started and stopped, never made or
    removed, and is left as it is when the cell is stopped.

  **When it runs.** Always, unless it `needs:` a share of a resource, as in `needs: {"gpu", 5.4}`: then only while
  somebody uses it, as `Morphogen.Lease` says.

  **When it is well.** `url:` is where it answers and `health:` the path (`/health`) that must give a 2xx. Without a `url:`,
  the container's own health check decides, and without that, that it runs.

  **When it is not.** A container that must always run is started again when it ends, and stopped and started when it
  was not well `fail_after` (6) times in a row: after 1 second, then 2, 4 and so on up to a minute, until it has been well
  for a minute. One that was started for somebody's use is not: whoever used it has lost their request, and the
  next request starts it.

  The cell itself may die and come back: it looks at the container and carries on, and the container never notices.

  Others: `start_s:` (120) for how long it may take to be well, `stop_s:` (10) for how long it may take to stop before it is
  killed, `every_ms:` (5000) between looks.
  """
  use GenServer
  alias Morphogen.{Cell, Engine, LiveMap, Observe, Placement}

  @defaults %{
    url: nil,
    health: "/health",
    needs: nil,
    existing: false,
    idle_s: 300,
    start_s: 120,
    stop_s: 10,
    every_ms: 5_000,
    fail_after: 6
  }

  # the task that asks the engine something for a cell just now
  @asking :morphogen_container_asking

  @doc false
  # called once by the application, whose process outlives every restart within it
  def create_book, do: :ets.new(@asking, [:named_table, :public, :set])

  @doc "Starts the cell `name`; see the module for `spec`."
  def start(name, spec), do: Placement.start({:container, name}, __MODULE__, {name, spec})

  @doc false
  def start_link(via, arg), do: GenServer.start_link(__MODULE__, arg, name: via)

  @doc "What is known of it: `:status` (`:unknown`, `:off`, `:starting`, `:up` or `:stopping`), `:error`, and its settings."
  def status(name, timeout \\ 5_000), do: GenServer.call(via(name), :status, timeout)

  @doc "Stops it and starts it again (one that must always run)."
  def restart(name), do: GenServer.call(via(name), :restart)

  @doc false
  # `Morphogen.Lease` says whether it is to run; it answers with `Morphogen.Lease.tell/2` each time its status changes.
  # Each word has a number, greater than those before, and an answer has that of the last word heard, so that one sent
  # before the word came is not taken for an answer to it
  def want(name, want) when want in [:up, :off] do
    number = number()
    GenServer.cast(via(name), {:want, want, number})
    number
  end

  defp number, do: System.unique_integer([:monotonic])

  defp via(name), do: Placement.via({:container, name})

  @impl true
  def init({name, spec}) do
    with {:ok, spec} <- Cell.check_spec(spec),
         {create, spec} = @defaults |> Map.merge(%{container: name}) |> Map.merge(spec) |> Map.pop(:create),
         {:ok, create} <- description(create, spec.existing) do
      # to stop what it made, when it is stopped itself
      Process.flag(:trap_exit, true)

      s = %{
        name: name,
        spec: spec,
        create: create,
        want: if(spec.needs, do: :off, else: :up),
        status: :unknown,
        # it is `:starting`, and the engine has not been asked yet
        start: false,
        error: nil,
        heard: number(),
        since: now(),
        fails: 0,
        pause: 0,
        not_before: now(),
        task: nil,
        timer: nil
      }

      s |> say() |> then(&{:ok, next(&1, 0)})
    else
      {:error, reason} -> {:stop, reason}
    end
  end

  @doc false
  def description(nil, true), do: {:ok, nil}
  def description(nil, _), do: {:error, :say_create_or_existing}
  def description(_, true), do: {:error, :say_create_or_existing}
  def description(create, false) when is_function(create, 0), do: description(create.(), false)

  def description(create, false) do
    host = Map.merge(%{"CapDrop" => ["ALL"], "SecurityOpt" => ["no-new-privileges"]}, create["HostConfig"] || %{})

    cond do
      not is_binary(create["Image"]) -> {:error, :no_image}
      not is_integer(host["Memory"]) -> {:error, :no_memory_limit}
      true -> {:ok, Map.put(create, "HostConfig", Map.put_new(host, "PidsLimit", 512))}
    end
  end

  @impl true
  def handle_call(:status, _from, s), do: {:reply, public(s), s}
  def handle_call(:restart, _from, %{spec: %{needs: {resource, _}}} = s), do: {:reply, {:error, {:leased, resource}}, s}
  def handle_call(:restart, _from, s), do: {:reply, :ok, next(become(%{s | not_before: now()}, :stopping), 0)}

  @impl true
  def handle_cast({:want, want, number}, s) do
    s = %{s | want: want, heard: max(s.heard, number)}

    s =
      cond do
        # it is so already: that needs an answer too
        s.status == want -> say(s)
        want == :off -> become(%{s | start: false}, :stopping)
        # said at once, so that its share is taken before the engine hears of it
        s.status == :off -> become(%{s | start: true}, :starting)
        true -> s
      end

    {:noreply, next(s, 0)}
  end

  # one thing at a time is asked of the engine, in a task, so that the cell itself always answers
  @impl true
  def handle_info(:next, %{task: nil} = s) do
    due = s.status == :off and s.want == :up and now() >= s.not_before
    s = if due, do: become(%{s | start: true}, :starting), else: s
    todo = if s.status == :stopping, do: :stop, else: if(s.start, do: :start, else: :look)
    s = %{s | start: false}
    cell = self()

    task =
      Task.async(fn ->
        # what is asked is carried out even if the cell dies meanwhile, and the next cell waits for it before it looks
        former(s.name, :infinity)
        :ets.insert(@asking, {s.name, self()})
        Process.unlink(cell)
        {todo, work(todo, s)}
      end)

    {:noreply, %{s | task: {task.ref, s.want}}}
  end

  def handle_info(:next, s), do: {:noreply, s}

  def handle_info({ref, {todo, result}}, %{task: {ref, want}} = s) do
    Process.demonitor(ref, [:flush])
    s = after_(todo, result, %{s | task: nil})
    # what was asked of the cell meanwhile is done at once
    {:noreply, next(s, if(s.want != want, do: 0, else: wait(s, todo)))}
  end

  def handle_info({:DOWN, ref, :process, _, reason}, %{task: {ref, _}} = s),
    do: {:noreply, next(%{s | task: nil, error: "asking the engine failed: #{inspect(reason)}"}, s.spec.every_ms)}

  def handle_info(_, s), do: {:noreply, s}

  # in the task

  defp former(name, ms) do
    for {_, pid} <- :ets.lookup(@asking, name) do
      ref = Process.monitor(pid)
      receive(do: ({:DOWN, ^ref, _, _, _} -> :ok), after: (ms -> Process.demonitor(ref, [:flush])))
    end
  end

  defp work(:look, %{spec: spec, status: status}) do
    case Engine.look(spec.container) do
      {:ok, %{running: true} = seen} ->
        {:ok, Map.put(seen, :well, well?(seen, spec))}

      # a server that has not been asked anything yet has nobody's words in its log
      {:ok, %{} = seen} when status == :starting ->
        {:ok, %{seen | exit: "#{seen.exit}. #{Engine.last_words(spec.container)}"}}

      other ->
        other
    end
  end

  defp work(:stop, %{spec: spec}), do: Engine.stop(spec.container, spec.stop_s)

  defp work(:start, %{spec: spec} = s) do
    with {:ok, seen} <- Engine.look(spec.container),
         :ok <- make(seen, s.name, spec.container, s.create),
         do: Engine.start(spec.container)
  end

  defp make(:absent, _, container, nil), do: {:error, "there is no container #{container}"}
  defp make(:absent, name, container, create), do: Engine.create(container, name, create)
  defp make(_, _, _, nil), do: :ok

  defp make(%{ours: name} = seen, name, container, create) do
    if seen.made_from == Engine.digest(create) do
      :ok
    else
      with :ok <- Engine.stop(container, 10),
           :ok <- Engine.remove(container),
           do: Engine.create(container, name, create)
    end
  end

  defp make(_, _, container, _), do: {:error, "#{container} is not this cell's: something else made it"}

  defp well?(%{health: health}, %{url: nil}), do: health in [nil, "healthy"]

  defp well?(_, spec) do
    alias Morphogen.Proxy.Templates.HTTP
    with {:ok, conn} <- HTTP.connect(%{url: spec.url, health_path: spec.health}), do: HTTP.probe(conn) == :ok
  end

  # what follows from the answer

  # a container the cell would have to make, and somebody else's has its name: that is not seen as its own
  defp after_(:look, {:ok, %{ours: ours}}, %{create: %{}, name: name, status: status} = s)
       when ours != name and status in [:unknown, :off],
       do: become(s, :off)

  # it was asked for while this look was on its way
  defp after_(:look, _, %{start: true} = s), do: s

  defp after_(:look, {:ok, seen}, s) do
    running = seen != :absent and seen.running
    well = running and seen.well

    case s.status do
      # found running, after a restart of this cell or because somebody started it: it counts
      status when status in [:unknown, :off] and running ->
        become(%{s | want: :up}, if(well, do: :up, else: :starting))

      :unknown ->
        become(s, :off)

      :off ->
        s

      :starting when well ->
        become(%{s | fails: 0, error: nil}, :up)

      :starting when running ->
        if now() - s.since > s.spec.start_s * 1000, do: failed(s, :stopping, too_slow(s)), else: s

      :starting ->
        failed(s, :off, ended(seen, s))

      :up when well and s.error != nil ->
        say(%{s | fails: 0, error: nil})

      :up when well ->
        rested(%{s | fails: 0})

      :up when running and s.fails + 1 < s.spec.fail_after ->
        %{s | fails: s.fails + 1}

      :up when running ->
        failed(s, :stopping, "it runs but was not well #{s.fails + 1} times")

      :up ->
        failed(s, :off, ended(seen, s))

      # asked to stop while this look was on its way
      :stopping ->
        s
    end
  end

  defp after_(:start, :ok, s), do: s
  defp after_(:start, {:error, why}, s), do: failed(s, :off, why)
  defp after_(:stop, :ok, s), do: become(s, :off)
  defp after_(_, {:error, why}, s), do: say(%{s | error: why})

  defp ended(:absent, _), do: "it is gone"
  defp ended(seen, %{status: :starting}), do: String.trim_trailing("it ended while starting, #{seen.exit}", ". ")
  defp ended(seen, _), do: "it ended, #{seen.exit}"
  defp too_slow(s), do: "it was not well after #{s.spec.start_s} s"

  defp failed(s, status, why) do
    emit(s, "container.failed", %{"was" => Atom.to_string(s.status), "reason" => to_string(why)})
    s = %{s | error: why, fails: 0}

    s =
      if s.spec.needs do
        %{s | want: :off}
      else
        pause = if s.pause == 0, do: 1_000, else: min(s.pause * 2, 60_000)
        %{s | pause: pause, not_before: now() + pause}
      end

    become(s, status)
  end

  defp rested(s), do: if(s.pause > 0 and now() - s.since > 60_000, do: %{s | pause: 0}, else: s)

  defp become(%{status: status} = s, status), do: s

  defp become(s, status) do
    s = %{s | status: status, since: now()}
    emit(s, "container.status", %{"status" => Atom.to_string(status)})
    say(s)
  end

  defp wait(%{start: true}, _), do: 0
  defp wait(%{status: :starting} = s, _), do: min(250, s.spec.every_ms)
  # one that can't be stopped just now is tried again later
  defp wait(%{status: :stopping}, todo) when todo != :stop, do: 0
  defp wait(%{status: :off, want: :up} = s, _), do: max(s.not_before - now(), 0)
  defp wait(s, _), do: s.spec.every_ms

  defp next(s, ms) do
    if s.timer, do: Process.cancel_timer(s.timer)
    %{s | timer: Process.send_after(self(), :next, ms)}
  end

  defp say(s) do
    if s.spec.needs, do: Morphogen.Lease.tell(self(), public(s))

    LiveMap.describe("container", s.name, s.spec, %{
      "container" => s.spec.container,
      "status" => Atom.to_string(s.status),
      "error" => s.error && to_string(s.error),
      "needs" => with({resource, size} <- s.spec.needs, do: %{resource => size})
    })

    s
  end

  defp public(s),
    do:
      s.spec
      |> Map.take([:container, :url, :needs, :idle_s])
      |> Map.merge(Map.take(s, [:name, :status, :error, :heard]))

  defp emit(s, kind, fields), do: Observe.emit(Map.merge(fields, %{"kind" => kind, "container" => s.name}))
  defp now, do: System.monotonic_time(:millisecond)

  # with an orderly stop, what the cell made stops too; a crash leaves it running, for the cell that comes next
  @impl true
  def terminate(reason, %{create: %{}, status: status} = s) when status in [:starting, :up, :stopping] do
    if reason == :shutdown or match?({:shutdown, _}, reason) do
      former(s.name, 1_000)

      if Engine.stop(s.spec.container, 2) == :ok and s.spec.needs,
        do: Morphogen.Lease.tell(self(), public(%{s | status: :off}))
    end
  end

  def terminate(_, _), do: :ok

  # what a container is made from can hold a key
  @impl true
  def format_status(status),
    do: Map.new(status, fn {k, v} -> {k, if(k == :state, do: Map.delete(v, :create), else: v)} end)
end
