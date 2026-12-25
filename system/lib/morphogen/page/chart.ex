defmodule Morphogen.Page.Chart do
  @moduledoc """
  Where each part of a map goes in a drawing of it. What uses something is left of it, a part's own parts are inside it, and what has no link is in rows
  below. Links of inner parts are drawn from the part that holds them. It is the layered way to draw a graph (Sugiyama): a column for each part, room
  for a long link in the columns that it passes, then a few sweeps that put each part near what it is linked to.
  """

  @wide 156
  @high 54
  @gap 74
  @apart 20
  @head 38
  @pad 12
  @inner 128
  @low 44
  @bend 8

  @doc "The drawing: `%{width, height, boxes, lines}`. A box has its `:part`, its place and those `:inside` it; a line the ids it joins (`:from`, `:to`), those whose own links it stands for (`:of`) and its `:path`."
  def draw(%{parts: parts, links: links}) do
    by_id = Map.new(parts, &{&1.id, &1})
    linked = MapSet.new(Enum.flat_map(links, &[&1.from, &1.to]))
    # an interface is drawn only when nothing here provides it: it is then outside
    drawn = Enum.filter(parts, &(&1.kind != "System" and (&1.kind != "API" or &1.id in linked)))
    ids = MapSet.new(drawn, & &1.id)
    top = Map.new(drawn, &{&1.id, top(&1.id, by_id, ids, [])})
    inside = Enum.group_by(Enum.filter(drawn, &(top[&1.id] != &1.id)), &top[&1.id])
    tops = Enum.filter(drawn, &(top[&1.id] == &1.id))

    # which parts' own links each line stands for
    stands_for =
      for %{from: from, to: to} <- links, a = top[from], b = top[to], a && b && a != b, reduce: %{} do
        lines -> Map.update(lines, {a, b}, [from, to], &[from, to | &1])
      end

    lines = stands_for |> Map.keys() |> Enum.sort()
    joined = MapSet.new(Enum.flat_map(lines, &Tuple.to_list/1))
    {within, alone} = Enum.split_with(tops, &(&1.id in joined))
    size = Map.new(tops, &{&1.id, size(length(inside[&1.id] || []))})

    column = columns(Enum.map(within, & &1.id), lines)
    {stacks, routes} = stacks(column, lines)
    stacks = order(stacks, routes)
    {places, width, height} = place(stacks, size)

    boxes = for p <- within, do: box(p, places[p.id], inside[p.id] || [])
    {rest, height} = rows(alone, size, inside, max(width, 700), height)

    %{
      width: max(width, 700),
      height: height,
      boxes: boxes ++ rest,
      alone_at: rest != [] && hd(rest).y - 14,
      lines: Enum.map(routes, &line(&1, places, stands_for))
    }
  end

  defp line([a | _] = route, places, stands_for) do
    b = List.last(route)
    %{from: a, to: b, of: MapSet.new([a, b | stands_for[{a, b}]]), path: path(route, places)}
  end

  # the outermost part that holds it, and is drawn
  defp top(id, by_id, ids, seen) do
    parent = by_id[id].parent

    if parent in ids and parent not in seen and parent != id,
      do: top(parent, by_id, ids, [id | seen]),
      else: id
  end

  defp size(0), do: {@wide, @high}
  defp size(n), do: {2 * @inner + 3 * @pad, @head + div(n + 1, 2) * (@low + @pad)}

  # the longest way to it from what nothing uses; a link that closes a circle does not count
  defp columns(ids, lines) do
    into = Enum.group_by(lines, &elem(&1, 1), &elem(&1, 0))
    Enum.reduce(ids, %{}, fn id, done -> depth(id, into, done, []) |> elem(1) end)
  end

  defp depth(id, into, done, on_the_way) do
    cond do
      Map.has_key?(done, id) ->
        {done[id], done}

      id in on_the_way ->
        {-1, done}

      true ->
        {deep, done} =
          Enum.reduce(into[id] || [], {0, done}, fn from, {deep, done} ->
            {d, done} = depth(from, into, done, [id | on_the_way])
            {max(deep, d + 1), done}
          end)

        {deep, Map.put(done, id, deep)}
    end
  end

  # each column's parts, with a stand-in where a long link passes, and for each link what it goes through
  defp stacks(column, lines) do
    routes =
      for {a, b} <- lines do
        {ca, cb} = {column[a], column[b]}
        [a] ++ for(c <- ca..cb//if(cb >= ca, do: 1, else: -1), c != ca and c != cb, do: {:pass, a, b, c}) ++ [b]
      end

    passing = for route <- routes, {:pass, _, _, c} = p <- route, do: {p, c}
    stacks = Enum.group_by(Enum.sort(Map.to_list(column)) ++ passing, &elem(&1, 1), &elem(&1, 0))
    {stacks, routes}
  end

  defp order(stacks, _) when stacks == %{}, do: stacks

  defp order(stacks, routes) do
    pairs = Enum.flat_map(routes, &Enum.zip(&1, tl(&1)))
    near = Enum.group_by(pairs ++ Enum.map(pairs, fn {a, b} -> {b, a} end), &elem(&1, 0), &elem(&1, 1))
    last = stacks |> Map.keys() |> Enum.max()
    there = Enum.to_list(0..last)

    Enum.reduce(1..6, stacks, fn turn, stacks ->
      Enum.reduce(if(rem(turn, 2) == 1, do: there, else: Enum.reverse(there)), stacks, fn c, stacks ->
        at =
          for {_, stack} <- stacks,
              {id, i} <- Enum.with_index(stack),
              into: %{},
              do: {id, i / max(length(stack) - 1, 1)}

        Map.update!(stacks, c, fn stack ->
          Enum.sort_by(stack, fn id ->
            case near[id] || [] do
              [] -> at[id]
              ids -> Enum.sum(Enum.map(ids, &at[&1])) / length(ids)
            end
          end)
        end)
      end)
    end)
  end

  defp place(stacks, _) when stacks == %{}, do: {%{}, 0, 0}

  defp place(stacks, size) do
    size = fn id -> size[id] || {0, @bend} end
    tall = fn stack -> Enum.sum(Enum.map(stack, &elem(size.(&1), 1))) + @apart * (length(stack) - 1) end
    height = stacks |> Map.values() |> Enum.map(tall) |> Enum.max()

    {places, x} =
      Enum.reduce(Enum.sort(stacks), {%{}, @pad}, fn {_, stack}, {places, x} ->
        wide = stack |> Enum.map(&elem(size.(&1), 0)) |> Enum.max() |> max(@bend)

        {places, _} =
          Enum.reduce(stack, {places, @pad + (height - tall.(stack)) / 2}, fn id, {places, y} ->
            {w, h} = size.(id)
            w = if w == 0, do: wide, else: w
            {Map.put(places, id, %{x: round(x + (wide - w) / 2), y: round(y), w: w, h: h}), y + h + @apart}
          end)

        {places, x + wide + @gap}
      end)

    {places, x - @gap + @pad, height + 2 * @pad}
  end

  defp rows([], _, _, _, height), do: {[], round(height)}

  defp rows(alone, size, inside, width, height) do
    {boxes, _, y, deep} =
      Enum.reduce(alone, {[], @pad, height + 44, 0}, fn p, {boxes, x, y, deep} ->
        {w, h} = size[p.id]
        {x, y, deep} = if x + w > width and x > @pad, do: {@pad, y + deep + @apart, 0}, else: {x, y, deep}
        {[box(p, %{x: x, y: round(y), w: w, h: h}, inside[p.id] || []) | boxes], x + w + @apart, y, max(deep, h)}
      end)

    {Enum.reverse(boxes), round(y + deep + @pad)}
  end

  defp box(part, at, inner) do
    held =
      for {p, i} <- Enum.with_index(inner) do
        %{
          part: p,
          x: at.x + @pad + rem(i, 2) * (@inner + @pad),
          y: at.y + @head + div(i, 2) * (@low + @pad),
          w: @inner,
          h: @low
        }
      end

    Map.merge(at, %{part: part, inside: held})
  end

  # from the right side of the first to the left side of the last, level where it passes a column
  defp path([a | rest] = route, places) do
    goal = middle(places[List.last(rest)])
    start = places[a]
    back? = places[List.last(route)].x < start.x
    y = goal |> max(start.y + 16) |> min(start.y + start.h - 16) |> round()
    x = if back?, do: start.x, else: start.x + start.w

    {path, _} =
      Enum.reduce(rest, {["M#{x} #{y}"], {x, y}}, fn id, {path, {x, y}} ->
        p = places[id]
        ty = middle(p)
        {near, far} = if back?, do: {p.x + p.w, p.x}, else: {p.x, p.x + p.w}
        half = round((near - x) / 2)
        step = " C#{x + half} #{y} #{near - half} #{ty} #{near} #{ty}"
        if match?({:pass, _, _, _}, id), do: {[path, step, " H#{far}"], {far, ty}}, else: {[path, step], {near, ty}}
      end)

    IO.iodata_to_binary(path)
  end

  defp middle(p), do: round(p.y + p.h / 2)

  @doc "What stops when `id` does: all that needs it, and what needs that, with what holds or is held by each."
  def stops(%{parts: parts, links: links}, id) do
    needs = Enum.group_by(Enum.filter(links, & &1.needs), & &1.to, & &1.from)
    held = Enum.group_by(parts, & &1.parent, & &1.id)
    spread([id], needs, held, MapSet.new())
  end

  defp spread([], _, _, seen), do: seen

  defp spread([id | rest], needs, held, seen) do
    if id in seen,
      do: spread(rest, needs, held, seen),
      else: spread((needs[id] || []) ++ (held[id] || []) ++ rest, needs, held, MapSet.put(seen, id))
  end
end
