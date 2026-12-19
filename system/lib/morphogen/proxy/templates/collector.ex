defmodule Morphogen.Proxy.Templates.Collector do
  @moduledoc """
  The OpenTelemetry Collector, seen through its `health_check` extension, which the Collector's configuration must
  turn on: it listens on port 13133 and answers at `/`, both its defaults. The endpoint's `:url` names that port, not
  the ones telemetry is sent to.
  """
  @behaviour Morphogen.Proxy.Template
  alias Morphogen.Proxy.Templates.HTTP

  @impl true
  def connect(endpoint), do: HTTP.connect(Map.put_new(endpoint, :health_path, "/"))

  @impl true
  defdelegate probe(conn), to: HTTP

  @impl true
  defdelegate forward(conn, request), to: HTTP
end
