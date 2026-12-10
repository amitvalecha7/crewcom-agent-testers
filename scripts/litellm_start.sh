#!/usr/bin/env bash
# Starts a LiteLLM proxy on the runner: Claude Code speaks the Anthropic API to it,
# it forwards to NVIDIA (Super VL). The NVIDIA key is in NVIDIA_NIM_API_KEY, never printed.
# Its log goes to a private temp file, not to this public repo's job log.
set -uo pipefail
PORT="${LITELLM_PORT:-4000}"
: "${NVIDIA_NIM_API_KEY:?NVIDIA key missing (LLM_API_KEY secret)}"
export NVIDIA_NIM_API_KEY
python3 -m pip install -q 'litellm[proxy]' > /dev/null 2>&1 || { echo "litellm install failed"; exit 1; }
LOG="${RUNNER_TEMP:-/tmp}/litellm.log"
nohup python3 -m litellm.proxy.proxy_cli --config scripts/litellm_config.yaml --host 127.0.0.1 --port "$PORT" > "$LOG" 2>&1 &
for _ in $(seq 1 90); do
  curl -s -o /dev/null "http://127.0.0.1:$PORT/health/liveliness" && { echo "LiteLLM proxy is up on port $PORT"; exit 0; }
  sleep 2
done
echo "LiteLLM did not start (log kept private)"; exit 1
