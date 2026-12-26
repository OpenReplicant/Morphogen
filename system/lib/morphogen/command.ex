defmodule Morphogen.Command do
  @moduledoc """
  A program of this machine as an Erlang port that leaves nothing behind: it runs under `priv/step.sh`, which ends it and its children
  when it is told to, and when the process that opened it or the whole BEAM goes, even when killed.

  The process that opens it gets `{port, {:data, {_, line}}}` for each line that it prints and `{port, {:exit_status, code}}` at its end.
  """

  @always ~w(PATH HOME LANG TZ TMPDIR)

  @doc """
  Starts `[program | arguments]` in the folder `:cd`. Of the variables here it gets `PATH`, `HOME`, `LANG`, `TZ` and those named in `:keep`,
  with those of the map `:env`, and no other. Raises when there is no process or file to spare.
  """
  def open(command, opts) do
    keep = @always ++ Keyword.get(opts, :keep, [])
    cleared = for {name, _} <- System.get_env(), name not in keep, into: %{}, do: {name, false}
    env = cleared |> Map.put("PATH", path()) |> Map.merge(Keyword.get(opts, :env, %{}))

    Port.open({:spawn_executable, find("sh")}, [
      :binary,
      :exit_status,
      :stderr_to_stdout,
      {:line, 4_096},
      args: [Application.app_dir(:morphogen, "priv/step.sh") | command],
      cd: opts[:cd] || "/",
      env: for({name, value} <- env, do: {String.to_charlist(name), value && to_charlist(value)})
    ])
  end

  @doc "Where `program` is, or false."
  def find(program), do: :os.find_executable(String.to_charlist(program), path())

  # a release puts its own folders first, and its own `morphogen`, which starts this system, is not the one meant
  defp path do
    own = System.get_env("RELEASE_ROOT")
    folders = String.split(System.get_env("PATH", ""), ":")
    folders |> Enum.reject(&(own && String.starts_with?(&1, own <> "/"))) |> Enum.join(":") |> String.to_charlist()
  end

  @doc "Has it end with all that it started, which is killed after `seconds`. Its `exit_status` comes when it has."
  def finish(port, seconds \\ 2) do
    Port.command(port, "#{seconds}\n")
  rescue
    # it has just ended by itself
    ArgumentError -> :ok
  end

  @doc "Lets go of one that has ended but whose output is still held open by something that got away."
  def close(port) do
    Port.close(port)
  rescue
    ArgumentError -> :ok
  end
end
