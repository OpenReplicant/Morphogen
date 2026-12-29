defmodule Morphogen.FlowTest do
  @moduledoc "A map that is the configuration (`Morphogen.Flow`), from a made-up graph to a made-up model."
  use ExUnit.Case, async: false
  import ExUnit.CaptureLog
  import Morphogen.TestHelpers
  alias Cascode.{Board, HTTP}
  alias Morphogen.{Flow, Placement}

  @rule %{
    "where" => [%{"as" => "i", "type" => "Invoice", "when" => %{"field" => "props.status", "eq" => "late"}}],
    "give" => %{"type" => "invoice.late", "data" => %{"text" => "late: {i.name}"}}
  }

  # a graph that has the changes that `graph` holds, and a model that tells the test what it was asked
  setup do
    {:ok, _} = Application.ensure_all_started(:morphogen)
    test = self()
    graph = start_supervised!({Agent, fn -> [] end})

    {_, port} =
      HTTP.serve(fn request, socket ->
        json = [{"content-type", "application/json"}]

        if request.path =~ "/api/changes" do
          after_ = Regex.run(~r/after=0-(\d+)/, request.path)
          after_ = if after_, do: after_ |> List.last() |> String.to_integer(), else: 0
          all = Agent.get(graph, & &1)
          send(test, {:read, after_, request.headers["authorization"]})
          new = Enum.drop(all, after_)
          if new == [], do: Process.sleep(50)
          HTTP.respond(socket, 200, json, JSON.encode!(%{"changes" => new, "cursor" => "0-#{length(all)}"}))
        else
          body = JSON.decode!(request.body)
          send(test, {:asked, body["model"], List.last(body["messages"])["content"]})

          answer = %{
            "choices" => [%{"message" => %{"role" => "assistant", "content" => "ok"}, "finish_reason" => "stop"}]
          }

          HTTP.respond(socket, 200, json, JSON.encode!(answer))
        end
      end)

    dir = Path.join(System.tmp_dir!(), "morphogen-flow-#{System.unique_integer([:positive])}")
    File.mkdir_p!(dir)
    name = "flow-#{System.unique_integer([:positive])}"
    file = Path.join(dir, name <> ".json")

    blocks = [
      %{
        "name" => "orders",
        "kind" => "graph",
        "to" => ["context"],
        "settings" => %{"url" => "http://127.0.0.1:#{port}", "wants" => [%{"what" => "node"}]}
      },
      %{
        "name" => "context",
        "kind" => "board",
        "to" => ["advice"],
        "settings" => %{"rules" => %{"late" => @rule}},
        "options" => %{"rules" => "any"}
      },
      %{
        "name" => "advice",
        "kind" => "model",
        "settings" => %{
          "gateway" => "http://127.0.0.1:#{port}/v1",
          "model" => "m/small",
          "local" => ["m"],
          "ledger" => Path.join(dir, "l.jsonl")
        },
        "options" => %{"model" => ["m/small", "m/large"]}
      }
    ]

    on_exit(fn ->
      Placement.stop({:flow, name})
      for b <- blocks, do: Placement.stop("#{name}/#{b["name"]}")
      :ets.match_delete(:morphogen_flow_book, {{:_, name, :_}, :_})
      :ets.delete(:morphogen_flow_book, {:flow, name})
      File.rm_rf!(dir)
    end)

    File.write!(file, JSON.encode!(%{"name" => name, "blocks" => blocks}))
    %{name: name, map: file, blocks: blocks, graph: graph, dir: dir}
  end

  defp started(ctx) do
    {:ok, _} = Flow.start(ctx.map)

    eventually(fn ->
      Enum.all?(Flow.read(ctx.name)["blocks"], &(&1["status"] == "up")) and Flow.read(ctx.name)["blocks"] != []
    end)
  end

  defp block(ctx, name), do: Enum.find(Flow.read(ctx.name)["blocks"], &(&1["name"] == name))
  defp pid(ctx, name), do: Placement.whereis("#{ctx.name}/#{name}")

  defp invoice(key, status),
    do: %{"nodes" => [%{"type" => "Invoice", "key" => key, "name" => key, "props" => %{"status" => status}}]}

  defp board(ctx), do: Placement.via("#{ctx.name}/context")

  test "what the map says runs, from the board's rule to the model, and it is counted", ctx do
    started(ctx)
    assert_receive {:read, _, nil}, 2_000
    :ok = Board.add(board(ctx), invoice("seven", "late"))
    assert_receive {:asked, "m/small", asked}, 3_000
    assert asked =~ "late: seven"
    eventually(fn -> block(ctx, "advice")["answered"] == 1 end)
    assert %{"seen" => 1, "ms" => ms} = block(ctx, "advice")
    assert is_integer(ms)
  end

  test "a change of the graph goes the whole way, and a graph's block that starts again goes on where it was", ctx do
    started(ctx)
    assert_receive {:read, _, _}, 2_000

    change = fn n, key ->
      data = %{"type" => "Invoice", "key" => key, "name" => key, "props" => %{"status" => "late"}}

      %{
        "cursor" => "0-#{n}",
        "what" => "node",
        "op" => "added",
        "id" => "id-#{n}",
        "at" => "2026-12-28T12:00:00Z",
        "board" => "main",
        "data" => data
      }
    end

    Agent.update(ctx.graph, &(&1 ++ [change.(1, "seven")]))
    assert_receive {:asked, _, asked}, 5_000
    assert asked =~ "late: seven"
    was = pid(ctx, "orders")
    eventually(fn -> Flow.kept({:cursor, ctx.name, "orders"}) == "0-1" end)
    Process.exit(was, :kill)
    Agent.update(ctx.graph, &(&1 ++ [change.(2, "eight")]))
    assert_receive {:asked, _, asked}, 5_000
    assert asked =~ "late: eight"
    refute_receive {:asked, _, _}, 200
  end

  test "a rule changes while the board runs, and what it holds stays", ctx do
    started(ctx)
    was = pid(ctx, "context")
    :ok = Board.add(board(ctx), invoice("seven", "paid"))
    other = put_in(@rule, ["where", Access.at(0), "when", "eq"], "lost")
    assert :ok = Flow.set(ctx.name, "context", "rules", %{"lost" => other})
    assert pid(ctx, "context") == was
    :ok = Board.add(board(ctx), invoice("seven", "late"))
    :ok = Board.add(board(ctx), invoice("seven", "lost"))
    assert_receive {:asked, _, asked}, 3_000
    assert asked =~ "late: seven"
    refute_receive {:asked, _, _}, 200
    assert block(ctx, "context")["running"]["rules"] == %{"lost" => other}
    # a board that fails comes back with the rules of now, not with those that it was first started with
    Process.exit(was, :kill)
    eventually(fn -> pid(ctx, "context") not in [nil, was] end)
    :ok = Board.add(board(ctx), invoice("eight", "lost"))
    assert_receive {:asked, _, asked}, 3_000
    assert asked =~ "late: eight"
  end

  test "another model starts that block again and no other, and the file has it, in its own order", ctx do
    started(ctx)
    {context, advice, order} = {pid(ctx, "context"), pid(ctx, "advice"), Regex.scan(~r/"(\w+)":/, File.read!(ctx.map))}
    assert :ok = Flow.set(ctx.name, "advice", "model", "m/large")
    assert pid(ctx, "context") == context
    assert pid(ctx, "advice") != advice
    :ok = Board.add(board(ctx), invoice("seven", "late"))
    assert_receive {:asked, "m/large", _}, 3_000
    text = File.read!(ctx.map)
    assert Enum.at(JSON.decode!(text)["blocks"], 2)["settings"]["model"] == "m/large"
    assert Regex.scan(~r/"(\w+)":/, text) == order
  end

  test "only what has options may be changed, and to one of them", ctx do
    started(ctx)
    was = File.read!(ctx.map)
    assert {:error, "it is one of" <> _} = Flow.set(ctx.name, "advice", "model", "m/other")
    assert {:error, "the map does not say" <> _} = Flow.set(ctx.name, "advice", "gateway", "http://elsewhere/v1")
    assert {:error, "the map does not say" <> _} = Flow.set(ctx.name, "orders", "url", "http://elsewhere")
    assert {:error, "there is no block" <> _} = Flow.set(ctx.name, "nobody", "url", "x")
    assert {:error, "the block context: the rule" <> _} = Flow.set(ctx.name, "context", "rules", %{"bad" => %{}})
    assert File.read!(ctx.map) == was
  end

  test "a file that is changed by hand is followed; one that is wrong, or a block that cannot start, leaves what runs",
       ctx do
    started(ctx)
    advice = pid(ctx, "advice")
    save = fn blocks -> File.write!(ctx.map, JSON.encode!(%{"blocks" => blocks})) end

    capture_log(fn ->
      File.write!(ctx.map, "{")
      eventually(fn -> Flow.read(ctx.name)["error"] == "it is not JSON" end, 4_000)
      assert pid(ctx, "advice") == advice

      # a key that is not there
      save.(put_in(ctx.blocks, [Access.at(2), "settings", "key_env"], "NOT_THERE_AT_ALL"))
      eventually(fn -> (block(ctx, "advice")["error"] || "") =~ "NOT_THERE_AT_ALL" end, 4_000)
    end)

    assert %{"status" => "up", "running" => running, "wanted" => wanted} = block(ctx, "advice")
    assert wanted["key_env"] == "NOT_THERE_AT_ALL" and running["key_env"] == nil
    assert Flow.read(ctx.name)["error"] == nil

    save.([ctx.blocks |> Enum.at(1) |> Map.put("to", [])])
    eventually(fn -> pid(ctx, "advice") == nil and pid(ctx, "orders") == nil and pid(ctx, "context") != nil end, 4_000)
    assert [%{"name" => "context"}] = Flow.read(ctx.name)["blocks"]
  end

  test "the process that follows the map can fail, and the blocks go on", ctx do
    started(ctx)
    was = Enum.map(~w(orders context advice), &pid(ctx, &1))
    flow = Placement.whereis({:flow, ctx.name})
    Process.exit(flow, :kill)
    eventually(fn -> Placement.whereis({:flow, ctx.name}) not in [nil, flow] end)
    assert :ok = Flow.set(ctx.name, "context", "rules", %{})
    assert Enum.map(~w(orders context advice), &pid(ctx, &1)) == was
  end

  test "blocks that end again and again are started again, later each time, and take nothing else with them", ctx do
    started(ctx)
    cells = Process.whereis(Morphogen.CellSupervisor)
    flow = Placement.whereis({:flow, ctx.name})
    names = ~w(orders context advice)

    # six ends in some seconds, where the cells' supervisor takes three
    for _ <- 1..2 do
      was = Enum.map(names, &pid(ctx, &1))
      Enum.each(was, &Process.exit(&1, :kill))
      eventually(fn -> Enum.all?(names, &(pid(ctx, &1) not in [nil | was])) end, 6_000)
    end

    assert Process.whereis(Morphogen.CellSupervisor) == cells and Placement.whereis({:flow, ctx.name}) == flow
    assert block(ctx, "advice")["ended"] == 2

    # the third is not at the next look
    Process.exit(pid(ctx, "advice"), :kill)
    Process.sleep(1_500)
    assert %{"status" => "down"} = block(ctx, "advice")

    # but a change of the map does not wait
    assert :ok = Flow.set(ctx.name, "advice", "model", "m/large")
    assert %{"status" => "up"} = block(ctx, "advice")
    :ok = Board.add(board(ctx), invoice("seven", "late"))
    assert_receive {:asked, "m/large", _}, 3_000
  end

  test "a sense tells something apart for the rules of its board, and only what it was wired for reaches a block",
       ctx do
    new = %{
      "where" => [%{"as" => "i", "type" => "Invoice"}],
      "give" => %{"type" => "invoice.new", "data" => %{"text" => "{i.name}"}}
    }

    big = %{
      "where" => [
        %{"as" => "i", "type" => "Invoice"},
        %{"as" => "s", "of" => "i", "link" => "how_big", "when" => %{"field" => "name", "eq" => "big"}}
      ],
      "give" => %{"type" => "invoice.big", "data" => %{"text" => "big: {i.name}"}}
    }

    [orders, context, advice] = ctx.blocks
    wires = [%{"block" => "how-big", "types" => ["invoice.new"]}, %{"block" => "advice", "types" => ["invoice.big"]}]

    sense = %{
      "name" => "how-big",
      "kind" => "sense",
      "to" => ["context"],
      "settings" => %{
        "labels" => ["big", "small"],
        "ledger" => Path.join(ctx.dir, "s.jsonl"),
        "rules" => [
          %{"when" => %{"field" => "data.text", "matches" => "^big"}, "action" => "big", "confidence" => 0.9},
          %{"when" => %{"field" => "data.text", "matches" => "^small"}, "action" => "small", "confidence" => 0.9}
        ]
      }
    }

    context = context |> Map.put("to", wires) |> put_in(["settings", "rules"], %{"new" => new, "big" => big})
    File.write!(ctx.map, JSON.encode!(%{"blocks" => [orders, context, sense, advice]}))
    on_exit(fn -> Placement.stop("#{ctx.name}/how-big") end)
    started(ctx)
    :ok = Board.add(board(ctx), invoice("small one", "x"))
    :ok = Board.add(board(ctx), invoice("neither", "x"))
    :ok = Board.add(board(ctx), invoice("big one", "x"))
    assert_receive {:asked, _, asked}, 3_000
    assert asked =~ "big: big one"
    refute_receive {:asked, _, _}, 200
    assert %{"seen" => 3, "answered" => 2, "levels" => levels} = block(ctx, "how-big")
    assert levels["rule_match"]["told"] == 2 and levels["nobody"]["told"] == 1

    [%{"s" => [%{"props" => %{"decision" => seq}}]}] = Board.find(board(ctx), big["where"])
    assert :ok = Cascode.Sense.correct(Placement.via("#{ctx.name}/how-big"), seq, "small")
    eventually(fn -> Board.find(board(ctx), big["where"]) == [] end)
    eventually(fn -> block(ctx, "how-big")["levels"]["rule_match"]["wrong"] == 1 end)

    html = Morphogen.Page.html(ctx.dir, DateTime.utc_now(), :flows, %{"flow" => ctx.name, "part" => "how-big"})
    assert html =~ "Tells apart" and html =~ "0 right and 1 wrong" and html =~ "invoice.new"
  end

  test "the page shows a flow, and changes it only where the configuration lets it", ctx do
    started(ctx)
    at = %{"flow" => ctx.name, "part" => "advice"}
    html = Morphogen.Page.html(ctx.dir, DateTime.utc_now(), :flows, at)
    assert html =~ "m/small" and html =~ "What is so now" and html =~ "Live map"
    refute html =~ ~s(phx-click="set") or html =~ "Use it"

    socket = fn edit ->
      %Phoenix.LiveView.Socket{assigns: %{__changed__: %{}, edit: edit, view: :flows, live: Flow.read(ctx.name)}}
    end

    set = fn edit, given -> Morphogen.Page.LabLive.handle_event("set", given, socket.(edit)) end
    large = %{"block" => "advice", "setting" => "model", "to" => ~s("m/large")}
    assert {:noreply, _} = set.(false, large)
    assert block(ctx, "advice")["wanted"]["model"] == "m/small"
    assert {:noreply, %{assigns: %{said: :ok, live: live}}} = set.(true, large)
    assert Enum.find(live["blocks"], &(&1["name"] == "advice"))["running"]["model"] == "m/large"

    assert {:noreply, %{assigns: %{said: {:error, "that is not JSON"}}}} =
             set.(true, %{large | "setting" => "tokens", "to" => "{"})

    assert ~s({"name": "x"})
           |> then(&set.(true, %{"block" => "context", "setting" => "rules", "to" => &1}))
           |> elem(1)
           |> then(& &1.assigns.said)
           |> elem(1) =~ "the rule"
  end

  test "no key gets into the words about what went wrong" do
    System.put_env("FLOW_TEST_KEY", "k3y-of-the-test")
    on_exit(fn -> System.delete_env("FLOW_TEST_KEY") end)
    words = Flow.Block.why(%ArgumentError{message: "bad: [api_key: \"k3y-of-the-test\"]"})

    assert Flow.Block.without_keys(words, %{"settings" => %{"key_env" => "FLOW_TEST_KEY"}}) ==
             ~s(bad: [api_key: "[FLOW_TEST_KEY]"])
  end

  test "what is not a flow says why" do
    bad = fn block ->
      Flow.check(
        JSON.encode!(%{
          "blocks" => [Map.merge(%{"name" => "a", "kind" => "board", "settings" => %{"rules" => %{}}}, block)]
        }),
        "f"
      )
    end

    assert {:ok, _} = bad.(%{})
    assert {:error, "the block a: there is no kind \"shell\"" <> _} = bad.(%{"kind" => "shell"})
    assert {:error, "the block a: it needs rules"} = bad.(%{"settings" => %{}})
    assert {:error, "the block a: it has no setting run"} = bad.(%{"settings" => %{"rules" => %{}, "run" => "rm"}})
    assert {:error, "the block a: `to` names" <> _} = bad.(%{"to" => ["b"]})
    assert {:error, _} = bad.(%{"name" => "../x"})

    sense =
      &%{"kind" => "sense", "to" => ["a"], "settings" => Map.merge(%{"labels" => ["x", "y"], "ledger" => "l"}, &1)}

    assert {:error, "the block a: `to` names" <> _} = bad.(sense.(%{}))
    model = %{"kind" => "model", "settings" => %{"gateway" => "http://g/v1", "model" => "m", "ledger" => "l"}}

    assert {:error, "the block a: gateway is only changed in the file"} =
             bad.(Map.put(model, "options", %{"gateway" => "any"}))

    assert {:error, _} = Flow.check(~s({"name": "other", "blocks": [1]}), "f")
    assert {:error, _} = Flow.check(~s({"blocks": [1]}), "f")
  end
end
