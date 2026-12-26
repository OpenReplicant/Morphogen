defmodule Morphogen.RestartTest do
  @moduledoc "Killing any child of the system layer restarts it, and placed cells come back by name."
  use ExUnit.Case, async: false
  import Morphogen.TestHelpers
  alias Morphogen.{Cell, Placement}

  # every supervised process in the tree, by its registered name
  @children [
    Morphogen.Observe,
    Morphogen.Kpi,
    Morphogen.Kpi.Writer,
    Morphogen.Driver.Program,
    Morphogen.Driver.Program.Names,
    Morphogen.Driver.Program.Held,
    Morphogen.Placement.Local,
    Morphogen.Registry,
    Morphogen.CellSupervisor
  ]

  test "every child of the tree is named here" do
    for {id, pid, _, _} <- Supervisor.which_children(Morphogen.Supervisor), is_pid(pid) do
      assert id in @children
    end
  end

  test "killing any child restarts it, and placed cells come back" do
    cell = {:cell, :restart_check}
    {:ok, _} = Cell.start(cell, Morphogen.TestCell, 0)

    for child <- @children do
      new = kill_and_wait(child)
      assert is_pid(new), "#{inspect(child)} did not come back"
      assert eventually(fn -> Cell.request(cell, :count) == 0 end)
    end

    Placement.stop(cell)
  end
end
