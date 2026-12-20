defmodule Morphogen.Messages.Feed do
  @keep 500

  @moduledoc """
  What the cells are doing while a person waits, and the calls that wait for that person's yes. A web page or a terminal
  follows it through `Morphogen.Messages.Endpoint`.

  A cell joins by its loop's hooks, given in the function that makes its options, since the cell itself must call it:

      {"assistant", spec, fn -> [ledger_path: path, tiers: tiers,
        hooks: Morphogen.Messages.Feed.hooks("assistant", ask: ["note"])] end}

  With `:ask`, a call of a tool named there waits until a person answers `answer/3`; after `:wait` ms (five minutes by
  default) with no answer, or with this process gone, it is refused. The time counts in the run's own.

  An event is a map with `"id"` (it only grows, over restarts too), `"at_ms"`, `"cell"`, `"event"` (a name of
  `Cascode.Hooks`, or `AskedPerson` and `PersonAnswered`) and what a person would want of it, long texts cut (`ModelText`, the reply as it is written, is whole, and only the newest is kept). The last
  #{@keep} are kept, in memory; the ledgers hold everything.
  """
  use GenServer
  @chars 600
  @wait 300_000
  @no "the person said no. Do not ask again; go on without it"

  def start_link(_opts), do: GenServer.start_link(__MODULE__, [], name: __MODULE__)

  @doc "The hooks that put the calling cell on the feed as `cell`. Options: `:ask`, names of tools, and `:wait`."
  def hooks(cell, opts \\ []) do
    # the loop keeps a pid for good, and the feed's changes when it restarts
    relay = spawn_link(fn -> relay(cell) end)
    ask = opts[:ask] || []
    wait = opts[:wait] || @wait
    [{:all, relay} | if(ask == [], do: [], else: [{"PreToolUse", &guard(&1, cell, ask, wait)}])]
  end

  @doc """
  The events after number `seen`, once there are any or `wait` ms have passed, as `%{"events", "last", "asking"}`:
  `"last"` is the number to ask with next, `"asking"` the calls that wait for a person. With `nil` for `seen`, how things
  stand now.
  """
  def after_event(seen, wait \\ 0), do: GenServer.call(__MODULE__, {:after, seen, wait}, :infinity)

  @doc "A person's word on the waiting call `id`. `{:error, :nothing_waits_under_that_number}` when none does."
  def answer(id, yes, note \\ nil), do: GenServer.call(__MODULE__, {:answer, id, yes, note})

  defp relay(cell) do
    receive do
      {:cascode, event} -> if about = about(event), do: GenServer.cast(__MODULE__, {:event, put(about, cell, event)})
    end

    relay(cell)
  end

  defp guard(event, cell, ask, wait) do
    name = if event["tool"] == "use_tool", do: event["arguments"]["name"], else: event["tool"]

    if name in ask,
      do: GenServer.call(__MODULE__, {:ask, put(about(event), cell, %{"event" => "AskedPerson"}), wait}, :infinity),
      else: :ok
  end

  defp put(about, cell, event), do: Map.merge(about, %{"cell" => cell, "event" => event["event"]})

  ## What is told of each event

  defp about(%{"event" => "UserPromptSubmit"} = e), do: %{"text" => cut(e["input"]["text"])}

  defp about(%{"event" => "PostTier"} = e) do
    by = Map.take(e["by"] || %{}, ~w(model ms cost reason))
    e |> Map.take(~w(tier confidence)) |> Map.merge(by) |> Map.put("action", cut(e["action"]))
  end

  defp about(%{"event" => start} = e) when start in ~w(SessionStart SubagentStart),
    do: Map.take(e, ~w(run parent agent class model))

  defp about(%{"event" => "PreModelCall"} = e), do: Map.take(e, ["run"])

  # whole, since it is what the person reads
  defp about(%{"event" => "ModelText"} = e), do: Map.take(e, ["run", "text"])

  defp about(%{"event" => "PostModelCall"} = e),
    do: %{"run" => e["run"], "text" => cut(e["text"]), "error" => cut(e["error"])}

  defp about(%{"event" => "PreToolUse"} = e), do: %{e | "arguments" => cut(e["arguments"])}

  defp about(%{"event" => done} = e) when done in ~w(PostToolUse PostToolUseFailure),
    do: %{e | "arguments" => cut(e["arguments"]), "result" => cut(e["result"])}

  defp about(%{"event" => stop} = e) when stop in ~w(SessionEnd SubagentStop),
    do: e |> Map.take(~w(run steps ms cost)) |> Map.put("reason", cut(e["reason"]))

  defp about(_), do: nil

  defp cut(nil), do: nil
  defp cut(text) when is_binary(text) and byte_size(text) <= @chars, do: text

  defp cut(text) when is_binary(text),
    do: if(String.length(text) > @chars, do: String.slice(text, 0, @chars) <> " [cut]", else: text)

  defp cut(other), do: other |> JSON.encode!() |> cut()

  ## The process

  @impl true
  # from the clock, so that a number from before a restart is an earlier one
  def init(_), do: {:ok, %{last: System.os_time(:millisecond), events: [], asking: %{}, waiting: %{}}}

  @impl true
  def handle_cast({:event, event}, s), do: {:noreply, s |> add(event) |> wake()}

  @impl true
  def handle_call({:after, seen, wait}, from, s) do
    if seen == nil or seen != s.last or wait == 0 do
      {:reply, since(s, seen), s}
    else
      timer = Process.send_after(self(), {:enough, from}, wait)
      {:noreply, put_in(s.waiting[from], {timer, seen})}
    end
  end

  def handle_call({:ask, event, wait}, {pid, _} = from, s) do
    s = add(s, event)
    ref = Process.monitor(pid)
    timer = Process.send_after(self(), {:unanswered, s.last, div(wait, 1000)}, wait)
    {:noreply, wake(put_in(s.asking[s.last], %{event: hd(s.events), from: from, ref: ref, timer: timer}))}
  end

  def handle_call({:answer, id, yes, note}, _from, s) do
    if s.asking[id],
      do: {:reply, :ok, close(s, id, if(yes, do: :ok, else: {:block, note || @no}))},
      else: {:reply, {:error, :nothing_waits_under_that_number}, s}
  end

  @impl true
  def handle_info({:enough, from}, s) do
    {waited, s} = pop_in(s.waiting[from])
    with {_, seen} <- waited, do: GenServer.reply(from, since(s, seen))
    {:noreply, s}
  end

  def handle_info({:unanswered, id, seconds}, s) do
    answer = {:block, "nobody answered in #{seconds} s"}
    {:noreply, if(s.asking[id], do: close(s, id, answer), else: s)}
  end

  # the run that asked is over
  def handle_info({:DOWN, ref, _, _, _}, s) do
    case Enum.find(s.asking, fn {_, a} -> a.ref == ref end) do
      {id, _} -> {:noreply, close(s, id, {:block, "the run ended first"})}
      nil -> {:noreply, s}
    end
  end

  def handle_info(_, s), do: {:noreply, s}

  defp close(s, id, answer) do
    {asked, s} = pop_in(s.asking[id])
    Process.demonitor(asked.ref, [:flush])
    Process.cancel_timer(asked.timer)
    GenServer.reply(asked.from, answer)
    reason = with {:block, reason} <- answer, do: cut(reason)
    said = %{"asked" => id, "yes" => answer == :ok, "reason" => if(answer != :ok, do: reason)}
    event = asked.event |> Map.take(~w(cell run tool)) |> Map.merge(said) |> Map.put("event", "PersonAnswered")
    s |> add(event) |> wake()
  end

  defp add(s, event) do
    id = s.last + 1
    event = Map.merge(event, %{"id" => id, "at_ms" => System.os_time(:millisecond)})
    # each holds all the text so far, so the newest says it all
    before = if event["event"] == "ModelText", do: Enum.reject(s.events, &(&1["event"] == "ModelText")), else: s.events
    %{s | last: id, events: Enum.take([event | before], @keep)}
  end

  defp wake(s) do
    for {from, {timer, seen}} <- s.waiting do
      Process.cancel_timer(timer)
      GenServer.reply(from, since(s, seen))
    end

    %{s | waiting: %{}}
  end

  defp since(s, seen) do
    events = if seen, do: s.events |> Enum.take_while(&(&1["id"] > seen)) |> Enum.reverse(), else: []
    asking = s.asking |> Enum.sort() |> Enum.map(fn {_, a} -> a.event end)
    %{"events" => events, "last" => s.last, "asking" => asking}
  end
end
