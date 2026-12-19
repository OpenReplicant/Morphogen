defmodule Morphogen.Application do
  @moduledoc """
  Morphogen's system layer: running a system on the BEAM, one actor per component.

      Morphogen.Supervisor
      ├── Morphogen.Kpi (an evaluator for each KPI pattern)
      ├── Morphogen.Observe
      ├── placement (Local: Registry, the cells' DynamicSupervisor, a restorer of booked cells)
      └── Morphogen.Otlp.Receiver, where configured

  `Morphogen.LiveMap` reads this tree as the map of the running system.
  """
  use Application

  @impl true
  def start(_type, _args) do
    {max_restarts, max_seconds} = Application.fetch_env!(:morphogen, :restart_intensity)
    backend = Morphogen.Placement.backend()
    if Code.ensure_loaded?(backend) and function_exported?(backend, :create_book, 0), do: backend.create_book()

    children =
      [Morphogen.Kpi, Morphogen.Observe] ++
        Morphogen.Placement.child_specs() ++
        for(opts <- otlp(), do: {Morphogen.Otlp.Receiver, opts})

    Supervisor.start_link(children,
      strategy: :one_for_one,
      name: Morphogen.Supervisor,
      max_restarts: max_restarts,
      max_seconds: max_seconds
    )
  end

  # a list of one child's options, or of none
  defp otlp do
    case Application.get_env(:morphogen, :otlp) do
      nil -> []
      opts -> [opts]
    end
  end
end
