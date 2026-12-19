import Config

config :morphogen,
  # where cells run: Morphogen.Placement.Local (Registry and DynamicSupervisor on this node); :syn or Horde later
  placement: Morphogen.Placement.Local,
  # every supervisor's restart intensity, {restarts, seconds} (OTP's default): more restarts than this in that
  # window escalates to the parent supervisor, and at the top stops the app
  restart_intensity: {3, 5}

import_config "#{config_env()}.exs"
