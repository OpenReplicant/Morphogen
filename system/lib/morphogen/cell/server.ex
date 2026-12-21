defmodule Morphogen.Cell.Server do
  @moduledoc "The process that runs a `Morphogen.Cell` module. Started only through `Morphogen.Placement.start/3`."
  use GenServer

  def start_link(via, {name, module, arg}), do: GenServer.start_link(__MODULE__, {name, module, arg}, name: via)

  @impl true
  def init({name, module, arg}) do
    with {:ok, spec} <- Morphogen.Cell.check_spec(module.spec(arg)),
         {:ok, state} <- module.init(arg) do
      about = if function_exported?(module, :about, 1), do: module.about(state), else: %{}
      Morphogen.LiveMap.describe("cell", name, spec, Map.put(about, "module", inspect(module)))
      Morphogen.Observe.emit(%{"kind" => "cell.started", "cell" => label(name), "module" => inspect(module)})
      {:ok, %{name: name, module: module, spec: spec, state: state}}
    else
      {:error, reason} -> {:stop, reason}
      {:stop, reason} -> {:stop, reason}
    end
  end

  @impl true
  def handle_call({:request, request}, _from, %{module: m} = s) do
    t0 = System.monotonic_time(:microsecond)
    result = m.handle_request(request, s.state)
    us = System.monotonic_time(:microsecond) - t0
    Morphogen.Observe.emit(%{"kind" => "cell.request", "cell" => label(s.name), "duration_us" => us})

    case result do
      {:reply, reply, state} -> {:reply, reply, %{s | state: state}}
      {:stop, reason, reply, state} -> {:stop, reason, reply, %{s | state: state}}
    end
  end

  def handle_call(:spec, _from, s), do: {:reply, s.spec, s}

  @impl true
  def handle_info(msg, %{module: m} = s) do
    if function_exported?(m, :handle_info, 2) do
      {:noreply, state} = m.handle_info(msg, s.state)
      {:noreply, %{s | state: state}}
    else
      {:noreply, s}
    end
  end

  # a crash report names the cell and leaves its state out, which can hold a key or what a person wrote
  @impl true
  def format_status(status) do
    for {key, value} <- status, into: %{} do
      case {key, value} do
        {:state, %{name: name}} -> {:state, name}
        {:message, _} -> {:message, :left_out}
        _ -> {key, value}
      end
    end
  end

  @doc false
  def label(name) when is_binary(name), do: name
  def label(name), do: inspect(name)
end
