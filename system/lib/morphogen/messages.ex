defmodule Morphogen.Messages do
  @moduledoc """
  What happens to a person's message: one loop cell says which class of task it is, another does it under that class's
  recipe, and the second one's ledger gets one `outcome` with what the message took.

      config :morphogen, messages: [port: 8097, token: token, triage: "triage", assistant: "assistant",
        classes: ["quick answer", "coding"], default_class: "quick answer"]

  Without `:triage` every message has the default class, and nothing is asked before the assistant is: a class is worth its
  time only where recipes differ by it.

  `:triage` and `:assistant` name cells (`Morphogen.Cell.Loop`), `:classes` the classes there are, and
  `:default_class` the one a message gets when the triage cell abstains. The conversation is the caller's to keep: it
  sends the exchanges before this one with each message.

  The outcome holds the `class`, what chose it (`chosen_by`: the triage decision's tier, or `"default"`) and in which
  decision (`triage`), the `profile` and `model`, `cost` (dollars, both cells; `nil` when one has no price), `ms` (from
  the message's arrival, waiting included) and `result`, `"answered"` or `"no answer"`. `correct/3` and `result/3` are a
  person's word on it afterwards. Nothing the triage cell decided for itself is taught back to it.
  """
  alias Morphogen.Cell.Loop

  @exchanges 6
  @exchange_chars 2_000
  @triage_chars 500

  @doc """
  Answers `text`, with the exchanges before it, oldest first (`[%{"text" => asked, "reply" => answered}]`, and `"message"`, the number its answer came with: the assistant then goes on
  from what it did for it, not only from what it said).
  Give all of them: the assistant gets the last #{@exchanges} to #{2 * @exchanges - 1}, each text cut to
  #{@exchange_chars} characters. The oldest go #{@exchanges} at a time, so most messages begin as the one before them did,
  and the model server has read that already.
  """
  def take(opts, text, earlier \\ []) do
    started = System.monotonic_time(:millisecond)
    input = %{"text" => text}

    triage =
      if opts[:triage],
        do: Loop.decide(opts[:triage], with_earlier(input, Enum.take(earlier, -1), @triage_chars)),
        else: %{}

    if triage["by"]["reason"] == "interrupted",
      do: %{"triage" => triage["seq"], "result" => "no answer", "reason" => "interrupted"},
      else: answer(opts, input, earlier, triage, started)
  end

  defp answer(opts, input, earlier, triage, started) do
    {class, chosen_by} = class(triage, opts)

    input = input |> Map.put("class", class) |> with_earlier(recent(earlier), @exchange_chars)
    done = Loop.decide(opts[:assistant], input)
    by = done["by"] || %{}

    took = %{
      "class" => class,
      "chosen_by" => chosen_by,
      "triage" => triage["seq"],
      "profile" => by["profile"],
      "model" => by["model"],
      "cost" => cost(triage, by),
      "ms" => System.monotonic_time(:millisecond) - started,
      "result" => if(done["action"], do: "answered", else: "no answer")
    }

    :ok = Loop.outcome(opts[:assistant], done["seq"], took)
    said = if done["action"], do: %{"reply" => by["text"]}, else: %{"reason" => by["reason"] || "every tier abstained"}
    took |> Map.put("message", done["seq"]) |> Map.merge(said)
  end

  @doc """
  Stops the message being worked on, wherever it is: its `take/3` returns with the reason `"interrupted"`. One that waits
  behind it is next.
  """
  def interrupt(opts), do: for(cell <- [opts[:triage], opts[:assistant]], cell, do: :ok = Loop.interrupt(cell)) && :ok

  @doc "A person says which class triage decision `seq` should have given; the triage cell learns it."
  def correct(opts, seq, class) do
    if opts[:triage] && class in opts[:classes],
      do: Loop.correct(opts[:triage], seq, class),
      else: {:error, :no_such_class}
  end

  @doc "A person says whether message `seq` came out well, with a note if they like."
  def result(opts, seq, good, note \\ nil) do
    outcome = %{"result" => if(good, do: "good", else: "bad"), "source" => "person"}
    Loop.outcome(opts[:assistant], seq, if(note, do: Map.put(outcome, "note", note), else: outcome))
  end

  defp class(%{"action" => class, "tier" => tier}, opts) when is_binary(class) do
    if class in opts[:classes], do: {class, tier}, else: {opts[:default_class], "default"}
  end

  defp class(_abstained, opts), do: {opts[:default_class], "default"}

  defp recent(earlier), do: Enum.drop(earlier, max(div(length(earlier), @exchanges) - 1, 0) * @exchanges)

  # a tier that answers without a model took nothing
  defp cost(triage, by) do
    first = if triage["by"], do: triage["by"]["cost"], else: 0
    if first && by["cost"], do: first + by["cost"]
  end

  defp with_earlier(input, [], _chars), do: input

  defp with_earlier(input, exchanges, chars) do
    cut = fn e -> Map.merge(Map.take(e, ["message"]), Map.new(~w(text reply), &{&1, cut(e[&1], chars)})) end
    Map.put(input, "earlier", Enum.map(exchanges, cut))
  end

  defp cut(text, chars), do: if(String.length(text) > chars, do: String.slice(text, 0, chars) <> " [cut]", else: text)
end
