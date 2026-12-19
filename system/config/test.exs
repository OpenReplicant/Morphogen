import Config

# the restart test kills every child in turn within a second; the default would rightly escalate
config :morphogen, restart_intensity: {100, 5}

config :logger, level: :warning
