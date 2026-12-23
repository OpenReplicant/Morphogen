defmodule Morphogen.TestEngine do
  @moduledoc false
  # A stand-in for Podman's API on a Unix socket, and for the servers in its containers on a port of 127.0.0.1. It keeps
  # what was asked of each container, and the most that ever ran at once, by the sizes it was given.
  @behaviour Plug
  import Plug.Conn

  def start(containers \\ []) do
    socket = Path.join(System.tmp_dir!(), "morphogen-engine-#{System.unique_integer([:positive])}.sock")
    File.rm(socket)
    ExUnit.Callbacks.on_exit(fn -> File.rm(socket) end)
    port = Morphogen.TestHelpers.free_port()
    known = for {name, c} <- containers, into: %{}, do: {name, new(c)}
    state = %{containers: known, sizes: %{}, peak: 0, waiting: %{}, down: false}
    agent = start({Agent, fn -> state end}, :state)
    start({Bandit, [plug: {__MODULE__, {:engine, agent}}, ip: {:local, socket}, port: 0, startup_log: false]}, :engine)
    server = [plug: {__MODULE__, {:server, agent}}, ip: {127, 0, 0, 1}, port: port, startup_log: false]
    start({Bandit, server}, :server)
    Application.put_env(:morphogen, :engine, socket)
    %{agent: agent, url: "http://127.0.0.1:#{port}/", socket: socket}
  end

  # stopped after the test, and after what the test itself has to stop
  defp start(child, id), do: ExUnit.Callbacks.start_supervised!(Supervisor.child_spec(child, id: id))

  defp new(c),
    do: Map.merge(%{running: false, well: true, exit: 0, labels: %{}, asked: [], body: nil, dies: nil, stop_ms: 0}, c)

  def get(e, name), do: Agent.get(e.agent, & &1.containers[name])
  def asked(e, name), do: Enum.reverse(get(e, name).asked)
  def set(e, name, fields), do: Agent.update(e.agent, &put(&1, name, fields))
  def down(e, down), do: Agent.update(e.agent, &%{&1 | down: down})
  def sizes(e, sizes), do: Agent.update(e.agent, &%{&1 | sizes: sizes})
  def peak(e), do: Agent.get(e.agent, & &1.peak)

  @doc "Lets a request that waits in the server at `/hold/KEY` go on."
  def let_go(e, key) do
    pid = Morphogen.TestHelpers.eventually(fn -> Agent.get(e.agent, & &1.waiting[key]) end)
    Agent.update(e.agent, &%{&1 | waiting: Map.delete(&1.waiting, key)})
    send(pid, :go)
  end

  defp put(s, name, fields) do
    s = put_in(s.containers[name], Map.merge(s.containers[name] || new(%{}), Map.new(fields)))
    running = for {n, %{running: true}} <- s.containers, do: s.sizes[n] || 0
    %{s | peak: max(s.peak, Enum.sum(running))}
  end

  @impl true
  def init(opts), do: opts

  @impl true
  def call(conn, {:engine, agent}) do
    conn = fetch_query_params(conn)
    {:ok, body, conn} = read_body(conn)

    {code, reply} =
      if Agent.get(agent, & &1.down),
        do: {500, %{"message" => "down"}},
        else: engine(agent, conn.method, conn.path_info, conn.query_params, body)

    send_resp(conn, code, if(is_binary(reply), do: reply, else: JSON.encode!(reply)))
  end

  # the server of the container NAME is at /NAME/
  def call(conn, {:server, agent}) do
    [name | path] = conn.path_info
    c = Agent.get(agent, & &1.containers[name])

    case path do
      _ when c == nil or not c.running ->
        send_resp(conn, 502, "nobody there")

      ["health"] ->
        send_resp(conn, if(c.well, do: 200, else: 503), "")

      ["echo"] ->
        {:ok, body, conn} = read_body(conn)
        send_resp(conn, 201, "#{conn.method} #{conn.query_string} #{body}")

      ["hold", key] ->
        pid = self()
        Agent.update(agent, &put_in(&1.waiting[key], pid))
        conn = send_chunked(conn, 200)
        # :httpc keeps a piece that comes together with the headers until the next one
        Process.sleep(50)
        {:ok, conn} = chunk(conn, "first ")
        receive(do: (:go -> :ok), after: (10_000 -> raise("nobody let it go")))
        {:ok, conn} = chunk(conn, "last")
        conn

      ["breaks"] ->
        conn = send_chunked(conn, 200)
        {:ok, _} = chunk(conn, "half")
        Process.sleep(50)
        exit(:shutdown)
    end
  end

  defp engine(agent, "GET", ["containers", name, "json"], _, _) do
    case Agent.get(agent, & &1.containers[name]) do
      nil ->
        {404, %{"message" => "no such container"}}

      c ->
        state = %{"Running" => c.running, "ExitCode" => c.exit, "OOMKilled" => false}
        {200, %{"State" => state, "Config" => %{"Labels" => c.labels}}}
    end
  end

  defp engine(agent, "POST", ["containers", "create"], %{"name" => name}, body) do
    body = JSON.decode!(body)

    Agent.get_and_update(agent, fn s ->
      if s.containers[name],
        do: {{409, %{"message" => "in use"}}, s},
        else: {{201, %{}}, put(s, name, body: body, labels: body["Labels"], asked: [:create])}
    end)
  end

  defp engine(agent, "GET", ["containers", _, "logs"], _, _) do
    _ = agent
    {200, <<2, 0, 0, 0, 8::32, "no room\n">>}
  end

  defp engine(agent, method, ["containers", name | what], _, _) do
    what = %{["start"] => :start, ["stop"] => :stop, [] => :remove}[what]
    true = what == :remove == (method == "DELETE")
    c = Agent.get(agent, & &1.containers[name])
    if what == :stop and c.running, do: Process.sleep(c.stop_ms)

    Agent.get_and_update(agent, fn s ->
      asked = [what | s.containers[name].asked]

      case what do
        :start -> {{204, ""}, put(s, name, asked: asked, running: c.dies == nil, exit: c.dies || 0)}
        :stop -> {{if(c.running, do: 204, else: 304), ""}, put(s, name, asked: asked, running: false)}
        :remove -> {{204, ""}, %{s | containers: Map.delete(s.containers, name)}}
      end
    end)
  end
end
