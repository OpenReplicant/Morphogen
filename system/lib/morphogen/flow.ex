defmodule Morphogen.Flow do
  @moduledoc """
  A map that is the configuration: a file says which blocks there are, how each is set and what is wired to what, and this process keeps what runs equal to it. Change the file, or a
  setting on the page (`Morphogen.Page`), and what runs changes; what cannot be done is not done, and the map shows both what is wanted and what runs.

      config :morphogen, flows: ["/state/flows/late-invoices.json"]

      {"name": "late-invoices", "about": "says what to do first about a late invoice of somebody who complained",
       "blocks": [
         {"name": "orders", "kind": "graph", "to": ["context"],
          "settings": {"url": "http://graph:8080", "key_env": "GRAPH_KEY", "wants": [{"what": ["node", "edge"]}]}},
         {"name": "context", "kind": "board", "to": ["advice"],
          "settings": {"rules": {"unhappy": {"where": [], "give": {"type": "invoice.unhappy"}}}}, "options": {"rules": "any"}},
         {"name": "advice", "kind": "model",
          "settings": {"gateway": "http://gateway:8080/v1", "key_env": "GATEWAY_KEY", "model": "local-llm/small", "local": ["local-llm"], "ledger": "/state/advice.jsonl"},
          "options": {"model": ["local-llm/small", "local-llm/large"]}}]}

  The kinds are in `Morphogen.Flow.Block`. A key is never in the file: `key_env` names the variable of the environment that has it.

  **`options` says what may be changed** from the page, by setting: a list of values, `{"min": 0, "max": 10}` for a number, or `"any"`. The page changes nothing else, so nobody can point
  a key at another address there. What is written is the file, whole or not at all, with its order kept; so its folder must be writable (not only the file, in a container).

  **What happens to a change.** A setting that a block can take while it runs (a board's rules) is handed to it, and what it holds stays. Otherwise that block alone is started
  again: a model's block goes on with the events that it had not decided, a graph's from the change where it was, a board begins empty. When it does not start as wanted, what ran before runs
  again, and the reason is on the map. A file that is not right changes nothing.

  Blocks are cells under `Morphogen.Placement`, named `FLOW/BLOCK`; this process carries nothing of what goes between them, and when it fails they go on. The file is looked at each second.

  **A block that ends** is started again by this process within a second, and when it ends again soon after, later each time, up to a minute. It never counts against the limit
  of restarts that the other cells share, so a block that always fails takes nothing else with it. What was on its way to it waits.
  """
  use GenServer
  require Logger
  alias Morphogen.{Flow.Block, Observe, Placement}

  @book :morphogen_flow_book
  @every 1_000
  # the longest wait before a block that keeps ending is started again; one that ran this long begins anew
  @longest 60_000

  @doc "Creates the table of what runs and what it did, called once as the application starts, so that no restart loses it."
  def create_book, do: :ets.new(@book, [:named_table, :public, :set])

  @doc "Starts the flow that `file` describes. Its name is the file's, without the ending."
  def start(file), do: Placement.start({:flow, Path.basename(file, ".json")}, __MODULE__, file)

  @doc false
  def start_link(via, file), do: GenServer.start_link(__MODULE__, file, name: via)

  @doc "The names of the flows that there are."
  def names, do: for({{:flow, name}, _} <- :ets.tab2list(@book), do: name) |> Enum.sort()

  @doc """
  How a flow stands, without asking any process: its `"about"`, the `"error"` of its file, and its `"blocks"`, each with `"name"`, `"kind"`, `"about"`, `"to"`, the `"types"` of events that a wire carries when not all, `"options"`, the `"wanted"` settings and
  those that are `"running"`, the `"status"` (`"up"` or `"down"`), an `"error"`, how often it `"ended"` by itself, how many events it has `"seen"`, and of a model how many it `"answered"`, the last answer's `"ms"`, and of a sense how each of its `"levels"` did (`Cascode.Sense.record/1`). `nil` when there is none.
  """
  def read(flow) do
    with [{_, %{"blocks" => blocks} = known}] <- :ets.lookup(@book, {:flow, flow}) do
      %{known | "blocks" => Enum.map(blocks, &stands(flow, &1))}
    else
      _ -> nil
    end
  end

  defp stands(flow, block) do
    name = block["name"]

    %{
      "name" => name,
      "kind" => block["kind"],
      "about" => block["about"],
      "to" => for({to, _} <- Block.to(block), do: to),
      "types" => for({to, types} <- Block.to(block), types, into: %{}, do: {to, types}),
      "levels" => kept({:levels, flow, name}),
      "options" => block["options"] || %{},
      "wanted" => block["settings"],
      "running" => running(flow, name)["settings"],
      "status" => if(Placement.whereis(Block.id(flow, name)), do: "up", else: "down"),
      "error" => kept({:error, flow, name}),
      "ended" => kept({:ended, flow, name}) || 0,
      "seen" => kept({:seen, flow, name}) || 0,
      "answered" => kept({:answered, flow, name}) || 0,
      "ms" => kept({:ms, flow, name})
    }
  end

  @doc "Sets one setting of a block to `value`, as its options allow: `:ok`, or `{:error, why}` and nothing is changed."
  def set(flow, block, setting, value),
    do: GenServer.call(Placement.via({:flow, flow}), {:set, block, setting, value}, 60_000)

  @doc false
  # what a block was last started with, for when its supervisor starts it again
  def running(flow, name), do: kept({:runs, flow, name})
  @doc false
  def kept(key), do: with([{_, value}] <- :ets.lookup(@book, key), do: value, else: (_ -> nil))
  @doc false
  def keep(key, value), do: :ets.insert(@book, {key, value})
  @doc false
  def count(key, by \\ 1), do: :ets.update_counter(@book, key, by, {key, 0})

  ## The process

  @impl true
  def init(file) do
    name = Path.basename(file, ".json")

    if kept({:flow, name}) == nil,
      do: keep({:flow, name}, %{"name" => name, "about" => nil, "error" => nil, "blocks" => []})

    {:ok, %{name: name, file: file, text: nil, boards: %{}, ended: %{}}, {:continue, :look}}
  end

  @impl true
  def handle_continue(:look, s), do: {:noreply, s |> look() |> again()}

  @impl true
  def handle_info(:look, s), do: {:noreply, s |> look() |> again()}

  def handle_info({Cascode.Board, board, changes}, s) do
    with {name, _} <- Enum.find(s.boards, fn {_, pid} -> pid == board end),
         do: count({:seen, s.name, name}, length(changes))

    {:noreply, s}
  end

  def handle_info(_, s), do: {:noreply, s}

  @impl true
  def handle_call({:set, block, setting, value}, _from, s) do
    # the file as it is now, so that what somebody wrote meanwhile stays
    with {:ok, text} <- read_file(s.file),
         {:ok, flow} <- check(text, s.name),
         %{} = b <- Enum.find(flow["blocks"], {:error, "there is no block of this name"}, &(&1["name"] == block)),
         :ok <- allowed(b["options"][setting], value),
         {:ok, new} <- changed(text, block, setting, value),
         {:ok, _} <- check(new, s.name),
         :ok <- write(s.file, new) do
      s = look(s)

      case kept({:error, s.name, block}) do
        nil -> {:reply, :ok, s}
        why -> {:reply, {:error, why}, s}
      end
    else
      {:error, why} -> {:reply, {:error, why}, s}
    end
  end

  defp again(s) do
    Process.send_after(self(), :look, @every)
    s
  end

  defp look(s) do
    case read_file(s.file) do
      {:ok, text} when text == s.text -> s
      {:ok, text} -> taken(s, text)
      {:error, why} -> wrong(s, why)
    end
    |> revive()
    |> watch()
  end

  # `ended`: of each block that ended, how often in a row and when it was last started again
  defp revive(s) do
    now = System.monotonic_time(:millisecond)

    ended =
      for {{:runs, flow, name}, block} <- :ets.tab2list(@book), flow == s.name, reduce: %{} do
        all ->
          up? = Placement.whereis(Block.id(flow, name)) != nil

          case {up?, s.ended[name]} do
            {true, nil} -> all
            {true, {_, at}} when now - at > @longest -> all
            {true, was} -> Map.put(all, name, was)
            {false, was} -> Map.put(all, name, revived(flow, block, was, now))
          end
      end

    %{s | ended: ended}
  end

  defp revived(flow, %{"name" => name} = block, was, now) do
    {times, last} = was || {0, nil}

    if last && now - last < min(@longest, @every * 2 ** min(times, 10)) do
      was
    else
      count({:ended, flow, name})

      case start(flow, block) do
        :ok ->
          wanted = Enum.find(kept({:flow, flow})["blocks"], &(&1["name"] == name))
          if wanted && Block.same?(wanted, block), do: keep({:error, flow, name}, nil)
          say(flow, name, "started")

        {:error, why} ->
          failed(flow, name, why)
      end

      {times + 1, now}
    end
  end

  defp taken(s, text) do
    case check(text, s.name) do
      {:ok, flow} ->
        keep({:flow, s.name}, %{"name" => s.name, "about" => flow["about"], "error" => nil, "blocks" => flow["blocks"]})
        run(s.name, flow["blocks"])
        %{s | text: text}

      {:error, why} ->
        %{wrong(s, why) | text: text}
    end
  end

  defp wrong(s, why) do
    known = kept({:flow, s.name})

    if known["error"] != why do
      Logger.warning("flow #{s.name}: its file is not used: #{why}")
      keep({:flow, s.name}, %{known | "error" => why})
    end

    s
  end

  # what events come from is started last: what they go to is there by then
  defp run(flow, blocks) do
    names = MapSet.new(blocks, & &1["name"])
    gone = for {{:runs, ^flow, name}, _} <- :ets.tab2list(@book), name not in names, do: name

    for name <- gone do
      Placement.stop(Block.id(flow, name))

      for key <- [:runs, :error, :ended, :seen, :answered, :ms, :levels, :cursor],
          do: :ets.delete(@book, {key, flow, name})

      say(flow, name, "gone")
    end

    for block <- Enum.reverse(blocks), do: apply_block(flow, block, running(flow, block["name"]))
  end

  defp apply_block(flow, %{"name" => name} = new, old) do
    keep({:error, flow, name}, nil)
    up? = Placement.whereis(Block.id(flow, name)) != nil

    cond do
      old != nil and up? and Block.same?(old, new) ->
        keep({:runs, flow, name}, new)

      old != nil and up? and Block.hot?(old, new) ->
        keep({:runs, flow, name}, new)

        case Block.hot(flow, new) do
          :ok ->
            say(flow, name, "changed")

          {:error, why} ->
            keep({:runs, flow, name}, old)
            failed(flow, name, why)
        end

      true ->
        with {:error, why} <- start(flow, new) do
          # what ran before runs again
          if old, do: start(flow, old), else: :ets.delete(@book, {:runs, flow, name})
          failed(flow, name, why)
        else
          :ok -> say(flow, name, if(old, do: "changed", else: "started"))
        end
    end
  end

  defp start(flow, %{"name" => name} = block) do
    id = Block.id(flow, name)
    Placement.stop(id)
    keep({:runs, flow, name}, block)

    case Placement.start(id, Block, {flow, name}, restart: :temporary) do
      {:ok, _} ->
        :ok

      {:error, why} ->
        {:error, why |> Block.why() |> Block.without_keys(block)}
    end
  end

  defp failed(flow, name, why) do
    Logger.warning("flow #{flow}: the block #{name} is not as the map says: #{why}")
    keep({:error, flow, name}, why)
    say(flow, name, "failed")
  end

  defp say(flow, name, what),
    do: Observe.emit(%{"kind" => "flow.block", "cell" => Block.id(flow, name), "status" => what})

  # a board tells of each write, which is how it is known that something goes through it; one that was started again has to be asked again
  defp watch(s) do
    boards =
      for {{:runs, flow, name}, %{"kind" => "board"}} <- :ets.tab2list(@book),
          flow == s.name,
          pid = Placement.whereis(Block.id(flow, name)),
          into: %{} do
        if s.boards[name] != pid, do: Cascode.Board.subscribe(pid)
        {name, pid}
      end

    %{s | boards: boards}
  catch
    # it ended meanwhile
    :exit, _ -> %{s | boards: %{}}
  end

  ## The file

  defp read_file(file) do
    with {:error, why} <- File.read(file), do: {:error, "it cannot be read: #{:file.format_error(why)}"}
  end

  @doc "The description in `text`, or `{:error, why}`."
  def check(text, name) do
    with {:json, {:ok, %{"blocks" => [_ | _] = blocks} = flow}} <- {:json, JSON.decode(text)},
         {:name, true} <- {:name, flow["name"] in [nil, name]},
         :ok <- Block.check(blocks) do
      {:ok, flow}
    else
      {:json, {:ok, _}} -> {:error, "it has a list of `blocks`"}
      {:json, _} -> {:error, "it is not JSON"}
      {:name, _} -> {:error, "its name is the file's, #{name}"}
      {:error, why} -> {:error, why}
    end
  end

  defp allowed(values, value) when is_list(values),
    do: if(value in values, do: :ok, else: {:error, "it is one of #{Enum.map_join(values, ", ", &JSON.encode!/1)}"})

  defp allowed(%{"min" => least, "max" => most}, value),
    do:
      if(is_number(value) and value >= least and value <= most,
        do: :ok,
        else: {:error, "it is a number from #{least} to #{most}"}
      )

  defp allowed("any", _), do: :ok
  defp allowed(_, _), do: {:error, "the map does not say that this may be changed"}

  # objects are lists of pairs in here, so that a person's order stays
  defp changed(text, block, setting, value) do
    object = %{
      object_start: fn _ -> [] end,
      object_push: fn k, v, all -> [{k, v} | all] end,
      object_finish: fn all, old -> {{:object, Enum.reverse(all)}, old} end
    }

    {tree, _, _} = :json.decode(text, nil, object)
    {_, value, _} = value |> JSON.encode!() |> :json.decode(nil, object) |> then(fn {v, a, r} -> {a, v, r} end)

    at = fn {:object, pairs}, key, change ->
      if List.keymember?(pairs, key, 0),
        do: {:object, Enum.map(pairs, fn {k, v} -> if(k == key, do: {k, change.(v)}, else: {k, v}) end)},
        else: {:object, pairs ++ [{key, change.({:object, []})}]}
    end

    tree =
      at.(tree, "blocks", fn blocks ->
        for {:object, pairs} = b <- blocks do
          if List.keyfind(pairs, "name", 0) == {"name", block},
            do: at.(b, "settings", &at.(&1, setting, fn _ -> value end)),
            else: b
        end
      end)

    write = fn
      {:object, pairs}, encode, state -> :json.format_key_value_list(pairs, encode, state)
      other, encode, state -> :json.format_value(other, encode, state)
    end

    {:ok, tree |> :json.format(write) |> IO.iodata_to_binary()}
  end

  defp write(file, text) do
    new = file <> ".new"

    with :ok <- File.write(new, text), :ok <- File.rename(new, file) do
      :ok
    else
      {:error, why} ->
        File.rm(new)
        {:error, "its file cannot be written: #{:file.format_error(why)}"}
    end
  end
end
