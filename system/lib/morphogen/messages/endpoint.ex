defmodule Morphogen.Messages.Endpoint do
  @moduledoc """
  `Morphogen.Messages` over HTTP, for whatever a person writes in. JSON in and out, and every request carries
  `Authorization: Bearer <:token>`, since what it takes is recorded as a person's word.

  - `POST /messages` `{"text": "...", "earlier": [{"text": "...", "reply": "..."}]}` answers when the message is done,
    which can be minutes: `message`, `triage`, `class`, `reply` (or `reason`, when there is none) and what it took;
  - `POST /corrections` `{"triage": n, "class": "coding"}`;
  - `POST /results` `{"message": n, "good": true, "note": "..."}`;
  - `POST /interrupt` `{}` stops the message being worked on, which gets `"reason": "interrupted"`;
  - `POST /events` `{"after": n}` answers with what the cells have done since event `n`, as soon as there is something or
    after 25 s: `events`, `last` to ask with next, `asking` and `classes`. Without `after`, how things stand now
    (`Morphogen.Messages.Feed`, which the cells must be on);
  - `POST /answers` `{"asked": n, "yes": false, "note": "..."}`, a person's word on a call that waits for it;
  - `GET /health` needs no token: 200 when both cells are running, else 503.

  A cell that is down, or dies on the way, is a 503; its ledger keeps what it had done.
  """
  alias Morphogen.{Http, Messages, Placement}
  alias Morphogen.Messages.Feed

  @max_body 1024 * 1024
  @poll 25_000
  @paths ~w(/messages /corrections /results /interrupt /events /answers)

  def child_spec(opts) do
    for key <- [:assistant, :classes, :default_class], do: Keyword.fetch!(opts, key)
    opts[:default_class] in opts[:classes] || raise ArgumentError, "messages: :default_class is not in :classes"
    (is_binary(opts[:token]) and byte_size(opts[:token]) >= 16) || raise ArgumentError, "messages: needs a :token"
    # without the token: a supervisor's reports show what its children were started with
    Http.child_spec(__MODULE__, opts |> Keyword.take([:port, :bind]) |> Keyword.put(:max_body, @max_body))
  end

  @doc false
  # :httpd's callback
  def unquote(:do)(req) do
    opts = Application.fetch_env!(:morphogen, :messages)
    Http.answer(req, &answer(&1, &2, &3, &4, opts))
  end

  defp answer("GET", "/health", _, _, opts) do
    down = Enum.reject([opts[:triage] || opts[:assistant], opts[:assistant]], &Placement.whereis/1)
    if down == [], do: {200, %{"status" => "ok"}}, else: {503, %{"down" => down}}
  end

  defp answer("POST", path, headers, body, opts) do
    with {_, true} <- {401, same?(headers["authorization"] || "", "Bearer " <> opts[:token])},
         {_, true} <- {415, Http.json?(headers["content-type"])},
         {:ok, body} <- JSON.decode(body) do
      post(path, body, opts)
    else
      {401, _} -> error(401, "the token is missing or wrong")
      {415, _} -> error(415, "send application/json")
      {:error, _} -> error(400, "the body is not JSON")
    end
  catch
    :exit, _ -> error(503, "the cell is down or went down on the way; its ledger has what it had done")
  end

  defp answer(_, _, _, _, _), do: error(404, "POST " <> Enum.join(@paths, ", "))

  defp post("/messages", %{"text" => text} = body, opts) when is_binary(text) and text != "" do
    earlier = body["earlier"] || []

    if is_list(earlier) and Enum.all?(earlier, &exchange?/1),
      do: {200, Messages.take(opts, text, earlier)},
      else: error(400, "earlier is a list of {text, reply}")
  end

  defp post("/corrections", %{"triage" => seq, "class" => class}, opts) when is_integer(seq),
    do: done(Messages.correct(opts, seq, class))

  defp post("/results", %{"message" => seq, "good" => good} = body, opts) when is_integer(seq) and is_boolean(good) do
    note = body["note"]
    if note == nil or is_binary(note), do: done(Messages.result(opts, seq, good, note)), else: error(400, "bad note")
  end

  defp post("/interrupt", _, opts), do: done(Messages.interrupt(opts))

  defp post("/events", body, opts) when is_map(body) do
    seen = body["after"]

    if seen == nil or is_integer(seen),
      do: {200, seen |> Feed.after_event(@poll) |> Map.put("classes", if(opts[:triage], do: opts[:classes], else: []))},
      else: error(400, "after is an event's number")
  end

  defp post("/answers", %{"asked" => id, "yes" => yes} = body, _) when is_integer(id) and is_boolean(yes) do
    note = body["note"]
    if note == nil or is_binary(note), do: done(Feed.answer(id, yes, note)), else: error(400, "bad note")
  end

  defp post(path, _, _) when path in @paths, do: error(400, "a field is missing")
  defp post(_, _, _), do: error(404, "POST " <> Enum.join(@paths, ", "))

  defp done(:ok), do: {200, %{}}
  defp done({:error, why}), do: error(404, why |> to_string() |> String.replace("_", " "))

  defp exchange?(%{"text" => a, "reply" => b} = e),
    do: is_binary(a) and is_binary(b) and is_integer(Map.get(e, "message", 0))

  defp exchange?(_), do: false

  defp error(code, why), do: {code, %{"message" => why}}

  defp same?(a, b), do: :crypto.hash(:sha256, a) == :crypto.hash(:sha256, b)
end
