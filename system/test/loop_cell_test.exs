defmodule Morphogen.LoopCellTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Cell, Placement}
  alias Morphogen.Cell.Loop

  defmodule Hang do
    # a tier that never answers an input that says so
    @behaviour Cascode.Tier
    def init(test, _taught), do: {:ok, test}

    def decide(%{"hang" => true}, test) do
      send(test, :deciding)
      Process.sleep(:infinity)
    end

    def decide(_input, _test), do: :abstain
  end

  setup do
    dir = Path.join(System.tmp_dir!(), "morphogen-loop-#{System.unique_integer([:positive])}")
    name = {:loop, dir}

    on_exit(fn ->
      Placement.stop(name)
      File.rm_rf!(dir)
    end)

    %{name: name, ledger: Path.join(dir, "ledger.jsonl")}
  end

  defp start(ctx, extra \\ %{}) do
    spec = Map.merge(%{intent: "route a message", kpis: %{}}, extra)
    Loop.start(ctx.name, spec, ledger_path: ctx.ledger, tiers: [{Cascode.Tier.ExactCache, []}, {Hang, self()}])
  end

  test "a cell decides through its loop, and killed in the middle of a decision it comes back knowing what it knew",
       ctx do
    {:ok, old} = start(ctx)
    input = %{"text" => "fix the build"}
    assert %{"tier" => "abstain", "seq" => seq} = Loop.decide(ctx.name, input)
    :ok = Loop.teach(ctx.name, input, %{"action" => "coding", "confidence" => 0.9}, "person")
    :ok = Loop.outcome(ctx.name, seq, %{"result" => "done"})

    caller = Task.async(fn -> catch_exit(Loop.decide(ctx.name, %{"hang" => true})) end)
    assert_receive :deciding
    Process.exit(old, :kill)
    assert {:killed, _} = Task.await(caller)
    eventually(fn -> (p = Placement.whereis(ctx.name)) && p != old end)

    assert %{"tier" => "exact_cache", "action" => "coding"} = Loop.decide(ctx.name, input)
    assert {:ok, 4} = Cascode.Ledger.verify(ctx.ledger)
  end

  test "a cell held to local models marks every input private; another leaves the input's own mark", ctx do
    {:ok, _} = start(ctx)
    assert %{privacy: :local_only} = Cell.spec(ctx.name)
    assert %{"input" => %{"private" => true}} = Loop.decide(ctx.name, %{"text" => "x", "private" => false})
    Placement.stop(ctx.name)

    {:ok, _} = start(ctx, %{privacy: :any_provider})
    assert %{"input" => %{"private" => false}} = Loop.decide(ctx.name, %{"text" => "x", "private" => false})
    assert %{"input" => input} = Loop.decide(ctx.name, %{"text" => "x"})
    refute Map.has_key?(input, "private")
  end

  test "a loop that cannot open its ledger is refused", ctx do
    File.mkdir_p!(Path.dirname(ctx.ledger))
    File.write!(ctx.ledger, ~s({"seq":1,"prev":"x","hash":"y","entry":{}}\n))
    assert {:error, {:broken_at, 1}} = start(ctx)
  end
end
