defmodule Morphogen.PostgresTemplateTest do
  use ExUnit.Case, async: true
  alias Morphogen.Proxy.Templates.Postgres

  # one that answers as Postgres does to whoever begins a session, and says what it was sent
  defp serve(answer) do
    {:ok, l} = :gen_tcp.listen(0, [:binary, active: false, ip: {127, 0, 0, 1}])
    {:ok, port} = :inet.port(l)
    test = self()

    spawn_link(fn ->
      {:ok, s} = :gen_tcp.accept(l)
      {:ok, <<size::32, rest::binary>>} = :gen_tcp.recv(s, 0)
      send(test, {:asked, size == byte_size(rest) + 4, rest})
      :gen_tcp.send(s, answer)
      :gen_tcp.close(s)
    end)

    {:ok, conn} = Postgres.connect(%{host: "127.0.0.1", port: port})
    conn
  end

  test "it is up when somebody could sign in, and not while it starts" do
    assert :ok = Postgres.probe(serve(<<"R", 23::32, 10::32, "SCRAM-SHA-256", 0, 0>>))
    assert_received {:asked, true, <<3::16, 0::16, "user\0", _::binary>>}
    # nobody of that name, but it is there
    assert :ok = Postgres.probe(serve(<<"E", 0::32, "SFATAL\0VFATAL\0C28000\0Mno\0\0">>))
    assert {:error, :not_ready} = Postgres.probe(serve(<<"E", 0::32, "SFATAL\0VFATAL\0C57P03\0Mstarting up\0\0">>))
    assert {:error, :not_postgres} = Postgres.probe(serve("HTTP/1.1 400"))
    assert {:error, :closed} = Postgres.probe(serve(""))
  end

  test "one that is not there is not up, and nothing is passed on to it" do
    {:ok, conn} = Postgres.connect(%{host: "127.0.0.1", port: 1})
    assert {:error, :econnrefused} = Postgres.probe(conn)
    assert {:error, :not_forwarded} = Postgres.forward(conn, "select 1")
    assert {:error, {:no_host, _}} = Postgres.connect(%{url: "x"})
  end
end
