defmodule Morphogen.PageTest do
  @moduledoc "The lab (`Morphogen.Page`), from files made up for each state."
  use ExUnit.Case, async: true
  alias Morphogen.Page

  @now ~U[2026-12-24 12:00:00Z]

  setup do
    dir = Path.join(System.tmp_dir!(), "morphogen-page-#{System.unique_integer([:positive])}")
    File.mkdir_p!(dir)
    on_exit(fn -> File.rm_rf!(dir) end)
    %{dir: dir}
  end

  defp write(dir, questions, more \\ %{}) do
    status = Map.merge(%{"version" => 1, "written" => "2026-12-24T11:55:00Z", "questions" => questions}, more)
    File.write!(Path.join(dir, "status.json"), JSON.encode!(status))
  end

  defp page(dir, view \\ :questions, at \\ %{}), do: dir |> Page.html(@now, view, at) |> String.replace(~r/\s+/, " ")
  defp of(dir, name), do: page(dir, :question, %{"name" => name})

  defp question(name, more \\ %{}) do
    Map.merge(
      %{
        "name" => name,
        "question" => "Why is #{name} slow?",
        "asked" => %{"at" => "2026-12-24T09:00:00Z", "because" => "220 s"}
      },
      more
    )
  end

  @proposed %{
    "of" => "reader",
    "answers" => [%{"name" => "shorter", "says" => "fewer words", "p" => 0.4, "by" => "claude", "because" => "x"}],
    "trial" => %{"measure" => "seconds", "better" => "lower"}
  }
  @held %{"answers" => %{"shorter" => %{"result" => "holds", "gain" => 5.5, "from" => 4.0, "to" => 7.0}}}

  test "a time of one minute is not told as several" do
    now = ~U[2026-12-24 12:00:00Z]
    assert Morphogen.Page.LabLive.ago(DateTime.add(now, -100), now) == "just now"
    assert Morphogen.Page.LabLive.ago(DateTime.add(now, -120), now) == "2 minutes ago"
  end

  @hopper %{
    "version" => 1,
    "written" => "2026-12-24T11:00:00Z",
    "topics" => [%{"name" => "less", "question" => "Must it read all of it?"}],
    "goals" => [%{"name" => "fast-answers", "says" => "within a minute", "weight" => 3, "because" => "people wait"}],
    "papers" => [
      %{
        "id" => "2611.1",
        "title" => "Shorter <b>Wins</b>",
        "url" => "https://arxiv.org/abs/2611.1",
        "status" => "read"
      },
      %{"id" => "2611.2", "title" => "Another", "url" => "javascript:alert(1)", "status" => "found"}
    ],
    "claims" => [
      %{
        "name" => "a",
        "paper" => "2611.1",
        "statement" => "Little worth",
        "chance" => 0.9,
        "worth" => 0.1,
        "serves" => [%{"goal" => "fast-answers", "by" => "little", "because" => "x"}],
        "state" => "to test",
        "tests" => ["paper-a"]
      },
      %{
        "name" => "b",
        "paper" => "2611.1",
        "statement" => "Much worth",
        "quote" => "it was <i>half</i>",
        "quote_checked" => true,
        "chance" => 0.4,
        "worth" => 1.0,
        "serves" => [%{"goal" => "fast-answers", "by" => "much", "because" => "reading is most of it"}],
        "state" => "to test",
        "tests" => ["paper-b", "gone"]
      },
      %{
        "name" => "c",
        "paper" => "2611.1",
        "statement" => "Thinks less",
        "needs" => "a setting for thinking",
        "state" => "not testable here"
      },
      %{
        "name" => "d",
        "paper" => "2611.1",
        "statement" => "Needs training",
        "quote" => "not looked up",
        "state" => "not testable here"
      },
      %{"name" => "e", "paper" => "nowhere", "statement" => "Of no paper", "state" => "to test"}
    ],
    "tests" => [
      %{
        "name" => "paper-a",
        "part" => "reader",
        "change" => "say less",
        "chance" => 0.9,
        "hours" => 7,
        "state" => "waiting"
      },
      %{
        "name" => "paper-b",
        "part" => "reader",
        "change" => "read half",
        "chance" => 0.4,
        "hours" => 7,
        "state" => "waiting"
      }
    ]
  }

  test "papers: what is worth most stands first, and what strangers wrote is text", %{dir: dir} do
    assert page(dir, :papers) =~ "No paper has been read yet."
    at = Path.join(dir, "research/research")
    File.mkdir_p!(at)
    File.write!(Path.join(at, "hopper.json"), JSON.encode!(@hopper))
    html = page(dir, :papers)

    assert html =~
             ~r/To be tried here.*Much worth.*Little worth.*Could be tried if.*Thinks less.*a setting for thinking.*nothing to try here: 1.*Needs training/

    assert html =~ ~r/100 %.*of the goals' weight.*7 h/
    assert html =~ "read half"
    assert html =~ "Shorter &lt;b&gt;Wins&lt;/b&gt;"
    assert html =~ "it was &lt;i&gt;half&lt;/i&gt;"
    assert html =~ ~s(href="https://arxiv.org/abs/2611.1")
    assert html =~ "Found and not read: 1"
    for bad <- ["<b>Wins", "javascript:", "not looked up", "Of no paper"], do: refute(html =~ bad)
    File.write!(Path.join(at, "hopper.json"), "[")
    assert page(dir, :papers) =~ "could not be read: it is not whole JSON"
  end

  test "with nothing there it says how to ask", %{dir: dir} do
    assert page(dir) =~ "has written no status here yet"
    assert page(dir) =~ "morphogen ask"
    assert page(dir, :map) =~ ~r/<h1>Morphogen's lab<\/h1> <p>The lab shows what a system is made of.*How to start/
    write(dir, [])
    assert page(dir) =~ "Nothing is asked."
    assert page(dir) =~ "morphogen ask"
    assert page(dir, :predictions) =~ "No prediction is settled yet."
    assert page(dir, :bench) =~ "The bench is free"
  end

  test "each state is told in words", %{dir: dir} do
    in_trial =
      Map.merge(@proposed, %{"registered" => %{"at" => "2026-12-24T10:00:00Z"}, "started" => "2026-12-24T10:30:00Z"})

    done = Map.merge(@proposed, %{"result" => Map.put(@held, "put_in", "shorter"), "pr" => "https://forge/pr/1"})

    write(dir, [
      question("asked"),
      question("proposed", @proposed),
      question("trial", in_trial),
      question("half", Map.merge(@proposed, %{"result" => @held})),
      question("half-again", %{"again_of" => "half", "started" => "2026-12-24T11:00:00Z"}),
      question("open", done),
      question(
        "merged",
        Map.merge(done, %{
          "merged" => true,
          "live" => %{
            "result" => "helped",
            "gain" => 2,
            "from" => 1,
            "to" => 3,
            "after" => %{"cases" => 12, "mean" => 4.5}
          }
        })
      ),
      question("fresh", Map.merge(done, %{"merged" => true})),
      question(
        "back",
        Map.merge(done, %{
          "merged" => true,
          "live" => %{"result" => "worse", "taken_out" => true},
          "live_pr" => "https://forge/pr/9",
          "live_pr_open" => true
        })
      ),
      question("no", Map.merge(done, %{"closed" => true})),
      question("found", %{
        "result" => %{"answers" => %{"a" => %{"result" => "fails"}}},
        "pr" => "https://forge/pr/3",
        "merged" => true
      }),
      question("nothing", %{
        "result" => %{"answers" => %{"a" => %{"result" => "undecided"}}},
        "of" => "component:default/model-server"
      })
    ])

    of = &of(dir, &1)
    assert of.("asked") =~ "Asked. No change is proposed yet."
    assert of.("asked") =~ "2026-12-24 09:00 UTC (3 hours ago)"
    assert of.("asked") =~ "<p>220 s</p>"
    assert of.("proposed") =~ "Its trial has not started."
    assert of.("proposed") =~ "<b>40 %</b> <small>chance given beforehand, by claude</small>"
    assert of.("trial") =~ "In trial: no result yet."
    assert of.("trial") =~ "Started 2026-12-24 10:30 UTC (90 minutes ago)."
    assert of.("half") =~ "It is being tried once more."
    assert of.("half") =~ "Started for the second time 2026-12-24 11:00"
    assert of.("half") =~ "gain 5.5<span> (95 % interval 4 to 7;"
    assert of.("open") =~ ~s(<a href="https://forge/pr/1" rel="noreferrer">The pull request</a>)
    assert of.("merged") =~ "Merged. It helped in use."
    assert of.("merged") =~ "After: 12 cases, mean 4.5."
    assert of.("fresh") =~ "Not judged in use yet."
    assert of.("back") =~ ~s(Waits for your yes or no. <a href="https://forge/pr/9")
    assert of.("back") =~ "takes the change out"
    assert of.("no") =~ "closed without a merge"
    assert of.("found") =~ "with no change"
    assert of.("found") =~ "did not hold"
    assert of.("nowhere") =~ "There is no question of that name."

    html = page(dir)
    refute html =~ "Why is half-again slow?"
    bench = page(dir, :bench)
    assert bench =~ "On the bench · Reader" and bench =~ ~s(aria-current="step">First trial</li>)
    assert bench =~ "Why is open slow?" and bench =~ "2 in trial"
    changes = page(dir, :changes)
    assert changes =~ "Why is half slow?" and changes =~ "Why is merged slow?" and changes =~ "fewer words"
    refute changes =~ "Why is trial slow?" or changes =~ "Why is found slow?"

    [_, waiting, under_way, merged, finished] =
      html |> String.split("<main") |> List.last() |> String.split("<h2>") |> Enum.take(5)

    assert waiting =~ "Waiting for your yes" and waiting =~ "Why is open" and waiting =~ "Why is back"
    assert under_way =~ "Under way" and under_way =~ "Why is trial"
    assert merged =~ "Why is fresh" and finished =~ "Why is no" and finished =~ "Why is nothing"
    assert finished =~ "Model server" and not (html =~ "component:default")
  end

  test "the second trial, the last step and the predictions", %{dir: dir} do
    scores = %{
      "settled" => 4,
      "held" => 1,
      "said" => 0.55,
      "brier" => 0.31,
      "bands" => %{"0.4-0.6" => %{"settled" => 4, "held" => 1}}
    }

    write(
      dir,
      [
        question("a", Map.put(@proposed, "result", @held)),
        question("a-again", %{
          "again_of" => "a",
          "result" => %{"unsound" => "too noisy", "answers" => %{"shorter" => %{"result" => "undecided"}}}
        })
      ],
      %{"scores" => scores, "said" => "a: its trial runs"}
    )

    html = of(dir, "a")
    assert html =~ "Second trial, by itself"
    assert html =~ "It says nothing: too noisy."
    assert html =~ "not settled"
    assert page(dir, :bench) =~ "<q>a: its trial runs</q>"
    html = page(dir, :predictions)
    assert html =~ "<dt>4</dt>" and html =~ "55 %" and html =~ "0.31"
    assert html =~ "<td>0.4-0.6</td><td>4</td><td>1</td>"
  end

  test "a change is told with the gain of its second trial, not the flattered first", %{dir: dir} do
    again = %{"answers" => %{"shorter" => %{"result" => "holds", "gain" => 3.5, "from" => 2.0, "to" => 5.0}}}

    write(dir, [
      question("a", Map.put(@proposed, "result", Map.put(@held, "put_in", "shorter"))),
      question("a-again", %{"again_of" => "a", "result" => again})
    ])

    assert page(dir, :changes) =~ "gain 3.5"
    assert page(dir, :changes) =~ "Measured: seconds."
    refute page(dir, :changes) =~ "gain 5.5"
  end

  test "words are escaped, and only an https address is a link", %{dir: dir} do
    evil = "<script>alert(1)</script>\"'"

    write(
      dir,
      [
        question("x", %{
          "question" => evil,
          "asked" => %{"at" => evil, "because" => evil},
          "of" => evil,
          "answers" => [%{"name" => evil, "says" => evil, "p" => 0.1, "by" => evil}],
          "pr" => "javascript:alert(1)",
          "result" => %{"unsound" => evil, "answers" => %{evil => %{"result" => evil, "why" => evil}}}
        })
      ],
      %{"said" => evil, "written" => evil}
    )

    for html <- [page(dir), page(dir, :bench), page(dir, :changes), of(dir, "x")] do
      refute html =~ "<script"
      refute html =~ ~s(href="javascript) or html =~ ~s(href="http)
      assert html =~ "&lt;script&gt;"
    end

    assert of(dir, "x") =~ "javascript:alert(1)"
  end

  test "a file that is broken, half written or of another form does not fail the page", %{dir: dir} do
    path = Path.join(dir, "status.json")

    for {text, says} <- [
          {~s({"version": 1, "questions": [), "not whole JSON"},
          {<<255, 254, 0>>, "not whole JSON"},
          {~s([1]), "another version"},
          {~s({"version": 2}), "another version"},
          {String.duplicate(" ", 8_000_001), "over 8000000 bytes"}
        ] do
      File.write!(path, text)
      assert page(dir) =~ says
    end

    File.rm!(path)
    File.mkdir!(path)
    assert page(dir) =~ "it is not a file"
    File.rmdir!(path)
    assert page(Path.join(dir, "nowhere")) =~ "no status here yet"

    write(
      dir,
      [7, %{}, question("bad", %{"answers" => 3, "asked" => [], "result" => "x", "live" => 4}), question("good")],
      %{"scores" => [1], "said" => %{}}
    )

    assert page(dir) =~ "Why is good slow?"
    assert page(dir) =~ "Why is bad slow?"

    write(dir, [question("odd", %{"result" => %{"answers" => %{"a" => %{"result" => %{}}}}}), question("good")])
    assert page(dir) =~ "Why is good slow?"
  end

  defp part(name, more \\ %{}),
    do: Map.merge(%{"id" => "c:" <> name, "name" => name, "kind" => "Component", "parent" => "s:all"}, more)

  defp write_map(dir, parts, links, more \\ %{}) do
    links = for {from, to, kind} <- links, do: %{"from" => "c:" <> from, "to" => "c:" <> to, "kind" => kind}
    all = %{"id" => "s:all", "name" => "all", "kind" => "System"}

    map = %{
      "version" => 1,
      "commit" => "abcdef0123",
      "system" => %{"name" => "all"},
      "parts" => [all | parts],
      "links" => links
    }

    File.write!(Path.join(dir, "map.json"), JSON.encode!(Map.merge(map, more)))
  end

  # what the page gives the map to draw
  defp drawn(html) do
    [_, data] = Regex.run(~r/data-map="([^"]*)"/, html)

    data
    |> String.replace("&quot;", ~s("))
    |> String.replace("&lt;", "<")
    |> String.replace("&#39;", "'")
    |> String.replace("&amp;", "&")
    |> JSON.decode!()
  end

  test "the map: a part's page, what may change in it, and what stops with it", %{dir: dir} do
    assert page(dir, :map) =~ "has written no map here yet"

    may = %{
      "name" => "steps",
      "file" => "s.json",
      "value" => 6,
      "range" => [2, 10],
      "choices" => nil,
      "why" => "ten was <slower>"
    }

    whole = %{"file" => "words.md"}

    write_map(
      dir,
      [
        part("helper"),
        part("helper-reader", %{
          "parent" => "c:helper",
          "about" => "looks things up",
          "may_change" => [may, whole],
          "trial" => true
        }),
        part("gateway"),
        part("model"),
        part("memory"),
        part("lone")
      ],
      [
        {"helper-reader", "gateway", "needs"},
        {"gateway", "model", "needs"},
        {"helper", "memory", "uses"},
        {"helper", "nowhere", "needs"}
      ]
    )

    write(dir, [question("q", %{"of" => "c:helper-reader"})])
    map = page(dir, :map)
    assert %{"layout" => "placed", "notes" => [%{"text" => "Linked to nothing on the map"}]} = drawn(map)
    assert map =~ "at abcdef0" and map =~ ~s(href="/map/c%3Ahelper-reader")

    reader = page(dir, :map, %{"part" => "c:helper-reader"})
    assert reader =~ "looks things up" and reader =~ "Why is q slow?"
    assert reader =~ "2 to 10" and reader =~ ~s(<circle cx="50") and reader =~ "ten was &lt;slower&gt;"
    assert reader =~ ~s(data-selected="c:helper-reader")
    # its own link alone is lit, not the other one of what holds it
    of = fn id -> Enum.count(drawn(reader)["links"], &(id in &1["of"])) end
    assert {of.("c:helper-reader"), of.("c:helper")} == {1, 2}
    # its settings are told on the map too
    about = fn html -> for p <- drawn(html)["parts"], into: %{}, do: {p["title"], p["about"]} end
    assert about.(map)["Reader"] == "2 settings"

    stops = page(dir, :map, %{"part" => "c:model", "show" => "stops"})

    marked = for p <- drawn(stops)["parts"], p["mark"] == "warn", do: p["title"]
    assert Enum.sort(marked) == ["Gateway", "Model", "Reader"]
    assert stops =~ "Stops with Model" and stops =~ ~s(href="/map/c%3Agateway?show=stops")
    tried = page(dir, :map, %{"show" => "tried"})
    assert about.(tried)["Reader"] == "1 question"

    # the other two ways to lay it out have all parts beside each other, and what holds one is linked to it
    web = page(dir, :map, %{"layout" => "web", "part" => "c:model"})
    assert %{"layout" => "web", "links" => links} = drawn(web)
    assert %{"from" => "c:helper", "to" => "c:helper-reader", "loose" => true} in links
    assert web =~ ~s(href="/map/c%3Agateway?layout=web") and web =~ ~s(href="/map/c%3Amodel?show=stops&amp;layout=web")
    settings = page(dir, :settings)
    assert settings =~ "Helper reader" or settings =~ ">Reader<"
    assert settings =~ "the whole file" and settings =~ "words.md"
  end

  test "the map: what is unsafe, told apart from what is not known", %{dir: dir} do
    found = fn kind, says, evidence -> %{"security" => [%{"kind" => kind, "says" => says, "evidence" => evidence}]} end

    write_map(
      dir,
      [
        part("mailer", found.("rule-of-two", "It has all three.", ["acts outside (<b>agent.md</b>)", 7])),
        part("helper", found.("rule-of-two-unknown", "Whether it has all three is not known.", [])),
        part("db", %{"security" => []}),
        part("old"),
        part("odd", %{"security" => [3, %{"kind" => 4}, %{"says" => "Something.", "evidence" => "x"}]})
      ],
      []
    )

    html = page(dir, :map, %{"show" => "unsafe", "part" => "c:mailer"})
    said = for p <- drawn(html)["parts"], into: %{}, do: {p["title"], {p["mark"], p["about"]}}
    assert said["Mailer"] == {"warn", "unsafe"} and said["Helper"] == {"on", "not known"}
    listed = page(dir, :map, %{"show" => "unsafe"})
    assert listed =~ ~r/<h3>Unsafe<\/h3>.*Mailer.*<h3>Not known<\/h3>.*Helper.*<h3>Others<\/h3>.*Db/
    assert {nil, _} = said["Db"]
    assert {nil, _} = said["Old"]
    assert html =~ "What is unsafe" and html =~ "It has all three."
    assert html =~ "acts outside (&lt;b&gt;agent.md&lt;/b&gt;)"
    # a part's finding is told whatever the map shows
    assert page(dir, :map, %{"part" => "c:helper"}) =~ "Whether it has all three is not known."
    refute page(dir, :map, %{"part" => "c:db"}) =~ "<h3>What is unsafe</h3>"
  end

  test "a map of any shape is drawn: circles, itself as its own part, nothing in it, and what is not of the form", %{
    dir: dir
  } do
    circle = [{"a", "b", "needs"}, {"b", "c", "needs"}, {"c", "a", "needs"}, {"a", "a", "uses"}]

    write_map(
      dir,
      [part("a", %{"parent" => "c:b"}), part("b", %{"parent" => "c:a"}), part("c"), part("d", %{"parent" => "c:d"})],
      circle
    )

    for show <- ["parts", "tried", "stops", "unsafe", "x"],
        layout <- ["placed", "web", "rings", "x"],
        do:
          assert(%{"parts" => [_ | _]} = drawn(page(dir, :map, %{"part" => "c:a", "show" => show, "layout" => layout})))

    write_map(dir, [], [])
    assert %{"parts" => []} = drawn(page(dir, :map))
    assert page(dir, :settings) =~ "allows no change yet"

    odd = [
      7,
      %{},
      part("e", %{"goals" => 3, "may_change" => [1, %{"file" => "f", "range" => ["a"], "value" => %{}}], "title" => 4})
    ]

    write_map(dir, odd, [], %{"links" => [1, %{"from" => 2}], "system" => []})
    assert page(dir, :map, %{"part" => "c:e"}) =~ "anything"
    write_map(dir, [], [], %{"error" => "no catalog"})
    assert page(dir, :map) =~ "could not be read: no catalog"
    # some hundred parts, each linked to the next ones
    many = for i <- 1..150, do: part("p#{i}")
    write_map(dir, many, for(i <- 1..140, j <- 1..3, do: {"p#{i}", "p#{i + j * 3}", "uses"}))
    {us, html} = :timer.tc(fn -> page(dir, :map) end)
    assert html =~ "P150" and us < 5_000_000
  end

  test "what runs is shown as it is now, without the reason of a failure", %{dir: dir} do
    alias Morphogen.{Cell, Observe, Placement, Proxy, TestRemote}
    n = System.unique_integer([:positive])
    {cell, store} = {"page cell #{n}", "page store #{n}"}
    {:ok, remote} = TestRemote.start()
    {:ok, _} = Cell.start(cell, Morphogen.TestCell, 0)
    spec = %{intent: "a <b>store</b>", kpis: %{}, role: :health_check, probe_every_ms: 20, endpoint: %{remote: remote}}
    {:ok, _} = Proxy.start({:proxy, store}, Morphogen.TestTemplate, spec)
    on_exit(fn -> Enum.each([cell, {:proxy, store}], &Placement.stop/1) end)

    shown = fn -> dir |> Page.html(DateTime.utc_now(), :running) |> String.replace(~r/\s+/, " ") end
    row = fn state -> ~r/<td>#{store}<\/td> <td><b class="is \w+">#{state}</ end
    Morphogen.TestHelpers.eventually(fn -> shown.() =~ row.("running") end)
    assert shown.() =~ "echo a request back"
    assert shown.() =~ "a &lt;b&gt;store"
    assert shown.() =~ "<b>#{cell}</b> started"

    TestRemote.set_healthy(remote, false)
    Morphogen.TestHelpers.eventually(fn -> shown.() =~ row.("down") end)
    refute shown.() =~ "unhealthy"

    # requests do not push out what changed
    Observe.take(for _ <- 1..300, do: %{"kind" => "span", "name" => "x"})
    assert shown.() =~ "<b>#{store}</b> is down"
  end

  describe "served" do
    defp serve(dir, more) do
      port = 20_000 + rem(System.unique_integer([:positive]), 20_000)
      start_supervised!(Page.child_spec([port: port, dir: dir] ++ more))
      "http://127.0.0.1:#{port}"
    end

    defp get(url, headers \\ [], method \\ :get) do
      headers = for {k, v} <- headers, do: {String.to_charlist(k), String.to_charlist(v)}

      request =
        if method == :get,
          do: {String.to_charlist(url), headers},
          else: {String.to_charlist(url), headers, ~c"text/plain", "x"}

      {:ok, {{_, code, _}, got, body}} = :httpc.request(method, request, [], body_format: :binary)
      {code, Map.new(got, fn {k, v} -> {to_string(k), to_string(v)} end), body}
    end

    test "it shows and changes nothing, to this machine alone without a password", %{dir: dir} do
      url = serve(dir, [])
      assert {200, headers, body} = get(url <> "/")
      assert body =~ "morphogen ask"
      assert headers["content-security-policy"] =~ "default-src 'none'"
      assert headers["content-type"] =~ "text/html"
      assert {200, _, "ok"} = get(url <> "/health")
      assert {404, _, _} = get(url <> "/status.json")
      assert {200, _, css} = get(url <> "/assets/lab.css")
      assert css =~ "--color-background-primary"
      assert {404, _, _} = get(url <> "/assets/lab.exs")

      for path <- ["/questions", "/changes", "/predictions", "/map", "/running", "/settings"],
          do: assert({200, _, _} = get(url <> path))

      assert {405, _, _} = get(url <> "/", [], :post)
      assert {403, _, _} = get(url <> "/", [{"host", "other.example"}])
      assert {403, _, _} = get(url <> "/assets/lab.css", [{"host", "other.example"}])
      assert File.ls!(dir) == []
    end

    test "an unknown address has a way back", %{dir: dir} do
      {status, _, body} = get(serve(dir, []) <> "/nope")
      assert status == 404
      assert body =~ "There is no page at this address" and body =~ ~s(<a href="/">)
    end

    test "with a password, it is asked for", %{dir: dir} do
      url = serve(dir, password: fn -> "a password of enough length" end)
      basic = &[{"authorization", "Basic " <> Base.encode64("me:" <> &1)}]
      assert {401, %{"www-authenticate" => "Basic" <> _}, _} = get(url <> "/")
      assert {401, _, _} = get(url <> "/", basic.("wrong"))
      assert {401, _, _} = get(url <> "/map")
      assert {401, _, _} = get(url <> "/assets/lab.js")
      assert {200, _, _} = get(url <> "/", basic.("a password of enough length"))
      assert {200, _, "ok"} = get(url <> "/health")
    end

    test "it does not listen beyond this machine without a password", %{dir: dir} do
      assert_raise ArgumentError, ~r/password is needed/, fn ->
        Page.child_spec(port: 1, dir: dir, bind: {0, 0, 0, 0})
      end

      assert_raise ArgumentError, ~r/shorter/, fn -> Page.child_spec(port: 1, dir: dir, password: "short") end
      assert_raise ArgumentError, ~r/dir:/, fn -> Page.child_spec(port: 1) end

      spec = Page.child_spec(port: 1, dir: dir, password: "a password of enough length", bind: {0, 0, 0, 0})
      refute inspect(spec) =~ "enough length"
    end
  end

  test "options: each part and role that has options, and where each stands", %{dir: dir} do
    assert page(dir, :options) =~ "has written no map here yet"

    option = %{
      "name" => "other-server",
      "about" => "<script>alert(1)</script>",
      "url" => "https://example.org/other",
      "licence" => "MIT",
      "version" => "v2",
      "date" => "2026-12-01",
      "stands" => "turned down",
      "evidence" => [
        %{"says" => "it did not hold", "url" => nil},
        %{"says" => "stated: fast", "url" => "http://example.org/fast"},
        %{"says" => "bad link", "url" => "javascript:alert(1)"}
      ]
    }

    steps = %{"name" => "steps", "file" => "s.json", "value" => 6, "range" => [2, 10]}
    role = %{"id" => "c:memory", "name" => "memory", "about" => "keeps", "options" => [%{option | "url" => "data:x"}]}

    write_map(
      dir,
      [
        part("embedder", %{"options" => [option], "about" => "vectors"}),
        part("reader", %{"may_change" => [steps]}),
        part("lone")
      ],
      [],
      %{"roles" => [role, 7, %{}]}
    )

    html = page(dir, :options)
    assert html =~ ~s(<a href="https://example.org/other" rel="noreferrer">other-server</a>)
    assert html =~ ~s(href="http://example.org/fast")
    # what the source says is folded away, and what was found is not
    [found, source] = html |> String.split("<details") |> Enum.take(2)
    assert found =~ "it did not hold" and source =~ "fast" and not (source =~ "stated:")
    refute html =~ ~s(href="javascript) or html =~ ~s(href="data) or html =~ "<script>alert"
    assert html =~ "turned down" and html =~ "v2, 2026-12-01" and html =~ "bad link"
    assert html =~ "Memory <small" and html =~ ~s(href="/settings")
    # what has no options is not repeated here
    refute html =~ "Lone" or html =~ "2 to 10"
  end
end
