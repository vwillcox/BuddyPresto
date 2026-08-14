#!/usr/bin/env bash
# Copy BuddyPresto to the board and (optionally) reset it.
#
#   tools/deploy.sh            copy files, leave the board at the REPL
#   tools/deploy.sh --run      copy files, then soft-reset into main.py
#
# This deploys the *standalone* buddy. To run it as a mode inside the
# Status-Display dashboard, use that project's deploy.sh instead.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
PORT="${PRESTO_PORT:-$(ls /dev/cu.usbmodem* 2>/dev/null | head -1)}"

if [[ -z "${PORT:-}" ]]; then
  echo "no Presto serial port found (set PRESTO_PORT to override)" >&2
  exit 1
fi

MODULES=(__init__.py config.py protocol.py state.py store.py xfer.py \
         bridge.py lights.py sound.py theme.py typo.py art.py ui.py app.py)

echo "deploying to $PORT"
mpremote connect "$PORT" mkdir :buddy >/dev/null 2>&1 || true
for f in "${MODULES[@]}"; do
  echo "  buddy/$f"
  mpremote connect "$PORT" cp "$ROOT/buddy/$f" ":buddy/$f" >/dev/null
done
echo "  main.py"
mpremote connect "$PORT" cp "$ROOT/main.py" ":main.py" >/dev/null

if [[ "${1:-}" == "--run" ]]; then
  echo "resetting board"
  mpremote connect "$PORT" reset
fi
echo "done"
