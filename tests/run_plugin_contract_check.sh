#!/bin/sh
# Stage the SDK contract test as a temporary module inside the Hermes checkout
# and run it with Hermes's managed Python (which has hermes_sdk installed).
set -eu
ROOT="$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)"
CHECKOUT="${PHILOSOPHY_HERMES_CHECKOUT:-$ROOT/runtime/hermes-agent}"
STAGED="$CHECKOUT/_philosophy_contract_check.py"
trap 'rm -f "$STAGED"' EXIT
cp "$ROOT/tests/plugin_contract_check.py" "$STAGED"
cd "$ROOT"
PROJECT_ROOT="$ROOT" ./scripts/hermes-local --run-module _philosophy_contract_check
