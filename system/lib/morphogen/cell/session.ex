defmodule Morphogen.Cell.Session do
  @moduledoc """
  A cell that is a conversation with a Cascode loop (`Cascode.Session`), run, watched and restarted as any other.

      {:ok, _} = Morphogen.Cell.Session.start("assistant",
        %{intent: "answer a person's messages", kpis: %{"result" => "the person's word on it"}},
        loop: fn -> [ledger_path: "var/assistant.jsonl", tiers: [{Cascode.Tier.System2, opts}]] end, ask: ["note"])

      Cascode.Session.say(Morphogen.Placement.via("assistant"), "hello")

  The options are `Cascode.Session.start_link/1`'s, less `:name`, or a function that returns `{:ok, options}` or `{:error, reason}`, called each
  time the cell starts. So a conversation that a file describes is started again with what the file says then:

      Morphogen.Cell.Session.start("assistant", spec, fn -> Cascode.Environment.conversation(from: "assistant.json") end)

  With `privacy: :local_only` (the default) every message is private, whatever `:input` says.

  Each decision is reported to `Morphogen.Observe` as a request of the cell: `"duration_us"`, from when the loop took
  the message up until its decision was recorded, and `"answered"`, false when it ended without an answer, as one that
  was stopped does. A KPI on the time to an answer selects `answered` `true`, or messages stopped early would make it
  look quick. The time a message waited for its turn is not in it, nor is one still being worked on; and with levels
  before System 2 (`Cascode.Session`'s two lanes) an event decided meanwhile makes the time wrong.

  What somebody says of an answer is an event too: `cell.outcome`, with the `"decision"` and its `"result"`, `"good"` or `"bad"`. A KPI on
  wrong answers counts those that are `"bad"`. When the cell first starts, those of the last 31 days are told again from its
  ledger, dated as they were, so that a window of a week goes through a restart; of an answer that was judged twice then, the last word.
  """
  alias Morphogen.{Cell, LiveMap, Observe, Placement}

  # in ms: as long as the longest window that is likely to count them
  @told_again 31 * 24 * 3_600_000

  def start(name, spec, opts), do: Placement.start(name, __MODULE__, {name, spec, opts})

  @doc false
  def start_link(via, {name, spec, opts}) do
    with {:ok, spec} <- Cell.check_spec(spec),
         {:ok, opts} <- if(is_function(opts, 0), do: opts.(), else: {:ok, opts}) do
      {loop, opts} = Keyword.pop!(opts, :loop)
      input = opts[:input] || %{}
      input = if spec.privacy == :local_only, do: Map.put(input, "private", true), else: input

      # called in the session's own process
      loop = fn ->
        loop = if is_function(loop, 0), do: loop.(), else: loop
        LiveMap.describe("cell", name, spec, %{"module" => inspect(__MODULE__), "ledger" => loop[:ledger_path]})
        Observe.emit(%{"kind" => "cell.started", "cell" => Cell.Server.label(name), "module" => inspect(__MODULE__)})
        before(name, loop[:ledger_path])
        Keyword.update(loop, :hooks, report(name), &(report(name) ++ &1))
      end

      opts |> Keyword.merge(loop: loop, input: input, name: via) |> Cascode.Session.start_link()
    end
  end

  defp report(name) do
    pid = spawn_link(fn -> report(Cell.Server.label(name), nil) end)
    for event <- ~w(UserPromptSubmit PostDecision PostOutcome), do: {event, pid}
  end

  # what was said of earlier answers. Once for as long as this program runs: whoever counts is still there when the cell alone starts again
  defp before(name, path) do
    if is_binary(path) and :persistent_term.get({__MODULE__, name}, nil) == nil do
      :persistent_term.put({__MODULE__, name}, true)
      since = System.os_time(:millisecond) - @told_again

      with true <- File.exists?(path) do
        path
        |> File.stream!()
        |> Stream.filter(&String.contains?(&1, ~s("outcome")))
        |> Enum.reduce(%{}, &said(&1, &2, since))
        |> Enum.sort_by(fn {_, {at, _}} -> at end)
        |> Enum.each(fn {seq, {at, result}} -> judged(Cell.Server.label(name), seq, result, %{"at_ms" => at}) end)
      end
    end
  end

  defp said(line, found, since) do
    with {:ok, %{"at" => at, "entry" => %{"kind" => "outcome", "decision" => seq, "outcome" => %{"result" => result}}}}
         when result in ["good", "bad"] <- JSON.decode(line),
         {:ok, at, _} <- DateTime.from_iso8601(at),
         at = DateTime.to_unix(at, :millisecond),
         true <- at > since do
      Map.put(found, seq, {at, result})
    else
      _ -> found
    end
  end

  defp judged(label, seq, result, more \\ %{}),
    do:
      Observe.emit(Map.merge(more, %{"kind" => "cell.outcome", "cell" => label, "decision" => seq, "result" => result}))

  defp report(label, since) do
    now = fn -> System.monotonic_time(:microsecond) end

    receive do
      {:cascode, %{"event" => "UserPromptSubmit"}} ->
        report(label, now.())

      {:cascode, %{"event" => "PostDecision"} = decision} ->
        if since do
          request = %{"kind" => "cell.request", "cell" => label, "duration_us" => now.() - since}
          Observe.emit(Map.put(request, "answered", decision["action"] != nil))
        end

        report(label, nil)

      {:cascode, %{"event" => "PostOutcome", "decision" => seq, "outcome" => %{"result" => result}}}
      when result in ["good", "bad"] ->
        judged(label, seq, result)
        report(label, since)

      {:cascode, %{"event" => "PostOutcome"}} ->
        report(label, since)
    end
  end
end
