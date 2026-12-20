defmodule Morphogen.SessionCellTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Cascode.Session
  alias Morphogen.{Cell, LiveMap, Observe, Placement}

  defmodule Says do
    @behaviour Cascode.Tier
    def init(test, _taught), do: {:ok, test}

    def decide(input, test) do
      send(test, {:asked, input})
      {:answer, "ok", 0.5}
    end
  end

  setup do
    {:ok, _} = Application.ensure_all_started(:morphogen)
    dir = Path.join(System.tmp_dir!(), "morphogen-session-#{System.unique_integer([:positive])}")
    name = "talk-#{System.unique_integer([:positive])}"
    test = self()
    loop = fn -> [ledger_path: Path.join(dir, "l.jsonl"), tiers: [{Says, test}]] end

    on_exit(fn ->
      Placement.stop(name)
      File.rm_rf!(dir)
    end)

    %{name: name, loop: loop, spec: %{intent: "talk", kpis: %{}}}
  end

  test "a conversation is a cell: named, on the map, reported, private, and back after a crash", ctx do
    {:ok, _} = Cell.Session.start(ctx.name, ctx.spec, loop: ctx.loop, input: %{"class" => "c", "private" => false})
    session = Placement.via(ctx.name)
    {:ok, id} = Session.say(session, "hello")
    assert %{state: :answered, reply: "ok"} = Session.await(session, id)
    assert_received {:asked, %{"text" => "hello", "class" => "c", "private" => true}}
    assert %{"kind" => "cell", "intent" => "talk"} = Enum.find(LiveMap.read(), &(&1["name"] == ctx.name))

    eventually(fn ->
      Enum.any?(
        Observe.recent(),
        &match?(%{"kind" => "cell.request", "duration_us" => _}, Map.take(&1, ~w(kind duration_us cell)))
      )
    end)

    log =
      ExUnit.CaptureLog.capture_log(fn ->
        pid = Placement.whereis(ctx.name)
        Process.exit(pid, :kill)
        eventually(fn -> Placement.whereis(ctx.name) not in [nil, pid] end)
      end)

    refute log =~ "hello"
    assert [%{text: "hello", reply: "ok"}] = Session.view(session).turns
  end

  test "one open to any provider has the input's own mark; a spec that says nothing is refused", ctx do
    {:ok, _} =
      Cell.Session.start(ctx.name, Map.put(ctx.spec, :privacy, :any_provider),
        loop: ctx.loop,
        input: %{"private" => false}
      )

    {:ok, _} = Session.say(Placement.via(ctx.name), "hi")
    assert_receive {:asked, %{"private" => false}}, 1000
    assert {:error, _} = Cell.Session.start("no", %{}, loop: ctx.loop)
  end
end
