defmodule Morphogen.Otlp do
  @moduledoc """
  OpenTelemetry spans as `Morphogen.Observe` events, from the JSON encoding of OTLP 1.12.0
  (https://github.com/open-telemetry/opentelemetry-proto/blob/v1.12.0/docs/specification.md).

  A span becomes

      %{"kind" => "span", "name" => "reply", "at_ms" => its end, "duration_ms" => 812.4, "status" => "ok",
        "span_kind" => "server", "trace_id" => ..., "span_id" => ..., "parent_span_id" => ..., "scope" => "my.library",
        "attributes" => %{"http" => %{"route" => "/"}}, "resource" => %{"service" => %{"name" => "assistant"}}}

  Attributes are nested at the dots in their names, so a condition reads one by its own name: `resource.service.name`.
  Where a name is also the start of another, which OpenTelemetry's naming rules forbid, the longer one is kept.
  """

  @span_kinds {"unspecified", "internal", "server", "client", "producer", "consumer"}

  @doc """
  The events in an `ExportTraceServiceRequest`, and how many of its spans were left out for having no name or no
  usable start and end. An error says why the request as a whole can't be read.
  """
  @spec traces(binary) :: {:ok, [map], rejected :: non_neg_integer} | {:error, String.t()}
  def traces(json) do
    case JSON.decode(json) do
      {:ok, %{} = request} ->
        spans =
          for r <- list(request, "resourceSpans"),
              s <- list(r, "scopeSpans"),
              span <- list(s, "spans"),
              do: span(span, attributes(object(r, "resource")), object(s, "scope")["name"])

        {events, rejected} = Enum.split_with(spans, &is_map/1)
        {:ok, events, length(rejected)}

      {:ok, _} ->
        {:error, "the request is not an object"}

      {:error, _} ->
        {:error, "the request is not JSON"}
    end
  catch
    {:bad, what} -> {:error, what}
  end

  defp span(%{"name" => name} = span, resource, scope) when is_binary(name) do
    with start when is_integer(start) and start > 0 <- int(span["startTimeUnixNano"]),
         stop when is_integer(stop) and stop >= start <- int(span["endTimeUnixNano"]) do
      %{
        "kind" => "span",
        "name" => name,
        "at_ms" => div(stop, 1_000_000),
        "duration_ms" => (stop - start) / 1_000_000,
        "status" => status(object(span, "status")["code"]),
        "span_kind" => span_kind(span["kind"]),
        "trace_id" => span["traceId"],
        "span_id" => span["spanId"],
        "parent_span_id" => span["parentSpanId"],
        "scope" => scope,
        "attributes" => attributes(span),
        "resource" => resource
      }
    else
      _ -> :rejected
    end
  end

  defp span(_, _, _), do: :rejected

  defp status(1), do: "ok"
  defp status(2), do: "error"
  defp status(_), do: "unset"

  defp span_kind(k) when k in 0..5, do: elem(@span_kinds, k)
  defp span_kind(_), do: "unspecified"

  defp attributes(of), do: Enum.reduce(list(of, "attributes"), %{}, &attribute/2)

  defp attribute(%{"key" => key} = a, acc) when is_binary(key),
    do: nest(acc, String.split(key, "."), value(a["value"]))

  defp attribute(_, acc), do: acc

  defp nest(m, [k], v), do: if(is_map(m[k]), do: m, else: Map.put(m, k, v))
  defp nest(m, [k | rest], v), do: Map.put(m, k, nest(if(is_map(m[k]), do: m[k], else: %{}), rest, v))

  defp value(%{"stringValue" => v}), do: v
  defp value(%{"boolValue" => v}), do: v
  defp value(%{"intValue" => v}), do: int(v)
  defp value(%{"doubleValue" => v}), do: v
  defp value(%{"bytesValue" => v}), do: v
  defp value(%{"arrayValue" => v}) when is_map(v), do: v |> list("values") |> Enum.map(&value/1)

  defp value(%{"kvlistValue" => v}) when is_map(v),
    do: for(%{"key" => k} = a <- list(v, "values"), is_binary(k), into: %{}, do: {k, value(a["value"])})

  defp value(_), do: nil

  # 64-bit integers come as decimal strings or as numbers
  defp int(v) when is_integer(v), do: v

  defp int(v) when is_binary(v) do
    case Integer.parse(v) do
      {n, ""} -> n
      _ -> nil
    end
  end

  defp int(_), do: nil

  defp list(m, key) do
    case m[key] do
      nil ->
        []

      l when is_list(l) ->
        if Enum.all?(l, &is_map/1), do: l, else: throw({:bad, "#{key} holds something not an object"})

      _ ->
        throw({:bad, "#{key} is not a list"})
    end
  end

  defp object(m, key) do
    case m[key] do
      nil -> %{}
      o when is_map(o) -> o
      _ -> throw({:bad, "#{key} is not an object"})
    end
  end
end
