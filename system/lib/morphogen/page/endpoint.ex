defmodule Morphogen.Page.LetIn do
  @moduledoc "Lets a socket in only for a page that was answered."
  import Phoenix.LiveView, only: [redirect: 2]

  def on_mount(:default, _params, %{"let_in" => true}, socket), do: {:cont, socket}
  def on_mount(:default, _params, _session, socket), do: {:halt, redirect(socket, to: "/")}
end

defmodule Morphogen.Page.Health do
  @moduledoc false
  def init(opts), do: opts
  def call(conn, _), do: Plug.Conn.send_resp(conn, 200, "ok")
end

defmodule Morphogen.Page.Errors do
  @moduledoc false
  use Phoenix.Component

  # an address that is not there: a page, with the way back
  def render("404.html", assigns) do
    ~H"""
    <!DOCTYPE html>
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>Not found · Morphogen</title>
        <link rel="stylesheet" href="/assets/lab.css" />
      </head>
      <body>
        <main>
          <h1>There is no page at this address</h1>
          <p><a href="/">Go to the start</a></p>
        </main>
      </body>
    </html>
    """
  end

  def render(template, _), do: Phoenix.Controller.status_message_from_template(template)
end

defmodule Morphogen.Page.Assets do
  @moduledoc "The pages' script and style, and the libraries as their packages ship them: no build step."
  use Plug.Builder

  # Plug's forgery check would refuse to send a script to a page's own `<script>`
  plug(:public)
  plug(Plug.Static, at: "/", from: {:phoenix, "priv/static"}, only: ["phoenix.min.js"])
  plug(Plug.Static, at: "/", from: {:phoenix_live_view, "priv/static"}, only: ["phoenix_live_view.min.js"])
  plug(Plug.Static, at: "/", from: :morphogen, only: ["lab.js", "lab.css"])
  # the map: what draws it, and the hook by which a page has one
  plug(Plug.Static, at: "/", from: :cascode_web, only: ["hooks.js", "map.js", "g6"])
  plug(:missing)

  defp public(conn, _), do: put_private(conn, :plug_skip_csrf_protection, true)
  defp missing(conn, _), do: conn |> send_resp(404, "not found") |> halt()
end

defmodule Morphogen.Page.Layout do
  @moduledoc false
  use Phoenix.Component

  def root(assigns) do
    ~H"""
    <!DOCTYPE html>
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <meta name="csrf-token" content={Plug.CSRFProtection.get_csrf_token()} />
        <.live_title default="Morphogen" suffix=" · Morphogen">{assigns[:page_title]}</.live_title>
        <link rel="stylesheet" href="/assets/lab.css" />
        <script defer src="/assets/phoenix.min.js"></script>
        <script defer src="/assets/phoenix_live_view.min.js"></script>
        <script defer src="/assets/hooks.js"></script>
        <script defer src="/assets/lab.js"></script>
      </head>
      <body>{@inner_content}</body>
    </html>
    """
  end
end

defmodule Morphogen.Page.Router do
  @moduledoc false
  use Phoenix.Router
  import Phoenix.LiveView.Router

  @here ~w(localhost 127.0.0.1 ::1 [::1])
  @csp Enum.join(
         [
           "default-src 'none'",
           "script-src 'self'",
           "style-src 'self'",
           "img-src 'self' data:",
           "connect-src 'self'",
           "base-uri 'none'",
           "form-action 'none'",
           "frame-ancestors 'none'"
         ],
         "; "
       )

  pipeline :who do
    plug(:allowed)
  end

  pipeline :page do
    plug(:accepts, ["html"])
    plug(:fetch_session)
    plug(:protect_from_forgery)

    plug(:put_secure_browser_headers, %{
      "content-security-policy" => @csp,
      "cache-control" => "no-store",
      "referrer-policy" => "no-referrer"
    })

    plug(:let_in)
  end

  get("/health", Morphogen.Page.Health, [])

  scope "/assets" do
    pipe_through(:who)
    forward("/", Morphogen.Page.Assets)
  end

  scope "/" do
    pipe_through([:who, :page])

    live_session :lab, root_layout: {Morphogen.Page.Layout, :root}, on_mount: Morphogen.Page.LetIn do
      live("/", Morphogen.Page.LabLive, :bench)
      live("/questions", Morphogen.Page.LabLive, :questions)
      live("/questions/:name", Morphogen.Page.LabLive, :question)
      live("/changes", Morphogen.Page.LabLive, :changes)
      live("/predictions", Morphogen.Page.LabLive, :predictions)
      live("/papers", Morphogen.Page.LabLive, :papers)
      live("/map", Morphogen.Page.LabLive, :map)
      live("/map/:part", Morphogen.Page.LabLive, :map)
      live("/running", Morphogen.Page.LabLive, :running)
      live("/flows", Morphogen.Page.LabLive, :flows)
      live("/flows/:flow", Morphogen.Page.LabLive, :flows)
      live("/flows/:flow/:part", Morphogen.Page.LabLive, :flows)
      live("/settings", Morphogen.Page.LabLive, :settings)
      live("/options", Morphogen.Page.LabLive, :options)
    end
  end

  defp allowed(conn, _) do
    case Morphogen.Page.config().password do
      nil ->
        if conn.host in @here,
          do: conn,
          else: conn |> send_resp(403, "ask for this page as 127.0.0.1 or localhost, or set a password") |> halt()

      password ->
        with {_, given} <- Plug.BasicAuth.parse_basic_auth(conn),
             true <- Plug.Crypto.secure_compare(given, password.()) do
          conn
        else
          _ -> conn |> Plug.BasicAuth.request_basic_auth(realm: "Morphogen") |> halt()
        end
    end
  end

  defp let_in(conn, _), do: put_session(conn, "let_in", true)
end

defmodule Morphogen.Page.Endpoint do
  @moduledoc "Where the lab's pages are served (`Morphogen.Page`), configured when it starts."
  use Phoenix.Endpoint, otp_app: :morphogen

  @session [store: :cookie, key: "_morphogen", signing_salt: "session", same_site: "Strict"]

  socket("/live", Phoenix.LiveView.Socket, websocket: [connect_info: [session: @session]], longpoll: false)

  plug(:only_shows)
  plug(Plug.Session, @session)
  plug(Morphogen.Page.Router)

  defp only_shows(%{method: m} = conn, _) when m in ["GET", "HEAD"], do: conn
  defp only_shows(conn, _), do: conn |> send_resp(405, "these pages take no such request") |> halt()
end
