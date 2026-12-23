defmodule Morphogen.Lease do
  @moduledoc """
  Something there is only so much of, such as the memory of a GPU, and who may use it now.

      Morphogen.Lease.start("gpu", %{intent: "the memory of the graphics card", kpis: %{}, size: 7.5, unit: "GB"})
      Morphogen.Cell.Container.start("chat", %{..., needs: {"gpu", 5.4}, url: "http://chat:8080", idle_s: 300})

      Morphogen.Lease.run("chat", fn url -> ask(url) end)

  The containers that need the resource (`Morphogen.Cell.Container`) are started when somebody asks for one:

  - There is room: it is started, and whoever asks waits until it is well.
  - There is none: those that nobody is using are stopped, the one used longest ago first, until there is. If all are in
    use, the request waits its turn. Nothing in use is stopped for another request.
  - Requests that wait for room are served in the order they came, so none is passed over for ever.
  - A request waits `wait_s:` (120) at most. If the container cannot start, all who wait for it are told why at once.
  - One that nobody has used for its `idle_s` is stopped.

  A person comes first:

  - `release/2`: everything on it is stopped. What is in use has `grace_s:` (10) to finish. The next request starts
    what it needs again.
  - `mine/2`: the same, and nothing is started until `open/2`: requests are told at once who has it and since when.
    With `size:` only that much is taken, for a program that is not Morphogen's.

  The sizes are what the configuration says; nothing is measured. What a program takes without saying so is not known here, and
  shows as a container that cannot start.

  With `file:` what a person has taken is kept there, and holds after Morphogen starts again. Who is using a container is
  kept in a table that outlives this process, and so is what has a share, so its restart interrupts nobody.
  """
  use GenServer
  alias Morphogen.{Cell, LiveMap, Observe, Placement}
  alias Morphogen.Cell.Container

  @book :morphogen_lease_book
  @restarted {:failed, "it was restarted just now; ask again"}

  @doc false
  # called once by the application, whose process outlives every restart within it
  def create_book, do: :ets.new(@book, [:named_table, :public, :set])

  @doc "Starts the resource `name`. `spec`: `:intent`, `:kpis`, `:size`, and `:unit` and `:file` where wanted."
  def start(name, spec), do: Placement.start({:resource, name}, __MODULE__, {name, spec})

  @doc false
  def start_link(via, arg), do: GenServer.start_link(__MODULE__, arg, name: via)

  @doc """
  Asks for the container `name`, waits until it is well and calls `fun` with its URL. It is this caller's until `fun`
  returns, or the caller dies. Returns `{:ok, result}` or `{:error, reason}`:

  - `{:unknown, name}`: no such container, or it needs no resource
  - `{:held, [%{by: name, since: time, size: size}]}`: a person has taken what it needs
  - `:no_room`: others were using the resource all the while; `:too_slow`: it was not well in time
  - `{:failed, why}`: it could not start; `:released`: a person had it released meanwhile
  """
  def run(name, fun, opts \\ []) do
    with {:ok, resource, url} <- needs(name) do
      ref = make_ref()

      try do
        with :ok <- GenServer.call(via(resource), {:take, ref, name, wait(opts)}, :infinity), do: {:ok, fun.(url)}
      catch
        :exit, {_, {GenServer, :call, [_, {:take, ^ref, _, _}, _]}} -> {:error, @restarted}
      after
        give_back(resource, ref)
      end
    end
  end

  defp needs(name) do
    case Container.status(name) do
      %{needs: {resource, _}, url: url} -> {:ok, resource, url}
      _ -> {:error, {:unknown, name}}
    end
  catch
    :exit, {:noproc, _} -> {:error, {:unknown, name}}
    :exit, _ -> {:error, @restarted}
  end

  defp wait(opts), do: round(Keyword.get(opts, :wait_s, 120) * 1000)

  # out of the table by the user itself, and then said: a resource that is being restarted hears nothing, but reads that
  defp give_back(resource, ref) do
    :ets.delete(@book, {resource, ref})
    GenServer.cast(via(resource), {:give_back, ref})
  end

  @doc "How the resource is: its size, what is free, who holds it, how many wait, and its containers."
  def status(resource), do: GenServer.call(via(resource), :status)

  @doc "Stops everything on the resource; `:ok` once it has all stopped, `{:error, :still_stopping}` after a minute."
  def release(resource, opts \\ []), do: person(resource, {:release, grace(opts)})

  @doc """
  Takes the resource for a person or a program (`by:`, "owner" by default), all of it or `size:`, until `open/2`. Returns
  as `release/2` does, or `{:error, {:held, others}}` when others hold too much of it.
  """
  def mine(resource, opts \\ []),
    do: person(resource, {:mine, Keyword.get(opts, :by, "owner"), Keyword.get(opts, :size), grace(opts)})

  @doc "Gives back what `by:` took."
  def open(resource, opts \\ []), do: person(resource, {:open, Keyword.get(opts, :by, "owner")})

  defp grace(opts), do: round(Keyword.get(opts, :grace_s, 10) * 1000)

  defp person(resource, request) do
    GenServer.call(via(resource), request, 60_000)
  catch
    :exit, {:timeout, _} -> {:error, :still_stopping}
    :exit, _ -> {:error, @restarted}
  end

  @doc false
  # a container says how it is, first of all as it starts
  def tell(pid, %{needs: {resource, _}} = status), do: GenServer.cast(via(resource), {:tell, pid, status})

  defp via(name), do: Placement.via({:resource, name})

  @impl true
  def init({name, spec}) do
    with {:ok, spec} <- Cell.check_spec(spec),
         spec = Map.merge(%{unit: "", file: nil}, spec),
         true <- (is_number(spec[:size]) and spec.size > 0) || {:error, :no_size},
         {:ok, held} <- read(spec.file) do
      s = %{name: name, spec: spec, held: held, members: %{}, users: %{}, queue: [], persons: []}
      {:ok, s, {:continue, :look}}
    else
      {:error, reason} -> {:stop, reason}
    end
  end

  # after a restart: the containers there are, and who was using them. One whose cell is just being restarted too can't be
  # asked, so those that had a share are in the table. A container never waits for this process
  @impl true
  def handle_continue(:look, s) do
    s =
      for {{name, {:share, c}}, size, idle_s} <- :ets.tab2list(@book), name == s.name, reduce: s do
        s -> news(s, nil, %{name: c, needs: {name, size}, idle_s: idle_s, status: :unknown, error: nil, heard: nil})
      end

    s =
      for {:container, c} <- Placement.names(), reduce: s do
        s ->
          try do
            case {Placement.whereis({:container, c}), Container.status(c, 1_000)} do
              {pid, %{needs: {name, _}} = status} when is_pid(pid) and name == s.name -> told(s, pid, status)
              _ -> s
            end
          catch
            :exit, _ -> s
          end
      end

    s =
      for {{name, ref}, member, pid} when is_reference(ref) <- :ets.tab2list(@book), name == s.name, reduce: s do
        s -> put_in(s.users[ref], %{member: member, pid: pid, monitor: Process.monitor(pid)})
      end

    {:noreply, serve(s)}
  end

  @impl true
  def handle_call({:take, ref, member, wait}, {pid, _} = from, s) do
    Process.send_after(self(), {:waited, ref}, wait)
    entry = %{ref: ref, member: member, pid: pid, monitor: Process.monitor(pid), from: from, since: now()}
    {:noreply, serve(%{s | queue: s.queue ++ [entry]})}
  end

  def handle_call({:release, grace}, from, s) do
    emit(s, "resource.released", %{})
    s = refuse(s, fn _ -> true end, :released)
    {:noreply, serve(%{make_room(s, 0, grace) | persons: [{from, 0} | s.persons]})}
  end

  def handle_call({:mine, by, size, grace}, from, s) do
    others = Enum.reject(s.held, &(&1.by == by))
    size = size || less(s.spec.size, sum(others))

    if is_number(size) and size > 0 and size + sum(others) <= s.spec.size do
      s = keep(%{s | held: others ++ [%{by: by, size: size, since: DateTime.to_iso8601(DateTime.utc_now())}]})
      emit(s, "resource.held", %{"by" => by, "size" => size})
      left = less(s.spec.size, sum(s.held))
      {:noreply, serve(%{make_room(s, left, grace) | persons: [{from, left} | s.persons]})}
    else
      {:reply, {:error, if(others == [], do: :bad_size, else: {:held, others})}, s}
    end
  end

  def handle_call({:open, by}, _from, s) do
    emit(s, "resource.opened", %{"by" => by})
    {:reply, :ok, serve(keep(%{s | held: Enum.reject(s.held, &(&1.by == by))}))}
  end

  def handle_call(:status, _from, s) do
    containers =
      for {name, m} <- Enum.sort(s.members),
          do: %{name: name, size: m.size, status: m.status, users: length(users(s, name)), error: m.error}

    status = %{size: s.spec.size, unit: s.spec.unit, free: free(s), held: s.held, waiting: length(s.queue)}
    {:reply, Map.put(status, :containers, containers), s}
  end

  @impl true
  def handle_cast({:tell, pid, status}, s), do: {:noreply, s |> told(pid, status) |> serve()}
  def handle_cast({:give_back, ref}, s) when is_map_key(s.users, ref), do: {:noreply, s |> gone(ref) |> serve()}
  # one that never got it
  def handle_cast({:give_back, _}, s), do: {:noreply, s}

  @impl true
  def handle_info({:waited, ref}, s) do
    why = fn entry -> if match?(%{status: :starting}, s.members[entry.member]), do: :too_slow, else: :no_room end
    {:noreply, s |> refuse(&(&1.ref == ref), why) |> serve()}
  end

  def handle_info({:idle, name, since}, s) do
    if match?(%{status: :up, idle_since: ^since}, s.members[name]) and users(s, name) == [],
      do: {:noreply, s |> off(name) |> serve()},
      else: {:noreply, s}
  end

  # the time to finish is over
  def handle_info({:grace, name, mark}, s) do
    if match?(%{status: :leaving, mark: ^mark}, s.members[name]), do: {:noreply, off(s, name)}, else: {:noreply, s}
  end

  def handle_info({:DOWN, monitor, :process, pid, _}, s) do
    s = refuse(s, &(&1.monitor == monitor), :gone)
    s = Enum.reduce(for({ref, %{monitor: ^monitor}} <- s.users, do: ref), s, &gone(&2, &1))
    # a container's cell died, not the container: its share stays taken until the cell is back and says how it is
    members = Map.new(s.members, fn {n, m} -> {n, if(m.pid == pid, do: lost(m), else: m)} end)
    {:noreply, serve(%{s | members: members})}
  end

  def handle_info(_, s), do: {:noreply, s}

  defp lost(%{status: :off} = m), do: %{m | pid: nil}
  defp lost(m), do: %{m | status: :unknown, pid: nil}

  # what a container said before it heard the last word is no news
  defp told(s, pid, %{name: name, heard: heard} = status) do
    if heard < (s.members[name][:asked] || heard), do: s, else: news(s, pid, status)
  end

  defp news(s, pid, %{name: name, needs: {_, size}} = status) do
    old = s.members[name] || %{pid: nil, idle_since: nil, mark: nil, status: nil}
    if pid && old.pid != pid, do: Process.monitor(pid)
    # one that is to finish its requests is up until it is stopped
    now = if old.status == :leaving and status.status == :up, do: :leaving, else: status.status

    m =
      Map.merge(old, %{
        pid: pid,
        size: size,
        idle_s: status.idle_s,
        status: now,
        error: status.error,
        asked: status.heard
      })

    s = put_in(s.members[name], m)
    if now == :off, do: :ets.delete(@book, {s.name, {:share, name}}), else: book_share(s, name)

    s =
      if status.error && now in [:off, :stopping], do: refuse(s, &(&1.member == name), {:failed, status.error}), else: s

    if now == :up and old.status != :up, do: idle(s, name), else: s
  end

  # one user less, and with the last one the idle time begins
  defp gone(s, ref) do
    {%{member: name, monitor: monitor}, s} = pop_in(s.users[ref])
    Process.demonitor(monitor, [:flush])
    :ets.delete(@book, {s.name, ref})

    case {users(s, name), s.members[name]} do
      {[], %{status: :leaving}} -> off(s, name)
      {[], %{status: :up}} -> idle(s, name)
      _ -> s
    end
  end

  defp idle(s, name) do
    if users(s, name) == [] do
      since = System.monotonic_time()
      Process.send_after(self(), {:idle, name, since}, round(s.members[name].idle_s * 1000))
      put_in(s.members[name].idle_since, since)
    else
      s
    end
  end

  defp off(s, name) do
    asked = Container.want(name, :off)
    update_in(s.members[name], &%{&1 | status: :stopping, asked: asked})
  end

  # Everyone who waits, in the order they came, until one has to wait for room: those after it wait too.
  defp serve(s) do
    s = answer_persons(s)
    s = Enum.reduce_while(s.queue, s, &serve(&1, s.members[&1.member], &2))
    describe(s)
    s
  end

  defp serve(entry, %{status: :up}, s), do: {:cont, grant(s, entry)}
  defp serve(_, m, s) when m == nil or m.status in [:starting, :unknown], do: {:cont, s}

  defp serve(entry, m, s) do
    cond do
      m.size > s.spec.size ->
        {:cont, refuse(s, &(&1.ref == entry.ref), {:failed, "it needs #{m.size} of #{s.spec.size}"})}

      m.size > less(s.spec.size, sum(s.held)) ->
        {:cont, refuse(s, &(&1.ref == entry.ref), {:held, s.held})}

      m.status == :off and m.size <= free(s) ->
        book_share(s, entry.member)
        asked = Container.want(entry.member, :up)
        {:cont, update_in(s.members[entry.member], &%{&1 | status: :starting, asked: asked})}

      # it has to stop first, by a person's word or to make room; or others have to
      true ->
        idle = for {name, %{status: :up}} <- s.members, users(s, name) == [], do: name
        {:halt, stop_for(s, less(s.spec.size, sum(s.held) + m.size), idle, 0)}
    end
  end

  defp book_share(s, name),
    do: :ets.insert(@book, {{s.name, {:share, name}}, s.members[name].size, s.members[name].idle_s})

  defp grant(s, %{ref: ref, member: member, pid: pid} = entry) do
    :ets.insert(@book, {{s.name, ref}, member, pid})
    GenServer.reply(entry.from, :ok)
    emit(s, "resource.used", %{"container" => member, "waited_ms" => now() - entry.since})
    s = %{s | queue: Enum.reject(s.queue, &(&1.ref == ref))}
    put_in(s.users[ref], Map.take(entry, [:member, :pid, :monitor]))
  end

  defp refuse(s, which, why) do
    {out, queue} = Enum.split_with(s.queue, which)

    for entry <- out do
      why = if is_function(why), do: why.(entry), else: why
      Process.demonitor(entry.monitor, [:flush])
      GenServer.reply(entry.from, {:error, why})

      emit(s, "resource.refused", %{
        "container" => entry.member,
        "reason" => reason(why),
        "waited_ms" => now() - entry.since
      })
    end

    %{s | queue: queue}
  end

  defp reason({kind, _}), do: Atom.to_string(kind)
  defp reason(kind), do: Atom.to_string(kind)

  # for a person: those in use too, after the others
  defp make_room(s, most, grace) do
    running = for {name, %{status: status}} <- s.members, status in [:up, :starting, :unknown], do: name
    stop_for(s, most, running, grace)
  end

  # stops as many of `names` as it takes for the containers to have at most `most`: idle ones first, the longest idle before
  defp stop_for(s, most, names, grace) do
    names
    |> Enum.sort_by(&{users(s, &1) != [], s.members[&1].idle_since})
    |> Enum.reduce_while(s, fn name, s ->
      staying = for {_, m} <- s.members, m.status not in [:off, :stopping, :leaving], do: m.size

      cond do
        round3(Enum.sum(staying)) <= most -> {:halt, s}
        users(s, name) == [] or grace == 0 -> {:cont, off(s, name)}
        true -> {:cont, leave(s, name, grace)}
      end
    end)
  end

  defp leave(s, name, grace) do
    mark = make_ref()
    Process.send_after(self(), {:grace, name, mark}, grace)
    update_in(s.members[name], &%{&1 | status: :leaving, mark: mark})
  end

  # a person hears when what they asked for is so
  defp answer_persons(s) do
    {done, waiting} = Enum.split_with(s.persons, fn {_, most} -> occupied(s) <= most end)
    for {from, _} <- done, do: GenServer.reply(from, :ok)
    %{s | persons: waiting}
  end

  defp users(s, name), do: for({ref, %{member: ^name}} <- s.users, do: ref)
  defp occupied(s), do: round3(Enum.sum(for {_, m} <- s.members, m.status != :off, do: m.size))
  defp free(s), do: less(s.spec.size, sum(s.held) + occupied(s))
  defp sum(held), do: round3(Enum.sum(Enum.map(held, & &1.size)))
  defp less(a, b), do: round3(a - b)
  # so that 7.5 has room for 5.4 and 2.1
  defp round3(n), do: Float.round(n / 1, 3)

  defp describe(s) do
    LiveMap.describe("resource", s.name, s.spec, %{
      "size" => s.spec.size,
      "unit" => s.spec.unit,
      "free" => free(s),
      "held" => Enum.map(s.held, &json/1),
      "waiting" => length(s.queue)
    })
  end

  defp json(held), do: Map.new(held, fn {k, v} -> {Atom.to_string(k), v} end)

  # what a person took is on disk before they are told that they have it
  defp keep(%{spec: %{file: nil}} = s), do: s

  defp keep(%{spec: %{file: file}} = s) do
    File.mkdir_p!(Path.dirname(file))
    File.write!(file <> ".part", JSON.encode!(Enum.map(s.held, &json/1)), [:sync])
    File.rename!(file <> ".part", file)
    s
  end

  defp read(nil), do: {:ok, []}

  defp read(file) do
    with {:ok, text} <- File.read(file), {:ok, held} when is_list(held) <- JSON.decode(text) do
      {:ok, for(%{"by" => by, "size" => size, "since" => since} <- held, do: %{by: by, size: size, since: since})}
    else
      {:error, :enoent} -> {:ok, []}
      _ -> {:error, {:unreadable, file}}
    end
  end

  defp emit(s, kind, fields), do: Observe.emit(Map.merge(fields, %{"kind" => kind, "resource" => s.name}))
  defp now, do: System.monotonic_time(:millisecond)
end
