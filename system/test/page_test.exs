defmodule Morphogen.PageTest do
  @moduledoc "The page of the questions (`Morphogen.Page`), from status files made up for each state."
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

  defp page(dir), do: Page.html(dir, @now)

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

  test "with nothing there it says how to ask", %{dir: dir} do
    assert page(dir) =~ "has written no status here yet"
    assert page(dir) =~ "morphogen ask"
    write(dir, [])
    assert page(dir) =~ "Nothing is asked."
    assert page(dir) =~ "morphogen ask"
    assert page(dir) =~ "No prediction is settled yet."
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
      })
    ])

    html = page(dir)
    of = fn name -> Enum.find(String.split(html, "<article>"), &(&1 =~ "Why is #{name} slow?")) end

    assert of.("asked") =~ "Asked. No change is proposed yet."
    assert of.("asked") =~ "2026-12-24 09:00 (3 hours ago)"
    assert of.("asked") =~ "because: 220 s"
    assert of.("proposed") =~ "Its trial has not started."
    assert of.("proposed") =~ "Chance given beforehand: 40 %, by claude."
    assert of.("trial") =~ "In trial: no result yet."
    assert of.("trial") =~ "Started 2026-12-24 10:30 (90 minutes ago)."
    assert of.("half") =~ "It is being tried once more."
    assert of.("half") =~ "Started for the second time 2026-12-24 11:00"
    assert of.("half") =~ "gain 5.5 (95 % interval 4.0 to 7.0)"
    refute html =~ "Why is half-again slow?"
    assert of.("open") =~ ~s(<a href="https://forge/pr/1" rel="noreferrer">the pull request</a>)
    assert of.("merged") =~ "Merged. It helped in use."
    assert of.("merged") =~ "After: 12 cases, mean 4.5."
    assert of.("fresh") =~ "Not judged in use yet."
    assert of.("back") =~ "Waits for your yes or no: <a href=\"https://forge/pr/9\""
    assert of.("back") =~ "takes the change out"
    assert of.("no") =~ "closed without a merge"
    assert of.("found") =~ "with no change"
    assert of.("found") =~ "did not hold"

    [_, waiting, under_way, merged, finished] = String.split(html, "<h2>") |> Enum.take(5)
    assert waiting =~ "Waiting for your yes" and waiting =~ "Why is open" and waiting =~ "Why is back"
    assert under_way =~ "Under way" and under_way =~ "Why is trial"
    assert merged =~ "Why is fresh" and finished =~ "Why is no"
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

    html = page(dir)
    assert html =~ "Second trial, by itself"
    assert html =~ "It says nothing: too noisy."
    assert html =~ "not settled"
    assert html =~ "<q>a: its trial runs</q>"
    assert html =~ "then settled: 4. Of those held: 1." and html =~ "55 %" and html =~ "0.31"
    assert html =~ "<td>0.4-0.6</td><td>4</td><td>1</td>"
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

    html = page(dir)
    refute html =~ "<script"
    refute html =~ "href="
    assert html =~ "&lt;script&gt;"
    assert html =~ "javascript:alert(1)"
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
      assert {405, _, _} = get(url <> "/", [], :post)
      assert {403, _, _} = get(url <> "/", [{"host", "other.example"}])
      assert File.ls!(dir) == []
    end

    test "with a password, it is asked for", %{dir: dir} do
      url = serve(dir, password: fn -> "a password of enough length" end)
      basic = &[{"authorization", "Basic " <> Base.encode64("me:" <> &1)}]
      assert {401, %{"www-authenticate" => "Basic" <> _}, _} = get(url <> "/")
      assert {401, _, _} = get(url <> "/", basic.("wrong"))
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
end
