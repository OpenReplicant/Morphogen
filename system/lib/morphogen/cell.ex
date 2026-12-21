defmodule Morphogen.Cell do
  @moduledoc """
  The cell behaviour: a part of the system that Morphogen runs, watches and restarts alone.

  A cell module declares its spec (what it is for and how it is measured) and handles requests; Morphogen runs it in
  `Morphogen.Cell.Server` under the placement backend, so the module holds no process code of its own:

      defmodule Triage do
        @behaviour Morphogen.Cell
        def spec(_arg), do: %{intent: "route a message to a task class", kpis: %{"error" => "no worse than System 2"}}
        def init(_arg), do: {:ok, %{}}
        def handle_request(msg, state), do: {:reply, route(msg), state}
      end

      Morphogen.Cell.start("triage", Triage, [])
      Morphogen.Cell.request("triage", "fix the build")

  A cell in another language is an OS process behind a port; a component off the BEAM that Morphogen does not run is
  a proxy (`Morphogen.Proxy`). A cell that decides through a Cascode loop is `Morphogen.Cell.Loop`, and a
  conversation `Morphogen.Cell.Session`. Each request is reported to `Morphogen.Observe`.
  """

  @typedoc """
  What a cell is for. Required: `:intent` (a paragraph) and `:kpis` (name => target). Optional: `:inputs`,
  `:outputs` (schemas), `:privacy` (`:local_only` or `:any_provider`, default `:local_only`) and `:risk`
  (`:low`, `:medium` or `:high`, default `:high`). The defaults are the strict ends.
  """
  @type spec :: %{
          required(:intent) => String.t(),
          required(:kpis) => map,
          optional(:inputs) => map,
          optional(:outputs) => map,
          optional(:privacy) => :local_only | :any_provider,
          optional(:risk) => :low | :medium | :high
        }

  @callback spec(arg :: term) :: spec
  @callback init(arg :: term) :: {:ok, state :: term} | {:stop, reason :: term}
  @callback handle_request(request :: term, state :: term) ::
              {:reply, reply :: term, state :: term} | {:stop, reason :: term, reply :: term, state :: term}
  @callback handle_info(msg :: term, state :: term) :: {:noreply, state :: term}
  @doc "Optional: more for the live map to say of the cell (JSON-shaped, nothing private), read once as it starts."
  @callback about(state :: term) :: map
  @optional_callbacks handle_info: 2, about: 1

  @doc "Starts `module` as the cell `name` through the placement function."
  def start(name, module, arg \\ []), do: Morphogen.Placement.start(name, Morphogen.Cell.Server, {name, module, arg})

  @doc "Sends a request to the cell `name` and waits for its reply."
  def request(name, request, timeout \\ 5_000),
    do: GenServer.call(Morphogen.Placement.via(name), {:request, request}, timeout)

  @doc "The spec of the cell `name`, with the defaults filled in."
  def spec(name), do: GenServer.call(Morphogen.Placement.via(name), :spec)

  @doc "Checks a spec and fills in the strict defaults."
  @spec check_spec(map) :: {:ok, spec} | {:error, term}
  def check_spec(%{intent: intent, kpis: kpis} = spec) when is_binary(intent) and is_map(kpis) do
    spec = Map.merge(%{privacy: :local_only, risk: :high, inputs: %{}, outputs: %{}}, spec)

    cond do
      spec.privacy not in [:local_only, :any_provider] -> {:error, {:bad_privacy, spec.privacy}}
      spec.risk not in [:low, :medium, :high] -> {:error, {:bad_risk, spec.risk}}
      true -> {:ok, spec}
    end
  end

  def check_spec(spec), do: {:error, {:spec_needs_intent_and_kpis, spec}}
end
