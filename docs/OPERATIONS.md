# Operations notes

All commands assume you are in the project folder (`philosophy-agent`). Use
`./scripts/hermes-local` for every Hermes command — it always points at this
project's dedicated `runtime/hermes-home`, never `~/.hermes` and never the
accountability bot's home.

## Start / stop the bot

```bash
./scripts/hermes-local gateway run      # run in foreground (Ctrl+C stops it)
./scripts/hermes-local gateway status   # check whether it is running
# After a config change: Ctrl+C the foreground gateway, then run `gateway run` again.
```

A foreground gateway runs only while that Terminal window is open and the
machine is awake. The accountability bot runs its own separate gateway; you can
run both at once in separate Terminal windows (different Hermes homes, different
Telegram bot tokens).

## Health checks

```bash
python3 scripts/check_setup.py            # everything, no secret values printed
./scripts/hermes-local doctor
./scripts/hermes-local plugins list --plain
./scripts/hermes-local tools list --platform telegram
```

Logs live under `runtime/hermes-home/logs/` (`gateway.log`, `errors.log`).

## Change configuration or rulebook

- Rulebook: edit `config/SOUL.md`, then run `python3 scripts/setup_local.py`.
- Hermes config: edit `config/config.yaml.template`, then `python3 scripts/setup_local.py`;
  it backs up the old runtime config first.
- Plugin code: edit `connector/philosophy/`, commit to Git, then
  `python3 scripts/setup_local.py` (or run
  `./scripts/hermes-local plugins install "file://$PWD#connector/philosophy" --force --yes-deps --enable`).
- Secrets / folder link / key file: re-run `python3 scripts/configure_local.py`
  (press Enter to keep values). Restart the gateway afterwards.
- Model ID or reasoning level: edit `model.default` / `agent.reasoning_effort` in
  `config/config.yaml.template`, run `setup_local.py`, verify with
  `check_setup.py`, restart gateway.

## Change the philosophy documents

Edit the markdown files in the Drive folder as usual. The bot reads the current
folder contents on every question — no restart or re-index needed. Adding a new
document is automatically picked up the next time you ask anything.

## What the bot can and cannot do

- Can: read every `.md`/`.markdown` file (and Google Doc) in the one configured
  Drive folder via `read_philosophy_library`.
- Cannot: edit/delete Drive files, read other folders or the accountability
  Sheet, browse the web, run commands, schedule check-ins, or remember anything
  across chats.
