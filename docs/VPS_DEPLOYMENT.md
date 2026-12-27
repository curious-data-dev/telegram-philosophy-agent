# VPS deployment runbook

This moves the Philosophy Advisor from the Mac to a small Ubuntu 24.04 VPS so
it runs 24/7. The bot, rulebook, philosophy plugin, Google Drive folder,
Telegram bot, and DeepSeek key stay the same. Only the host changes.

This deployment is completely separate from the accountability partner:

| | Accountability partner | Philosophy Advisor |
|---|---|---|
| Code | `/opt/hermes-accountability` | `/opt/hermes-philosophy` |
| Hermes data | `/srv/hermes/home` | `/srv/hermes-philosophy/home` |
| Secrets | `/srv/hermes/secrets` | `/srv/hermes-philosophy/secrets` |
| Service user | `hermes` | `hermes-philosophy` |
| Env file | `/etc/default/hermes-accountability` | `/etc/default/hermes-philosophy` |
| Helper | `/usr/local/bin/hermes-accountability` | `/usr/local/bin/hermes-philosophy` |
| systemd unit | `hermes-accountability.service` | `hermes-philosophy.service` |

Both can run on the same VPS without touching each other. Each has its own
Telegram bot token and only one gateway may poll a given token.

The service uses outbound HTTPS only (Telegram long polling, DeepSeek API,
Google Drive API). It opens **no listening ports**; do not publish 9119, 9120,
or 8642.

## Data security (read this first)

- **No secrets in Git.** The repository contains code, docs, and tests only —
  never `.env`, API keys, bot tokens, service-account JSON, or personal
  philosophy documents. Runtime and secret paths are ignored by `.gitignore`.
- **Secrets on the VPS live in two owner-only files:** `/srv/hermes-philosophy/home/.env`
  and `/srv/hermes-philosophy/secrets/google-service-account.json` (mode 600,
  owned by `hermes-philosophy`, parent dirs mode 700). Never copy them into
  chat, Git, or logs.
- **Separate unprivileged service user.** The gateway runs as
  `hermes-philosophy` (no login shell) with systemd hardening
  (`ProtectSystem=strict`, `ProtectHome=true`, empty capability set,
  `UMask=0077`, no new privileges), and can write only `/srv/hermes-philosophy`
  and `/opt/hermes-philosophy/runtime`.
- **Least-privilege Google access.** The philosophy plugin is read-only
  (`drive.readonly`) and only ever reads the single Drive folder ID from
  `.env`; the service account is shared with that folder as **Viewer** only.
  The same service-account key may be reused from the accountability setup;
  each service gets its own private copy with mode 600.
- **Restricted service-account file.** Google's API access is limited to the
  resources explicitly shared with the service-account email (the
  accountability Sheet and the philosophy folder). Do not share other Drive
  content with it.
- **Rotate/revoke when needed:** remove the service account from the folder's
  Share list to revoke philosophy access; rotate keys in Google Cloud and
  re-run `configure_local.py` on both services if a key is ever exposed.
- **Transport:** Telegram and DeepSeek see message content. This is private to
  your account but not end-to-end encrypted.

## Before you start — things you need

1. **DeepSeek API key** (you can reuse the accountability key or create a
   dedicated one; optionally set a monthly spending cap). Enter it on the VPS
   through hidden prompts — never paste it into chat.
2. **VPS access:** Ubuntu 24.04+ with a non-root `sudo` user reachable by SSH
   key (or root, if that is how you manage it).
3. **Bot details:** the Philosophy Advisor Telegram bot token and your numeric
   Telegram user ID. **Only one gateway may poll this bot token** — the local
   Mac gateway must be stopped at cutover.
4. **Google:** the existing service-account JSON key file and your philosophy
   Drive folder link/ID.

## Step 1 — Prepare the VPS (one-time, if not already done)

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y curl git python3 rsync ufw unattended-upgrades

# Firewall: allow SSH only (add Tailscale later if you use it)
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw enable
sudo ufw status verbose
```

Keep SSH key-only and never open 9119, 9120, or 8642 in the OS firewall or the
VPS provider firewall.

## Step 2 — Install the code on the VPS

On the **VPS**, clone the repository and run the installer as root:

```bash
sudo git clone https://github.com/curious-data-dev/telegram-philosophy-agent.git /opt/hermes-philosophy
sudo bash /opt/hermes-philosophy/deploy/vps/install.sh
```

The repository includes `.git` because Hermes's plugin installer installs the
philosophy plugin from the local Git repository. No local runtime or secrets
are downloaded.

What the installer does:

- Puts the code at `/opt/hermes-philosophy` (owned by `hermes-philosophy`).
- Creates the unprivileged `hermes-philosophy` system user (no login shell).
- Creates `/srv/hermes-philosophy`, `/srv/hermes-philosophy/home`, and
  `/srv/hermes-philosophy/secrets` as mode `700`.
- Installs pinned Hermes Agent **v1.1.1** for Linux and its managed Python into
  `/opt/hermes-philosophy/runtime` and `/srv/hermes-philosophy/home`.
- Installs the hardened systemd unit, log rotation, `/etc/default/hermes-philosophy`,
  and the `sudo hermes-philosophy ...` helper.
- **Does not start or enable the gateway** — that waits until cutover.

Re-running the installer later is safe and will not restart an active service.

### Updating an existing VPS later

```bash
sudo hermes-philosophy git -C /opt/hermes-philosophy pull --ff-only
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/setup_local.py
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/check_setup.py
sudo systemctl restart hermes-philosophy
sudo bash /opt/hermes-philosophy/deploy/vps/verify.sh
```

## Step 3 — Enter secrets on the VPS

Transfer the Google service-account JSON from the Mac to the VPS first. On the
**Mac**:

```bash
scp personal-agent/runtime/secrets/google-service-account.json root@YOUR_VPS_IP:/tmp/google-service-account.json
```

On the **VPS**, make it readable only by the service user:

```bash
sudo chown hermes-philosophy:hermes-philosophy /tmp/google-service-account.json
sudo chmod 600 /tmp/google-service-account.json
```

Now run the configuration helper on the VPS (hidden prompts; values are never
echoed or put in shell history):

```bash
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/configure_local.py
```

Answer the prompts:

1. **DeepSeek API key:** paste the key for this VPS.
2. **New Telegram bot token:** paste the Philosophy Advisor bot token.
3. **Your numeric Telegram user ID:** your owner ID.
4. **Home chat ID:** press Enter to use your user ID.
5. **Drive folder link or ID:** paste your philosophy folder URL/ID.
6. **Path to Google JSON key:** `/tmp/google-service-account.json` (it is copied
   to `/srv/hermes-philosophy/secrets/google-service-account.json` with mode 600).

After it saves, remove the temporary upload:

```bash
sudo rm -f /tmp/google-service-account.json
```

Secrets are now at `/srv/hermes-philosophy/home/.env` (mode 600) and
`/srv/hermes-philosophy/secrets/google-service-account.json` (mode 600). Never
copy them into chat, Git, or logs.

## Step 4 — Apply config, rulebook, and plugin

On the **VPS**:

```bash
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/setup_local.py
```

## Step 5 — Verify before cutover

```bash
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/check_setup.py
```

Expect all checks to pass:

- DeepSeek key works and `deepseek-flash` is available.
- Telegram token works for the Philosophy Advisor bot (this only calls `getMe`;
  it does not poll updates).
- Google key is mode 600 and the Drive folder is reachable with your markdown
  documents.
- Config/SOUL/plugin are in place and tools are philosophy-only on cli,
  telegram, and cron; memory is absent.

If this fails, fix the issue before cutover. Do not start the service yet.

## Step 6 — Cutover (only one poller)

1. **Stop the local Mac gateway.** On the Mac:

   ```bash
   cd /path/to/philosophy-agent
   ./scripts/hermes-local gateway status
   ```

   Stop it (kill its PID from the status output or `pgrep -fl 'philosophy-agent.*gateway run'`),
   then confirm it is not running. Do not restart the local gateway after this
   point (unless rolling back).

2. **Start the VPS gateway** (enable at boot and start now):

   ```bash
   sudo systemctl enable --now hermes-philosophy
   systemctl status hermes-philosophy --no-pager
   journalctl -u hermes-philosophy -n 80 --no-pager
   ```

   Look for Telegram connected. If Telegram reports a conflict or another
   poller, the local gateway is still running — stop it.

3. **Run the VPS verification script:**

   ```bash
   sudo bash /opt/hermes-philosophy/deploy/vps/verify.sh
   ```

   It checks the service is active/enabled, systemd hardening directives,
   directory/secret permissions, Hermes version, full `check_setup.py`,
   forbidden ports 9119/9120/8642, and prints all listening TCP sockets.

4. **In Telegram:** send `/sethome` once to the Philosophy Advisor bot (if not
   already set with this bot token), then ask a question and confirm the answer
   follows the new plain-language shape with the `From your notes:` line.

## Step 7 — Post-cutover checks

- **Second Telegram account allowlist:** another account messaging the bot must
  get no reply (silently ignored).
- **Data access check:** only the philosophy folder is shared with the service
  account as Viewer; the accountability Sheet remains as before; `ss -ltnp`
  shows only SSH/Tailscale; `ufw status` is active.
- **Cost:** check the DeepSeek dashboard for the key's usage and set a monthly
  cap if desired.
- **Reboot test (optional but recommended):** `sudo reboot`, reconnect, and
  confirm `systemctl status hermes-philosophy` is active with Telegram
  reconnected in logs.

## Step 8 — Cleanup, rotation, operations

- **Revoke any old local-only DeepSeek key** after the VPS is verified. Keep
  the key only on the VPS (and your password manager if needed).
- **Never run the Mac gateway with the same Telegram bot token while the VPS
  service is active.** Only one poller per token.
- **Logs:** service stdout/stderr in `journalctl -u hermes-philosophy`; Hermes
  logs under `/srv/hermes-philosophy/home/logs/` rotate weekly (8 weeks) via
  `/etc/logrotate.d/hermes-philosophy`.
- **Backups:** the Drive folder of philosophy documents remains your primary
  backup. VPS snapshots include `/srv/hermes-philosophy/secrets` — restrict
  snapshot access accordingly.
- **Updates:** pinned to Hermes v1.1.1. Do not run `hermes update` in
  production. Update deliberately: commit and push to GitHub, pull on the VPS
  (`sudo hermes-philosophy git -C /opt/hermes-philosophy pull --ff-only`), run
  `setup_local.py` and `check_setup.py`, restart `hermes-philosophy`, and run
  `verify.sh`.
- **Rollback:** `sudo systemctl disable --now hermes-philosophy`, then restart
  the local Mac gateway if you need to roll back. Because the philosophy
  documents live in Drive, no data migration is needed.

## Changing secret values later

```bash
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/configure_local.py
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/setup_local.py
sudo systemctl restart hermes-philosophy
sudo hermes-philosophy python3 /opt/hermes-philosophy/scripts/check_setup.py
```

## Troubleshooting

| Symptom | Check / fix |
|---|---|
| Service stops or loops | `journalctl -u hermes-philosophy -n 100 --no-pager` |
| `check_setup.py` says DeepSeek key fails | Re-enter the key with `configure_local.py`; confirm `deepseek-flash` is in its model list |
| Telegram conflict / no replies | Confirm the local Mac gateway is stopped; only one process may poll the bot token |
| Telegram unauthorized DM | Expected: silently ignored, no reply, no session |
| Google permission/credential error | Check key mode 600 and that **Google Drive API** is enabled in the service account's Cloud project and the folder is shared as Viewer |
| Permission denied on runtime files | `sudo chown -R hermes-philosophy:hermes-philosophy /srv/hermes-philosophy /opt/hermes-philosophy/runtime`; keep dirs 700 and `.env`/JSON 600 |
| Need to stop/restart | `sudo systemctl stop hermes-philosophy` / `sudo systemctl restart hermes-philosophy` |
| Need to verify again | `sudo bash /opt/hermes-philosophy/deploy/vps/verify.sh` |
