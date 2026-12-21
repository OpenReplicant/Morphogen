defmodule Morphogen.Cell.Session do
  @moduledoc """
  A cell that is a conversation with a Cascode loop (`Cascode.Session`), run, watched and restarted as any other.

      {:ok, _} = Morphogen.Cell.Session.start("assistant",
        %{intent: "answer a person's messages", kpis: %{"result" => "the person's word on it"}},
        loop: fn -> [ledger_path: "var/assistant.jsonl", tiers: [{Cascode.Tier.System2, opts}]] end, ask: ["note"])

      Cascode.Session.say(Morphogen.Placement.via("assistant"), "hello")

  The options are `Cascode.Session.start_link/1`'s, less `:name`. With `privacy: :local_only` (the default) every message is private, whatever `:input` says.

  Each decision is reported to `Morphogen.Observe` as a request of the cell: `"duration_us"`, from when the loop took
  the message up until its decision was recorded, and `"answered"`, false when it ended without an answer, as one that
  was stopped does. A KPI on the time to an answer selects `answered` `true`, or messages stopped early would make it
  look quick. The time a message waited for its turn is not in it, nor is one still being worked on; and with levels
  before System 2 (`Cascode.Session`'s two lanes) an event decided meanwhile makes the time wrong.
  """
  alias Morphogen.{Cell, LiveMap, Observe, Placement}

  def start(name, spec, opts), do: Placement.start(name, __MODULE__, {name, spec, opts})

  @doc false
  def start_link(via, {name, spec, opts}) do
    with {:ok, spec} <- Cell.check_spec(spec) do
      {loop, opts} = Keyword.pop!(opts, :loop)
      input = opts[:input] || %{}
      input = if spec.privacy == :local_only, do: Map.put(input, "private", true), else: input

      # called in the session's own process
      loop = fn ->
        loop = if is_function(loop, 0), do: loop.(), else: loop
        LiveMap.describe("cell", name, spec, %{"module" => inspect(__MODULE__), "ledger" => loop[:ledger_path]})
        Observe.emit(%{"kind" => "cell.started", "cell" => Cell.Server.label(name), "module" => inspect(__MODULE__)})
        Keyword.update(loop, :hooks, report(name), &(report(name) ++ &1))
      end

      opts |> Keyword.merge(loop: loop, input: input, name: via) |> Cascode.Session.start_link()
    end
  end

  defp report(name) do
    pid = spawn_link(fn -> report(Cell.Server.label(name), nil) end)
    for event <- ~w(UserPromptSubmit PostDecision), do: {event, pid}
  end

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
    end
  end
end
