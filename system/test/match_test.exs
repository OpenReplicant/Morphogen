defmodule Morphogen.MatchTest do
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers

  test "an observed event that meets a trigger is kept as a match; others are not" do
    env = Application.get_env(:morphogen, :triggers, [])
    Application.put_env(:morphogen, :triggers, [%{"id" => "slow-cell", "when" => %{"kind" => "test.slow"}}])
    :ok = Morphogen.Match.reload()

    try do
      Morphogen.Observe.emit(%{"kind" => "test.slow", "cell" => "x"})
      Morphogen.Observe.emit(%{"kind" => "test.fast", "cell" => "x"})
      eventually(fn -> Enum.any?(Morphogen.Match.recent(), &(&1["trigger"] == "slow-cell")) end)
      refute Enum.any?(Morphogen.Match.recent(), &(&1["event"]["kind"] == "test.fast"))
    after
      Application.put_env(:morphogen, :triggers, env)
      :ok = Morphogen.Match.reload()
    end
  end
end
