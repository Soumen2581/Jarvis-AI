#!/usr/bin/env bash
# Optional live end-to-end smoke check (requires DEVOS_LIVE=1 and running services).
set -euo pipefail

if [[ "${DEVOS_LIVE:-0}" != "1" ]]; then
  echo "Refusing to run live smoke test without DEVOS_LIVE=1" >&2
  exit 1
fi

DEVOS_URL="${DEVOS_API_URL:-http://127.0.0.1:8100}"
OJ_URL="${OPENJARVIS_BASE_URL:-http://127.0.0.1:8000}"
OLLAMA_URL="${OLLAMA_HOST:-http://127.0.0.1:11434}"
AUTH_HDR=()
if [[ -n "${DEVOS_API_TOKEN:-}" ]]; then
  AUTH_HDR=(-H "Authorization: Bearer ${DEVOS_API_TOKEN}")
fi

echo "1. Checking DevOS health..."
curl -sf "${DEVOS_URL}/health" | python3 -m json.tool

echo "2. Checking DevOS JARVIS aggregated health..."
curl -sf "${AUTH_HDR[@]}" "${DEVOS_URL}/api/v1/jarvis/health" | python3 -c "import sys,json; d=json.load(sys.stdin); print('status=', d['status'], 'orb=', d['orb_state'], 'active_model=', d['active_model'])"

echo "3. Checking single Ollama daemon..."
ollama_count=$(pgrep -f "ollama serve" | wc -l | tr -d ' ')
echo "   ollama serve processes: ${ollama_count}"
if [[ "$ollama_count" -gt 1 ]]; then
  echo "ERROR: multiple Ollama daemons detected!" >&2
  exit 1
fi
curl -sf "${OLLAMA_URL}/api/tags" | python3 -c "import sys,json; m=json.load(sys.stdin).get('models',[]); print('   installed models:', [x['name'] for x in m])"

echo "4. Checking OpenJarvis /v1/models..."
curl -sf "${OJ_URL}/v1/models" | python3 -c "import sys,json; d=json.load(sys.stdin).get('data',[]); print('   openjarvis models:', [x['id'] for x in d])"

echo "Live JARVIS smoke check passed."
