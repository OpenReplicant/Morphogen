defmodule Morphogen.MessagesTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Cascode.Ledger
  alias Morphogen.{Messages, Placement}

  defmodule Answers do
    # a tier that does what its options say, and keeps what it was asked
    @behaviour Cascode.Tier
    def init({test, fun}, _taught), do: {:ok, {test, fun}}

    def decide(input, {test, fun}) do
      send(test, {:asked, input})
      fun.(input)
    end
  end

  @classes ["quick answer", "coding"]

  # a tier at work until it is interrupted, as a run of System 2 is
  defp work(test, cell) do
    send(test, {:working, cell})
    receive(do: ({:cascode, :interrupt} -> {:abstain, %{"reason" => "interrupted"}}))
  end

  @token "a-token-of-some-length"
  @took %{"cost" => 0.25, "steps" => 2, "tokens" => 10, "ms" => 5}

  setup do
    dir = Path.join(System.tmp_dir!(), "morphogen-messages-#{System.unique_integer([:positive])}")
    test = self()

    triage = fn
      %{"text" => "fix " <> _} -> {:answer, "coding", 0.9, @took}
      %{"text" => "long to sort"} -> work(test, "triage")
      %{"text" => "odd"} -> {:answer, "no such class", 0.9, @took}
      _ -> {:abstain, Map.put(@took, "reason", "unsure")}
    end

    assistant = fn
      %{"text" => "long"} ->
        work(test, "assistant")

      %{"text" => "die"} ->
        exit(:kill)

      %{"text" => "fix nothing"} ->
        {:abstain, Map.merge(@took, %{"reason" => "out of steps", "model" => "m"})}

      %{"text" => t} ->
        {:answer, "reply", nil, Map.merge(@took, %{"text" => "did #{t}", "model" => "m", "profile" => "p"})}
    end

    cell = fn name, tiers ->
      opts = fn -> [ledger_path: Path.join(dir, name <> ".jsonl"), tiers: tiers] end
      {name, %{intent: name, kpis: %{}}, opts}
    end

    port = free_port()
    config = Path.join(dir, "system.exs")
    File.mkdir_p!(dir)
    # the file an operator writes, for what can be written in one; the cells' tiers here hold this test's functions
    File.write!(config, """
    import Config
    config :morphogen,
      proxies: [{"gone", Morphogen.Proxy.Templates.HTTP, %{intent: "x", kpis: %{}, endpoint: %{url: "http://127.0.0.1:1"}}}],
      messages: [port: #{port}, token: "#{@token}", triage: "triage", assistant: "assistant",
        classes: #{inspect(@classes)}, default_class: "quick answer"]
    """)

    cells = [
      cell.("triage", [{Cascode.Tier.ExactCache, []}, {Answers, {test, triage}}]),
      cell.("assistant", [{Answers, {test, assistant}}])
    ]

    restart(fn ->
      Application.put_env(:morphogen, :cells, cells)
      System.put_env("MORPHOGEN_CONFIG", config)
    end)

    on_exit(fn ->
      restart(fn ->
        System.delete_env("MORPHOGEN_CONFIG")
        for {k, v} <- [cells: [], proxies: [], messages: nil], do: Application.put_env(:morphogen, k, v)
      end)

      File.rm_rf!(dir)
    end)

    %{dir: dir, url: "http://127.0.0.1:#{port}", opts: Application.get_env(:morphogen, :messages)}
  end

  defp restart(between) do
    ExUnit.CaptureLog.capture_log(fn -> :ok = Application.stop(:morphogen) end)
    between.()
    :ok = Application.start(:morphogen)
  end

  defp post(ctx, path, body, headers \\ [{~c"authorization", ~c"Bearer #{@token}"}], type \\ ~c"application/json") do
    body = if is_binary(body), do: body, else: JSON.encode!(body)
    request = {to_charlist(ctx.url <> path), headers, type, body}
    {:ok, {{_, code, _}, _, body}} = :httpc.request(:post, request, [], body_format: :binary)
    {code, JSON.decode!(body)}
  end

  defp entries(ctx, cell, kind) do
    path = Path.join(ctx.dir, cell <> ".jsonl")
    for %{"entry" => %{"kind" => ^kind} = e} <- Ledger.read(path), do: e
  end

  test "the configured parts run, and a message goes through both cells and leaves one outcome", ctx do
    assert Placement.whereis({:proxy, "gone"})
    assert {200, reply} = post(ctx, "/messages", %{"text" => "fix the build"})
    assert %{"reply" => "did fix the build", "class" => "coding", "chosen_by" => "answers"} = reply
    assert_receive {:asked, %{"text" => "fix the build", "private" => true} = first}
    refute Map.has_key?(first, "class")
    assert_receive {:asked, %{"text" => "fix the build", "class" => "coding", "private" => true}}

    assert [%{"decision" => seq, "outcome" => outcome}] = entries(ctx, "assistant", "outcome")
    assert seq == reply["message"]
    assert %{"class" => "coding", "profile" => "p", "model" => "m", "cost" => 0.5, "result" => "answered"} = outcome
    assert is_integer(outcome["ms"]) and outcome["triage"] == reply["triage"]
    assert entries(ctx, "triage", "taught") == []
  end

  test "the default class when triage abstains or names none of ours; no answer is said and recorded", ctx do
    for text <- ["hello", "odd"],
        do: assert(%{"class" => "quick answer", "chosen_by" => "default"} = Messages.take(ctx.opts, text))

    assert %{"result" => "no answer", "reason" => "out of steps"} = reply = Messages.take(ctx.opts, "fix nothing")
    refute Map.has_key?(reply, "reply")
    assert %{"outcome" => %{"result" => "no answer"}} = List.last(entries(ctx, "assistant", "outcome"))
  end

  test "a correction is gold for the same message, and costs nothing the next time", ctx do
    {200, %{"triage" => seq}} = post(ctx, "/messages", %{"text" => "hello"})
    assert {200, %{}} = post(ctx, "/corrections", %{"triage" => seq, "class" => "coding"})
    assert [%{"source" => "person", "answer" => %{"action" => "coding"}}] = entries(ctx, "triage", "taught")
    assert [%{"decision" => ^seq, "outcome" => %{"result" => "corrected"}}] = entries(ctx, "triage", "outcome")

    assert {200, %{"class" => "coding", "chosen_by" => "exact_cache", "cost" => 0.25}} =
             post(ctx, "/messages", %{"text" => "hello"})

    assert {404, %{"message" => "no such class"}} = post(ctx, "/corrections", %{"triage" => seq, "class" => "x"})
    # an entry of the ledger that is not a decision
    assert {404, _} = post(ctx, "/corrections", %{"triage" => seq + 1, "class" => "coding"})
  end

  test "a person's word on a message goes in the assistant's ledger", ctx do
    {200, %{"message" => seq}} = post(ctx, "/messages", %{"text" => "hello"})
    assert {200, _} = post(ctx, "/results", %{"message" => seq, "good" => false, "note" => "too long"})

    assert %{"decision" => ^seq, "outcome" => %{"result" => "bad", "note" => "too long", "source" => "person"}} =
             List.last(entries(ctx, "assistant", "outcome"))

    assert {404, _} = post(ctx, "/results", %{"message" => 999, "good" => true})
  end

  test "earlier exchanges: triage sees the last, shortened; for the assistant the oldest go six at a time", ctx do
    earlier = for i <- 1..11, do: %{"text" => "q#{i}", "reply" => String.duplicate("é", 3000)}
    Messages.take(ctx.opts, "hello", earlier)
    assert_receive {:asked, %{"earlier" => [%{"text" => "q11", "reply" => reply}]}}
    assert String.length(reply) == 506
    assert_receive {:asked, %{"earlier" => [%{"text" => "q1"} | _] = all, "class" => _}}
    assert length(all) == 11

    Messages.take(ctx.opts, "hello", earlier ++ [%{"text" => "q12", "reply" => "a"}])
    assert_receive {:asked, %{"earlier" => [%{"text" => "q7"} | _] = six, "class" => _}}
    assert length(six) == 6
  end

  test "without a triage cell a message goes straight to the assistant, with the default class", ctx do
    opts = Keyword.delete(ctx.opts, :triage)

    assert %{"reply" => "did fix it", "class" => "quick answer", "chosen_by" => "default"} =
             Messages.take(opts, "fix it")

    assert_receive {:asked, %{"class" => "quick answer"}}
    refute_received {:asked, _}
    assert entries(ctx, "triage", "decision") == []
    assert Messages.interrupt(opts) == :ok
    assert {:error, :no_such_class} = Messages.correct(opts, 1, "coding")

    Application.put_env(:morphogen, :messages, opts)
    assert {200, %{"classes" => []}} = post(ctx, "/events", %{})
    assert {200, %{"reply" => "did fix it"}} = post(ctx, "/messages", %{"text" => "fix it"})
  end

  test "a message is interrupted in either cell, and the one behind it is taken; with none, nothing happens", ctx do
    assert {200, %{}} = post(ctx, "/interrupt", %{})

    for {text, cell} <- [{"long", "assistant"}, {"long to sort", "triage"}] do
      first = Task.async(fn -> post(ctx, "/messages", %{"text" => text}) end)
      assert_receive {:working, ^cell}
      next = Task.async(fn -> post(ctx, "/messages", %{"text" => "hello"}) end)
      assert {200, %{}} = post(ctx, "/interrupt", %{})
      assert {200, %{"reason" => "interrupted", "result" => "no answer"} = reply} = Task.await(first)
      refute Map.has_key?(reply, "reply")
      assert {200, %{"reply" => "did hello"}} = Task.await(next)
    end

    # one stopped before it was sorted never reached the assistant
    assert [_, _, _] = entries(ctx, "assistant", "outcome")
  end

  test "without the token, or with something else than JSON, nothing is taken", ctx do
    good = %{"text" => "hello"}
    assert {401, _} = post(ctx, "/messages", good, [])
    assert {401, _} = post(ctx, "/corrections", good, [{~c"authorization", ~c"Bearer wrong"}])
    bearer = [{~c"authorization", ~c"Bearer #{@token}"}]
    assert {415, _} = post(ctx, "/messages", good, bearer, ~c"text/plain")

    for body <- ["{", "[]", %{}, %{"text" => ""}, %{"text" => "x", "earlier" => [%{}]}],
        do: assert({400, _} = post(ctx, "/messages", body))

    assert {404, _} = post(ctx, "/nothing", good)
    refute_received {:asked, _}
  end

  test "a cell that dies on the way is a 503, and comes back; the log shows no option or message", ctx do
    log =
      ExUnit.CaptureLog.capture_log(fn ->
        assert {503, _} = post(ctx, "/messages", %{"text" => "die"})
        eventually(fn -> Placement.whereis("assistant") end)
        Process.sleep(50)
      end)

    assert log =~ "assistant"
    refute log =~ ~s("die")
    refute log =~ "ledger_path"
    refute log =~ @token
    assert {200, _} = post(ctx, "/messages", %{"text" => "hello"})
    {:ok, {{_, 200, _}, _, _}} = :httpc.request(to_charlist(ctx.url <> "/health"))
  end

  test "a part that cannot start stops the application, by name", ctx do
    ExUnit.CaptureLog.capture_log(fn ->
      File.write!(Path.join(ctx.dir, "assistant.jsonl"), "{}\n")
      Application.stop(:morphogen)
      assert {:error, {{:could_not_start, "assistant", _}, _}} = Application.start(:morphogen)
      File.rm!(Path.join(ctx.dir, "assistant.jsonl"))
      :ok = Application.start(:morphogen)
    end)
  end
end
