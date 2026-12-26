defmodule Morphogen.Driver.Container do
  @moduledoc """
  A container, through the engine (`Morphogen.Engine`). `container:` is its name there, the service's by default. One of these two is said:

  - `create:` is a description in the engine API's own words (or a function that returns one, when it holds a key). The container is made
    and labelled. One of that name without the label is somebody else's and is refused. If the description changed, it is made anew.
    A memory limit is required; no capabilities, no new privileges and at most 512 processes are the defaults.
  - `existing: true` is one that something else made, such as compose. It is started and stopped, never made or removed.

  With `trust: :untrusted`, the default, a description that takes down the wall is refused: privileged, capabilities beyond those that Podman gives a container by itself, the host's
  network, processes or users, no confinement, the host's root folder or a socket mounted. What else is mounted, it can read: that is for
  whoever writes the description to know. How an `existing:` one was made is not looked at.
  """
  @behaviour Morphogen.Driver
  alias Morphogen.Engine

  # what Podman 4.9 gives a container by itself (containers.conf(5), default_capabilities)
  @usual ~w(CHOWN DAC_OVERRIDE FOWNER FSETID KILL NET_BIND_SERVICE SETFCAP SETGID SETPCAP SETUID SYS_CHROOT)

  @impl true
  def check(name, spec) do
    {create, spec} = %{container: name, existing: false} |> Map.merge(spec) |> Map.pop(:create)
    with {:ok, create} <- description(create, spec.existing, spec.trust), do: {:ok, spec, create}
  end

  defp description(nil, true, _), do: {:ok, nil}
  defp description(nil, _, _), do: {:error, :say_create_or_existing_or_program}
  defp description(_, true, _), do: {:error, :say_create_or_existing_or_program}
  defp description(create, false, trust) when is_function(create, 0), do: description(create.(), false, trust)

  defp description(create, false, trust) do
    host = Map.merge(%{"CapDrop" => ["ALL"], "SecurityOpt" => ["no-new-privileges"]}, create["HostConfig"] || %{})

    cond do
      not is_binary(create["Image"]) -> {:error, :no_image}
      not is_integer(host["Memory"]) -> {:error, :no_memory_limit}
      trust == :untrusted and holes(host) != [] -> {:error, {:not_for_untrusted, holes(host)}}
      true -> {:ok, Map.put(create, "HostConfig", Map.put_new(host, "PidsLimit", 512))}
    end
  end

  # what in a description lets it out of its container, by the engine API's own names
  defp holes(host) do
    options = host["SecurityOpt"] || []
    shared = for key <- ~w(NetworkMode PidMode IpcMode UTSMode UsernsMode CgroupnsMode), host[key] == "host", do: key

    shared ++
      for {key, true} <- [
            {"Privileged", host["Privileged"] == true},
            {"CapAdd", Enum.any?(host["CapAdd"] || [], &(String.replace_prefix(&1, "CAP_", "") not in @usual))},
            {"CapDrop", "ALL" not in (host["CapDrop"] || [])},
            {"SecurityOpt",
             "no-new-privileges" not in options or Enum.any?(options, &(&1 =~ ~r/unconfined|disable|false/))},
            {"Binds", Enum.any?(sources(host), &(Path.expand(&1) == "/" or String.ends_with?(&1, ".sock")))}
          ],
          do: key
  end

  defp sources(host) do
    for(bind <- host["Binds"] || [], do: bind |> String.split(":") |> hd()) ++
      for %{"Source" => source} <- host["Mounts"] || [], do: source
  end

  @impl true
  def look(name, spec) do
    with {:ok, %{} = seen} <- Engine.look(spec.container),
         do:
           {:ok,
            %{running: seen.running, exit: seen.exit, well: seen.health in [nil, "healthy"], mine: seen.ours == name}}
  end

  @impl true
  def start(name, spec, create) do
    with {:ok, seen} <- Engine.look(spec.container),
         :ok <- make(seen, name, spec.container, create),
         do: Engine.start(spec.container)
  end

  defp make(:absent, _, container, nil), do: {:error, "there is no container #{container}"}
  defp make(:absent, name, container, create), do: Engine.create(container, name, create)
  defp make(_, _, _, nil), do: :ok

  defp make(%{ours: name} = seen, name, container, create) do
    if seen.made_from == Engine.digest(create) do
      :ok
    else
      with :ok <- Engine.stop(container, 10),
           :ok <- Engine.remove(container),
           do: Engine.create(container, name, create)
    end
  end

  defp make(_, _, container, _), do: {:error, "#{container} is not this cell's: something else made it"}

  @impl true
  def stop(_name, spec, seconds), do: Engine.stop(spec.container, seconds)

  @impl true
  def last_words(_name, spec), do: Engine.last_words(spec.container)

  @impl true
  def about(spec), do: %{"runs_as" => "container", "container" => spec.container}
end
