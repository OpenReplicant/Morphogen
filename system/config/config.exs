import Config

config :morphogen,
  # where cells run: Morphogen.Placement.Local (Registry and DynamicSupervisor on this node); :syn or Horde later
  placement: Morphogen.Placement.Local,
  # every supervisor's restart intensity, {restarts, seconds} (OTP's default): more restarts than this in that
  # window escalates to the parent supervisor, and at the top stops the app
  restart_intensity: {3, 5},
  # the KPI patterns to watch, a JSON file (Morphogen.Kpi has its format); nil watches nothing
  kpi_file: nil,
  # where to receive OpenTelemetry traces, e.g. [port: 4318]; nil receives none (Morphogen.Otlp.Receiver)
  otlp: nil,
  # the loop cells and proxies to start (Morphogen.Application)
  cells: [],
  proxies: [],
  # where to receive a person's messages (Morphogen.Messages); nil takes none
  messages: nil

import_config "#{config_env()}.exs"
