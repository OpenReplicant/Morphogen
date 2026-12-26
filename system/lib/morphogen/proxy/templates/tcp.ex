defmodule Morphogen.Proxy.Templates.Tcp do
  @moduledoc """
  Anything that listens on a TCP port, when there is no better question to ask it. Endpoint: `%{host: "127.0.0.1", port: 6379,
  timeout_ms: 2_000}`. It is up when it takes a connection, which says that it listens and not that it works. Nothing is forwarded.
  """
  @behaviour Morphogen.Proxy.Template

  @impl true
  def connect(%{host: host, port: port} = endpoint) when is_binary(host) and is_integer(port),
    do: {:ok, Map.merge(%{timeout_ms: 2_000}, endpoint)}

  def connect(endpoint), do: {:error, {:no_host_or_port, endpoint}}

  @impl true
  def probe(conn) do
    with {:ok, socket} <- :gen_tcp.connect(String.to_charlist(conn.host), conn.port, [active: false], conn.timeout_ms),
         do: :gen_tcp.close(socket)
  end

  @impl true
  def forward(_conn, _request), do: {:error, :not_forwarded}
end
