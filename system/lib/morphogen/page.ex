defmodule Morphogen.Page do
  @moduledoc """
  A page that shows where the questions of `morphogen maintain` stand. It is off unless it is configured:

      config :morphogen, page: [port: 4322, dir: "/state/maintain"]

  - `port:` where to listen, and `bind:` an address tuple, 127.0.0.1 by default.
  - `dir:` `maintain`'s folder (`dir` in morphogen.local.yaml). It is only read, so it may be mounted read-only, and `maintain` may run elsewhere.
  - `password:` at least 12 bytes, or a function that returns it; asked for by HTTP's Basic scheme, with any name. It has to be there unless
    `bind:` is this machine alone. Without one, only a request that names this machine is answered, so that no other name can be pointed at it.

  It reads one file, `status.json` in `dir`, which `maintain` writes (README.md has its form), at each view. It changes nothing. Everything in
  the file is taken as words from strangers: it is escaped, and only an `https` address becomes a link. A file that is missing, broken or
  not of the form is said on the page; the page does not fail for it.
  """
  @behaviour Plug
  import Plug.Conn

  @file_name "status.json"
  @largest 8_000_000
  @here ~w(localhost 127.0.0.1 ::1 [::1])
  @csp "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

  def child_spec(opts) do
    {:ok, opts} = Keyword.validate(opts, [:port, :dir, :password, bind: {127, 0, 0, 1}])
    dir = opts[:dir]
    is_binary(dir) || raise ArgumentError, "page: dir: names maintain's folder"
    password = secret(opts[:password])

    password || loopback?(opts[:bind]) ||
      raise ArgumentError, "page: a password is needed to listen beyond this machine"

    # as a function, so that no report of a crash shows it
    plug = {__MODULE__, %{dir: dir, password: password && fn -> password end}}

    Supervisor.child_spec(
      {Bandit, plug: plug, ip: opts[:bind], port: Keyword.fetch!(opts, :port), startup_log: false},
      id: __MODULE__
    )
  end

  defp secret(nil), do: nil
  defp secret(fun) when is_function(fun, 0), do: secret(fun.())
  defp secret(p) when is_binary(p) and byte_size(p) >= 12, do: p
  defp secret(_), do: raise(ArgumentError, "page: the password is shorter than 12 bytes, or not text")

  defp loopback?({127, _, _, _}), do: true
  defp loopback?({0, 0, 0, 0, 0, 0, 0, 1}), do: true
  defp loopback?(_), do: false

  @impl true
  def init(config), do: config

  @impl true
  def call(%{path_info: ["health"]} = conn, _), do: send_resp(conn, 200, "ok")

  def call(conn, config) do
    conn =
      merge_resp_headers(conn, [
        {"content-security-policy", @csp},
        {"cache-control", "no-store"},
        {"x-content-type-options", "nosniff"},
        {"referrer-policy", "no-referrer"}
      ])

    cond do
      not allowed?(conn, config.password) -> refuse(conn, config.password)
      conn.method not in ["GET", "HEAD"] -> send_resp(conn, 405, "this page only shows")
      conn.path_info != [] -> send_resp(conn, 404, "not found")
      true -> conn |> put_resp_content_type("text/html") |> send_resp(200, html(config.dir))
    end
  end

  defp allowed?(conn, nil), do: conn.host in @here

  defp allowed?(conn, password) do
    case Plug.BasicAuth.parse_basic_auth(conn) do
      {_, given} -> Plug.Crypto.secure_compare(given, password.())
      :error -> false
    end
  end

  defp refuse(conn, nil), do: send_resp(conn, 403, "ask for this page as 127.0.0.1 or localhost, or set a password")
  defp refuse(conn, _), do: conn |> Plug.BasicAuth.request_basic_auth(realm: "Morphogen") |> halt()

  @doc "The page, from what is in maintain's folder now."
  def html(dir, now \\ DateTime.utc_now()) do
    body =
      case read(Path.join(dir, @file_name)) do
        {:ok, status} -> safely(fn -> page(status, now) end, "The status file is not of the form that this page reads.")
        :none -> [note("maintain has written no status here yet."), how_to_ask()]
        {:error, why} -> note("The status file could not be read: #{why}.")
      end

    IO.iodata_to_binary([
      "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">",
      "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>Morphogen: questions</title>",
      "<style>",
      style(),
      "</style></head><body><main><h1>Questions</h1>",
      body,
      "</main></body></html>"
    ])
  end

  defp read(path) do
    case File.stat(path) do
      {:error, :enoent} ->
        :none

      {:error, why} ->
        {:error, to_string(:file.format_error(why))}

      {:ok, %{type: type}} when type != :regular ->
        {:error, "it is not a file"}

      {:ok, %{size: size}} when size > @largest ->
        {:error, "it is over #{@largest} bytes"}

      {:ok, _} ->
        with {:ok, text} <- File.read(path),
             {:ok, %{"version" => 1} = status} <- JSON.decode(text) do
          {:ok, status}
        else
          {:ok, _} -> {:error, "it is of another version than this page reads"}
          {:error, why} when is_atom(why) -> {:error, to_string(:file.format_error(why))}
          {:error, _} -> {:error, "it is not whole JSON"}
        end
    end
  end

  # a value of an unexpected type costs the part it is in, never the page
  defp safely(fun, words) do
    fun.()
  rescue
    _ -> note(words)
  end

  defp page(status, now) do
    all = for %{"name" => name} = q <- list(status["questions"]), is_binary(name), do: q
    seconds = Map.new(for q <- all, is_binary(q["again_of"]), do: {q["again_of"], q})
    firsts = all |> Enum.reject(&is_binary(&1["again_of"])) |> Enum.sort_by(&{&1["under_way"] == true, at(&1)}, :desc)
    grouped = Enum.group_by(firsts, &group/1)

    [
      "<p class=\"quiet\">Written by maintain ",
      moment(status["written"], now),
      ". Times are UTC.</p>",
      if(said = text(status["said"]), do: ["<p>Its last step said: <q>", said, "</q></p>"], else: []),
      if(all == [], do: [note("Nothing is asked."), how_to_ask()], else: []),
      for {key, title} <- [
            waits: "Waiting for your yes",
            open: "Under way",
            merged: "Merged",
            done: "Finished with no change"
          ],
          questions = grouped[key] do
        [
          "<h2>",
          title,
          "</h2>",
          for q <- questions do
            safely(
              fn -> question(q, seconds[q["name"]], now) end,
              "The question #{q["name"] |> String.slice(0, 80)} could not be shown."
            )
          end
        ]
      end,
      safely(fn -> scores(status["scores"]) end, "The predictions could not be shown.")
    ]
  end

  defp at(%{"asked" => %{"at" => at}}) when is_binary(at), do: at
  defp at(_), do: ""

  defp group(q) do
    cond do
      waits(q) != [] -> :waits
      q["merged"] == true and is_binary(map(q["result"])["put_in"]) -> :merged
      q["merged"] == true or q["closed"] == true -> :done
      true -> :open
    end
  end

  # the pull requests that wait for a person
  defp waits(q) do
    change = if q["pr"] && q["merged"] != true && q["closed"] != true, do: [{"the pull request", q["pr"]}], else: []

    change ++
      if(q["live_pr"] && q["live_pr_open"] == true, do: [{"the pull request on its use", q["live_pr"]}], else: [])
  end

  defp question(q, again, now) do
    result = map(q["result"])

    [
      "<article><h3>",
      text(q["question"]) || text(q["name"]),
      "</h3><p class=\"state\">",
      state(q, again, result),
      "</p>",
      asked(q, now),
      proposed(q),
      trial(q, again, now),
      results(result, "First trial"),
      results(map(map(again)["result"]), "Second trial, by itself"),
      used(map(q["live"]), q),
      if(waits(q) == [] and q["pr"], do: ["<p>", link(q["pr"], "The pull request"), "</p>"], else: []),
      "<p class=\"quiet\">",
      text(q["name"]),
      "</p></article>"
    ]
  end

  defp state(q, again, result) do
    live = map(q["live"])["result"]

    cond do
      waits(q) != [] ->
        links = for {words, url} <- waits(q), do: link(url, words)
        ["Waits for your yes or no: ", Enum.intersperse(links, ", ")]

      q["merged"] == true and is_binary(result["put_in"]) ->
        ["Merged. ", in_use(live)]

      q["merged"] == true ->
        "Answered; what was found is merged, with no change."

      q["closed"] == true ->
        "Its pull request was closed without a merge."

      result != %{} and again != nil and map(again["result"]) == %{} ->
        "A change held once. It is being tried once more."

      result != %{} ->
        "Answered."

      map(q["registered"]) != %{} ->
        "In trial: no result yet."

      list(q["answers"]) != [] ->
        "A change is proposed. Its trial has not started."

      true ->
        "Asked. No change is proposed yet."
    end
  end

  defp in_use("helped"), do: "It helped in use."
  defp in_use("worse"), do: "It is worse in use."
  defp in_use("unknown"), do: "Whether it helps in use is not known."
  defp in_use(_), do: "Not judged in use yet."

  defp asked(q, now) do
    asked = map(q["asked"])

    [
      "<p><b>Asked</b> ",
      moment(asked["at"], now),
      if(why = text(asked["because"]), do: [", because: ", why], else: []),
      "</p>"
    ]
  end

  defp proposed(q) do
    case for(%{} = a <- list(q["answers"]), do: a) do
      [] ->
        []

      answers ->
        [
          "<p><b>Proposed</b>",
          if(of = text(q["of"]), do: [" for ", of], else: []),
          "</p><ul>",
          for a <- answers do
            [
              "<li><b>",
              text(a["name"]),
              "</b>: ",
              text(a["says"]),
              if(is_number(a["p"]),
                do: [" <span class=\"quiet\">Chance given beforehand: ", percent(a["p"]), by(a["by"]), ".</span>"],
                else: []
              ),
              "</li>"
            ]
          end,
          "</ul>"
        ]
    end
  end

  defp by(who), do: if(who = text(who), do: [", by ", who], else: [])

  defp trial(q, again, now) do
    case map(q["trial"]) do
      t when t == %{} ->
        []

      t ->
        [
          "<p><b>Trial</b>: measures ",
          text(t["measure"]),
          if(better = text(t["better"]), do: ["; ", better, " is better"], else: []),
          ".",
          running(q, "", now),
          running(map(again), " for the second time", now),
          "</p>"
        ]
    end
  end

  # of a trial that has no result: since when
  defp running(q, which, now) do
    since = text(q["started"]) && q["started"]
    fixed = map(q["registered"])["at"]

    cond do
      map(q["result"]) != %{} or q["closed"] == true -> []
      since -> [" Started", which, " ", moment(since, now), "."]
      fixed -> [" Fixed", which, " ", moment(fixed, now), "."]
      true -> []
    end
  end

  defp results(result, title) do
    answers = map(result["answers"])

    [
      if(answers != %{} or result["unsound"], do: ["<p><b>", title, "</b></p>"], else: []),
      if(why = text(result["unsound"]), do: ["<p>It says nothing: ", why, ".</p>"], else: []),
      if(answers != %{},
        do: [
          "<ul>",
          for {name, %{} = a} <- Enum.sort(answers) do
            why = text(a["why"]) || text(a["failed"])

            [
              "<li>",
              text(name),
              ": <b>",
              verdict(a["result"]),
              "</b>",
              if(is_number(a["gain"]) and is_number(a["from"]) and is_number(a["to"]),
                do: [", gain ", number(a["gain"]), " (95 % interval ", number(a["from"]), " to ", number(a["to"]), ")"],
                else: []
              ),
              if(why, do: [". ", why], else: []),
              "</li>"
            ]
          end,
          "</ul>"
        ],
        else: []
      )
    ]
  end

  defp verdict("holds"), do: "held"
  defp verdict("fails"), do: "did not hold"
  defp verdict("undecided"), do: "not settled"
  defp verdict(other), do: text(other) || "?"

  defp used(live, _) when live == %{}, do: []

  defp used(live, q) do
    side = fn key, words ->
      case map(live[key]) do
        %{"cases" => n} = s when is_number(n) ->
          [
            words,
            " ",
            number(n),
            " cases",
            if(is_number(s["mean"]), do: [", mean ", number(s["mean"])], else: []),
            ". "
          ]

        _ ->
          []
      end
    end

    [
      "<p><b>In use</b>: ",
      in_use(live["result"]),
      " ",
      if(why = text(live["why"]), do: [why, ". "], else: []),
      if(m = text(live["measure"]), do: ["Measured: ", m, ". "], else: []),
      side.("before", "Before:"),
      side.("after", "After:"),
      if(is_number(live["gain"]) and is_number(live["from"]) and is_number(live["to"]),
        do: ["Gain ", number(live["gain"]), " (", number(live["from"]), " to ", number(live["to"]), "). "],
        else: []
      ),
      if(live["taken_out"] == true and q["live_pr_open"] == true,
        do: "The pull request takes the change out.",
        else: []
      ),
      if(live["taken_out"] == false, do: "The change is not taken out by itself: that is yours to do.", else: []),
      "</p>"
    ]
  end

  defp scores(%{"settled" => n} = s) when is_number(n) and n > 0 do
    [
      "<h2>Predictions</h2><p>Changes that were given a chance and then settled: ",
      number(n),
      ". Of those held: ",
      number(s["held"]),
      ". The mean chance given was ",
      percent(s["said"]),
      ". Brier score ",
      number(s["brier"]),
      " (0 is perfect; 0.25 is what saying 50 % of everything gives).</p>",
      case map(s["bands"]) do
        bands when bands == %{} ->
          []

        bands ->
          [
            "<table><tr><th>Chance given</th><th>Settled</th><th>Held</th></tr>",
            for {band, %{} = b} <- Enum.sort(bands) do
              ["<tr><td>", text(band), "</td><td>", number(b["settled"]), "</td><td>", number(b["held"]), "</td></tr>"]
            end,
            "</table>"
          ]
      end
    ]
  end

  defp scores(_), do: "<h2>Predictions</h2><p>No prediction is settled yet.</p>"

  defp how_to_ask do
    "<p>A KPI that stays beyond its limit is written as a work item, and <code>morphogen maintain</code> makes a question of it. " <>
      "To ask one yourself, run <code>morphogen ask \"Why is it slow?\"</code> in the system's checkout, then commit and push the file.</p>"
  end

  defp note(words), do: ["<p class=\"note\">", escape(words), "</p>"]

  # -- words and numbers from the file

  defp list(l) when is_list(l), do: l
  defp list(_), do: []
  defp map(m) when is_map(m), do: m
  defp map(_), do: %{}

  # escaped, or nil when it is not words
  defp text(s) when is_binary(s) and s != "", do: s |> String.slice(0, 2_000) |> escape()
  defp text(_), do: nil

  defp escape(s), do: Plug.HTML.html_escape(s)

  defp number(n) when is_integer(n), do: Integer.to_string(n)
  defp number(n) when is_float(n), do: :erlang.float_to_binary(n, [:short])
  defp number(_), do: "?"

  defp percent(p) when is_number(p), do: [Integer.to_string(round(p * 100)), " %"]
  defp percent(_), do: "?"

  defp moment(s, now) do
    with true <- is_binary(s),
         {:ok, t, _} <- DateTime.from_iso8601(s) do
      [Calendar.strftime(t, "%Y-%m-%d %H:%M"), " (", ago(DateTime.diff(now, t)), ")"]
    else
      _ -> text(s) || "at an unknown time"
    end
  end

  defp ago(s) when s < 90, do: "just now"
  defp ago(s) when s < 7_200, do: "#{div(s, 60)} minutes ago"
  defp ago(s) when s < 172_800, do: "#{div(s, 3600)} hours ago"
  defp ago(s), do: "#{div(s, 86_400)} days ago"

  defp link(url, words) do
    case is_binary(url) && URI.new(url) do
      {:ok, %URI{scheme: "https", host: host}} when is_binary(host) and host != "" ->
        ["<a href=\"", escape(url), "\" rel=\"noreferrer\">", words, "</a>"]

      _ ->
        [words, ": ", text(url) || "no address"]
    end
  end

  defp style do
    """
    :root{color-scheme:light dark}
    body{font:16px/1.45 system-ui,sans-serif;margin:0;padding:1rem}
    main{max-width:46rem;margin:0 auto;overflow-wrap:anywhere}
    h1{font-size:1.4rem}h2{font-size:1.15rem;margin-top:2rem;border-bottom:1px solid #8886}h3{font-size:1rem;margin:.2rem 0}
    article{border:1px solid #8886;border-radius:6px;padding:.6rem .9rem;margin:.8rem 0}
    p,ul{margin:.4rem 0}ul{padding-left:1.2rem}
    .state{font-weight:600}.quiet{opacity:.7;font-size:.9rem}.note{border-left:3px solid #888;padding-left:.7rem}
    table{border-collapse:collapse}td,th{border:1px solid #8886;padding:.2rem .6rem;text-align:left}
    """
  end
end
