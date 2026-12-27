#!/usr/bin/env bash
# Install or refresh the Philosophy Advisor on an Ubuntu 24.04+ VPS.
#
# Run as root from the repository checkout at /opt/hermes-philosophy:
#     sudo bash /opt/hermes-philosophy/deploy/vps/install.sh
#
# This script does NOT start or enable the Telegram gateway. That is deliberate:
# any local gateway must be stopped first so two pollers never share one bot
# token. Secrets are entered afterwards with configure_local.py (hidden prompts).
set -euo pipefail
umask 022

APP_DIR="/opt/hermes-philosophy"
SERVICE_USER="hermes-philosophy"
SERVICE_GROUP="hermes-philosophy"
HERMES_PARENT="/srv/hermes-philosophy"
HERMES_HOME="$HERMES_PARENT/home"
SECRETS_DIR="$HERMES_PARENT/secrets"
RUNTIME_DIR="$APP_DIR/runtime"
ENV_DEFAULTS="/etc/default/hermes-philosophy"
HELPER="/usr/local/bin/hermes-philosophy"
UNIT_NAME="hermes-philosophy.service"
UNIT_PATH="/etc/systemd/system/$UNIT_NAME"
LOGROTATE_PATH="/etc/logrotate.d/hermes-philosophy"

SOURCE_ROOT="$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)"

log() { printf '==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

if [ "$(id -u)" -ne 0 ]; then
  die "Run with sudo: sudo bash $0"
fi
for cmd in systemctl useradd runuser curl git python3 install tar ss; do
  command -v "$cmd" >/dev/null 2>&1 || die "Missing required command: $cmd"
done
[ -f "$SOURCE_ROOT/scripts/setup_local.py" ] || die "Source tree is incomplete (missing scripts/setup_local.py)."
[ -f "$SOURCE_ROOT/connector/philosophy/plugin.yaml" ] || die "Source tree is incomplete (missing connector/philosophy/plugin.yaml)."
[ -f "$SOURCE_ROOT/deploy/vps/$UNIT_NAME" ] || die "Source tree is incomplete (missing systemd unit)."

if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  if [ "${ID:-}" != "ubuntu" ]; then
    log "Warning: this bundle is tested for Ubuntu 24.04; detected ${PRETTY_NAME:-unknown}."
  fi
fi

log "Installing application code into $APP_DIR"
if [ "$SOURCE_ROOT" != "$APP_DIR" ]; then
  mkdir -p "$APP_DIR"
  tar -C "$SOURCE_ROOT" \
    --exclude='./runtime' \
    --exclude='./.DS_Store' \
    --exclude='*/__pycache__' \
    --exclude='*.pyc' \
    -cf - . | tar --no-same-owner -C "$APP_DIR" -xf -
else
  log "Source is already in $APP_DIR; refreshing permissions only"
fi

if ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
  log "Creating unprivileged service user '$SERVICE_USER'"
  useradd --system --user-group --home-dir "$HERMES_PARENT" --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi
getent group "$SERVICE_GROUP" >/dev/null 2>&1 || groupadd --system "$SERVICE_GROUP"

log "Preparing private runtime directories (mode 700)"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$HERMES_PARENT"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$HERMES_HOME"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$SECRETS_DIR"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_GROUP" "$RUNTIME_DIR"
chown -R "$SERVICE_USER:$SERVICE_GROUP" "$APP_DIR"
chmod 0755 "$APP_DIR"
chmod 0755 \
  "$APP_DIR/scripts/hermes-local" \
  "$APP_DIR/scripts/install_hermes.sh" \
  "$APP_DIR/scripts/setup_local.py" \
  "$APP_DIR/scripts/configure_local.py" \
  "$APP_DIR/scripts/check_setup.py" \
  "$APP_DIR/deploy/vps/install.sh" \
  "$APP_DIR/deploy/vps/verify.sh"

log "Writing fixed path environment file $ENV_DEFAULTS (no secrets)"
cat >"$ENV_DEFAULTS" <<EOF
# Fixed VPS paths for the Philosophy Advisor. No secrets live here.
PHILOSOPHY_RUNTIME=$RUNTIME_DIR
PHILOSOPHY_HERMES_HOME=$HERMES_HOME
PHILOSOPHY_SECRETS_DIR=$SECRETS_DIR
EOF
chown root:root "$ENV_DEFAULTS"
chmod 0644 "$ENV_DEFAULTS"

log "Installing helper $HELPER"
cat >"$HELPER" <<'HELPER_EOF'
#!/bin/sh
# Run a command as the hermes-philosophy service user with the VPS paths configured.
set -eu
if [ "$(id -u)" -ne 0 ]; then
  echo "Run this helper with sudo: sudo hermes-philosophy <command...>" >&2
  exit 1
fi
if [ "$#" -lt 1 ]; then
  echo "Usage: sudo hermes-philosophy <command> [args...]" >&2
  exit 2
fi
set -a
. /etc/default/hermes-philosophy
set +a
exec runuser -u hermes-philosophy -- env \
  HOME=/srv/hermes-philosophy \
  PHILOSOPHY_RUNTIME="$PHILOSOPHY_RUNTIME" \
  PHILOSOPHY_HERMES_HOME="$PHILOSOPHY_HERMES_HOME" \
  PHILOSOPHY_SECRETS_DIR="$PHILOSOPHY_SECRETS_DIR" \
  "$@"
HELPER_EOF
chown root:root "$HELPER"
chmod 0755 "$HELPER"

log "Installing pinned Hermes Agent v1.1.1 (network required; this can take a few minutes)"
runuser -u "$SERVICE_USER" -- env \
  HOME="$HERMES_PARENT" \
  PHILOSOPHY_RUNTIME="$RUNTIME_DIR" \
  PHILOSOPHY_HERMES_HOME="$HERMES_HOME" \
  PHILOSOPHY_SECRETS_DIR="$SECRETS_DIR" \
  bash "$APP_DIR/scripts/install_hermes.sh"

log "Installing systemd unit and log rotation (service NOT started)"
install -m 0644 -o root -g root "$APP_DIR/deploy/vps/$UNIT_NAME" "$UNIT_PATH"
install -m 0644 -o root -g root "$APP_DIR/deploy/vps/logrotate.conf" "$LOGROTATE_PATH"
systemctl daemon-reload

# Tighten any existing secrets from an earlier run without reading them.
if [ -f "$HERMES_HOME/.env" ]; then
  chown "$SERVICE_USER:$SERVICE_GROUP" "$HERMES_HOME/.env"
  chmod 0600 "$HERMES_HOME/.env"
fi
if [ -f "$SECRETS_DIR/google-service-account.json" ]; then
  chown "$SERVICE_USER:$SERVICE_GROUP" "$SECRETS_DIR/google-service-account.json"
  chmod 0600 "$SECRETS_DIR/google-service-account.json"
fi

if systemctl is-active --quiet "$UNIT_NAME"; then
  log "Service $UNIT_NAME is already active; it was NOT restarted by this script."
else
  log "Service $UNIT_NAME is installed but not running."
fi

cat <<EOF

Installation complete. Next steps on the VPS (in order):

  1. Enter secrets as the service user (hidden prompts; never in chat/shell history):
       sudo hermes-philosophy python3 $APP_DIR/scripts/configure_local.py

  2. Apply config, SOUL.md and the philosophy plugin:
       sudo hermes-philosophy python3 $APP_DIR/scripts/setup_local.py

  3. Verify DeepSeek key, Telegram token, Drive folder access and lockdown:
       sudo hermes-philosophy python3 $APP_DIR/scripts/check_setup.py

  4. STOP the local Mac gateway BEFORE starting this one (same bot token = one poller):
       sudo systemctl enable --now $UNIT_NAME

  5. Verify service, permissions, ports and setup:
       sudo bash $APP_DIR/deploy/vps/verify.sh

See $APP_DIR/docs/VPS_DEPLOYMENT.md for the full runbook.
EOF
