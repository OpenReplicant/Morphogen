defmodule Morphogen.Proxy.Templates.Postgres do
  @moduledoc """
  A Postgres server, seen as `pg_isready` sees it: it is asked to begin a session and is left as soon as it answers, so this
  needs no login and holds no secret. Endpoint: `%{host: "db", port: 5432, timeout_ms: 2_000}`. It is up when it would let
  somebody sign in, and not while it starts, recovers or shuts down. Nothing is forwarded to it: a query needs a login, which
  belongs to the part that has it.
  """
  @behaviour Morphogen.Proxy.Template

  @impl true
  def connect(%{host: host} = endpoint) when is_binary(host),
    do: {:ok, Map.merge(%{port: 5432, timeout_ms: 2_000}, endpoint)}

  def connect(endpoint), do: {:error, {:no_host, endpoint}}

  @impl true
  def probe(conn) do
    options = [:binary, active: false]

    with {:ok, socket} <- :gen_tcp.connect(String.to_charlist(conn.host), conn.port, options, conn.timeout_ms) do
      # protocol 3.0 and who wants to begin; every server lets anybody get this far
      body = <<196_608::32, "user\0morphogen\0database\0postgres\0\0">>
      :ok = :gen_tcp.send(socket, [<<byte_size(body) + 4::32>>, body])
      answer = :gen_tcp.recv(socket, 0, conn.timeout_ms)
      :gen_tcp.close(socket)
      ready(answer)
    end
  end

  # `R` asks for a password; an error says why not, and 57P03 is "cannot connect now"
  defp ready({:ok, "R" <> _}), do: :ok
  defp ready({:ok, "E" <> error}), do: if(error =~ "C57P03", do: {:error, :not_ready}, else: :ok)
  defp ready({:ok, _}), do: {:error, :not_postgres}
  defp ready({:error, _} = error), do: error

  @impl true
  def forward(_conn, _request), do: {:error, :not_forwarded}
end
