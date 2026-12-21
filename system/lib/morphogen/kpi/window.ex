defmodule Morphogen.Kpi.Window do
  @moduledoc """
  One KPI pattern evaluated over a sliding window, as plain data: the same events give the same breaches, live or
  replayed.

  Time is the events' own (`"at_ms"`). The pattern is judged at every whole second `t`, over the selected events in
  `(t - window, t]`, once the clock has passed `t` by `late_s`; so events may arrive in any order within that time.

  - The threshold met at every second from `since` to `since + hold_s` is a breach, reported once. The first second it
    isn't met clears it, and the next breach needs the whole hold again.
  - Over no events, every aggregate but `count` and `sum` has no value and meets no threshold. A component that has
    gone quiet is caught by a `count` below 1, not by its latency.
  - `count` and `sum` below a threshold wait for one whole window to pass first, or each start would be a breach.

  An event that came too late for every window still to be judged, is dated ahead of the clock by more than `late_s`,
  or lacks the number to aggregate, is left out and counted in `skipped`. `value` is the latest second's.
  """
  alias Cascode.Condition

  @second 1000
  defstruct [:pattern, :next, :full, :since, :value, breached: false, events: [], skipped: 0]

  @doc "Whether `aggregate` is one a pattern may have; raises `ArgumentError` for a bad condition in a `share`."
  def aggregate?(%{"op" => "count"} = a), do: map_size(a) == 1
  def aggregate?(%{"op" => "share", "of" => c} = a), do: map_size(a) == 2 and Condition.check!(c) == :ok

  def aggregate?(%{"op" => op, "field" => f} = a) when is_binary(op) and is_binary(f),
    do: map_size(a) == 2 and (op in ["sum", "mean", "max"] or op =~ ~r/\Ap[1-9][0-9]?\z/)

  def aggregate?(_), do: false

  @doc "A window for a checked pattern, watching from `now` (Unix time in ms)."
  def new(pattern, now) do
    next = (div(now - pattern["late_s"] * @second, @second) + 1) * @second
    %__MODULE__{pattern: pattern, next: next, full: next + pattern["window_s"] * @second}
  end

  @doc "Takes in one event, if the pattern selects it."
  def observe(%__MODULE__{pattern: p} = w, event, now) do
    if Condition.matches?(event, p["select"]) do
      at = event["at_ms"]
      value = value(p["aggregate"], event)

      if is_number(value) and is_number(at) and at > w.next - p["window_s"] * @second and
           at <= now + p["late_s"] * @second,
         do: %{w | events: [{at, value} | w.events]},
         else: %{w | skipped: w.skipped + 1}
    else
      w
    end
  end

  defp value(%{"op" => "count"}, _), do: 1
  defp value(%{"op" => "share", "of" => c}, event), do: if(Condition.matches?(event, c), do: 1, else: 0)
  defp value(%{"field" => f}, event), do: Condition.lookup(event, f)

  @doc "Judges every second that is due at `now`; returns the breaches and clearings found, in order, and the window."
  def advance(%__MODULE__{} = w, now), do: advance(w, now - w.pattern["late_s"] * @second, [])

  defp advance(%{next: t} = w, due, found) when t <= due do
    {new, w} = judge(w, t)
    advance(%{w | next: t + @second}, due, new ++ found)
  end

  defp advance(w, _due, found), do: {Enum.reverse(found), w}

  defp judge(%{pattern: p} = w, t) do
    events = Enum.filter(w.events, fn {at, _} -> at > t - p["window_s"] * @second end)
    values = for {at, v} <- events, at <= t, do: v
    op = p["aggregate"]["op"]
    value = aggregate(op, values)
    w = %{w | events: events, value: value}

    if met?(p["threshold"], value) and not (op in ["count", "sum"] and is_map_key(p["threshold"], "lt") and t < w.full) do
      since = w.since || t

      if not w.breached and t - since >= p["hold_s"] * @second do
        breach = Map.merge(report("kpi.breach", p, value, t), %{"since_ms" => since, "events" => length(values)})
        {[breach], %{w | since: since, breached: true}}
      else
        {[], %{w | since: since}}
      end
    else
      {if(w.breached, do: [report("kpi.cleared", p, value, t)], else: []), %{w | since: nil, breached: false}}
    end
  end

  defp report(kind, p, value, t) do
    p
    |> Map.take(["aggregate", "window_s", "threshold", "hold_s"])
    |> Map.merge(%{"kind" => kind, "pattern" => p["name"], "value" => value, "at_ms" => t})
  end

  defp met?(_, nil), do: false
  defp met?(%{"gt" => n}, value), do: value > n
  defp met?(%{"lt" => n}, value), do: value < n

  defp aggregate(op, values) when op in ["count", "sum"], do: Enum.sum(values)
  defp aggregate(_, []), do: nil
  defp aggregate(op, values) when op in ["mean", "share"], do: Enum.sum(values) / length(values)
  defp aggregate("max", values), do: Enum.max(values)

  defp aggregate("p" <> n, values) do
    rank = ceil(String.to_integer(n) * length(values) / 100)
    values |> Enum.sort() |> Enum.at(rank - 1)
  end
end
