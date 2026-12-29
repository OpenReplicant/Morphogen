import Config

config :morphogen,
  # where cells run: Morphogen.Placement.Local (Registry and DynamicSupervisor on this node); :syn or Horde later
  placement: Morphogen.Placement.Local,
  # every supervisor's restart intensity, {restarts, seconds} (OTP's default): more restarts than this in that
  # window escalates to the parent supervisor, and at the top stops the app
  restart_intensity: {3, 5},
  # the KPI patterns to watch, a JSON file (Morphogen.Kpi has its format); nil watches nothing
  kpi_file: nil,
  # the folder where a breach becomes a work item, a JSON file (Morphogen.Kpi.WorkItem); nil writes none
  work_dir: nil,
  # `morphogen maintain` on a timer, e.g. [root: "/system", every_min: 30]; nil runs none (Morphogen.Maintain)
  maintain: nil,
  # a page that shows where its questions stand, e.g. [port: 4322, dir: "/state/maintain"]; nil serves none (Morphogen.Page)
  page: nil,
  # where to receive OpenTelemetry traces, e.g. [port: 4318]; nil receives none (Morphogen.Otlp.Receiver)
  otlp: nil,
  # the container engine's socket (Morphogen.Engine), and where requests for its containers come in (Morphogen.Door)
  engine: nil,
  door: nil,
  # what to start (Morphogen.Application): resources and containers, loop cells, conversations, proxies, and child
  # specs of anything else
  resources: [],
  services: [],
  cells: [],
  sessions: [],
  proxies: [],
  # files that describe blocks and their wiring (Morphogen.Flow)
  flows: [],
  children: []

# what the pages in this node are sent is not for a log: Phoenix prints it at the level `debug`, less what has these in its name
config :phoenix, :filter_parameters, ["password", "token", "key", "text", "query", "note"]

import_config "#{config_env()}.exs"
