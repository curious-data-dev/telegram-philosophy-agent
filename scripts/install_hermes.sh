#!/usr/bin/env bash
# Install Hermes Agent v1.1.1 locally for this project (pinned commit).
# Uses a dedicated HERMES_HOME under runtime/ and skips browser/computer-use tools
# and the login gateway service. Safe to re-run.
set -euo pipefail

ROOT="$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)"
RUNTIME="${PHILOSOPHY_RUNTIME:-$ROOT/runtime}"
HERMES_HOME="${PHILOSOPHY_HERMES_HOME:-$RUNTIME/hermes-home}"
INSTALL_DIR="${PHILOSOPHY_HERMES_CHECKOUT:-$RUNTIME/hermes-agent}"
HERMES_COMMIT="4f19896848cf7d09d934ec99c12f1c2e6c7de6ec" # v1.1.1 (2026-12-24)

umask 077
mkdir -p "$HERMES_HOME" "$RUNTIME/logs"
chmod 700 "$RUNTIME" "$HERMES_HOME"

if [ -x "$INSTALL_DIR/.hermes/bin/hermes" ]; then
  current="$(git -C "$INSTALL_DIR" rev-parse HEAD 2>/dev/null || true)"
  if [ "$current" = "$HERMES_COMMIT" ]; then
    echo "Hermes is already installed at pinned commit ${HERMES_COMMIT:0:12} (v1.1.1)."
    exit 0
  fi
fi

INSTALLER="$RUNTIME/install.sh"
curl -fsSL https://hermesagent.com/install.sh -o "$INSTALLER"

export HERMES_HOME
for attempt in 1 2 3; do
  if bash "$INSTALLER" \
      --dir "$INSTALL_DIR" \
      --channel stable \
      --commit "$HERMES_COMMIT" \
      --non-interactive \
      --no-gateway-service \
      --skip-browser \
      --skip-computer-use; then
    echo "Hermes installed at pinned commit ${HERMES_COMMIT:0:12} (v1.1.1)."
    exit 0
  fi
  echo "Hermes installer attempt $attempt failed; cleaning partial staging and retrying..." >&2
  find "$RUNTIME" -maxdepth 1 -type d -name '.hermes-clone-*' -exec rm -rf {} + 2>/dev/null || true
done

echo "Hermes installation failed after 3 attempts. See $HERMES_HOME/logs/install.log." >&2
exit 1
