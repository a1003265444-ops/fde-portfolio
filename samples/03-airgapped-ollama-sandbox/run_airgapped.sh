#!/usr/bin/env bash
set -euo pipefail

# Verify Ollama local service is listening on loopback only
if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null; then
  echo "[ERROR] Local Ollama service not reachable on 127.0.0.1:11434" >&2
  exit 1
fi

echo "[INFO] Launching local AI runner inside macOS Seatbelt air-gapped sandbox..."
# Any attempt by the child process (or third-party Python libs) to reach external IPs is denied by kernel.
sandbox-exec -f "$(dirname "$0")/localhost-only.sb" \
  python3 -c 'import urllib.request; print("Loopback Ollama OK:", urllib.request.urlopen("http://127.0.0.1:11434/api/tags").status)'
