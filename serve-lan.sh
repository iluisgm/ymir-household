#!/usr/bin/env bash
# Serve the Financial dashboards to anyone on the same WiFi/LAN.
#
# Usage:
#   ./serve-lan.sh            # port 9192
#   ./serve-lan.sh 9000       # custom port
#
# Port 9192, not 8080: whisper-server.exe holds 127.0.0.1:8080 on this machine,
# so http://localhost:8080 never reaches the dashboard.
#
# Builds whatever hasn't been built yet, then starts serve_lan.py, which binds
# 0.0.0.0 and prints the link to share. Ctrl+C stops it.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${1:-9192}"

# macOS ships python3, not python; Windows may have either. Pick whichever
# exists rather than assuming, so this runs on both our machines.
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1; then PYTHON="$candidate"; break; fi
  done
fi
if [ -z "$PYTHON" ]; then echo "No Python found on PATH." >&2; exit 1; fi

if [ ! -f "$ROOT/HTML/Financial.html" ]; then
  echo "Building Version A..."
  "$PYTHON" "$ROOT/SRC/etl/build_html.py"
fi

if [ ! -f "$ROOT/REACT/dist/index.html" ]; then
  echo "Building Version B..."
  ( cd "$ROOT/REACT" && npm run build )
fi

exec "$PYTHON" "$ROOT/serve_lan.py" "$PORT"
