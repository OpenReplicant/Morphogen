defmodule Morphogen.Http do
  @moduledoc """
  An endpoint on OTP's own web server (`:httpd`), for the modules that serve one: `Morphogen.Otlp.Receiver` and
  `Morphogen.Messages.Endpoint`. Such a module exports `do/1`, `:httpd`'s callback, and answers with `answer/2`.

  Options: `:port`, and `:bind`, an address tuple, 127.0.0.1 by default.
  """
  require Record
  Record.defrecordp(:request, :mod, Record.extract(:mod, from_lib: "inets/include/httpd.hrl"))

  def child_spec(module, opts),
    do: %{id: module, start: {__MODULE__, :start_link, [module, opts]}, type: :supervisor}

  def start_link(module, opts) do
    # :httpd wants directories that exist; with one module alone in charge it serves nothing from them
    dir = String.to_charlist(System.tmp_dir!())

    :inets.start(
      :httpd,
      [
        port: Keyword.fetch!(opts, :port),
        bind_address: Keyword.get(opts, :bind, {127, 0, 0, 1}),
        server_name: ~c"morphogen",
        server_tokens: :none,
        server_root: dir,
        document_root: dir,
        modules: [module],
        max_body_size: Keyword.fetch!(opts, :max_body)
      ],
      :stand_alone
    )
  end

  @doc """
  Answers a request of `:httpd`'s with what `fun` makes of it: `fun` takes the method, the path, the headers (a map,
  names in lower case) and the body, and returns `{status, map}`; the map is sent as JSON.
  """
  def answer(req, fun) do
    headers = Map.new(request(req, :parsed_header), fn {k, v} -> {to_string(k), to_string(v)} end)
    path = req |> request(:request_uri) |> to_string() |> String.split("?") |> hd()
    body = IO.iodata_to_binary(request(req, :entity_body))
    {code, reply} = fun.(to_string(request(req, :method)), path, headers, body)
    reply = JSON.encode!(reply)
    head = [code: code, content_type: ~c"application/json", content_length: Integer.to_charlist(byte_size(reply))]
    {:proceed, [response: {:response, head, [reply]}]}
  end

  @doc "Whether a `content-type` is JSON's."
  def json?(type),
    do: type != nil and type |> String.split(";") |> hd() |> String.trim() |> String.downcase() == "application/json"
end
