defmodule Morphogen.MixProject do
  use Mix.Project

  # Developed and tested on one pair, Elixir 1.18.4 on OTP 27.3.4 (.github/workflows/system.yml).
  # One dependency, Cascode's loop, pinned by commit; `mix deps.get` fetches it once, and the tests run offline.
  def project do
    [
      app: :morphogen,
      version: "0.1.0",
      elixir: "~> 1.18",
      elixirc_paths: elixirc_paths(Mix.env()),
      start_permanent: Mix.env() == :prod,
      # new versions are taken when a week old, by when most that were tampered with have been found; HEX_COOLDOWN=0d (or 3d, 2w) sets another wait
      hex: [cooldown: "7d"],
      deps: [
        {:cascode_web,
         git: "https://github.com/OpenReplicant/Cascode.git",
         ref: "3bfbd7db816b090f8779e04ef5e13b4d58603acf",
         subdir: "web"}
      ],
      aliases: [test: "test --no-start"]
    ]
  end

  def application do
    [extra_applications: [:logger, :inets, :ssl], mod: {Morphogen.Application, []}]
  end

  defp elixirc_paths(:test), do: ["lib", "test/support"]
  defp elixirc_paths(_), do: ["lib"]
end
