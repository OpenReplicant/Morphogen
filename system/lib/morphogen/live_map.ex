defmodule Morphogen.LiveMap do
  @moduledoc """
  The map of the running system, read from the supervision tree each time, so there is nothing to keep in step.

  `read/0` returns one JSON-shaped node for each process the tree holds:

  - every node: `"id"` (the pid), `"parent"` (its supervisor's id, nil at the top), `"kind"` (`"supervisor"`,
    `"process"`, `"cell"`, `"service"`, `"resource"`, `"proxy"`, `"child"` or `"kpi"`) and `"name"`;
  - a cell or a proxy also has what its spec says it is for (`"intent"`, `"kpis"`, `"privacy"`, `"risk"`), and a cell
    its `"module"`, a proxy its `"template"`, `"role"` and last known `"status"`; one with a Cascode loop has the
    path of its `"ledger"`;
  - a service (`Morphogen.Cell.Service`) has what it `"runs_as"` (`"program"` or `"container"`), its `"trust"`, `"status"`, the last `"error"` and what it `"needs"`, a resource
    (`Morphogen.Lease`) its `"size"`, what is `"free"`, by whom it is `"held"` and how many are `"waiting"`;
  - a KPI evaluator has its pattern's `"aggregate"`, `"window_s"`, `"threshold"`, `"hold_s"` and `"cell"`, and whether it
    is in `"breach"` or `"ok"` as its `"status"`;
  - a child of the configuration (`Morphogen.Child`) is `"up"` or `"down"`, and its processes are beside it;
  - the cell that runs `morphogen maintain` (`Morphogen.Maintain`) has the `"status"` of its latest step and what it `"says"`.

  A cell, proxy or evaluator describes itself in its process label, which is read without asking it, so one that is busy or stuck
  still shows up. A process that dies while the map is read is left out.
  """

  @doc false
  # called by a cell's or a proxy's own process
  def describe(kind, name, spec, fields) do
    Process.set_label(
      {:morphogen,
       Map.merge(fields, %{
         "kind" => kind,
         "name" => Morphogen.Cell.Server.label(name),
         "intent" => spec.intent,
         "kpis" => spec.kpis,
         "privacy" => Atom.to_string(spec.privacy),
         "risk" => Atom.to_string(spec.risk)
       })}
    )
  end

  @doc "The live map: every process under `top`, parents before their children."
  @spec read(Supervisor.supervisor()) :: [map]
  def read(top \\ Morphogen.Supervisor) do
    case GenServer.whereis(top) do
      nil -> []
      pid -> walk(pid, nil, top, :supervisor)
    end
  end

  @doc "What the cell or proxy called `name` on the map says of itself, or nil when none is running."
  @spec placed(String.t()) :: map | nil
  def placed(name) do
    with id when id != nil <- Enum.find(Morphogen.Placement.names(), &(Morphogen.Cell.Server.label(&1) == name)),
         pid when is_pid(pid) <- Morphogen.Placement.whereis(id),
         {:morphogen, described} <- :proc_lib.get_label(pid) do
      described
    else
      _ -> nil
    end
  rescue
    # the names are being restarted
    ArgumentError -> nil
  end

  defp walk(pid, parent, id, type) do
    if Process.alive?(pid) do
      node = %{"id" => inspect(pid), "parent" => parent && inspect(parent)}
      children = if type == :supervisor, do: children(pid), else: []
      [Map.merge(node, about(pid, id, type)) | Enum.flat_map(children, &child(&1, pid))]
    else
      []
    end
  end

  defp child({id, pid, type, _modules}, parent) when is_pid(pid), do: walk(pid, parent, id, type)
  defp child(_not_running, _parent), do: []

  defp children(pid) do
    Supervisor.which_children(pid)
  catch
    :exit, _ -> []
  end

  defp about(pid, id, type) do
    case :proc_lib.get_label(pid) do
      {:morphogen, described} -> described
      _ -> %{"kind" => if(type == :supervisor, do: "supervisor", else: "process"), "name" => name(pid, id)}
    end
  end

  defp name(pid, id) do
    case Process.info(pid, :registered_name) do
      {:registered_name, name} when is_atom(name) -> inspect(name)
      _ -> inspect(id)
    end
  end
end
