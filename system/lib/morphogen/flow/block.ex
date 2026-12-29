defmodule Morphogen.Flow.Block do
  @moduledoc """
  The kinds of blocks that a flow (`Morphogen.Flow`) has, and their settings:

  - `graph`, the changes of a Graphboard as events (`Cascode.Source.Graph`): `url`, `wants`, and if need be `key_env`, `quiet`, `each`, `limit`;
  - `board`, what is so now, with rules that tell when something becomes so (`Cascode.Board`): `rules`, which change while it runs, and if need be `attention`, `most`, `keep_ms`;
  - `model`, a language model that is asked about each event and has no tools (`Cascode.Session`, as the cell `Morphogen.Cell.Session`): `gateway`, `model`, `ledger`, and if need be `key_env`, `private_key_env`,
    `local`, `prompt`, `tokens`, `time`, and `private` (`true` unless it says `false`): then only models of the `local` providers;
  - `conversation`, a session that runs here already (`:sessions`), by its name, `cell`. It is not started or changed from here.

  A `graph` goes to boards, models and conversations, a `board` to models and conversations.
  """
  alias Morphogen.{Cell, Flow, Placement}

  # what each kind needs, what it may have, and where it may lead
  @kinds %{
    "graph" => {~w(url wants), ~w(key_env quiet each limit), ~w(board model conversation)},
    "board" => {~w(rules), ~w(attention most keep_ms), ~w(model conversation)},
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
    to = block["to"] || []
    options = block["options"] || %{}

    why =
      cond do
        not (name =~ @name) ->
          "its name has small letters, digits and `-`"

        (missing = needs -- Map.keys(settings)) != [] ->
          "it needs #{Enum.join(missing, ", ")}"

        (more = Map.keys(settings) -- (needs ++ may)) != [] ->
          "it has no setting #{Enum.join(more, ", ")}"

        not (is_list(to) and Enum.all?(to, &(kinds[&1] in leads))) ->
          "`to` names blocks of #{Enum.join(leads, ", ")}"

        kind == "graph" and length(to) != 1 ->
          "`to` names one block"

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

  defp option?({_, values}) when is_list(values), do: values != []
  defp option?({_, %{"min" => a, "max" => b}}), do: is_number(a) and is_number(b) and a <= b
  defp option?({_, any}), do: any == "any"

  defp settings_wrong("board", %{"rules" => rules}) do
    Cascode.Board.Rule.check!(rules)
    nil
  rescue
    e in ArgumentError -> e.message
  end

  defp settings_wrong(_, _), do: nil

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

  ## Starting one

  @doc false
  def start_link(via, {flow, name}) do
    %{"kind" => kind, "settings" => settings} = block = Flow.running(flow, name)
    to = for t <- block["to"] || [], do: goes(flow, t)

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

  defp run("model", via, {flow, name}, settings, _, block) do
    private? = settings["private"] != false

    keys =
      for {k, from} <- [api_key: "key_env", private_key: "private_key_env"],
          n = settings[from],
          do: {k, System.fetch_env!(n)}

    tier =
      [gateway: settings["gateway"], model: settings["model"], tools: []]
      |> Keyword.merge(given(settings, ~w(local prompt tokens time)a))
      |> Keyword.merge(keys)
      |> Keyword.merge(if(private?, do: [], else: [unmarked: :open]))

    loop = fn ->
      [ledger_path: settings["ledger"], hooks: counted(flow, name), tiers: [{Cascode.Tier.System2, tier}]]
    end

    spec = %{
      intent: block["about"] || "a block of the flow #{flow}",
      kpis: %{},
      privacy: if(private?, do: :local_only, else: :any_provider)
    }

    Cell.Session.start_link(via, {id(flow, name), spec, [loop: loop]})
  end

  # it stands for one that has a cell of its own, whose name this is
  defp run("conversation", via, _, %{"cell" => cell}, _, _) do
    if Placement.whereis(cell),
      do: Agent.start_link(fn -> cell end, name: via),
      else: {:error, {:not_here, "no conversation #{cell} runs here"}}
  end

  defp given(settings, names), do: for(n <- names, (v = settings[to_string(n)]) != nil, do: {n, v})

  # how many came, how many were answered and how long the last took; nothing of what was said
  defp counted(flow, name) do
    pid = spawn_link(fn -> counting(flow, name, nil) end)
    for event <- ~w(UserPromptSubmit PostDecision), do: {event, pid}
  end

  defp counting(flow, name, since) do
    now = System.monotonic_time(:millisecond)

    receive do
      {:cascode, %{"event" => "UserPromptSubmit"}} ->
        Flow.count({:seen, flow, name})
        counting(flow, name, System.monotonic_time(:millisecond))

      {:cascode, %{"event" => "PostDecision"} = d} ->
        if d["action"], do: Flow.count({:answered, flow, name})
        Flow.keep({:ms, flow, name}, System.monotonic_time(:millisecond) - (since || now))
        counting(flow, name, nil)
    end
  end
end
