defmodule Morphogen.Page.Flows do
  @moduledoc """
  The lab's page "Live map": the flows that run here (`Morphogen.Flow`), drawn as they are wired. A block lights up when something goes through it, and is marked when it is not as its file says.
  Choose one to see its settings, wanted and running. With `edit: true` (`Morphogen.Page`) those that have options in the file can be changed here, and take effect at once.
  It counts events and shows none.
  """
  use Phoenix.Component
  alias Morphogen.{Flow, Observe}

  @groups [{"graph", "Comes in"}, {"board", "What is so now"}, {"sense", "Tells apart"}, {"model", "Decides"}]

  @doc "The flow `name`, or the first one; `nil` when there is none."
  def read(name) do
    names = Flow.names()

    with name when name != nil <- if(name in names, do: name, else: List.first(names)),
         do: name |> Flow.read() |> Map.put("lately", lately(name))
  end

  defp lately(name) do
    for(
      %{"kind" => "flow.block", "cell" => cell} = e <- Observe.changes(),
      String.starts_with?(cell, name <> "/"),
      do: e
    )
    |> Enum.take(8)
  catch
    :exit, _ -> []
  end

  @doc "The blocks that something went through since `old`."
  def moved(%{"name" => name} = new, %{"name" => name} = old) do
    was = Map.new(old["blocks"], &{&1["name"], &1["seen"] + &1["answered"]})
    for b <- new["blocks"], b["seen"] + b["answered"] > (was[b["name"]] || 0), do: b["name"]
  end

  def moved(_, _), do: []

  @doc "Takes what the page was given for a setting: JSON, or as `\"text\"` the words themselves."
  def set(flow, block, setting, given, as) do
    case if(as == "text", do: {:ok, given}, else: JSON.decode(given)) do
      {:ok, value} -> Flow.set(flow, block, setting, value)
      _ -> {:error, "that is not JSON"}
    end
  catch
    :exit, _ -> {:error, "the flow does not answer now"}
  end

  defp drawn(flow) do
    %{
      layout: "lanes",
      groups:
        for(
          {{kind, title}, i} <- Enum.with_index(@groups),
          Enum.any?(flow["blocks"], &(group(&1) == kind)),
          do: %{id: kind, title: title, column: i}
        ),
      parts:
        for(
          b <- flow["blocks"],
          do:
            %{id: b["name"], group: group(b), title: b["name"], about: short(b)}
            |> Map.merge(if(well?(b), do: %{}, else: %{mark: "warn"}))
        ),
      links: for(b <- flow["blocks"], to <- b["to"], do: wire(b, to))
    }
  end

  defp wire(b, to) do
    case b["types"][to] do
      nil -> %{from: b["name"], to: to}
      types -> %{from: b["name"], to: to, label: Enum.join(types, ", ")}
    end
  end

  defp group(%{"kind" => "conversation"}), do: "model"
  defp group(%{"kind" => kind}), do: kind

  defp well?(b), do: b["status"] == "up" and b["error"] == nil

  defp short(%{"status" => "down"}), do: "does not run"
  defp short(%{"error" => e}) when e != nil, do: "not as wanted"
  defp short(%{"kind" => "graph"} = b), do: URI.parse(b["running"]["url"]).host
  defp short(%{"kind" => "board"} = b), do: b["running"]["rules"] |> map_size() |> many("rule")
  defp short(%{"kind" => "sense"} = b), do: b["running"]["labels"] |> Enum.count() |> many("label")
  defp short(%{"kind" => "model"} = b), do: b["running"]["model"]
  defp short(%{"kind" => "conversation"} = b), do: b["running"]["cell"]

  defp many(1, of), do: "1 #{of}"
  defp many(n, of), do: "#{n} #{of}s"

  attr(:flow, :map, required: true)
  attr(:part, :string, default: nil)
  attr(:edit, :boolean, required: true)
  attr(:said, :any, default: nil)
  attr(:now, :any, required: true)

  def show(%{flow: nil} = assigns) do
    ~H"""
    <h1>Live map</h1>
    <p>No flow runs here. A flow is a file that says which blocks run and how they are wired; <code>flows:</code> in the configuration names it.</p>
    """
  end

  def show(assigns) do
    assigns =
      assign(assigns,
        names: Flow.names(),
        drawn: drawn(assigns.flow),
        chosen: Enum.find(assigns.flow["blocks"], &(&1["name"] == assigns.part))
      )

    ~H"""
    <h1>{@flow["name"]}</h1>
    <p :if={@flow["about"]}>{@flow["about"]}</p>
    <div :if={length(@names) > 1} class="lenses" role="group" aria-label="Which flow">
      <.link :for={n <- @names} patch={at(n, nil)} aria-current={n == @flow["name"] && "true"}>{n}</.link>
    </div>
    <p :if={@flow["error"]} class="note" role="alert">Its file is not used, and what ran before goes on: {@flow["error"]}.</p>
    <div class="mapped full">
      <CascodeWeb.Map.map
        id={"flow-" <> @flow["name"]}
        data={@drawn}
        selected={@chosen && @chosen["name"]}
        pick="part"
        assets="/assets"
        label="The blocks of this flow and what goes from one to another. The same blocks are links beside it."
      />
      <.block :if={@chosen} b={@chosen} flow={@flow["name"]} edit={@edit} said={@said} />
      <section class="part">
        <h2>Its blocks</h2>
        <p class="chips"><.link :for={b <- @flow["blocks"]} patch={at(@flow["name"], b["name"])}>{b["name"]}</.link></p>
        <p :if={!@chosen} class="quiet">Choose one, here or on the map, to see how it is set.</p>
        <h3 :if={@flow["lately"] != []}>Lately</h3>
        <ul class="plain">
          <li :for={e <- @flow["lately"]}>{String.replace_prefix(e["cell"], @flow["name"] <> "/", "")} {happened(e["status"])}
            <small>{ago(e["at_ms"], @now)}</small></li>
        </ul>
      </section>
    </div>
    """
  end

  attr(:b, :map, required: true)
  attr(:flow, :string, required: true)
  attr(:edit, :boolean, required: true)
  attr(:said, :any, required: true)

  defp block(assigns) do
    ~H"""
    <section class="part" id="part">
      <h2>{@b["name"]}</h2>
      <p :if={@b["about"]}>{@b["about"]}</p>
      <p :if={@b["error"]} class="note" role="alert">
        It is not as its file says: {@b["error"]}. {if @b["status"] == "up", do: "What ran before goes on.", else: "Nothing runs in its place."}</p>
      <p :if={match?({:error, _}, @said) and @b["error"] == nil} class="note" role="alert">Not changed: {elem(@said, 1)}.</p>
      <p :if={@said == :ok} role="status" class="state">Changed, and in use now.</p>
      <dl class="points">
        <div><dt>Now</dt><dd><b class={["is", @b["status"]]}>{if @b["status"] == "up", do: "running", else: "does not run"}</b></dd></div>
        <div :if={@b["ended"] > 0}><dt>Ended by itself</dt><dd>{@b["ended"]} times, and was started again</dd></div>
        <div :if={@b["kind"] in ["board", "sense", "model"]}><dt>{if @b["kind"] == "board", do: "Writes", else: "Events"}</dt><dd>{@b["seen"]}</dd></div>
        <div :if={@b["levels"] not in [nil, %{}]}>
          <dt>Told by</dt>
          <dd><span :for={{level, n} <- Enum.sort_by(@b["levels"], fn {_, n} -> -n["told"] end)}>{level(level)}: {n["told"]}{judged(n)}<br /></span></dd>
        </div>
        <div :if={@b["kind"] in ["sense", "model"]}><dt>{if @b["kind"] == "sense", do: "Told", else: "Answered"}</dt><dd>{@b["answered"]}{if @b["ms"], do: ", the last in #{Float.round(@b["ms"] / 1000, 1)} s"}</dd></div>
        <div :for={{name, value} <- Enum.sort(@b["wanted"])}>
          <dt>{name}</dt>
          <dd>
            <.setting name={name} value={value} options={@edit && @b["options"][name]} block={@b["name"]} />
            <small :if={@b["running"] && @b["running"][name] != value}>runs now: {said(@b["running"][name])}</small>
          </dd>
        </div>
      </dl>
    </section>
    """
  end

  # a sense's levels, in words
  defp level("exact_cache"), do: "what was corrected before"
  defp level("rule_match"), do: "a rule"
  defp level("system2"), do: "the model"
  defp level("nobody"), do: "nobody could"
  defp level(other), do: other

  defp judged(%{"right" => 0, "wrong" => 0}), do: ""
  defp judged(n), do: " (#{n["right"]} right and #{n["wrong"]} wrong, of those that somebody judged)"

  defp setting(%{options: options} = assigns) when is_list(options) do
    ~H"""
    <span class="chips" role="group" aria-label={@name}>
      <button :for={o <- @options} type="button" phx-click="set" phx-value-block={@block} phx-value-setting={@name} phx-value-to={JSON.encode!(o)} aria-pressed={to_string(o == @value)}>{said(o)}</button>
    </span>
    """
  end

  # what is being typed is left alone (`ignore`) until the setting itself is another, and then the field is a new one
  defp setting(%{options: options} = assigns) when is_map(options) or options == "any" do
    assigns = assign(assigns, id: "set-#{assigns.block}-#{assigns.name}-#{:erlang.phash2(assigns.value)}")

    ~H"""
    <form phx-submit="set" id={@id}>
      <input type="hidden" name="block" value={@block} />
      <input type="hidden" name="setting" value={@name} />
      <input type="hidden" name="as" value={if is_binary(@value), do: "text", else: "json"} />
      <div id={@id <> "-to"} phx-update="ignore">
        <input :if={is_map(@options)} type="number" step="any" name="to" aria-label={@name} min={@options["min"]} max={@options["max"]} value={@value} />
        <textarea :if={@options == "any"} name="to" aria-label={@name} rows={min(length(String.split(pretty(@value), "\n")) + 1, 24)} spellcheck="false">{pretty(@value)}</textarea>
      </div>
      <button type="submit">Use it</button>
    </form>
    """
  end

  defp setting(assigns), do: ~H"<code>{said(@value)}</code>"

  defp pretty(value) when is_binary(value), do: value
  # `null` is another word for Erlang's writer
  defp pretty(value),
    do: value |> JSON.encode!() |> :json.decode() |> :json.format() |> IO.iodata_to_binary() |> String.trim()

  defp said(nil), do: "not set"
  defp said(value) when is_binary(value), do: value
  defp said(value), do: JSON.encode!(value)

  def at(flow, nil), do: "/flows/" <> URI.encode(flow, &URI.char_unreserved?/1)
  def at(flow, part), do: at(flow, nil) <> "/" <> URI.encode(part, &URI.char_unreserved?/1)

  defp happened("failed"), do: "could not be changed"
  defp happened("gone"), do: "was taken away"
  defp happened(status), do: "was #{status}"

  defp ago(ms, now), do: Morphogen.Page.LabLive.ago(DateTime.from_unix!(ms, :millisecond), now)
end
