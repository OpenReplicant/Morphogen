defmodule Morphogen.Proxy.Templates.ModelProvider do
  @moduledoc """
  An OpenAI-compatible model server or gateway (the local llama.cpp server, Bifrost): an HTTP service whose health
  probe is `GET /health`, which both answer without a key (llama.cpp's says 503 while a model loads). Bifrost already gates model calls, so its proxy
  stays an observer; the template still allows the other roles.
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
