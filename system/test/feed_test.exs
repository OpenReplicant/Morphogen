defmodule Morphogen.FeedTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.Messages.{Endpoint, Feed}

  setup do
    {:ok, _} = Application.ensure_all_started(:morphogen)
    :ok
  end

  # what a cell does: the hooks are made, and the loop runs, in its own process
  defp cell(opts, event, trail \\ false) do
    Task.async(fn ->
      hooks = Feed.hooks("c", opts)
      answer = Cascode.Hooks.guard(hooks, "PreToolUse", event)
      send(hooks |> hd() |> elem(1), {:cascode, %{"event" => "SessionEnd", "run" => 1, "reason" => "done"}})
      # the relay ends with its cell; give it the time to pass that on
      if trail, do: eventually(fn -> Enum.any?(Feed.after_event(0)["events"], &(&1["event"] == "SessionEnd")) end)
      answer
    end)
  end

  defp asking, do: eventually(fn -> List.first(Feed.after_event(nil)["asking"]) end)
  defp note(text \\ "x"), do: %{"run" => 1, "tool" => "note", "arguments" => %{"text" => text}}

  test "a watcher gets what happened after the number it has, as it happens, with long texts cut" do
    %{"last" => last, "events" => []} = Feed.after_event(nil)
    waiting = Task.async(fn -> Feed.after_event(last, 2_000) end)
    eventually(fn -> map_size(:sys.get_state(Feed).waiting) == 1 end)
    assert :ok = Task.await(cell([], note(String.duplicate("é", 2_000)), true))

    assert %{"events" => [%{"event" => "PreToolUse", "cell" => "c", "id" => id} = first], "last" => id} =
             Task.await(waiting)

    assert String.length(first["arguments"]) < 620
    assert [%{"event" => "SessionEnd", "reason" => "done"}] = Feed.after_event(id)["events"]
    assert %{"events" => []} = Feed.after_event(Feed.after_event(nil)["last"], 20)

    # the reply as it is written comes whole, and once: the newest holds what the ones before it did
    %{"last" => last} = Feed.after_event(nil)
    long = String.duplicate("a", 2_000)
    hooks = Feed.hooks("c", [])
    for text <- ["a", long], do: Cascode.Hooks.tell(hooks, "ModelText", %{"run" => 1, "text" => text})
    eventually(fn -> Feed.after_event(nil)["last"] == last + 2 end)
    assert [%{"event" => "ModelText", "text" => ^long, "run" => 1}] = Feed.after_event(last)["events"]
  end

  test "a named tool waits for a person, whose no reaches the model; another does not" do
    assert :ok = Task.await(cell([ask: ["other"]], note()))

    for {yes, why, answer} <- [{true, nil, :ok}, {false, "not now", {:block, "not now"}}] do
      run = cell([ask: ["note"]], note())
      assert %{"tool" => "note", "event" => "AskedPerson", "id" => id} = asking()
      assert :ok = Feed.answer(id, yes, why)
      assert Task.await(run) == answer
      assert {:error, _} = Feed.answer(id, true)
      assert Enum.any?(Feed.after_event(id)["events"], &match?(%{"event" => "PersonAnswered", "yes" => ^yes}, &1))
    end
  end

  test "a tool of the catalog is known by its own name" do
    run = cell([ask: ["mail"]], %{"run" => 1, "tool" => "use_tool", "arguments" => %{"name" => "mail"}})
    Feed.answer(asking()["id"], true)
    assert Task.await(run) == :ok
  end

  test "no answer, an ended run and a feed that is gone are all a no, and nothing is left waiting" do
    assert {:block, "nobody answered" <> _} = Task.await(cell([ask: ["note"], wait: 10], note()))

    {:ok, pid} = Task.start(fn -> Cascode.Hooks.guard(Feed.hooks("c", ask: ["note"]), "PreToolUse", note()) end)
    asking()
    Process.exit(pid, :kill)
    eventually(fn -> Feed.after_event(nil)["asking"] == [] end)

    run = cell([ask: ["note"]], note())
    asking()
    %{"last" => last} = Feed.after_event(nil)
    ExUnit.CaptureLog.capture_log(fn -> kill_and_wait(Feed) end)
    assert {:block, "a hook crashed"} = Task.await(run)
    assert Feed.after_event(nil)["last"] > last
  end

  test "over HTTP, with the token only" do
    port = free_port()
    token = "a-token-of-some-length"
    opts = [port: port, token: token, triage: "t", assistant: "a", classes: ["x"], default_class: "x"]
    Application.put_env(:morphogen, :messages, opts)
    on_exit(fn -> Application.put_env(:morphogen, :messages, nil) end)
    start_supervised!(Endpoint.child_spec(opts))

    post = fn path, body, token ->
      headers = [{~c"authorization", ~c"Bearer #{token}"}]
      request = {~c"http://127.0.0.1:#{port}#{path}", headers, ~c"application/json", JSON.encode!(body)}
      {:ok, {{_, code, _}, _, body}} = :httpc.request(:post, request, [], body_format: :binary)
      {code, JSON.decode!(body)}
    end

    assert {401, _} = post.("/events", %{}, "wrong")
    assert {401, _} = post.("/answers", %{"asked" => 1, "yes" => true}, "wrong")
    assert {200, %{"last" => last, "classes" => ["x"]}} = post.("/events", %{}, token)
    run = cell([ask: ["note"]], note())
    assert {200, %{"events" => [_ | _]}} = post.("/events", %{"after" => last}, token)
    assert {200, _} = post.("/answers", %{"asked" => asking()["id"], "yes" => false}, token)
    assert {:block, "the person said no" <> _} = Task.await(run)
    assert {404, _} = post.("/answers", %{"asked" => 1, "yes" => true}, token)
    for body <- [%{"after" => "x"}, []], do: assert({400, _} = post.("/events", body, token))
    assert {400, _} = post.("/answers", %{"asked" => 1}, token)
  end
end
