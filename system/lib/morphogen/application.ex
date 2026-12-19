defmodule Morphogen.Application do
  @moduledoc """
  Morphogen's system layer: running a system on the BEAM, one actor per component.

      Morphogen.Supervisor
      ├── Morphogen.Observe
      ├── Morphogen.Match
      └── placement (Local: Registry, the cells' DynamicSupervisor, a restorer of booked cells)

  Moved here from Cascode's step 2 branch on 2026-12-19 (Pete: "cascode is the cascading agent loop"); wiring it to
  a Cascode instance is a later step.
  """
  use Application

  @impl true
  def start(_type, _args) do
    {max_restarts, max_seconds} = Application.fetch_env!(:morphogen, :restart_intensity)
    backend = Morphogen.Placement.backend()
    if Code.ensure_loaded?(backend) and function_exported?(backend, :create_book, 0), do: backend.create_book()

    children =
      [Morphogen.Observe, Morphogen.Match] ++
        Morphogen.Placement.child_specs()

    Supervisor.start_link(children,
      strategy: :one_for_one,
      name: Morphogen.Supervisor,
      max_restarts: max_restarts,
      max_seconds: max_seconds
    )
  end
end
