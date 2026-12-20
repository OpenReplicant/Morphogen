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
      deps: [
        {:cascode_web,
         git: "https://github.com/OpenReplicant/Cascode.git",
         ref: "9d35fb77e378f750a076b926267f7f08677eecc9",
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
