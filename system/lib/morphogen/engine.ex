defmodule Morphogen.Engine do
  @moduledoc """
  The container engine, over its HTTP API on a Unix socket: the few calls `Morphogen.Driver.Container` needs.

      config :morphogen, engine: "/run/user/1000/podman/podman.sock"

  The paths are the ones Podman and Docker share, without a version. Used with Podman 4.9.3; not tried with Docker.

  **Whoever has that socket can do all that its user can**, on the host too: a container may mount any folder. So
  give a Morphogen that is itself in a container a socket that lets through only what it needs (`docs/actors.md`).
  """

  # an own profile: options are for a profile, and this one's requests all go to the socket
  @profile :morphogen_engine

  @typedoc "`:absent`, or how the container is: `ours` is the cell that made it, `made_from` the digest of its description."
  @type seen :: :absent | %{running: boolean, exit: String.t(), health: String.t() | nil, ours: String.t() | nil}

  @doc "How the container `name` is."
  @spec look(String.t()) :: {:ok, seen} | {:error, String.t()}
  def look(name) do
    case request(:get, "/containers/#{escape(name)}/json", nil, 10_000) do
      {:ok, 200, body} ->
        %{"State" => state} = json = JSON.decode!(body)
        labels = json["Config"]["Labels"] || %{}

        {:ok,
         %{
           running: state["Running"] == true,
           exit: ending(state),
           health: with("" <- state["Health"]["Status"], do: nil),
           ours: labels["morphogen.cell"],
           made_from: labels["morphogen.made_from"]
         }}

      {:ok, 404, _} ->
        {:ok, :absent}

      other ->
        error(other)
    end
  end

  @doc """
  Makes the container `name` for the cell `cell` from `body`, the API's own description of a container (`Image`, `Cmd`,
  `HostConfig` and so on). The image must be there: nothing is fetched.
  """
  def create(name, cell, body) do
    labels = Map.merge(body["Labels"] || %{}, %{"morphogen.cell" => cell, "morphogen.made_from" => digest(body)})

    case request(:post, "/containers/create?name=#{escape(name)}", Map.put(body, "Labels", labels), 30_000) do
      {:ok, 201, _} -> :ok
      other -> error(other)
    end
  end

  @doc "A digest of a description, which `create/3` leaves on the container, to tell one made from another."
  def digest(body), do: :sha256 |> :crypto.hash(:erlang.term_to_binary(body, [:deterministic])) |> Base.encode16()

  @doc "Starts a container; one that runs is fine."
  def start(name), do: done(request(:post, "/containers/#{escape(name)}/start", nil, 60_000))

  @doc "Stops a container: asked to, then killed after `seconds`. One that is stopped or gone is fine."
  def stop(name, seconds) do
    case request(:post, "/containers/#{escape(name)}/stop?t=#{seconds}", nil, seconds * 1000 + 20_000) do
      {:ok, 404, _} -> :ok
      other -> done(other)
    end
  end

  @doc "Removes a stopped container."
  def remove(name), do: done(request(:delete, "/containers/#{escape(name)}", nil, 30_000))

  @doc "The last lines a container wrote, or nothing when they can't be had."
  def last_words(name) do
    case request(:get, "/containers/#{escape(name)}/logs?stdout=1&stderr=1&tail=3", nil, 5_000) do
      {:ok, 200, body} -> body |> frames() |> String.trim() |> String.slice(0, 500)
      _ -> ""
    end
  end

  # without a terminal the output comes in frames: a stream's number, three zeros, a length and that many bytes
  defp frames(<<stream, 0, 0, 0, n::32, text::binary-size(n), rest::binary>>) when stream in 0..2,
    do: text <> frames(rest)

  defp frames(""), do: ""
  defp frames(text), do: if(String.valid?(text), do: text, else: "")

  defp ending(%{"OOMKilled" => true}), do: "out of memory"
  defp ending(state), do: "exit code #{state["ExitCode"]}"

  # 304: it is that way already
  defp done({:ok, code, _}) when code in [200, 204, 304], do: :ok
  defp done(other), do: error(other)

  defp error({:ok, code, body}) do
    case JSON.decode(body) do
      {:ok, %{"message" => why}} -> {:error, "#{code}: #{why}"}
      _ -> {:error, "the engine answered #{code}"}
    end
  end

  defp error({:error, reason}), do: {:error, "the engine does not answer: #{inspect(reason)}"}

  defp request(method, path, body, timeout) do
    case Application.get_env(:morphogen, :engine) do
      nil ->
        {:error, :no_engine_configured}

      socket ->
        profile(socket)
        url = String.to_charlist("http://localhost" <> path)
        headers = [{~c"connection", ~c"close"}]

        request =
          if method == :post,
            do: {url, headers, ~c"application/json", if(body, do: JSON.encode!(body), else: "")},
            else: {url, headers}

        case :httpc.request(method, request, [timeout: timeout], [body_format: :binary], @profile) do
          {:ok, {{_, code, _}, _, body}} -> {:ok, code, body}
          {:error, reason} -> {:error, reason}
        end
    end
  end

  # Only when it is not so already: while Morphogen stops, and its containers with it, the first two calls would fail
  defp profile(socket) do
    socket = String.to_charlist(socket)

    if :httpc.get_options([:unix_socket], @profile) != {:ok, [unix_socket: socket]} do
      :inets.start(:httpc, profile: @profile)
      # no request waits behind another on one connection: a stop can take as long as the container likes
      :ok = :httpc.set_options([ipfamily: :local, unix_socket: socket, max_keep_alive_length: 0], @profile)
    end
  end

  defp escape(name), do: URI.encode(name, &URI.char_unreserved?/1)
end
