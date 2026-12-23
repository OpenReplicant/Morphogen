defmodule Morphogen.Door do
  @moduledoc """
  Containers that share a resource (`Morphogen.Lease`), over HTTP, for programs and people who are not on the BEAM.

      config :morphogen, door: [port: 4320]                    # on 127.0.0.1, or `bind:` an address tuple
      config :morphogen, door: [socket: "/run/morphogen/door.sock"]

  For a program, the container's own address with this in front of it. A request waits until the container is up, and
  holds it until the answer has been passed on, piece by piece as it comes:

      POST /use/chat/v1/chat/completions

  A GET is passed on to a container that is up and starts none, nor keeps one from being idle: a health check or a list of models is
  no use of it.

  For a person or a script, with JSON (which may be `{}`):

      GET  /resources
      POST /resources/gpu/release                              stop what is on it; what needs it may start again
      POST /resources/gpu/mine     {"by": "pete"}              the same, and nothing starts until
      POST /resources/gpu/open     {"by": "pete"}
      POST /resources/gpu/mine     {"by": "batch", "size": 3}  only so much of it, for a program of one's own

  `release` and `mine` answer once it is free. What can't be done is answered with a 503 and the reason in words, as
  `{"error": {"type": ..., "message": ...}}`, the form of OpenAI's API.

  It has no login, so it is for this machine or a private network of containers. A request from a web page is refused.
  """
  @behaviour Plug
  import Plug.Conn
  alias Morphogen.{Lease, Placement}
  alias Morphogen.Cell.Container

  @profile :morphogen_door
  @max_body 64 * 1024 * 1024
  @methods %{"GET" => :get, "HEAD" => :head, "POST" => :post, "PUT" => :put, "PATCH" => :patch, "DELETE" => :delete}
  # they are about one connection, not about the request or the answer
  @own ~w(connection keep-alive proxy-authenticate proxy-authorization te trailer transfer-encoding upgrade host content-length)

  def child_spec(opts) do
    :inets.start(:httpc, profile: @profile)
    # no request waits behind another on one connection: an answer can take minutes
    :ok = :httpc.set_options([max_keep_alive_length: 0], @profile)

    where =
      case Keyword.fetch(opts, :socket) do
        {:ok, path} -> [ip: {:local, path}, port: 0]
        :error -> [ip: Keyword.get(opts, :bind, {127, 0, 0, 1}), port: Keyword.fetch!(opts, :port)]
      end

    # a socket that was left behind can't be listened on again
    if path = opts[:socket], do: File.rm(path)
    Supervisor.child_spec({Bandit, [plug: __MODULE__, startup_log: false] ++ where}, id: __MODULE__)
  end

  @impl true
  def init(opts), do: opts

  @impl true
  def call(conn, _) do
    if get_req_header(conn, "origin") == [],
      do: route(conn, conn.method, conn.path_info),
      else: error(conn, 403, "origin", "not for web pages")
  end

  defp route(conn, "GET", ["health"]), do: json(conn, 200, %{"status" => "ok"})

  defp route(conn, "GET", ["resources"]) do
    json(conn, 200, for({:resource, name} <- Enum.sort(Placement.names()), into: %{}, do: {name, Lease.status(name)}))
  end

  defp route(conn, "POST", ["resources", name, "release"]), do: person(conn, name, &Lease.release/2)
  defp route(conn, "POST", ["resources", name, "mine"]), do: person(conn, name, &Lease.mine/2)
  defp route(conn, "POST", ["resources", name, "open"]), do: person(conn, name, &Lease.open/2)

  defp route(conn, method, ["use", name | _]) when is_map_key(@methods, method) do
    case Placement.whereis({:container, name}) && Container.status(name) do
      %{url: url} = container when is_binary(url) -> use_(conn, method, name, container)
      _ -> error(conn, 404, "unknown", "there is no container #{name} with an address")
    end
  end

  defp route(conn, _, _), do: error(conn, 404, "unknown", "see Morphogen.Door for what there is")

  defp person(conn, name, ask) do
    with true <- Placement.whereis({:resource, name}) != nil || {404, "there is no resource #{name}"},
         {:ok, body, conn} <- read_body(conn, length: 10_000),
         {:ok, opts} <- options(body) do
      case ask.(name, opts) do
        :ok -> json(conn, 200, Lease.status(name))
        {:error, why} -> refused(conn, why)
      end
    else
      {code, why} -> error(conn, code, "request", why)
      _ -> error(conn, 400, "request", "too long")
    end
  end

  defp use_(conn, method, _, %{status: :up, url: url}) when method in ["GET", "HEAD"], do: pass(conn, url, "")

  defp use_(conn, method, name, %{status: status}) when method in ["GET", "HEAD"],
    do: error(conn, 503, "off", "#{name} is #{status}, and a #{method} does not start it")

  defp use_(conn, _, name, _) do
    with {:ok, body, conn} <- read_body(conn, length: @max_body),
         {:ok, conn} <- Lease.run(name, &pass(conn, &1, body)) do
      conn
    else
      {:more, _, conn} -> error(conn, 413, "request", "the body is over #{@max_body} bytes")
      {:error, why} -> refused(conn, why)
    end
  end

  defp options(body) do
    case JSON.decode(if(body == "", do: "{}", else: body)) do
      {:ok, %{} = body} ->
        case {body["by"], body["size"], body["grace_s"], Map.keys(body) -- ~w(by size grace_s)} do
          {by, size, grace, []}
          when (by == nil or (is_binary(by) and by != "")) and (size == nil or is_number(size)) and
                 (grace == nil or (is_number(grace) and grace >= 0)) ->
            {:ok, for({k, v} when v != nil <- [by: by, size: size, grace_s: grace], do: {k, v})}

          _ ->
            {400, "it takes by, size and grace_s"}
        end

      _ ->
        {400, "it takes a JSON object"}
    end
  end

  # the path as it came, after /use/NAME
  defp pass(conn, url, body) do
    [_, _, _ | rest] = String.split(conn.request_path, "/", parts: 4)
    query = if conn.query_string == "", do: "", else: "?" <> conn.query_string
    url = String.to_charlist(String.trim_trailing(url, "/") <> "/" <> Enum.join(rest) <> query)
    headers = for {k, v} <- conn.req_headers, k not in @own, do: {String.to_charlist(k), String.to_charlist(v)}
    type = conn |> get_req_header("content-type") |> List.first("application/octet-stream") |> String.to_charlist()
    method = @methods[conn.method]

    request =
      if method in [:get, :head, :delete],
        do: {url, headers},
        else: {url, List.keydelete(headers, ~c"content-type", 0), type, body}

    options = [sync: false, stream: :self, body_format: :binary]
    http = [timeout: :infinity, connect_timeout: 5_000, autoredirect: false]

    case :httpc.request(method, request, http, options, @profile) do
      {:ok, ref} -> receive(do: ({:http, message} when elem(message, 0) == ref -> answer(conn, message)))
      {:error, why} -> error(conn, 502, "failed", inspect(why))
    end
  end

  # :httpc gives a 200 piece by piece, and any other answer whole. A first piece that comes together with the headers it
  # keeps until the second, so a first word can be one word late
  defp answer(conn, {ref, :stream_start, headers}), do: conn |> headers(headers) |> send_chunked(200) |> pieces(ref)
  defp answer(conn, {_, {{_, code, _}, headers, body}}), do: conn |> headers(headers) |> send_resp(code, body)
  defp answer(conn, {_, {:error, _}}), do: error(conn, 502, "failed", "it did not answer: it stopped, or was stopped")

  defp pieces(conn, ref) do
    receive do
      {:http, {^ref, :stream, piece}} ->
        case chunk(conn, piece) do
          {:ok, conn} ->
            pieces(conn, ref)

          # whoever asked has gone: so has the reason to go on
          {:error, _} ->
            :httpc.cancel_request(ref, @profile)
            receive(do: ({:http, {^ref, _, _}} -> :ok), after: (0 -> :ok))
            conn
        end

      {:http, {^ref, :stream_end, _}} ->
        conn

      # half an answer must not look like a whole one: this breaks the connection off
      {:http, {^ref, {:error, _}}} ->
        exit(:shutdown)
    end
  end

  defp headers(conn, headers) do
    for {k, v} <- headers, (k = k |> to_string() |> String.downcase()) not in @own, reduce: conn do
      conn -> put_resp_header(conn, k, to_string(v))
    end
  end

  defp refused(conn, why) do
    {type, message} = say(why)
    # no Retry-After: a client that heeds it (Erlang's own does) would wait and ask again, and tell nobody why
    error(conn, 503, type, message)
  end

  defp say({:held, held}),
    do:
      {"held",
       "taken by " <>
         Enum.map_join(held, " and ", &"#{&1.by} (#{&1.size}, since #{&1.since})") <> " until they give it back"}

  defp say({:failed, why}), do: {"failed", "it could not start: #{why}"}
  defp say({:unknown, name}), do: {"unknown", "there is no container #{name} that needs a resource"}
  defp say(:no_room), do: {"no_room", "others were using it all the while"}
  defp say(:too_slow), do: {"too_slow", "it is still starting"}
  defp say(:released), do: {"released", "it was released just now; ask again if it is still needed"}
  defp say(:still_stopping), do: {"still_stopping", "it has not all stopped after a minute"}
  defp say(:bad_size), do: {"bad_size", "there is not that much of it"}

  defp error(conn, code, type, message), do: json(conn, code, %{"error" => %{"type" => type, "message" => message}})

  defp json(conn, code, body),
    do: conn |> put_resp_content_type("application/json") |> send_resp(code, JSON.encode!(body))
end
