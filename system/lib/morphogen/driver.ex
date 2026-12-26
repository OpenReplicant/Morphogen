defmodule Morphogen.Driver do
  @moduledoc """
  How something off the BEAM is run: started, stopped and looked at. `Morphogen.Cell.Service` has the rules that are the same for all
  (when it runs, when it is well, what follows when it is not) and asks a driver for the rest, so another place to run things is one
  module with these functions, named in a service's spec as `driver:`.

  - `Morphogen.Driver.Program`: a program of this machine, for `program:`
  - `Morphogen.Driver.Container`: a container, through the engine's API, for `create:` and `existing:`

  Each function is called in a task of its own and may take its time. `made` is what `check/2` made of the spec, and may hold keys: it is
  handed back to `start/3` and shown nowhere. It is nil for what something else made, which is then left alone when the cell stops.

  **Somebody else's is never touched**: a driver says `mine: false` of what has the name and was made by another, and refuses to start or
  stop it.
  """

  @typedoc "What is there: `exit` says how it ended, `well` what the place itself says of its health (true if it says nothing)."
  @type seen :: :absent | %{running: boolean, exit: String.t(), well: boolean, mine: boolean}

  @doc "Checks a spec before anything is started, and fills in this driver's defaults."
  @callback check(name :: term, spec :: map) :: {:ok, spec :: map, made :: term} | {:error, term}
  @callback look(name :: term, spec :: map) :: {:ok, seen} | {:error, String.t()}
  @callback start(name :: term, spec :: map, made :: term) :: :ok | {:error, String.t()}
  @doc "Asks it to stop, and kills it after `seconds`. One that is stopped or gone is fine."
  @callback stop(name :: term, spec :: map, seconds :: pos_integer) :: :ok | {:error, String.t()}
  @doc "The last lines it wrote, or nothing."
  @callback last_words(name :: term, spec :: map) :: String.t()
  @doc "What the live map says of where it runs: `\"runs_as\"`, and more if there is more. Nothing private."
  @callback about(spec :: map) :: map
end
