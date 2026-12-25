defmodule Morphogen.Page.Drawing do
  @moduledoc """
  The system's map as `CascodeWeb.Map` draws it: `:placed` where `Morphogen.Page.Chart` puts each part, or as a `:web` or in `:rings`, where a
  part that is held by another is linked to it with a dashed line.
  """
  alias Morphogen.Page.Chart

  @doc "The parts that are drawn: not the system itself, and an interface only when something here is linked to it."
  def parts(%{parts: parts, links: links}) do
    linked = MapSet.new(Enum.flat_map(links, &[&1.from, &1.to]))
    Enum.filter(parts, &(&1.kind != "System" and (&1.kind != "API" or &1.id in linked)))
  end

  @doc "`title` is given a part and the one that holds it, or nil; `more` a part, and returns what else its box has."
  def of(map, :placed, title, more) do
    chart = Chart.draw(map)

    boxes =
      Enum.flat_map(chart.boxes, fn b ->
        outer = b |> box(title.(b.part, nil), more) |> Map.put(:holds, b.inside != [])
        [outer | for(i <- b.inside, do: box(i, title.(i.part, b.part), more))]
      end)

    %{
      layout: "placed",
      width: chart.width,
      height: chart.height,
      parts: boxes,
      links: for(l <- chart.lines, do: %{from: l.from, to: l.to, of: MapSet.to_list(l.of), path: l.path}),
      notes: if(chart.alone_at, do: [%{x: 2, y: chart.alone_at - 4, text: "Linked to nothing on the map"}], else: [])
    }
  end

  def of(map, layout, title, more) do
    parts = parts(map)
    ids = MapSet.new(parts, & &1.id)
    links = for l <- map.links, l.from in ids, l.to in ids, do: %{from: l.from, to: l.to}
    held = for p <- parts, p.parent in ids, p.parent != p.id, do: %{from: p.parent, to: p.id, loose: true}

    %{
      layout: to_string(layout),
      parts: for(p <- parts, do: p |> said(title.(p, nil), more)),
      links: Enum.uniq_by(links ++ held, &{&1.from, &1.to})
    }
  end

  defp box(b, title, more), do: b.part |> said(title, more) |> Map.put(:at, [b.x, b.y, b.w, b.h])

  defp said(p, title, more),
    do:
      Map.merge(
        %{id: p.id, title: title, loose: p.kind == "API", strong: p.may_change != [] or p.options != []},
        more.(p)
      )
end
