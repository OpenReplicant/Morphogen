defmodule Morphogen.Page.Running do
  @moduledoc """
  The lab's page "Running": what the system layer runs and watches at this moment, from `Morphogen.LiveMap`, and what changed
  lately, from `Morphogen.Observe`. It asks no cell anything, so one that is busy or stuck is shown too. It gives names, states
  and what a spec says a part is for; the reason of a failure is in the log, since it may hold an address.
  """
  use Phoenix.Component
  alias Morphogen.{LiveMap, Observe}
  alias Morphogen.Page.LabLive

  @kinds ~w(cell child service resource proxy kpi)

  @doc "What runs now, by kind, and the latest changes."
  def read do
    parts = for %{"kind" => kind} = node <- LiveMap.read(), kind in @kinds, do: Map.update!(node, "name", &name/1)
    Map.merge(Map.new(@kinds, &{&1, []}), Enum.group_by(parts, & &1["kind"])) |> Map.put("lately", lately())
  end

  defp lately do
    # that a proxy has a connection does not say yet that anything answers
    Observe.changes() |> Enum.reject(&(&1["kind"] == "proxy.connected")) |> Enum.take(25)
  catch
    # it is being restarted
    :exit, _ -> []
  end

  attr(:live, :map, required: true)
  attr(:now, :any, required: true)

  def show(assigns) do
    live = assigns.live
    not_well = for kind <- ~w(child service proxy), p <- live[kind], p["status"] in ["down", "failed"], do: p

    assigns =
      assign(assigns,
        here: live["cell"] ++ live["child"],
        ours: live["service"],
        shared: live["resource"],
        far: live["proxy"],
        measures: live["kpi"],
        not_well: not_well,
        breached: Enum.filter(live["kpi"], &(&1["status"] == "breach")),
        lately: live["lately"]
      )

    ~H"""
    <h1>Running</h1>
    <p>What Morphogen runs and watches in this process at the moment. Each part has a process of its own, so one that fails is started again
      without the others noticing.</p>
    <dl class="figures">
      <div><dt>{length(@here) + length(@ours)}</dt><dd>run by Morphogen</dd></div>
      <div><dt>{length(@far)}</dt><dd>run elsewhere, and watched</dd></div>
      <div><dt>{length(@not_well)}</dt><dd>not well</dd></div>
      <div><dt>{length(@breached)} of {length(@measures)}</dt><dd>measures beyond their limit</dd></div>
    </dl>
    <.parts title="Run here" about="Started again when it fails." parts={@here} />
    <.parts title="Programs and containers" about="Started, watched, and started again when they end." parts={@ours} />
    <section :if={@shared != []}>
      <h2>Shared by turns</h2>
      <p class="quiet">What needs a share of these runs only while somebody uses it, and waits its turn.</p>
      <div class="scroll">
        <table>
          <thead><tr><th>Resource</th><th>Free</th><th>Waiting</th><th>Taken by a person</th></tr></thead>
          <tbody>
            <tr :for={r <- @shared}>
              <td>{r["name"]}<br /><small>{r["intent"]}</small></td>
              <td><b>{r["free"]}</b> of {r["size"]} {r["unit"]}</td>
              <td>{r["waiting"]}</td>
              <td>{for(h <- r["held"], do: "#{h["by"]} (#{h["size"]})") |> Enum.join(", ") |> or_none()}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <.parts title="Run elsewhere" about="Asked how they are. None is restarted from here." parts={@far} />
    <section :if={@measures != []}>
      <h2>Measures</h2>
      <p class="quiet">One that stays beyond its limit becomes a piece of work, and then a question for the lab, where that is set up.</p>
      <div class="scroll">
        <table>
          <thead><tr><th>Measure</th><th>Now</th><th>Limit</th><th>Over</th></tr></thead>
          <tbody>
            <tr :for={k <- @measures}>
              <td>{k["name"]}</td>
              <td><b class={["is", k["status"]]}>{word(k["status"])}</b></td>
              <td>{limit(k["threshold"], k["aggregate"])}</td>
              <td>{time(k["window_s"])}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <section>
      <h2>Lately</h2>
      <p :if={@lately == []} class="quiet">Nothing has changed since it started.</p>
      <ul class="plain">
        <li :for={e <- @lately}><b>{name(e["cell"] || e["child"] || e["service"] || e["resource"] || e["proxy"] || e["pattern"])}</b>
          {happened(e)} <span class="quiet">{LabLive.ago(DateTime.from_unix!(e["at_ms"], :millisecond), @now)}</span></li>
      </ul>
    </section>
    """
  end

  attr(:title, :string, required: true)
  attr(:about, :string, required: true)
  attr(:parts, :list, required: true)

  defp parts(assigns) do
    ~H"""
    <section :if={@parts != []}>
      <h2>{@title}</h2>
      <p class="quiet">{@about}</p>
      <div class="scroll">
        <table>
          <thead><tr><th>Part</th><th>Now</th><th>What it is for</th></tr></thead>
          <tbody>
            <tr :for={p <- @parts}>
              <td>{p["name"]}</td>
              <td><b class={["is", p["status"]]}>{if p["role"] == "observer" and p["status"] == "unknown", do: "not asked", else: word(p["status"])}</b></td>
              <td class="why">{p["intent"] || "a part of the configuration"}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    """
  end

  # a proxy is placed as {:proxy, NAME}, and a child of the configuration is known by its module
  defp name(nil), do: "?"

  defp name(label) do
    case Regex.run(~r/\A\{:\w+, "(.+)"\}\z/, label) do
      [_, inner] -> inner
      nil -> label
    end
  end

  # a cell without a status is there, so it runs
  defp word(nil), do: "running"
  defp word("up"), do: "running"
  defp word("ok"), do: "within"
  defp word("breach"), do: "beyond"
  defp word("off"), do: "stopped"
  defp word("unknown"), do: "not known yet"
  defp word(status), do: status

  defp happened(%{"kind" => "cell.started"}), do: "started"
  defp happened(%{"kind" => "cell.outcome", "result" => result}), do: "gave an answer that you called #{result}"
  defp happened(%{"kind" => "maintain.step", "status" => status}), do: "took a step: #{status}"
  defp happened(%{"kind" => "kpi.breach"}), do: "went beyond its limit"
  defp happened(%{"kind" => "kpi.cleared"}), do: "is within its limit again"
  defp happened(%{"kind" => "resource.held", "by" => by}), do: "was taken by #{by}"
  defp happened(%{"kind" => kind, "status" => status}) when is_binary(status), do: "#{noun(kind)}#{word(status)}"
  defp happened(%{"kind" => kind}), do: kind |> String.split(".") |> List.last() |> String.replace("_", " ")

  defp noun(kind), do: if(String.ends_with?(kind, ".status"), do: "is ", else: "")

  defp limit(threshold, aggregate) when is_map(threshold) do
    Enum.map_join(threshold, " and ", fn {op, n} ->
      "#{if op == "gt", do: "at most", else: "at least"} #{amount(n, aggregate)}"
    end)
  end

  defp limit(_, _), do: "?"

  # the unit is in the field's name, as in duration_us
  defp amount(n, %{"op" => "share"}), do: "#{round(n * 100)} %"
  defp amount(n, %{"op" => "count"}), do: "#{n}"

  defp amount(n, %{"field" => field}) when is_binary(field) do
    cond do
      String.ends_with?(field, "_us") -> "#{Float.round(n / 1_000_000, 2)} s"
      String.ends_with?(field, "_ms") -> "#{Float.round(n / 1_000, 2)} s"
      true -> "#{n}"
    end
  end

  defp amount(n, _), do: "#{n}"

  defp time(s) when is_number(s) and s >= 7_200, do: "#{round(s / 3600)} hours"
  defp time(s) when is_number(s) and s >= 120, do: "#{round(s / 60)} minutes"
  defp time(s), do: "#{s} seconds"

  defp or_none(""), do: "nobody"
  defp or_none(words), do: words
end
