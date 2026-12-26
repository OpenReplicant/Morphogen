{:ok, _} = Application.ensure_all_started(:morphogen)
# those with a real container engine are run by hand (test/podman_test.exs)
# and those with a limit on memory only where there is a user's systemd, which CI and a container may not have
systemd? =
  System.find_executable("systemd-run") != nil and
    match?({_, 0}, System.cmd("systemd-run", ~w(--user --scope --quiet --collect true), stderr_to_stdout: true))

ExUnit.start(exclude: [:podman] ++ if(systemd?, do: [], else: [:systemd]))

# or httpc puts a request behind the one before it on the same connection, though that one may wait for minutes
:httpc.set_options(max_keep_alive_length: 0)
