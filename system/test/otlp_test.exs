defmodule Morphogen.OtlpTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Observe, Otlp}

  # the specification's own example (examples/trace.json at v1.12.0), shortened
  defp request(changes \\ %{}) do
    span =
      Map.merge(
        %{
          "traceId" => "5B8EFFF798038103D269B633813FC60C",
          "spanId" => "EEE19B7EC3C1B174",
          "parentSpanId" => "EEE19B7EC3C1B173",
          "name" => "I'm a server span",
          "startTimeUnixNano" => "1544712660000000000",
          "endTimeUnixNano" => "1544712661000000000",
          "kind" => 2,
          "attributes" => [%{"key" => "my.span.attr", "value" => %{"stringValue" => "some value"}}]
        },
        changes
      )

    %{
      "resourceSpans" => [
        %{
          "resource" => %{"attributes" => [%{"key" => "service.name", "value" => %{"stringValue" => "my.service"}}]},
          "scopeSpans" => [%{"scope" => %{"name" => "my.library", "version" => "1.0.0"}, "spans" => [span]}]
        }
      ]
    }
  end

  defp traces(request), do: Otlp.traces(JSON.encode!(request))

  test "a span becomes an event" do
    assert {:ok, [event], 0} = traces(request())

    assert event == %{
             "kind" => "span",
             "name" => "I'm a server span",
             "at_ms" => 1_544_712_661_000,
             "duration_ms" => 1000.0,
             "status" => "unset",
             "span_kind" => "server",
             "trace_id" => "5B8EFFF798038103D269B633813FC60C",
             "span_id" => "EEE19B7EC3C1B174",
             "parent_span_id" => "EEE19B7EC3C1B173",
             "scope" => "my.library",
             "attributes" => %{"my" => %{"span" => %{"attr" => "some value"}}},
             "resource" => %{"service" => %{"name" => "my.service"}}
           }
  end

  test "attribute values of every type, and names that are the start of others, in either order" do
    attributes = [
      {"a.int", %{"intValue" => "12"}},
      {"a.number", %{"intValue" => 12}},
      {"a.double", %{"doubleValue" => 1.5}},
      {"a.bool", %{"boolValue" => false}},
      {"a.list", %{"arrayValue" => %{"values" => [%{"intValue" => "1"}, %{"stringValue" => "x"}]}}},
      {"a.map", %{"kvlistValue" => %{"values" => [%{"key" => "k", "value" => %{"intValue" => "1"}}]}}},
      {"a.empty", %{}},
      {"b", %{"intValue" => "1"}},
      {"b.c", %{"intValue" => "2"}}
    ]

    expected = %{
      "a" => %{
        "int" => 12,
        "number" => 12,
        "double" => 1.5,
        "bool" => false,
        "list" => [1, "x"],
        "map" => %{"k" => 1},
        "empty" => nil
      },
      "b" => %{"c" => 2}
    }

    for attributes <- [attributes, Enum.reverse(attributes)] do
      attributes = for {k, v} <- attributes, do: %{"key" => k, "value" => v}
      assert {:ok, [%{"attributes" => ^expected}], 0} = traces(request(%{"attributes" => attributes}))
    end
  end

  test "numeric times and unknown fields are read; a span without a usable time is left out; nonsense is refused" do
    assert {:ok, [%{"duration_ms" => 1.0, "status" => "error"}], 0} =
             traces(
               request(%{
                 "startTimeUnixNano" => 1_000_000,
                 "endTimeUnixNano" => 2_000_000,
                 "status" => %{"code" => 2},
                 "new" => []
               })
             )

    for changes <- [%{"endTimeUnixNano" => "0"}, %{"startTimeUnixNano" => "soon"}, %{"name" => nil}],
        do: assert({:ok, [], 1} = traces(request(changes)))

    bare = %{"name" => "x", "startTimeUnixNano" => "1000000", "endTimeUnixNano" => "1000000"}
    bare = %{"resourceSpans" => [%{"scopeSpans" => [%{"spans" => [bare]}]}]}
    assert {:ok, [%{"name" => "x", "scope" => nil, "resource" => %{}, "attributes" => %{}}], 0} = traces(bare)

    assert {:ok, [], 0} = traces(%{})
    assert {:error, _} = traces(%{"resourceSpans" => %{}})
    assert {:error, _} = traces(%{"resourceSpans" => ["x"]})
    assert {:error, _} = traces([])
    assert {:error, _} = Otlp.traces("\x0a\x0b")
  end

  describe "over HTTP" do
    setup do
      port = free_port()
      start_supervised!({Otlp.Receiver, port: port})
      %{url: "http://127.0.0.1:#{port}"}
    end

    defp post(url, body, headers \\ [], type \\ "application/json") do
      headers = for {k, v} <- headers, do: {to_charlist(k), to_charlist(v)}
      request = {to_charlist(url), headers, to_charlist(type), body}
      {:ok, {{_, code, _}, headers, body}} = :httpc.request(:post, request, [], body_format: :binary)
      assert {~c"content-type", ~c"application/json"} in headers
      {code, JSON.decode!(body)}
    end

    test "spans are taken in, plain and gzipped, and what is left out is said", %{url: url} do
      for {name, body, headers} <- [
            {"plain", & &1, []},
            {"zipped", &:zlib.gzip/1, [{"content-encoding", "gzip"}]}
          ] do
        assert {200, %{}} == post(url <> "/v1/traces", body.(JSON.encode!(request(%{"name" => name}))), headers)
        assert eventually(fn -> Enum.any?(Observe.recent(), &(&1["name"] == name)) end)
      end

      assert {200, %{"partialSuccess" => %{"rejectedSpans" => "1", "errorMessage" => _}}} =
               post(url <> "/v1/traces", JSON.encode!(request(%{"name" => nil})))
    end

    test "what can't be read is refused with the reason", %{url: url} do
      ok = JSON.encode!(request())
      assert {400, %{"message" => _}} = post(url <> "/v1/traces", "{")
      assert {400, _} = post(url <> "/v1/traces", ok, [{"content-encoding", "gzip"}])
      assert {415, %{"message" => why}} = post(url <> "/v1/traces", "\x0a\x0b", [], "application/x-protobuf")
      assert why =~ "encoding: json"
      assert {415, _} = post(url <> "/v1/traces", ok, [{"content-encoding", "br"}])
      assert {404, _} = post(url <> "/v1/metrics", ok)
      bomb = :zlib.gzip(:binary.copy(" ", 64 * 1024 * 1024 + 1))
      assert {413, _} = post(url <> "/v1/traces", bomb, [{"content-encoding", "gzip"}])
      {:ok, {{_, 405, _}, _, _}} = :httpc.request(to_charlist(url <> "/v1/traces"))
    end

    test "while events can't be taken in the sender is told to try again", %{url: url} do
      Supervisor.terminate_child(Morphogen.Supervisor, Observe)
      assert {503, _} = post(url <> "/v1/traces", JSON.encode!(request()))
    after
      Supervisor.restart_child(Morphogen.Supervisor, Observe)
    end
  end
end
