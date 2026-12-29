defmodule Morphogen.Flow.Block do
  @moduledoc """
  The kinds of blocks that a flow (`Morphogen.Flow`) has, and their settings:

  - `graph`, the changes of a Graphboard as events (`Cascode.Source.Graph`): `url`, `wants`, and if need be `key_env`, `quiet`, `each`, `limit`;
  - `board`, what is so now, with rules that tell when something becomes so (`Cascode.Board`): `rules`, which change while it runs, and if need be `attention`, `most`, `keep_ms`;
  - `sense`, which tells one thing apart about what a board tells it of, and writes the label back there (`Cascode.Sense`; its name is the block's, with `_` for `-`): `labels`,
    `ledger`, and if need be `asks`, `rules` (tried first, `Cascode.Tier.RuleMatch`), and for the rest a `model` with the settings that a block `model` has;
  - `model`, a language model that is asked about each event and has no tools (`Cascode.Session`, as the cell `Morphogen.Cell.Session`): `gateway`, `model`, `ledger`, and if need be `key_env`, `private_key_env`,
    `local`, `prompt`, `tokens`, `time`, and `private` (`true` unless it says `false`): then only models of the `local` providers;
  - `conversation`, a session that runs here already (`:sessions`), by its name, `cell`. It is not started or changed from here.

  A `graph` goes to boards, models and conversations, a `board` to senses, models and conversations, a `sense` to one board. In `to` stands the name of a block, or
  `{"block": "mood", "types": ["message.new"]}` for a wire that carries only events of these types.
  """
  alias Cascode.{Condition, Sense, Tier}
  alias Morphogen.{Cell, Flow, Placement}

  # what each kind needs, what it may have, and where it may lead
  @kinds %{
    "graph" => {~w(url wants), ~w(key_env quiet each limit), ~w(board model conversation)},
    "board" => {~w(rules), ~w(attention most keep_ms), ~w(sense model conversation)},
    "sense" =>
      {~w(labels ledger), ~w(asks rules gateway model key_env private_key_env local tokens time private), ~w(board)},
    "model" => {~w(gateway model ledger), ~w(key_env private_key_env local prompt tokens time private), []},
    "conversation" => {~w(cell), [], []}
  }
  @name ~r/\A[a-z][a-z0-9-]{0,39}\z/

  @doc "The name of the block's cell."
  def id(flow, name), do: "#{flow}/#{name}"

  @doc "`:ok`, or what is wrong with the blocks."
  def check(blocks) do
    kinds = for %{"name" => n, "kind" => k} <- blocks, into: %{}, do: {n, k}
    twice = blocks |> Enum.frequencies_by(&(is_map(&1) && &1["name"])) |> Enum.find(fn {_, n} -> n > 1 end)

    cond do
      twice -> {:error, "two blocks are called #{inspect(elem(twice, 0))}"}
      why = Enum.find_value(blocks, &wrong(&1, kinds)) -> {:error, why}
      true -> :ok
    end
  end

  defp wrong(%{"name" => name, "kind" => kind, "settings" => %{} = settings} = block, kinds)
       when is_binary(name) and is_map_key(@kinds, kind) do
    {needs, may, leads} = @kinds[kind]
    to = to(block)
    options = block["options"] || %{}

    why =
      cond do
        not (name =~ @name) ->
          "its name has small letters, digits and `-`"

        (missing = needs -- Map.keys(settings)) != [] ->
          "it needs #{Enum.join(missing, ", ")}"

        (more = Map.keys(settings) -- (needs ++ may)) != [] ->
          "it has no setting #{Enum.join(more, ", ")}"

        not (is_list(to) and Enum.all?(to, fn {name, types} -> kinds[name] in leads and types?(types) end)) ->
          "`to` names blocks of #{Enum.join(leads, ", ")}"

        kind in ~w(graph sense) and length(to) != 1 ->
          "`to` names one block"

        kind != "board" and Enum.any?(to, &elem(&1, 1)) ->
          "only a wire from a board has `types`"

        not (is_map(options) and Enum.all?(options, &option?/1)) ->
          "an option is a list, a `min` and a `max`, or \"any\""

        (more = Map.keys(options) -- (needs ++ may)) != [] ->
          "it has no setting #{Enum.join(more, ", ")} to give options for"

        # with these a page could send a key somewhere else
        (more =
           Enum.filter(Map.keys(options), &(&1 in ~w(url gateway key_env private_key_env ledger cell private local)))) !=
            [] ->
          "#{Enum.join(more, ", ")} is only changed in the file"

        true ->
          settings_wrong(kind, settings)
      end

    why && "the block #{name}: #{why}"
  end

  defp wrong(%{"name" => name, "kind" => kind, "settings" => %{}}, _) when is_binary(name),
    do: "the block #{name}: there is no kind #{inspect(kind)}, only #{@kinds |> Map.keys() |> Enum.join(", ")}"

  defp wrong(_, _), do: "a block has a `name`, a `kind` and `settings`"

  @doc "What a block is wired to: `[{name, types}]`, with `nil` for every type; `nil` when `to` is not well formed."
  def to(block) do
    with to when is_list(to) <- block["to"] || [] do
      for wire <- to do
        case wire do
          %{"block" => name, "types" => types} when map_size(wire) == 2 -> {name, types}
          name -> {name, nil}
        end
      end
    else
      _ -> nil
    end
  end

  defp types?(nil), do: true
  defp types?(types), do: is_list(types) and types != [] and Enum.all?(types, &(is_binary(&1) and &1 != ""))

  defp option?({_, values}) when is_list(values), do: values != []
  defp option?({_, %{"min" => a, "max" => b}}), do: is_number(a) and is_number(b) and a <= b
  defp option?({_, any}), do: any == "any"

  defp settings_wrong("board", %{"rules" => rules}) do
    Cascode.Board.Rule.check!(rules)
    nil
  rescue
    e in ArgumentError -> e.message
  end

  defp settings_wrong("sense", settings) do
    for rule <- settings["rules"] || [], do: Condition.check!(rule["when"])
    Sense.check!(sense("x", nil, settings))
    if is_nil(settings["gateway"]) != is_nil(settings["model"]), do: "a `model` goes with its `gateway`"
  rescue
    e in ArgumentError -> e.message
    _ -> "`rules` is a list of rules, each with `when`, `action` and `confidence`"
  end

  defp settings_wrong(_, _), do: nil

  defp sense(name, board, settings) do
    rules = if settings["rules"], do: [{Tier.RuleMatch, rules: settings["rules"]}], else: []

    [sense: String.replace(name, "-", "_"), board: board || :none, ledger_path: settings["ledger"]] ++
      [labels: settings["labels"], tiers: rules] ++ given(settings, [:asks])
  end

  ## Changing one

  @doc "Whether nothing that runs is different."
  def same?(a, b), do: Map.take(a, ~w(kind to settings)) == Map.take(b, ~w(kind to settings))

  @doc "Whether the difference can be handed to it while it runs."
  def hot?(%{"kind" => "board"} = a, %{"kind" => "board"} = b),
    do: a["to"] == b["to"] and Map.delete(a["settings"], "rules") == Map.delete(b["settings"], "rules")

  def hot?(_, _), do: false

  @doc false
  def hot(flow, %{"name" => name, "settings" => %{"rules" => rules}}) do
    Cascode.Board.rules(Placement.via(id(flow, name)), rules)
    :ok
  catch
    kind, why -> {:error, why({kind, why})}
  end

  @doc false
  # a reason may hold what the block was given, so only the words of an error of ours are passed on
  def why({%ArgumentError{message: m}, _}), do: m
  def why(%ArgumentError{message: m}), do: m
  def why({:not_here, what}), do: what
  def why({:shutdown, why}), do: why(why)
  def why(_), do: "it did not start; the log says more"

  @doc "The words without any key that the block was given, wherever they come from: they go to the log and the page."
  def without_keys(words, %{"settings" => settings}) do
    for k <- ~w(key_env private_key_env), name = settings[k], key = System.get_env(name), key != "", reduce: words do
      words -> String.replace(words, key, "[#{name}]")
    end
  end

  ## Starting one

  @doc false
  def start_link(via, {flow, name}) do
    %{"kind" => kind, "settings" => settings} = block = Flow.running(flow, name)

    to =
      for {t, types} <- to(block) do
        if types,
          do: {goes(flow, t), %{"any" => for(type <- types, do: %{"exact" => %{"type" => type}})}},
          else: goes(flow, t)
      end

    with :ok <- keys(settings), do: run(kind, via, {flow, name}, settings, to, block)
  end

  # another block may be a conversation, which has a name of its own
  defp goes(flow, name) do
    blocks = Flow.kept({:flow, flow})["blocks"]

    case Enum.find(blocks, &(&1["name"] == name)) do
      %{"kind" => "conversation", "settings" => %{"cell" => cell}} -> Placement.via(cell)
      _ -> Placement.via(id(flow, name))
    end
  end

  defp keys(settings) do
    missing = for k <- ~w(key_env private_key_env), name = settings[k], System.get_env(name) in [nil, ""], do: name
    if missing == [], do: :ok, else: {:error, {:not_here, "the environment has no #{Enum.join(missing, ", ")}"}}
  end

  defp key(nil), do: nil
  defp key(name), do: fn -> System.fetch_env!(name) end

  defp run("graph", via, {flow, name}, settings, [to], _) do
    cursor = {:cursor, flow, name}

    read = fn at ->
      Flow.keep(cursor, at)
      Flow.count({:seen, flow, name})
    end

    [name: via, session: to, url: settings["url"], wants: settings["wants"], key: key(settings["key_env"])]
    |> Keyword.merge(on_cursor: read, quiet: 0, each: 500)
    |> Keyword.merge(given(settings, ~w(quiet each limit)a))
    |> Keyword.merge(if(at = Flow.kept(cursor), do: [after: at], else: []))
    |> Cascode.Source.Graph.start_link()
  end

  defp run("board", via, _, settings, to, _) do
    [name: via, to: to, rules: settings["rules"]]
    |> Keyword.merge(given(settings, ~w(attention most keep_ms)a))
    |> Cascode.Board.start_link()
  end

  defp run("sense", via, {flow, name}, settings, [board], block) do
    model = if settings["model"], do: [model: asked(settings)], else: []
    own = sense(name, board, settings) ++ model
    keep = {:levels, flow, name}

    # in the session's own process, as `Cascode.Sense.loop/1` wants it
    loop = fn ->
      Flow.keep(keep, Sense.record(settings["ledger"]))
      Sense.loop(own ++ [hooks: counted(flow, name, settings["ledger"])])
    end

    session(via, {flow, name}, settings, block, loop)
  end

  defp run("model", via, {flow, name}, settings, _, block) do
    loop = fn ->
      [ledger_path: settings["ledger"], hooks: counted(flow, name), tiers: [{Tier.System2, asked(settings)}]]
    end

    session(via, {flow, name}, settings, block, loop)
  end

  # it stands for one that has a cell of its own, whose name this is
  defp run("conversation", via, _, %{"cell" => cell}, _, _) do
    if Placement.whereis(cell),
      do: Agent.start_link(fn -> cell end, name: via),
      else: {:error, {:not_here, "no conversation #{cell} runs here"}}
  end

  # how a model is asked, by the settings
  defp asked(settings) do
    keys =
      for {k, from} <- [api_key: "key_env", private_key: "private_key_env"],
          n = settings[from],
          do: {k, System.fetch_env!(n)}

    [gateway: settings["gateway"], model: settings["model"], tools: []]
    |> Keyword.merge(given(settings, ~w(local prompt tokens time)a))
    |> Keyword.merge(keys)
    |> Keyword.merge(if(settings["private"] != false, do: [], else: [unmarked: :open]))
  end

  defp session(via, {flow, name}, settings, block, loop) do
    spec = %{
      intent: block["about"] || "a block of the flow #{flow}",
      kpis: %{},
      privacy: if(settings["private"] != false, do: :local_only, else: :any_provider)
    }

    Cell.Session.start_link(via, {id(flow, name), spec, [loop: loop]})
  end

  defp given(settings, names), do: for(n <- names, (v = settings[to_string(n)]) != nil, do: {n, v})

  # how many came, how many were answered, how long the last took, and of a sense how each level did; nothing of what was said
  defp counted(flow, name, ledger \\ nil) do
    pid = spawn_link(fn -> counting({flow, name, ledger}, nil) end)
    for event <- ~w(UserPromptSubmit PostDecision PostOutcome), do: {event, pid}
  end

  defp counting({flow, name, ledger} = who, since) do
    now = System.monotonic_time(:millisecond)

    receive do
      {:cascode, %{"event" => "UserPromptSubmit"}} ->
        Flow.count({:seen, flow, name})
        counting(who, System.monotonic_time(:millisecond))

      {:cascode, %{"event" => "PostDecision"} = d} ->
        told? = d["action"] not in [nil, "unknown"]
        if told?, do: Flow.count({:answered, flow, name})
        Flow.keep({:ms, flow, name}, System.monotonic_time(:millisecond) - (since || now))
        if ledger, do: level(who, if(told?, do: d["tier"], else: "nobody"))
        counting(who, nil)

      # rare, and only the ledger has whose answer it was
      {:cascode, %{"event" => "PostOutcome", "outcome" => %{"result" => _}}} when ledger != nil ->
        Flow.keep({:levels, flow, name}, Sense.record(ledger))
        counting(who, since)

      _ ->
        counting(who, since)
    end
  end

  defp level({flow, name, _}, level) do
    levels = Flow.kept({:levels, flow, name}) || %{}
    one = %{"told" => 1, "right" => 0, "wrong" => 0}
    Flow.keep({:levels, flow, name}, Map.update(levels, level, one, &Map.update!(&1, "told", fn n -> n + 1 end)))
  end
end
