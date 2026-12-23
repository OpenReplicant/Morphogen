{:ok, _} = Application.ensure_all_started(:morphogen)
# those with a real container engine are run by hand (test/podman_test.exs)
ExUnit.start(exclude: [:podman])

# or httpc puts a request behind the one before it on the same connection, though that one may wait for minutes
:httpc.set_options(max_keep_alive_length: 0)
