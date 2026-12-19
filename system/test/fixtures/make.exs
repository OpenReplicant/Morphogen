# Makes traces-incidents.jsonl and traces-clean.jsonl: `elixir test/fixtures/make.exs`. They are made, not recorded
# from a live system. Each line is one export as it would arrive: {"arrived_s": seconds from the start, "request":
# an OTLP/JSON trace request}. Five minutes, sent as a batch every 5 seconds, one to three seconds after its last span;
# one batch is held up and arrives after the next.
#
#   assistant  "reply"   ends every 2 s    800 ms; incidents: 3000 ms from 100 to 158 s; both: 3000 ms once, at 240 s
#   gateway    "chat"    ends every 1 s    ok;     incidents: an error every 3 s from 200 to 227; both: 3 errors, 20 to 60 s
#   memory     "health"  ends every 5 s            incidents: none between 150 and 215 s
t0 = 1_766_000_000

span = fn service, name, at, ms, error? ->
  stop = (t0 + at) * 1_000_000_000
  id = Base.encode16(:crypto.hash(:md5, "#{service} #{at}"), case: :lower)

  {service,
   %{
     traceId: id,
     spanId: binary_part(id, 0, 16),
     name: name,
     kind: 2,
     startTimeUnixNano: Integer.to_string(stop - ms * 1_000_000),
     endTimeUnixNano: Integer.to_string(stop),
     status: if(error?, do: %{code: 2}, else: %{})
   }}
end

for {file, incidents?} <- [{"traces-incidents.jsonl", true}, {"traces-clean.jsonl", false}] do
  slow? = fn at -> at == 240 or (incidents? and at in 100..158) end
  error? = fn at -> at in [20, 40, 60] or (incidents? and at in 200..227//3) end

  lines =
    for batch <- 0..59 do
      ats = (batch * 5 + 1)..(batch * 5 + 5)

      spans =
        for(at <- ats, rem(at, 2) == 0, do: span.("assistant", "reply", at, if(slow?.(at), do: 3000, else: 800), false)) ++
          for(at <- ats, do: span.("gateway", "chat", at, 300, error?.(at))) ++
          for at <- ats,
              rem(at, 5) == 0,
              not (incidents? and at in 151..214),
              do: span.("memory", "health", at, 4, false)

      resources =
        for {service, of} <- Enum.group_by(spans, &elem(&1, 0), &elem(&1, 1)) do
          %{
            resource: %{attributes: [%{key: "service.name", value: %{stringValue: service}}]},
            scopeSpans: [%{scope: %{name: "fixture"}, spans: of}]
          }
        end

      late = if batch == 30, do: 8, else: 1 + rem(batch, 3)
      {ats.last + late, JSON.encode!(%{arrived_s: ats.last + late, request: %{resourceSpans: resources}})}
    end

  text = for {_, line} <- Enum.sort_by(lines, &elem(&1, 0)), do: [line, "\n"]
  File.write!(Path.join(__DIR__, file), text)
end
