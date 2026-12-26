defmodule Morphogen.Cell.Service do
  @moduledoc """
  A program or a container as a cell: started, watched, stopped and started again.

      Morphogen.Cell.Service.start("chat", %{
        intent: "the chat model", kpis: %{}, trust: :trusted,
        program: ["llama-server", "--port", "8080", "-m", "/models/chat.gguf"], memory: 8_000_000_000,
        url: "http://127.0.0.1:8080"
      })

      Morphogen.Cell.Service.start("search", %{
        intent: "searches the web", kpis: %{},
        create: %{"Image" => "docker.io/searxng/searxng:2026.12.19", "HostConfig" => %{"Memory" => 1_000_000_000}},
        url: "http://127.0.0.1:8099", health: "/healthz"
      })

  **How it runs** is a driver's (`Morphogen.Driver`): `program:` is a program of this machine (`Morphogen.Driver.Program`), `create:` or
  `existing: true` a container (`Morphogen.Driver.Container`), and `driver:` names another module.

  **How far it is trusted.** `trust:` is `:untrusted` unless said otherwise. What is not trusted runs only behind a wall: in a container,
  whose description may not take the wall down. A program has the rights of whoever runs Morphogen, so it needs `trust: :trusted`.

  **When it runs.** Always, unless it `needs:` a share of a resource, as in `needs: {"gpu", 5.4}`: then only while
  somebody uses it, as `Morphogen.Lease` says.

  **When it is well.** `url:` is where it answers and `health:` the path (`/health`) that must give a 2xx. For what does not speak
  HTTP, `health:` is a template and its endpoint (`Morphogen.Proxy.Template`), such as
  `{Morphogen.Proxy.Templates.Tcp, %{host: "127.0.0.1", port: 6379}}`. Without either, a container's own health check decides, and
  without that, that it runs.

  **When it is not.** One that must always run is started again when it ends, and stopped and started when it
  was not well `fail_after` (6) times in a row: after 1 second, then 2, 4 and so on up to a minute, until it has been well
  for a minute. One that was started for somebody's use is not: whoever used it has lost their request, and the
  next request starts it.

  **Asking it.** `call/3` passes a request on through the same template, and has it started first if it runs by turns.

  The cell itself may die and come back: it looks at what it runs and carries on, and that never notices. With an orderly stop, what the
  cell made stops too, and what something else made is left as it is.

  Others: `start_s:` (120) for how long it may take to be well, `stop_s:` (10) for how long it may take to stop before it is
  killed, `every_ms:` (5000) between looks.
  """
  use GenServer
  alias Morphogen.{Cell, Driver, Lease, LiveMap, Observe, Placement}
  alias Morphogen.Proxy.Templates

  @defaults %{
    url: nil,
    health: "/health",
    trust: :untrusted,
    needs: nil,
    idle_s: 300,
    start_s: 120,
    stop_s: 10,
    every_ms: 5_000,
    fail_after: 6
  }

  # the task that asks the driver something for a cell just now
  @asking :morphogen_service_asking

  @doc false
  # called once by the application, whose process outlives every restart within it
  def create_book, do: :ets.new(@asking, [:named_table, :public, :set])

  @doc "Starts the cell `name`; see the module for `spec`."
  def start(name, spec), do: Placement.start({:service, name}, __MODULE__, {name, spec})

  @doc false
  def start_link(via, arg), do: GenServer.start_link(__MODULE__, arg, name: via)

  @doc "What is known of it: `:status` (`:unknown`, `:off`, `:starting`, `:up` or `:stopping`), `:error`, and its settings."
  def status(name, timeout \\ 5_000), do: GenServer.call(via(name), :status, timeout)

  @doc "Stops it and starts it again (one that must always run)."
  def restart(name), do: GenServer.call(via(name), :restart)

  @doc false
  # `Morphogen.Lease` says whether it is to run; it answers with `Lease.tell/2` each time its status changes.
  # Each word has a number, greater than those before, and an answer has that of the last word heard, so that one sent
  # before the word came is not taken for an answer to it
  def want(name, want) when want in [:up, :off] do
    number = number()
    GenServer.cast(via(name), {:want, want, number})
    number
  end

  @doc """
  Passes `request` on through the template of its `health:`, HTTP for one with a `url:`, so in that template's words, such as
  `%{method: :get, path: "/v1/models"}`. Of one that runs by turns it is a use (`Morphogen.Lease.run/3`, with its errors and its `wait_s:`).
  `{:error, {status, why}}` when it is not up. `timeout_ms:` (30,000) is how long the answer may take.
  """
  def call(name, request, opts \\ []) do
    ask = fn ->
      {template, endpoint} = status(name).protocol
      endpoint = Map.put(endpoint, :timeout_ms, Keyword.get(opts, :timeout_ms, 30_000))
      with {:ok, conn} <- template.connect(endpoint), do: template.forward(conn, request)
    end

    case status(name) do
      %{protocol: nil} -> {:error, :no_protocol}
      %{needs: {_, _}} -> with {:ok, answer} <- Lease.run(name, fn _ -> ask.() end, opts), do: answer
      %{status: :up} -> ask.()
      %{status: status, error: why} -> {:error, {status, why}}
    end
  end

  defp number, do: System.unique_integer([:monotonic])

  defp via(name), do: Placement.via({:service, name})

  @impl true
  def init({name, spec}) do
    with {:ok, spec} <- Cell.check_spec(spec),
         spec = Map.merge(@defaults, spec),
         {:ok, protocol} <- protocol(spec),
         true <- spec.trust in [:untrusted, :trusted] || {:error, {:bad_trust, spec.trust}},
         driver = spec[:driver] || if(spec[:program], do: Driver.Program, else: Driver.Container),
         {:ok, spec, made} <- driver.check(name, spec) do
      # to stop what it made, when it is stopped itself
      Process.flag(:trap_exit, true)

      s = %{
        name: name,
        spec: spec,
        driver: driver,
        protocol: protocol,
        made: made,
        want: if(spec.needs, do: :off, else: :up),
        status: :unknown,
        # it is `:starting`, and the driver has not been asked yet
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

  # how it is asked, for its health and by `call/3`
  defp protocol(%{health: {template, endpoint}}) when is_atom(template) and is_map(endpoint),
    do: {:ok, {template, endpoint}}

  defp protocol(%{url: nil}), do: {:ok, nil}

  defp protocol(%{url: url, health: "/" <> _ = path}) when is_binary(url),
    do: {:ok, {Templates.HTTP, %{url: url, health_path: path}}}

  defp protocol(spec), do: {:error, {:bad_health, spec.health}}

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
        # said at once, so that its share is taken before the driver hears of it
        s.status == :off -> become(%{s | start: true}, :starting)
        true -> s
      end

    {:noreply, next(s, 0)}
  end

  # one thing at a time is asked of the driver, in a task, so that the cell itself always answers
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
    do: {:noreply, next(%{s | task: nil, error: "asking the driver failed: #{inspect(reason)}"}, s.spec.every_ms)}

  def handle_info(_, s), do: {:noreply, s}

  # in the task

  defp former(name, ms) do
    for {_, pid} <- :ets.lookup(@asking, name) do
      ref = Process.monitor(pid)
      receive(do: ({:DOWN, ^ref, _, _, _} -> :ok), after: (ms -> Process.demonitor(ref, [:flush])))
    end
  end

  defp work(:look, s) do
    case s.driver.look(s.name, s.spec) do
      {:ok, %{running: true} = seen} ->
        {:ok, %{seen | well: well?(seen, s.protocol)}}

      # a server that has not been asked anything yet has nobody's words in its log
      {:ok, %{} = seen} when s.status == :starting ->
        {:ok, %{seen | exit: "#{seen.exit}. #{s.driver.last_words(s.name, s.spec)}"}}

      other ->
        other
    end
  end

  defp work(:stop, s), do: s.driver.stop(s.name, s.spec, s.spec.stop_s)
  defp work(:start, s), do: s.driver.start(s.name, s.spec, s.made)

  defp well?(seen, nil), do: seen.well

  defp well?(_, {template, endpoint}),
    do:
      with({:ok, conn} <- template.connect(Map.put_new(endpoint, :timeout_ms, 2_000)), do: template.probe(conn)) == :ok

  # what follows from the answer

  # one that the cell would have to make, and somebody else's has its name: that is not seen as its own
  defp after_(:look, {:ok, %{mine: false}}, %{made: made, status: status} = s)
       when made != nil and status in [:unknown, :off],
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
    emit(s, "service.failed", %{"was" => Atom.to_string(s.status), "reason" => to_string(why)})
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
    emit(s, "service.status", %{"status" => Atom.to_string(status)})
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
    if s.spec.needs, do: Lease.tell(self(), public(s))

    fields = %{
      "trust" => Atom.to_string(s.spec.trust),
      "status" => Atom.to_string(s.status),
      "error" => s.error && to_string(s.error),
      "needs" => with({resource, size} <- s.spec.needs, do: %{resource => size})
    }

    LiveMap.describe("service", s.name, s.spec, Map.merge(s.driver.about(s.spec), fields))
    s
  end

  defp public(s),
    do:
      s.spec
      |> Map.take([:container, :url, :needs, :idle_s, :trust])
      |> Map.merge(Map.take(s, [:name, :status, :error, :heard, :protocol]))

  defp emit(s, kind, fields), do: Observe.emit(Map.merge(fields, %{"kind" => kind, "service" => s.name}))
  defp now, do: System.monotonic_time(:millisecond)

  # with an orderly stop, what the cell made stops too; a crash leaves it running, for the cell that comes next
  @impl true
  def terminate(reason, %{made: made, status: status} = s) when made != nil and status in [:starting, :up, :stopping] do
    if reason == :shutdown or match?({:shutdown, _}, reason) do
      former(s.name, 1_000)

      if s.driver.stop(s.name, s.spec, 2) == :ok and s.spec.needs,
        do: Lease.tell(self(), public(%{s | status: :off}))
    end
  end

  def terminate(_, _), do: :ok

  # what it is made from can hold a key
  @impl true
  def format_status(status),
    do: Map.new(status, fn {k, v} -> {k, if(k == :state, do: Map.delete(v, :made), else: v)} end)
end
