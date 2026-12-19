defmodule Morphogen.Proxy.Templates.Cognee do
  @moduledoc """
  Cognee's API: an HTTP service whose `GET /health` needs no key and says 503 when one of its stores is unhealthy.
  """
  @behaviour Morphogen.Proxy.Template
  alias Morphogen.Proxy.Templates.HTTP

  @impl true
  defdelegate connect(endpoint), to: HTTP

  @impl true
  defdelegate probe(conn), to: HTTP

  @impl true
  defdelegate forward(conn, request), to: HTTP
end
