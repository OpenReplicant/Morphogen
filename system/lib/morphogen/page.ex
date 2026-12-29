defmodule Morphogen.Page do
  @moduledoc """
  The lab: pages that show the system's map, what `morphogen maintain` asks of it, its trials and what came of them. Off unless it is configured:

      config :morphogen, page: [port: 4322, dir: "/state/maintain"]

  - `port:` where to listen, and `bind:` an address tuple, 127.0.0.1 by default.
  - `dir:` `maintain`'s folder (`dir` in morphogen.local.yaml). It is only read, so it may be mounted read-only, and `maintain` may run elsewhere.
  - `password:` at least 12 bytes, or a function that returns it; asked for by HTTP's Basic scheme, with any name. It has to be there unless
    `bind:` is this machine alone. Without one, only a request that names this machine is answered, so that no other name can be pointed at it.
  - `edit:` `true` lets whoever sees the page change the settings of a flow (`Morphogen.Flow`) for which its file has options. `false` by default.
  - `links:` other pages to lead to, `[{"Graph", "http://127.0.0.1:8120"}]`.

  It reads two files that `maintain` writes in `dir`, `status.json` and `map.json` (README.md has their form), and again when they change. It
  changes nothing but, with `edit:`, a flow. What is in them is taken as words from strangers (`Morphogen.Page.Files`). One of these runs per node.
  """
  use Supervisor
  alias Morphogen.Page.{Endpoint, LabLive}

  def child_spec(opts) do
    {:ok, opts} = Keyword.validate(opts, [:port, :dir, :password, bind: {127, 0, 0, 1}, links: [], edit: false])
    is_binary(opts[:dir]) || raise ArgumentError, "page: dir: names maintain's folder"
    password = secret(opts[:password])

    password || loopback?(opts[:bind]) ||
      raise ArgumentError, "page: a password is needed to listen beyond this machine"

    config = %{
      dir: opts[:dir],
      links: opts[:links],
      edit: opts[:edit] == true,
      # as a function, so that no report of a crash shows it
      password: password && fn -> password end
    }

    %{
      id: __MODULE__,
      type: :supervisor,
      start: {__MODULE__, :start_link, [config, [ip: opts[:bind], port: Keyword.fetch!(opts, :port)]]}
    }
  end

  def start_link(config, http), do: Supervisor.start_link(__MODULE__, {config, http})

  @impl true
  def init({config, http}) do
    Application.put_env(:morphogen, __MODULE__, config)
    if Application.get_env(:phoenix, :json_library) == nil, do: Application.put_env(:phoenix, :json_library, JSON)
    # the endpoint's own settings are its start options; Phoenix wants the key to exist
    if Application.get_env(:morphogen, Endpoint) == nil, do: Application.put_env(:morphogen, Endpoint, [])

    endpoint = [
      adapter: Bandit.PhoenixAdapter,
      pubsub_server: Morphogen.Page.PubSub,
      render_errors: [formats: [html: Morphogen.Page.Errors], layout: false],
      # a page may open the socket only to the address it came from
      check_origin: :conn,
      server: true,
      log_access_url: false,
      http: [startup_log: false] ++ http,
      # new at each start: a browser that was let in is let in again by itself
      secret_key_base: Base.encode64(:crypto.strong_rand_bytes(48)),
      live_view: [signing_salt: Base.encode64(:crypto.strong_rand_bytes(12))]
    ]

    Supervisor.init([{Phoenix.PubSub, name: Morphogen.Page.PubSub}, {Endpoint, endpoint}], strategy: :one_for_one)
  end

  @doc false
  def config, do: Application.fetch_env!(:morphogen, __MODULE__)

  @doc "What a page says, from what is in maintain's folder now: `view` is one of its places and `at` what it is of."
  def html(dir, now \\ DateTime.utc_now(), view \\ :questions, at \\ %{}) do
    %{__changed__: nil, dir: dir, now: now, links: [], edit: false, said: nil}
    |> Map.merge(LabLive.looked(dir))
    |> Map.merge(LabLive.place(view, at))
    |> LabLive.render()
    |> Phoenix.HTML.Safe.to_iodata()
    |> IO.iodata_to_binary()
  end

  defp secret(nil), do: nil
  defp secret(fun) when is_function(fun, 0), do: secret(fun.())
  defp secret(p) when is_binary(p) and byte_size(p) >= 12, do: p
  defp secret(_), do: raise(ArgumentError, "page: the password is shorter than 12 bytes, or not text")

  defp loopback?({127, _, _, _}), do: true
  defp loopback?({0, 0, 0, 0, 0, 0, 0, 1}), do: true
  defp loopback?(_), do: false
end
