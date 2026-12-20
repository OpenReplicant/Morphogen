defmodule Morphogen.Cell.Session do
  @moduledoc """
  A cell that is a conversation with a Cascode loop (`Cascode.Session`), run, watched and restarted as any other.

      {:ok, _} = Morphogen.Cell.Session.start("assistant",
        %{intent: "answer a person's messages", kpis: %{"result" => "the person's word on it"}},
        loop: fn -> [ledger_path: "var/assistant.jsonl", tiers: [{Cascode.Tier.System2, opts}]] end, ask: ["note"])

      Cascode.Session.say(Morphogen.Placement.via("assistant"), "hello")

  The options are `Cascode.Session.start_link/1`'s, less `:name`. Each decision is reported to `Morphogen.Observe` as a
  request of the cell. With `privacy: :local_only` (the default) every message is private, whatever `:input` says.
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
        LiveMap.describe("cell", name, spec, %{"module" => inspect(__MODULE__)})
        Observe.emit(%{"kind" => "cell.started", "cell" => Cell.Server.label(name), "module" => inspect(__MODULE__)})
        loop = if is_function(loop, 0), do: loop.(), else: loop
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

      {:cascode, %{"event" => "PostDecision"}} ->
        if since, do: Observe.emit(%{"kind" => "cell.request", "cell" => label, "duration_us" => now.() - since})
        report(label, nil)
    end
  end
end
