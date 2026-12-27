# Philosophy Advisor

A private Telegram coach that answers "what should I do?" using **your own
philosophy documents** — the markdown files in one Google Drive folder — and
cites the document and section it drew from. It never invents a philosophy you
don't hold.

This is a separate project and a separate bot from the accountability partner
(`personal-agent`):

- its own folder (`philosophy-agent/`), Hermes home, `.env`, and plugin
- its own **new** Telegram bot token
- read-only access to **one Drive folder only** (shared as Viewer with the
  existing service account)
- the philosophy documents stay in Drive as the source of truth

## How it works

```text
Your phone (Telegram)
      │  long polling, outbound HTTPS
      ▼
Hermes gateway (this project's own runtime/)
  ├─ rulebook: config/SOUL.md
  ├─ tools: philosophy connector ONLY (no memory, files, shell, web, cron)
  ├─ philosophy connector → Google Drive API (read-only) → one folder
  └─ DeepSeek API (deepseek-flash, high reasoning)
```

The connector's only tool is `read_philosophy_library`, which returns every
markdown document in the configured Drive folder. In v1 the whole library is
loaded on each question; with two ~3,000-token documents that is ~6k tokens per
question (roughly **$0.50/month** at 10 questions/day). Retrieval (picking only
relevant documents/sections) can be added later when the library grows to ~8–10
documents — the documents don't need to change format for that.

## What is in this folder

| Path | What it is |
|---|---|
| `config/SOUL.md` | Advisor rulebook (ground in the library, cite sources, never invent) |
| `config/config.yaml.template` | Hermes config: DeepSeek, high reasoning, lockdown, Telegram |
| `config/hermes.env.template` | Secret/setting names with placeholders (no real values) |
| `connector/philosophy/` | Custom Hermes plugin (`philosophy` toolset) + folder-scoped Drive reader |
| `scripts/` | `configure_local.py`, `setup_local.py`, `check_setup.py`, `install_hermes.sh`, `hermes-local` |
| `deploy/vps/` | Hardened VPS deployment bundle (systemd unit, installer, verifier, logrotate) |
| `docs/` | `GOOGLE_FOLDER_SETUP.md`, `OPERATIONS.md`, `VPS_DEPLOYMENT.md` |
| `tests/` | Unit tests + Hermes plugin contract check |
| `runtime/` | **Ignored by Git**: Hermes install/home, secrets, logs |

## Setup (once)

Do these in order. Never paste secrets into chat; the helper prompts for them
locally with hidden input.

1. **Install Hermes for this project** (pinned v1.1.1, own `runtime/`):
   ```bash
   python3 scripts/install_hermes.sh
   ```
   (You need `bash`/`curl`; re-running is safe.)

2. **Google setup** — follow [`docs/GOOGLE_FOLDER_SETUP.md`](docs/GOOGLE_FOLDER_SETUP.md):
   enable the **Google Drive API** in the same Google Cloud project as the
   existing service account, and share **only your philosophy folder** with the
   existing service-account email as **Viewer**.

3. **Create a second Telegram bot** with @BotFather (`/newbot`) — do not reuse
   the accountability bot's token. Get your numeric ID from @userinfobot.

4. **Store secrets locally** (DeepSeek key, new Telegram token/IDs, folder link,
   path to the existing service-account JSON key):
   ```bash
   python3 scripts/configure_local.py
   ```
   Writes `runtime/hermes-home/.env` and copies the key to
   `runtime/secrets/google-service-account.json` (both mode 600).

5. **Apply Hermes config, rulebook, and plugin**:
   ```bash
   python3 scripts/setup_local.py
   ```

6. **Verify everything**:
   ```bash
   python3 scripts/check_setup.py
   ```
   Checks DeepSeek, Telegram, Drive folder access (and counts your markdown
   docs), plugin/SOUL/config, and tool lockdown — without printing secrets.

7. **Start the gateway and test**:
   ```bash
   ./scripts/hermes-local gateway run
   ```
   In Telegram send `/start`, `/sethome`, then ask it a question like
   *"I'm stuck deciding what to focus on this week."* It should answer citing
   your documents and sections.

You can run the accountability bot's gateway and this one at the same time in
two Terminal windows (or separately); they use different Hermes homes and
different Telegram tokens.

## Running 24/7 on a VPS

See [`docs/VPS_DEPLOYMENT.md`](docs/VPS_DEPLOYMENT.md) for the hardened Ubuntu
24.04 deployment: separate unprivileged user `hermes-philosophy`,
owner-only secrets, systemd hardening, no listening ports, and its own
`/opt/hermes-philosophy` + `/srv/hermes-philosophy` paths so it never touches
the accountability bot's files.

## How to use it

- **Ask about a live situation:** e.g. "My analyst handed me a flawed
  recommendation — how should I review it?" / "I'm exhausted and keep scrolling
  at night; what should I do?" It reads the library, picks the relevant
  frameworks, cites them, and gives a concrete next step.
- **Ask what your notes say:** e.g. "What does my playbook say about someone
  missing a check?" It answers from the document with citations.
- **Not covered?** It will say "Your notes don't cover this yet" rather than
  invent a philosophy.

## Security and privacy summary

- Only your numeric Telegram account is allowlisted; other DMs are silently ignored.
- Only the `philosophy` plugin's toolset is enabled on CLI, Telegram, and cron.
  Hermes's memory toolset, `MEMORY.md`/`USER.md` injection, background review,
  and skill curator are disabled, so the Drive folder is the only durable
  model-accessible data.
- The service account has no project roles; the only things shared with it are
  the accountability Sheet (Editor) and this philosophy folder (**Viewer**).
  The connector requests only the `drive.readonly` OAuth scope and only ever
  reads the one folder ID from `.env` — the model cannot choose another folder
  or file.
- No write tools, no shell, no browser, no web search, no Gmail/other Sheets.
- Secrets live only under `runtime/` (mode 600) and are excluded by `.gitignore`.
- Telegram and DeepSeek see message content; this is private to your account
  but **not end-to-end encrypted**.

## Not in v1 (possible next steps)

- Editing/adding philosophy documents from Telegram (Capture flow)
- Retrieval when the library reaches ~8–10 documents
- Proactive nudges/check-ins
- Connecting open problems from the accountability Sheet to relevant philosophies
