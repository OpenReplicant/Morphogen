defmodule Morphogen.Application do
  @moduledoc """
  Morphogen's system layer: running a system on the BEAM, one actor per component.

      Morphogen.Supervisor
      ├── Morphogen.Kpi.Writer (the work items)
      ├── Morphogen.Kpi (an evaluator for each KPI pattern)
      ├── Morphogen.Observe
      ├── Morphogen.Driver.Program (the programs of this machine that it runs)
      ├── placement (Local: Registry, the cells' DynamicSupervisor, a restorer of booked cells)
      ├── Morphogen.Otlp.Receiver, Morphogen.Door and Morphogen.Page, where configured
      └── the parts given by `:children`, such as a web page, each kept apart (`Morphogen.Child`)

  `Morphogen.LiveMap` reads this tree as the map of the running system.

  The system to run is configuration. `MORPHOGEN_CONFIG` names an Elixir config file that is read as the application
  starts, over what it was built with, so a release runs any system:

      import Config

      config :morphogen,
        cells: [{"triage", %{intent: "...", kpis: %{}}, ledger_path: "...", tiers: [...]}],
        proxies: [{"gateway", Morphogen.Proxy.Templates.ModelProvider, %{intent: "...", kpis: %{}, endpoint: %{...}}}]

  `:cells` are loop cells (`Morphogen.Cell.Loop.start/3`), `:sessions` conversations
  (`Morphogen.Cell.Session.start/3`) and `:proxies` are named `{:proxy, name}` (`Morphogen.Proxy.start/3`). `:children`
  are child specs of anything else that is to run with them. One that cannot start stops the application, with the
  reason.

  `:services` are programs and containers, `{name, spec}` (`Morphogen.Cell.Service`), and `:resources`, which some of them need, too
  (`Morphogen.Lease`); `:engine` is the container engine's socket (`Morphogen.Engine`) and `:door` where requests for
  them come in (`Morphogen.Door`).

  `:flows` are files that say which blocks run and how they are wired, and what runs follows them (`Morphogen.Flow`).

  `:maintain` runs `morphogen maintain` on a timer, which turns the work items into pull requests (`Morphogen.Maintain`).
  `:page` shows where its questions stand (`Morphogen.Page`).
  """
  use Application

  @impl true
  def start(_type, _args) do
    if path = System.get_env("MORPHOGEN_CONFIG"), do: Application.put_all_env(Config.Reader.read!(path))
    {max_restarts, max_seconds} = Application.fetch_env!(:morphogen, :restart_intensity)
    backend = Morphogen.Placement.backend()
    if Code.ensure_loaded?(backend) and function_exported?(backend, :create_book, 0), do: backend.create_book()
    Morphogen.Lease.create_book()
    Morphogen.Cell.Service.create_book()
    Morphogen.Flow.create_book()

    children =
      [Morphogen.Kpi.Writer, Morphogen.Kpi, Morphogen.Observe, Morphogen.Driver.Program] ++
        Morphogen.Placement.child_specs() ++
        configured(:otlp, Morphogen.Otlp.Receiver) ++
        configured(:door, Morphogen.Door) ++
        configured(:page, Morphogen.Page) ++ Enum.map(env(:children), &{Morphogen.Child, &1})

    options = [
      strategy: :one_for_one,
      name: Morphogen.Supervisor,
      max_restarts: max_restarts,
      max_seconds: max_seconds
    ]

    with {:ok, top} <- Supervisor.start_link(children, options) do
      case place() do
        :ok ->
          {:ok, top}

        error ->
          Supervisor.stop(top)
          error
      end
    end
  end

  defp configured(key, module) do
    case Application.get_env(:morphogen, key) do
      nil -> []
      opts -> [{module, opts}]
    end
  end

  # the system's own parts. A cell the book still holds, from before a restart of the application, is there already
  defp place do
    cells = for {name, spec, opts} <- env(:cells), do: {name, fn -> Morphogen.Cell.Loop.start(name, spec, opts) end}

    sessions =
      for {name, spec, opts} <- env(:sessions), do: {name, fn -> Morphogen.Cell.Session.start(name, spec, opts) end}

    proxies =
      for {name, template, spec} <- env(:proxies),
          do: {name, fn -> Morphogen.Proxy.start({:proxy, name}, template, spec) end}

    resources = for {name, spec} <- env(:resources), do: {name, fn -> Morphogen.Lease.start(name, spec) end}

    services =
      for {name, spec} <- env(:services), do: {name, fn -> Morphogen.Cell.Service.start(name, spec) end}

    # after the conversations that they may lead to
    flows = for file <- env(:flows), do: {file, fn -> Morphogen.Flow.start(file) end}

    maintain =
      if opts = Application.get_env(:morphogen, :maintain),
        do: [{"maintain", fn -> Morphogen.Maintain.start(opts) end}],
        else: []

    # a service tells the resource it needs how it is, so the resource is there first
    Enum.reduce_while(resources ++ services ++ cells ++ sessions ++ proxies ++ flows ++ maintain, :ok, fn {name, start},
                                                                                                          :ok ->
      case start.() do
        {:ok, _} -> {:cont, :ok}
        {:error, {:already_started, _}} -> {:cont, :ok}
        {:error, reason} -> {:halt, {:error, {:could_not_start, name, reason}}}
      end
    end)
  end

  defp env(key), do: Application.get_env(:morphogen, key, [])
end
