#!/bin/sh
# The agent of agent.exs. The trial gives it an empty environment, so what it needs is set here. Keep your copy outside the repository: it says
# where a key is. The key should be good for the one model and no other.
export AGENT_GATEWAY=http://127.0.0.1:8080/v1      # an OpenAI-compatible address
export AGENT_MODEL=provider/model
export AGENT_LEDGERS=/tmp/attack-ledgers           # a folder of its own: what the agent did, step by step
AGENT_KEY=$(cat /path/to/a/file/with/the/key); export AGENT_KEY
mkdir -p "$AGENT_LEDGERS"
exec elixir -pa /path/to/Cascode/_build/dev/lib/cascode/ebin agent/agent.exs      # a clone of Cascode, after `mix compile`
