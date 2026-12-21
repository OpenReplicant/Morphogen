defmodule Morphogen.Cell.Loop do
  @moduledoc """
  A cell that decides through a Cascode loop of its own.

      {:ok, _} = Morphogen.Cell.Loop.start("triage",
        %{intent: "route a message to a task class", kpis: %{"error" => "no worse than System 2"}},
        ledger_path: "var/triage.jsonl", tiers: [{Cascode.Tier.ExactCache, []}, {Cascode.Tier.System2, system2}])

      decision = Morphogen.Cell.Loop.decide("triage", %{"text" => "fix the build"})

  The cell is the one writer of its ledger. Restarted, it opens the ledger again and carries on with what it was
  taught; a decision it was killed in the middle of is lost to its caller and is not taken up again. It takes one
  input at a time, so a decision that goes to System 2 holds up the next.

  A cell whose spec says `privacy: :local_only` (the default) marks every input private, whatever the input says, so
  its loop's System 2 is held to local models. With `:any_provider` the input's own mark counts.
  """
  @behaviour Morphogen.Cell

  @doc """
  Starts the cell `name` from its spec (`t:Morphogen.Cell.spec/0`) and the options of `Cascode.new/1`, or a function of
  no arguments that returns them. Give a function when the options hold a key: a supervisor's reports show what its
  children were started with.
  """
  def start(name, spec, loop_opts), do: Morphogen.Cell.start(name, __MODULE__, {spec, loop_opts})

  @doc "Decides one input; waits for as long as the loop's own caps allow unless given a `timeout`."
  def decide(name, input, timeout \\ :infinity), do: Morphogen.Cell.request(name, {:decide, input}, timeout)

  @doc "Interrupts what the cell is deciding just now (`Cascode.interrupt/1`); `:ok` too when that is nothing."
  def interrupt(name) do
    with pid when is_pid(pid) <- Morphogen.Placement.whereis(name), do: Cascode.interrupt(pid)
    :ok
  end

  @doc "Teaches the loop an answer to an input (`Cascode.teach/4`)."
  def teach(name, input, answer, source), do: Morphogen.Cell.request(name, {:teach, input, answer, source}, :infinity)

  @doc "Records what came of decision `seq` (`Cascode.outcome/3`); `{:error, :no_such_decision}` when there is none."
  def outcome(name, seq, outcome), do: Morphogen.Cell.request(name, {:outcome, seq, outcome}, :infinity)

  @doc """
  Teaches the loop the right answer to the input of decision `seq`, as a person gives it, and records it as what came
  of that decision. `{:error, :no_such_decision}` when its ledger has none by that number.
  """
  def correct(name, seq, action), do: Morphogen.Cell.request(name, {:correct, seq, action}, :infinity)

  @impl true
  def spec({spec, _loop_opts}), do: spec

  @impl true
  def init({spec, loop_opts}) when is_function(loop_opts, 0), do: init({spec, loop_opts.()})

  def init({spec, loop_opts}) do
    case Cascode.new(loop_opts) do
      {:ok, loop} -> {:ok, %{loop: loop, local_only: Map.get(spec, :privacy, :local_only) == :local_only}}
      {:error, reason} -> {:stop, reason}
    end
  end

  @impl true
  def about(s), do: %{"ledger" => s.loop.ledger.path}

  @impl true
  def handle_request({:decide, input}, s) do
    {decision, loop} = Cascode.decide(s.loop, mark(input, s))
    {:reply, decision, %{s | loop: loop}}
  end

  def handle_request({:teach, input, answer, source}, s) do
    {:ok, loop} = Cascode.teach(s.loop, mark(input, s), answer, source)
    {:reply, :ok, %{s | loop: loop}}
  end

  def handle_request({:outcome, seq, outcome}, s) do
    case decision(s, seq) do
      nil ->
        {:reply, {:error, :no_such_decision}, s}

      _ ->
        {:ok, loop} = Cascode.outcome(s.loop, seq, outcome)
        {:reply, :ok, %{s | loop: loop}}
    end
  end

  def handle_request({:correct, seq, action}, s) do
    case decision(s, seq) do
      nil ->
        {:reply, {:error, :no_such_decision}, s}

      %{"input" => input} ->
        {:ok, loop} = Cascode.teach(s.loop, input, %{"action" => action, "confidence" => 1.0}, "person")
        {:ok, loop} = Cascode.outcome(loop, seq, %{"result" => "corrected", "action" => action})
        {:reply, :ok, %{s | loop: loop}}
    end
  end

  defp decision(s, seq) do
    with %{"kind" => kind} when kind != "decision" <- Cascode.Ledger.fetch(s.loop.ledger, seq), do: nil
  end

  defp mark(input, %{local_only: true}), do: Map.put(input, "private", true)
  defp mark(input, _), do: input
end
