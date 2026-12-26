defmodule Morphogen.Page.Files do
  @moduledoc """
  What `maintain` has written, for the lab's pages to show. Whatever is in the files, what comes from here is of the form that the pages expect: a
  value of another type is left out (`nil`, or nothing in a list), and words are cut at 2,000 letters.
  """

  @largest 8_000_000
  # `maintain` keeps a research project beside its clone, and that has its files in a folder of the same name
  @hopper "research/research/hopper.json"

  @doc "`{:ok, what}`, `:none` when the file is not there, or `{:error, why}`."
  def status(dir), do: with({:ok, s} <- read(Path.join(dir, "status.json")), do: {:ok, clean_status(s)})

  @doc "As `status/1`, of the map."
  def map(dir) do
    with {:ok, m} <- read(Path.join(dir, "map.json")) do
      if why = words(m["error"]), do: {:error, why}, else: {:ok, clean_map(m)}
    end
  end

  @doc "As `status/1`, of the papers that were read and what they claim (docs/research-loop.md)."
  def papers(dir), do: with({:ok, h} <- read(Path.join(dir, @hopper)), do: {:ok, clean_papers(h)})

  @doc "What tells whether a file is another one than before."
  def stamp(dir) do
    for name <- ["status.json", "map.json", @hopper] do
      case File.stat(Path.join(dir, name), time: :posix) do
        {:ok, s} -> {s.mtime, s.size, s.inode}
        {:error, why} -> why
      end
    end
  end

  defp read(path) do
    with {:ok, %{type: :regular, size: size}} when size <= @largest <- File.stat(path),
         {:ok, text} <- File.read(path),
         {:ok, %{"version" => 1} = read} <- JSON.decode(text) do
      {:ok, read}
    else
      {:error, :enoent} -> :none
      {:ok, %File.Stat{type: :regular}} -> {:error, "it is over #{@largest} bytes"}
      {:ok, %File.Stat{}} -> {:error, "it is not a file"}
      {:ok, _} -> {:error, "it is of another version than this page reads"}
      {:error, why} when is_atom(why) -> {:error, to_string(:file.format_error(why))}
      {:error, _} -> {:error, "it is not whole JSON"}
    end
  end

  defp clean_status(s) do
    all = for %{} = q <- list(s["questions"]), name = words(q["name"]), do: clean_question(q, name)
    seconds = for q <- all, q.again_of, into: %{}, do: {q.again_of, q}
    firsts = for q <- all, q.again_of == nil, do: Map.put(q, :again, seconds[q.name])

    %{
      written: time(s["written"]),
      said: words(s["said"]),
      questions: Enum.sort_by(firsts, &{&1.under_way, sorted(&1.asked_at)}, :desc),
      scores: clean_scores(map_of(s["scores"]))
    }
  end

  defp sorted(nil), do: 0
  defp sorted(t), do: DateTime.to_unix(t)

  defp clean_question(q, name) do
    asked = map_of(q["asked"])
    trial = map_of(q["trial"])
    live = map_of(q["live"])

    %{
      name: name,
      question: words(q["question"]) || name,
      of: words(q["of"]),
      asked_at: time(asked["at"]),
      because: words(asked["because"]),
      evidence: for({k, v} <- map_of(asked["evidence"]), v = words(v), do: {String.replace(k, "_", " "), v}),
      answers: for(%{} = a <- list(q["answers"]), do: clean_answer(a)),
      trial:
        trial != %{} &&
          %{measure: words(trial["measure"]), better: words(trial["better"]), hours: number(trial["cost_hours"])},
      registered_at: time(map_of(q["registered"])["at"]),
      started: time(q["started"]),
      result: clean_result(map_of(q["result"])),
      live: live != %{} && clean_live(live),
      again_of: words(q["again_of"]),
      again: nil,
      pr: words(q["pr"]),
      live_pr: words(q["live_pr"]),
      live_pr_open: q["live_pr_open"] == true,
      merged: q["merged"] == true,
      closed: q["closed"] == true,
      under_way: q["under_way"] == true
    }
  end

  defp clean_answer(a),
    do: %{
      name: words(a["name"]),
      says: words(a["says"]),
      because: words(a["because"]),
      by: words(a["by"]),
      p: number(a["p"])
    }

  defp clean_result(r) when r == %{}, do: nil

  defp clean_result(r) do
    %{
      at: time(r["at"]),
      run: words(r["run"]),
      put_in: words(r["put_in"]),
      unsound: words(r["unsound"]),
      answers:
        for {name, %{} = a} <- Enum.sort(map_of(r["answers"])) do
          %{
            name: name,
            result: words(a["result"]),
            why: words(a["why"]) || words(a["failed"]),
            pairs: number(a["pairs"]),
            gain: span(a, "gain"),
            loses: span(map_of(a["loses"]), "mean")
          }
        end
    }
  end

  # a value with how far it may be off
  defp span(m, key) do
    with gain when gain != nil <- number(m[key]),
         from when from != nil <- number(m["from"]),
         to when to != nil <- number(m["to"]) do
      %{is: gain, from: from, to: to}
    end
  end

  defp clean_live(l) do
    %{
      result: words(l["result"]),
      why: words(l["why"]),
      measure: words(l["measure"]),
      gain: span(l, "gain"),
      taken_out: if(is_boolean(l["taken_out"]), do: l["taken_out"]),
      sides: Enum.flat_map([{"before", "Before"}, {"after", "After"}], &side(&1, l))
    }
  end

  defp side({key, said}, l) do
    side = map_of(l[key])
    if n = number(side["cases"]), do: [%{said: said, cases: n, mean: number(side["mean"])}], else: []
  end

  defp clean_scores(s) do
    n = number(s["settled"])

    if n && n > 0 do
      bands =
        for {band, %{} = b} <- Enum.sort(map_of(s["bands"])),
            do: %{band: band, settled: number(b["settled"]) || 0, held: number(b["held"]) || 0, said: number(b["said"])}

      %{settled: n, held: number(s["held"]), said: number(s["said"]), brier: number(s["brier"]), bands: bands}
    end
  end

  defp clean_papers(h) do
    papers =
      for %{} = p <- list(h["papers"]), id = words(p["id"]), title = words(p["title"]) do
        %{
          id: id,
          title: title,
          url: address(p["url"]),
          published: words(p["published"]),
          read: p["status"] == "read",
          why: words(p["why"])
        }
      end

    of = Map.new(papers, &{&1.id, &1})

    tests =
      for %{} = t <- list(h["tests"]), name = words(t["name"]), into: %{} do
        {name,
         %{
           name: name,
           part: words(t["part"]),
           change: words(t["change"]),
           chance: number(t["chance"]),
           hours: number(t["hours"]),
           state: words(t["state"])
         }}
      end

    claims =
      for %{} = c <- list(h["claims"]), says = words(c["statement"]), paper = of[c["paper"]] do
        %{
          says: says,
          paper: paper,
          quote: if(c["quote_checked"] == true, do: words(c["quote"])),
          chance: number(c["chance"]),
          reason: words(c["reason"]),
          needs: words(c["needs"]),
          worth: number(c["worth"]),
          serves:
            for(
              %{} = s <- list(c["serves"]),
              goal = words(s["goal"]),
              do: %{goal: goal, by: words(s["by"]), because: words(s["because"])}
            ),
          state: words(c["state"]),
          tests: for(n <- list(c["tests"]), t = tests[n], do: t)
        }
      end

    looks_for = for %{} = t <- list(h["topics"]), q = words(t["question"]) || words(t["name"]), do: q

    goals =
      for %{} = g <- list(h["goals"]), name = words(g["name"]) do
        %{name: name, says: words(g["says"]), weight: number(g["weight"]) || 0, because: words(g["because"])}
      end

    # what is worth most, is likeliest and takes least comes first, as `maintain` takes them (hopper.py, `waiting`)
    claims = Enum.sort_by(claims, &order/1, :desc)
    %{written: time(h["written"]), looks_for: looks_for, goals: goals, papers: papers, claims: claims}
  end

  defp order(c) do
    hours = c.tests |> Enum.map(& &1.hours) |> Enum.filter(&(is_number(&1) and &1 > 0)) |> Enum.min(fn -> 1 end)
    chance = c.tests |> Enum.map(& &1.chance) |> Enum.filter(&is_number/1) |> Enum.max(fn -> c.chance || 0 end)
    {(c.worth || 0) * chance / hours, chance / hours}
  end

  defp clean_map(m) do
    parts = for %{} = p <- list(m["parts"]), id = words(p["id"]), do: clean_part(p, id)
    parts = Enum.uniq_by(parts, & &1.id)
    known = MapSet.new(parts, & &1.id)

    links =
      for %{} = l <- list(m["links"]),
          from = words(l["from"]),
          to = words(l["to"]),
          from in known and to in known and from != to,
          do: %{from: from, to: to, needs: l["kind"] == "needs", through: words(l["through"])}

    system = map_of(m["system"])
    name = words(system["title"]) || words(system["name"])

    roles =
      for %{} = r <- list(m["roles"]),
          id = words(r["id"]),
          do: %{
            id: id,
            name: words(r["name"]) || id,
            about: words(r["about"]),
            options: clean_options(r["options"])
          }

    %{
      written: time(m["written"]),
      commit: words(m["commit"]),
      name: name,
      about: words(system["about"]),
      parts: parts,
      links: links,
      roles: roles
    }
  end

  defp clean_part(p, id) do
    name = words(p["name"]) || id
    title = words(p["title"])

    %{
      id: id,
      name: name,
      title: if(title && title != name, do: title),
      kind: words(p["kind"]) || "Component",
      type: words(p["type"]),
      about: words(p["about"]),
      parent: words(p["parent"]),
      trial: p["trial"] == true,
      options: clean_options(p["options"]),
      unsafe:
        for(
          %{} = f <- list(p["security"]),
          says = words(f["says"]),
          do: %{
            says: says,
            known: f["kind"] != "rule-of-two-unknown",
            evidence: f["evidence"] |> list() |> Enum.map(&words/1) |> Enum.filter(& &1)
          }
        ),
      goals: for(%{} = g <- list(p["goals"]), says = words(g["says"]), do: %{says: says, target: words(g["target"])}),
      may_change:
        for %{} = c <- list(p["may_change"]), file = words(c["file"]) do
          %{
            name: words(c["name"]) || words(c["key"]),
            file: file,
            value: plain(c["value"]),
            range: range(c["range"]),
            choices: c["choices"] |> list() |> Enum.map(&plain/1) |> Enum.filter(& &1),
            why: words(c["why"])
          }
        end
    }
  end

  defp clean_options(options) do
    for %{} = o <- list(options), name = words(o["name"]) do
      %{
        name: name,
        about: words(o["about"]),
        url: address(o["url"]),
        licence: words(o["licence"]),
        version: words(o["version"]),
        date: words(o["date"]),
        stands: words(o["stands"]),
        evidence:
          for(%{} = e <- list(o["evidence"]), says = words(e["says"]), do: %{says: says, url: address(e["url"])})
      }
    end
  end

  # only an address of the web is kept, so that nothing else can be a link
  defp address(url) do
    with s when is_binary(s) <- words(url),
         {:ok, %URI{scheme: scheme, host: host, userinfo: nil}} when scheme in ["http", "https"] <- URI.new(s),
         true <- is_binary(host) and host != "" do
      s
    else
      _ -> nil
    end
  end

  defp range([a, b]) when is_number(a) and is_number(b), do: {a, b}
  defp range(_), do: nil

  defp plain(v) when is_boolean(v), do: if(v, do: "on", else: "off")
  defp plain(v) when is_number(v), do: said(v)
  defp plain(v), do: words(v)

  @doc "A number in words: a whole one without a point, and at most four digits after it."
  def said(n) when is_integer(n), do: Integer.to_string(n)
  def said(n) when is_float(n) and n == trunc(n) and abs(n) < 1.0e15, do: n |> trunc() |> Integer.to_string()
  def said(n) when is_float(n), do: n |> Float.round(4) |> Float.to_string()
  def said(_), do: "?"

  defp words(s) when is_binary(s) and s != "", do: String.slice(s, 0, 2_000)
  defp words(_), do: nil
  defp number(n) when is_number(n), do: n
  defp number(_), do: nil
  defp list(l) when is_list(l), do: l
  defp list(_), do: []
  defp map_of(m) when is_map(m), do: m
  defp map_of(_), do: %{}

  defp time(s) when is_binary(s) do
    case DateTime.from_iso8601(s) do
      {:ok, t, _} -> t
      _ -> nil
    end
  end

  defp time(_), do: nil
end
