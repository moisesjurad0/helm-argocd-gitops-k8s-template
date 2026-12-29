#!/usr/bin/env bash
# Run scripts/e2e.sh while recording it twice: the terminal (asciinema) and the Argo CD web UI
# (screenshots from a headless browser). Both recordings come from the same real run.
#
#   OUT_DIR=recording REPO_URL=... REVISION=... bash scripts/record_e2e.sh
#
# Writes $OUT_DIR/e2e.cast and $OUT_DIR/ui/ui-<milliseconds>.png. The exit code is the story's:
# a failed run fails this script, whatever the recordings look like.
set -euo pipefail

: "${OUT_DIR:?OUT_DIR is required}"
mkdir -p "$OUT_DIR/ui" "$OUT_DIR/signals"
rm -f "$OUT_DIR/stop" "$OUT_DIR/signals/healthy"

# The UI is read through a port-forward, anonymously and read-only (see the workflow).
kubectl --namespace argocd port-forward service/argocd-server 8443:443 > "$OUT_DIR/port-forward-ui.log" 2>&1 &
forward=$!
python scripts/ui_capture.py --url https://127.0.0.1:8443 --out "$OUT_DIR/ui" \
  --signals "$OUT_DIR/signals" --stop-file "$OUT_DIR/stop" > "$OUT_DIR/ui-capture.log" 2>&1 &
capture=$!

status=0
export PACE=3 SIGNALS="$OUT_DIR/signals" TERM=xterm-256color
asciinema rec --headless --window-size 104x31 --output-format asciicast-v2 --overwrite --return \
  --command "bash scripts/e2e.sh" "$OUT_DIR/e2e.cast" || status=$?

touch "$OUT_DIR/stop"
wait "$capture" || echo "ui capture exited with an error; see ui-capture.log"
kill "$forward" 2> /dev/null || true
exit "$status"
