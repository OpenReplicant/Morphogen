defmodule Morphogen.Kpi.WorkItem do
  @moduledoc """
  A breach as a piece of work: a JSON file that a coding agent or a person can pick up. Morphogen only writes it;
  nothing is carried out by itself.

  The files go into the folder `config :morphogen, :work_dir` (none by default, and nothing is written). A KPI has one
  file, named after it, so it has one item however often it is breached, and a restart finds the item it wrote before. `Morphogen.Kpi.Writer` writes them all.
  **An item is open for as long as its file is there.** Whoever has done the work, or decided against it, moves the file
  out of the folder or deletes it; the next breach then writes a new one. While the file is there it is written again
  when the KPI recovers and when it is breached again, so notes on the work belong elsewhere.

      {"kind": "kpi.breach",
       "status": "breach",                       or "recovered", or "no events": the window has nothing left to judge
       "began": "2026-12-21T09:00:00.000Z",      the first second of the first breach
       "breaches": 1,                            how many there were since
       "kpi": {"name": ..., "select": ..., "aggregate": ..., "window_s": ..., "threshold": ..., "hold_s": ...},
       "observed": {"value": 31000000, "events": 12, "since": ..., "at": ...},     as the latest breach was found
       "ended": {"value": 900000, "at": ...},    the latest end of a breach; null before the first
       "cell": {"name": "assistant", "intent": ..., "kpis": ...},                  what the KPI is of; or null
       "evidence": {"kpi_file": ..., "from": ..., "to": ..., "ledger": ...}}

  `cell` is the pattern's `about`, and its intent and KPIs are from its spec. The evidence is the events that `select`
  selects between `from` and `to`; a cell with a Cascode loop has its decisions of that time in the file `ledger`. An
  item points there and copies nothing, so no message is in it: its numbers are measured, the rest is configuration.
  """
  alias Morphogen.LiveMap

  @kpi ["name", "select", "aggregate", "window_s", "threshold", "hold_s"]

  # a file's name has at most 255 bytes on Linux
  @longest 200

  @doc """
  The file of the pattern called `name`: characters that can't be in a file's name are percent-encoded, and one that is
  too long is cut, with a hash of the whole name after it.
  """
  def path(dir, name) do
    file = URI.encode(name, &URI.char_unreserved?/1)

    file =
      if byte_size(file) > @longest do
        hash = :sha256 |> :crypto.hash(name) |> Base.encode16(case: :lower) |> binary_part(0, 16)
        binary_part(file, 0, @longest) <> "-" <> hash
      else
        file
      end

    Path.join(dir, file <> ".json")
  end

  @doc """
  Adds a `kpi.breach` or `kpi.cleared` to those that are not in the item yet, oldest first. They stay at most four, with
  which the item becomes what it would have been with each of them in turn: a breach that has ended and the next one
  are made one, which counts for both, began with the first and is otherwise the second.
  """
  @spec add([map], map) :: [map]
  def add(events, event) do
    case {Enum.reverse(events), event} do
      # the same breach, found again after a restart
      {[%{"kind" => "kpi.breach"} = b | rest], %{"kind" => "kpi.breach"}} -> [join(b, event, 0) | rest]
      {[%{"kind" => "kpi.cleared"} | _] = same, %{"kind" => "kpi.cleared"}} -> same
      {[%{"kind" => "kpi.breach"} = b, _, a | rest], %{"kind" => "kpi.cleared"}} -> [event, join(a, b, 1) | rest]
      {others, _} -> [event | others]
    end
    |> Enum.reverse()
  end

  defp join(a, b, more),
    do: Map.merge(b, %{"began_ms" => began(a), "breaches" => count(a) + count(b) - 1 + more})

  defp began(b), do: b["began_ms"] || b["since_ms"]
  defp count(b), do: b["breaches"] || 1

  @doc """
  Records `events` of `pattern`, as `add/2` gives them, in its item. Returns the file written, or nil where there was
  nothing to record: a breach has ended that has no open item.

  It can take for ever, if the disk does. Erlang's file server is one process for the whole node, so nothing here goes
  through it: `:file`'s `:raw` where there is one, and for `rename` and `make_dir`, which have none, the module that the
  file server itself calls.
  """
  @spec record(Path.t(), map, [map]) :: {:ok, Path.t() | nil} | {:error, term}
  def record(dir, pattern, events) do
    path = path(dir, pattern["name"])

    with {:ok, old} <- read(path) do
      case Enum.reduce(events, old, &(item(&2, pattern, &1) || &2)) do
        ^old -> {:ok, nil}
        new -> with :ok <- write(path, new), do: {:ok, path}
      end
    end
  end

  # a file that is there but can't be read is somebody's: it is left as it is
  defp read(path) do
    with {:ok, text} <- :file.read_file(path, [:raw]), {:ok, %{} = item} <- JSON.decode(text) do
      {:ok, item}
    else
      {:error, :enoent} -> {:ok, nil}
      {:error, reason} -> {:error, reason}
      {:ok, _} -> {:error, :not_an_item}
    end
  end

  defp item(old, p, %{"kind" => "kpi.breach"} = b) do
    start = %{"kind" => "kpi.breach", "began" => time(began(b)), "breaches" => 0, "ended" => nil}
    item = old || start
    # one that is in breach already is the same breach, found again after a restart
    breaches = if item["status"] == "breach", do: item["breaches"] + count(b) - 1, else: item["breaches"] + count(b)
    cell = cell(p["about"], item["cell"])

    Map.merge(item, %{
      "status" => "breach",
      "breaches" => breaches,
      "kpi" => Map.take(p, @kpi),
      "observed" => %{
        "value" => b["value"],
        "events" => b["events"],
        "since" => time(b["since_ms"]),
        "at" => time(b["at_ms"])
      },
      "cell" => cell && Map.delete(cell, "ledger"),
      "evidence" => %{
        "kpi_file" => absolute(Application.get_env(:morphogen, :kpi_file)),
        "from" => item["evidence"]["from"] || time(began(b) - p["window_s"] * 1000),
        "to" => time(b["at_ms"]),
        "ledger" => absolute(cell["ledger"]) || item["evidence"]["ledger"]
      }
    })
  end

  defp item(%{"status" => "breach"} = item, _, %{"kind" => "kpi.cleared"} = c) do
    at = time(c["at_ms"])

    item
    |> Map.merge(%{
      "status" => if(c["value"] == nil, do: "no events", else: "recovered"),
      "ended" => %{"value" => c["value"], "at" => at}
    })
    |> put_in(["evidence", "to"], at)
  end

  defp item(_, _, %{"kind" => "kpi.cleared"}), do: nil

  defp cell(nil, _), do: nil

  # one that is not running just now is as it was last known
  defp cell(name, old) do
    case {LiveMap.placed(name), old} do
      {%{} = described, _} -> Map.take(described, ["name", "intent", "kpis", "ledger"])
      {nil, %{"name" => ^name}} -> old
      {nil, _} -> %{"name" => name, "intent" => nil, "kpis" => nil}
    end
  end

  defp time(ms), do: ms |> DateTime.from_unix!(:millisecond) |> DateTime.to_iso8601()
  defp absolute(path), do: path && Path.expand(path)

  # the whole file is on disk under another name before it takes its own, so a reader has the old one or the new one
  defp write(path, item) do
    part = Path.join(Path.dirname(path), ".#{System.os_time()}-#{System.unique_integer([:positive])}.part")

    with :ok <- make_dir(Path.dirname(path)),
         :ok <- :file.write_file(part, [JSON.encode!(item), "\n"], [:raw, :sync]),
         :ok <- :prim_file.rename(part, path) do
      :ok
    else
      error ->
        :file.delete(part, [:raw])
        error
    end
  end

  # with its parents. One that is still missing after them is under a link to nothing, such as a drive not mounted
  defp make_dir(dir) do
    with {:error, :enoent} <- make_one(dir), :ok <- make_dir(Path.dirname(dir)), do: make_one(dir)
  end

  defp make_one(dir), do: with({:error, :eexist} <- :prim_file.make_dir(dir), do: :ok)
end
