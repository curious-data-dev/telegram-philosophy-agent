#!/usr/bin/env bash
# Post-install / post-cutover verification for the VPS deployment.
# Run as root on the VPS:  sudo bash /opt/hermes-philosophy/deploy/vps/verify.sh
set -uo pipefail

APP_DIR="/opt/hermes-philosophy"
UNIT_NAME="hermes-philosophy.service"
UNIT_PATH="/etc/systemd/system/$UNIT_NAME"
HERMES_PARENT="/srv/hermes-philosophy"
HERMES_HOME="$HERMES_PARENT/home"
SECRETS_DIR="$HERMES_PARENT/secrets"
HELPER="/usr/local/bin/hermes-philosophy"

PASS=0
WARN=0
FAIL=0

pass() { printf '✓ %s\n' "$*"; PASS=$((PASS + 1)); }
warn() { printf '! %s\n' "$*"; WARN=$((WARN + 1)); }
fail() { printf '✗ %s\n' "$*" >&2; FAIL=$((FAIL + 1)); }

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo bash $0" >&2
  exit 1
fi

echo "Philosophy Advisor — VPS deployment verification\n"

# --- systemd unit ---
if [ ! -f "$UNIT_PATH" ]; then
  fail "systemd unit missing at $UNIT_PATH"
else
  pass "systemd unit installed at $UNIT_PATH"
  for directive in \
    'User=hermes-philosophy' \
    'Group=hermes-philosophy' \
    'EnvironmentFile=/etc/default/hermes-philosophy' \
    'ExecStart=/opt/hermes-philosophy/scripts/hermes-local gateway run' \
    'Restart=on-failure' \
    'NoNewPrivileges=true' \
    'CapabilityBoundingSet=' \
    'PrivateTmp=true' \
    'ProtectSystem=strict' \
    'ProtectHome=true' \
    'ReadWritePaths=/srv/hermes-philosophy /opt/hermes-philosophy/runtime' \
    'RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX' \
    'SystemCallFilter=@system-service'; do
    if grep -qxF "$directive" "$UNIT_PATH"; then
      pass "unit hardening: $directive"
    else
      fail "unit missing expected directive: $directive"
    fi
  done
fi

if systemctl is-active --quiet "$UNIT_NAME"; then
  pass "service is active"
else
  fail "service is not active (check: journalctl -u $UNIT_NAME -n 100 --no-pager)"
fi
if systemctl is-enabled --quiet "$UNIT_NAME"; then
  pass "service is enabled at boot"
else
  fail "service is not enabled at boot (run: systemctl enable --now $UNIT_NAME)"
fi
if [ -x "$HELPER" ]; then
  pass "helper installed: $HELPER"
else
  fail "helper missing: $HELPER"
fi

# --- permissions / ownership ---
check_owner_mode() {
  local path="$1" expected="$2"
  if [ ! -e "$path" ]; then
    fail "missing path: $path"
    return
  fi
  local actual
  actual="$(stat -c '%a %U:%G' "$path")"
  if [ "$actual" = "$expected" ]; then
    pass "$path ($actual)"
  else
    fail "$path has $actual (expected $expected)"
  fi
}

check_owner_mode "$HERMES_PARENT" "700 hermes-philosophy:hermes-philosophy"
check_owner_mode "$HERMES_HOME" "700 hermes-philosophy:hermes-philosophy"
check_owner_mode "$SECRETS_DIR" "700 hermes-philosophy:hermes-philosophy"
check_owner_mode "$HERMES_HOME/.env" "600 hermes-philosophy:hermes-philosophy"
if [ -f "$SECRETS_DIR/google-service-account.json" ]; then
  check_owner_mode "$SECRETS_DIR/google-service-account.json" "600 hermes-philosophy:hermes-philosophy"
else
  warn "google-service-account.json not at the default path; verify PHILOSOPHY_SERVICE_ACCOUNT_FILE separately"
fi
check_owner_mode "/etc/default/hermes-philosophy" "644 root:root"

# --- Hermes version and setup checks (run as hermes-philosophy) ---
VERSION_OUT="$(hermes-philosophy "$APP_DIR/scripts/hermes-local" --version 2>&1 || true)"
if printf '%s\n' "$VERSION_OUT" | grep -q 'Hermes Agent v1.1.1'; then
  pass "pinned Hermes Agent v1.1.1 responds correctly"
else
  fail "could not confirm Hermes v1.1.1: $(printf '%s' "$VERSION_OUT" | head -3)"
fi

echo ""
if hermes-philosophy python3 "$APP_DIR/scripts/check_setup.py"; then
  pass "check_setup.py passed (DeepSeek, Telegram, Google Drive folder, lockdown)"
else
  fail "check_setup.py reported failures (see output above)"
fi

# --- listening ports ---
echo ""
LISTEN="$(ss -ltnH 2>/dev/null || true)"
for port in 9119 9120 8642; do
  if printf '%s\n' "$LISTEN" | awk '{print $4}' | grep -Eq "[:.]${port}$"; then
    fail "forbidden dashboard/API port $port is listening"
  else
    pass "port $port is not listening"
  fi
done

echo ""
echo "Listening TCP sockets (should only be SSH/Tailscale; nothing from Hermes):"
if [ -n "$LISTEN" ]; then
  ss -ltnp 2>/dev/null || printf '%s\n' "$LISTEN"
else
  echo "  (none reported)"
fi
echo "Note: Telegram uses outbound long polling, so the gateway needs no inbound port."

# --- optional systemd hardening score ---
if command -v systemd-analyze >/dev/null 2>&1; then
  echo ""
  echo "systemd-analyze security summary (informational):"
  systemd-analyze security "$UNIT_NAME" 2>/dev/null | tail -2 || true
fi

echo ""
echo "Summary: $PASS passed, $WARN warnings, $FAIL failed."
[ "$FAIL" -eq 0 ]
