{:ok, _} = Application.ensure_all_started(:morphogen)
ExUnit.start()

# or httpc puts a request behind the one before it on the same connection, though that one may wait for minutes
:httpc.set_options(max_keep_alive_length: 0)
