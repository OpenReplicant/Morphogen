defmodule Morphogen.Kpi do
  @moduledoc """
  The Analyze step: KPI patterns, each watched by an evaluator of its own that says when the KPI is breached.

  The patterns are a JSON file, named by `config :morphogen, :kpi_file` (none by default):

      {"patterns": [{
        "name": "reply-p95",
        "select": {"all": [{"field": "kind", "eq": "span"}, {"field": "name", "eq": "reply"}]},
        "aggregate": {"op": "p95", "field": "duration_ms"},
        "window_s": 60,
        "threshold": {"gt": 2000},
        "hold_s": 30,
        "cell": "repair"
      }]}

  - `select`: a `Cascode.Condition` over the event (`Morphogen.Observe` says what events look like).
  - `aggregate`: `count`; `sum`, `mean`, `max` or a percentile (`p1` to `p99`, nearest rank) of a numeric `field`; or
    `share`, the part of the selected events that meet the condition `of`.
  - `window_s`: how far back the aggregate looks, in whole seconds.
  - `threshold`: `gt` or `lt` and a number. `hold_s`: for how long without a break it must be met to be a breach.
  - `late_s` (default 10): how long to wait for events that arrive late; a breach is seen that much later.
  - `cell` (optional): the `Morphogen.Cell.Loop` that a breach is handed to for a plan.
  - `about` (optional): the cell or proxy the KPI is of, by its name on the live map, for the breach's work item
    (`Morphogen.Kpi.WorkItem`).

  A percentile of the time to an answer comes from a cell's own reports: select `kind` `cell.request` and the `cell`,
  and take `p50` or `p95` of `duration_us`, in microseconds. `Morphogen.Cell.Session` says what that time is.

  A file with anything else in it is refused whole, so a misspelt limit can't pass for no limit. `Morphogen.Kpi.Window`
  has the rules of evaluation and `Morphogen.Kpi.Evaluator` what follows a breach.
  """
  use Supervisor
  alias Morphogen.Kpi.{Evaluator, Window}

  @required ["name", "select", "aggregate", "window_s", "threshold", "hold_s"]
  @optional ["late_s", "cell", "about"]

  def start_link(opts \\ []), do: Supervisor.start_link(__MODULE__, opts, name: __MODULE__)

  @impl true
  def init(_opts) do
    patterns =
      case load() do
        {:ok, patterns} -> patterns
        {:error, reason} -> raise ArgumentError, "the KPI file can't be used: #{reason}"
      end

    {max_restarts, max_seconds} = Application.fetch_env!(:morphogen, :restart_intensity)

    # nothing in here has a registered name: killed, this supervisor is started again before its children are all gone
    children = for p <- patterns, do: Supervisor.child_spec({Evaluator, p}, id: {:kpi, p["name"]})
    Supervisor.init(children, strategy: :one_for_one, max_restarts: max_restarts, max_seconds: max_seconds)
  end

  @doc "Reads the KPI file again and starts watching afresh; a file that can't be used changes nothing."
  def reload do
    with {:ok, _} <- load(),
         :ok <- Supervisor.terminate_child(Morphogen.Supervisor, __MODULE__),
         {:ok, _} <- Supervisor.restart_child(Morphogen.Supervisor, __MODULE__),
         do: :ok
  end

  @doc "Hands events to every evaluator."
  def feed(events), do: for(pid <- evaluators(), do: GenServer.cast(pid, {:events, events}))

  @doc "The running evaluators."
  def evaluators do
    for {_, pid, _, _} <- Supervisor.which_children(__MODULE__), is_pid(pid), do: pid
  catch
    # it is being restarted, and no evaluator is there to hear
    :exit, _ -> []
  end

  defp load do
    case Application.get_env(:morphogen, :kpi_file) do
      nil -> {:ok, []}
      path -> read(path)
    end
  end

  @doc "The patterns of a KPI file, checked and with defaults filled in, or why it can't be used."
  @spec read(Path.t()) :: {:ok, [map]} | {:error, String.t()}
  def read(path) do
    with {:ok, text} <- File.read(path),
         {:ok, %{"patterns" => patterns} = file} when is_list(patterns) and map_size(file) == 1 <- JSON.decode(text) do
      patterns = Enum.map(patterns, &check!/1)
      names = Enum.map(patterns, & &1["name"])
      if names != Enum.uniq(names), do: raise(ArgumentError, "two patterns have the same name")
      {:ok, patterns}
    else
      {:error, reason} -> {:error, "#{path}: #{inspect(reason)}"}
      {:ok, _} -> {:error, "#{path}: expected an object with only a list of \"patterns\""}
    end
  rescue
    e in ArgumentError -> {:error, "#{path}: #{Exception.message(e)}"}
  end

  @doc "A pattern with its defaults filled in; raises `ArgumentError` unless it is well formed."
  def check!(%{"name" => name} = p) when is_binary(name) and name != "" do
    bad = fn what -> raise ArgumentError, "pattern #{name}: #{what}" end
    for k <- @required, not is_map_key(p, k), do: bad.("no #{k}")
    for k <- Map.keys(p) -- (@required ++ @optional), do: bad.("unknown field #{inspect(k)}")
    p = Map.put_new(p, "late_s", 10)
    Cascode.Condition.check!(p["select"])
    Window.aggregate?(p["aggregate"]) || bad.("bad aggregate #{inspect(p["aggregate"])}")
    (is_integer(p["window_s"]) and p["window_s"] > 0) || bad.("window_s is a whole number of seconds above 0")
    for k <- ["hold_s", "late_s"], not (is_integer(p[k]) and p[k] >= 0), do: bad.("#{k} is a whole number of seconds")
    threshold?(p["threshold"]) || bad.("threshold is gt or lt and a number")
    for k <- ["cell", "about"], not (is_nil(p[k]) or is_binary(p[k])), do: bad.("#{k} is a name")
    p
  end

  def check!(p), do: raise(ArgumentError, "a pattern needs a name: #{inspect(p)}")

  defp threshold?(%{"gt" => n} = t), do: is_number(n) and map_size(t) == 1
  defp threshold?(%{"lt" => n} = t), do: is_number(n) and map_size(t) == 1
  defp threshold?(_), do: false
end
