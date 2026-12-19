defmodule Morphogen.Otlp.Receiver do
  @moduledoc """
  An OTLP/HTTP endpoint for traces, `POST /v1/traces`, on OTP's own web server (`:httpd`).

  It runs when `config :morphogen, :otlp` gives a `:port` (and `:bind`, an address tuple; 127.0.0.1 by default). It has
  no login, so it is for this machine or a private network of containers.

  It reads the JSON encoding, plain or gzipped. An OpenTelemetry Collector sends that with `encoding: json` on its
  `otlp_http` exporter, and turns whatever else components send into it. Protobuf is answered with 415, and metrics
  and logs with 404: no KPI pattern needs them yet.
  """
  # the limit OTLP recommends, before and after decompression
  @max_body 64 * 1024 * 1024

  def child_spec(opts), do: Morphogen.Http.child_spec(__MODULE__, Keyword.put(opts, :max_body, @max_body))

  @doc false
  # :httpd's callback
  def unquote(:do)(req), do: Morphogen.Http.answer(req, &answer/4)

  defp answer("POST", "/v1/traces", headers, body) do
    with :ok <- json(headers["content-type"]),
         {:ok, body} <- plain(headers["content-encoding"], body),
         {:ok, events, rejected} <- Morphogen.Otlp.traces(body),
         :ok <- take(events) do
      {200, accepted(rejected)}
    else
      {:error, why} -> error(400, why)
      {code, why} -> error(code, why)
    end
  end

  defp answer(_, "/v1/traces", _, _), do: error(405, "send traces with POST")
  defp answer(_, _, _, _), do: error(404, "only /v1/traces is served")

  defp accepted(0), do: %{}

  defp accepted(n) do
    why = "a span needs a name, a start and an end that is not before it"
    %{"partialSuccess" => %{"rejectedSpans" => Integer.to_string(n), "errorMessage" => why}}
  end

  defp error(code, why), do: {code, %{"message" => why}}

  defp json(type) do
    if Morphogen.Http.json?(type),
      do: :ok,
      else: {415, "only application/json is read; set the Collector's otlp_http exporter to encoding: json"}
  end

  # 503 tells the sender to try again
  defp take(events) do
    Morphogen.Observe.take(events)
  catch
    :exit, _ -> {503, "not taking events just now"}
  end

  defp plain(none, body) when none in [nil, "identity"], do: {:ok, body}

  defp plain("gzip", body) do
    z = :zlib.open()

    try do
      :ok = :zlib.inflateInit(z, 31)
      inflate(z, :zlib.safeInflate(z, body), [], 0)
    rescue
      ErlangError -> {:error, "the body is not gzip"}
    after
      :zlib.close(z)
    end
  end

  defp plain(_, _), do: {415, "the body may be gzipped or plain"}

  defp inflate(z, {more?, part}, acc, size) do
    size = size + IO.iodata_length(part)

    cond do
      size > @max_body -> {413, "the body is over #{@max_body} bytes once unpacked"}
      more? == :finished -> {:ok, IO.iodata_to_binary([acc | part])}
      true -> inflate(z, :zlib.safeInflate(z, []), [acc | part], size)
    end
  end
end
