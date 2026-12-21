defmodule Morphogen.Kpi.WorkItem do
  @moduledoc """
  A breach as a piece of work: a JSON file that a coding agent or a person can pick up. Morphogen only writes it;
  nothing is carried out by itself.

  The files go into the folder `config :morphogen, :work_dir` (none by default, and nothing is written). A KPI has one
  file, named after it, so it has one item however often it is breached, and a restart finds the item it wrote before.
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

  @doc "The file of the pattern called `name`: characters that can't be in a file's name are percent-encoded."
  def path(dir, name), do: Path.join(dir, URI.encode(name, &URI.char_unreserved?/1) <> ".json")

  @doc """
  Records a `kpi.breach` or `kpi.cleared` of `pattern` in its item. Returns the file written, or nil where there was
  nothing to record: a breach has ended that has no open item.
  """
  @spec record(Path.t(), map, map) :: {:ok, Path.t() | nil} | {:error, term}
  def record(dir, pattern, event) do
    path = path(dir, pattern["name"])

    with {:ok, old} <- read(path) do
      case item(old, pattern, event) do
        nil -> {:ok, nil}
        new -> with :ok <- write(path, new), do: {:ok, path}
      end
    end
  end

  # a file that is there but can't be read is somebody's: it is left as it is
  defp read(path) do
    with {:ok, text} <- File.read(path), {:ok, %{} = item} <- JSON.decode(text) do
      {:ok, item}
    else
      {:error, :enoent} -> {:ok, nil}
      {:error, reason} -> {:error, reason}
      {:ok, _} -> {:error, :not_an_item}
    end
  end

  defp item(old, p, %{"kind" => "kpi.breach"} = b) do
    start = %{"kind" => "kpi.breach", "began" => time(b["since_ms"]), "breaches" => 0, "ended" => nil}
    item = old || start
    # one that is in breach already is the same breach, found again after a restart
    breaches = if item["status"] == "breach", do: item["breaches"], else: item["breaches"] + 1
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
        "from" => item["evidence"]["from"] || time(b["since_ms"] - p["window_s"] * 1000),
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

    with :ok <- File.mkdir_p(Path.dirname(path)),
         :ok <- File.write(part, [JSON.encode!(item), "\n"], [:sync]),
         :ok <- File.rename(part, path) do
      :ok
    else
      error ->
        File.rm(part)
        error
    end
  end
end
