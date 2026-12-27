# Google Drive folder + service-account setup (click-by-click)

You will do this once. It gives the Philosophy Advisor **read-only access to
one Drive folder** — your philosophy documents — using the service account you
already created for the accountability partner. You never give this bot your
Google password, and it cannot see the rest of your Drive.

**Time:** about 5–10 minutes. **Cost:** free.

> Never paste the downloaded JSON key, API keys, or tokens into chat. Keep the
> key file on your Mac only.

---

## Part A — Confirm the folder

1. Make sure the philosophy documents are `.md` files (plain markdown) inside
   your philosophy Google Drive folder. You can also use subfolders; the
   connector reads `.md`/`.markdown` files (and Google Docs) recursively.
2. You can edit them in Drive at any time; the bot reads the current contents
   on each question, so no re-indexing step is needed.

## Part B — Reuse the existing Google Cloud project and service account

You already have a Google Cloud project with a service account from the
accountability bot setup (the one whose email ends in
`@...iam.gserviceaccount.com`). We reuse it — no new service account, no new
key download.

1. Go to <https://console.cloud.google.com/> and select that same project (the
   one that owns the accountability service account).
2. Open **APIs & Services** → **Library**.
3. Search for `Google Drive API`.
4. Click **Google Drive API** → **Enable**. Wait until it says enabled.
   - You do **not** need to enable anything else, and you do **not** need to
     add billing.

## Part C — Share only the philosophy folder with the service account

1. Open your philosophy folder in Google Drive.
2. Click **Share** (top-right).
3. Paste the service-account email into "Add people and groups". You can find
   it in one of two places:
   - in the accountability setup file
     `personal-agent/runtime/secrets/google-service-account.json` under
     `"client_email"`, or
   - in Google Cloud: **IAM & Admin → Service Accounts →** the accountability
     service account → copy the email.
4. Set the role to **Viewer** (not Editor — this bot only reads).
5. Click **Send** / **Share**. If Google warns the service account is outside
   your organization, continue anyway.
6. Do not share any other Drive folder or file with this service account
   (the accountability Sheet is already shared separately as Editor).

## Part D — Store the folder link and key locally with the helper

Open Terminal in the `philosophy-agent` project folder and run:

```bash
python3 scripts/configure_local.py
```

When you reach the Google questions:

- **Drive folder link or ID:** paste the full folder URL from your browser
  (it looks like `https://drive.google.com/drive/folders/<folder-id>?usp=share_link`).
- **Path to the JSON key file:** drag the existing key file into Terminal and press
  Enter — usually `personal-agent/runtime/secrets/google-service-account.json`,
  or the original downloaded JSON key if you still have it.

The helper copies the key to `runtime/secrets/google-service-account.json`
(owner-only permissions), writes the folder ID and key path into
`runtime/hermes-home/.env` (mode 600), and prints the service-account email so
you can double-check Part C.

## Part E — Verify access

```bash
python3 scripts/check_setup.py
```

Look for a line like:

```text
✓ Google Drive folder access — connected to '<folder name>'; 2 markdown document(s), 26000 characters
```

(You can run this check before configuring Telegram/DeepSeek too; other checks
will fail until `configure_local.py` is complete.)

## If something fails

| Symptom | What it means | Fix |
|---|---|---|
| `HTTP 404` / "folder was not found" | Folder is not shared with the service account, or wrong folder ID | Re-check Part C: exact `client_email`, role **Viewer**; paste the folder URL again in `configure_local.py` |
| `HTTP 403` / "Google Drive refused access" | Google Drive API is not enabled in the service account's project, or folder not shared | Part B: enable **Google Drive API** in the same project; Part C: share folder |
| "No markdown documents were found" | Folder has no `.md` files (or only `.gdoc` link shortcuts) | Upload the `.md` files directly into the folder (not shortcuts) |
| "The philosophy folder is too large to load in full" | Total markdown text exceeds the current cap (~250,000 characters) | Reduce the number/size of documents for now; retrieval can be added later |
| "Could not initialise Google Drive access" | Key file path is wrong or file is not a valid service-account JSON | Re-run `python3 scripts/configure_local.py` and drag the JSON key in again |
| "Google client libraries are not installed" | Plugin dependencies were not installed into Hermes's Python | Re-run `python3 scripts/setup_local.py` |

## How to revoke access later

- Remove the service account from the **philosophy folder's Share** list (the
  accountability Sheet and all other resources stay as they are), or
- Delete/rotate the key in Google Cloud: **IAM & Admin → Service Accounts →**
  the accountability service account **→ Keys**, then re-run
  `python3 scripts/configure_local.py` in both projects with the new key.

To fully split the bots later, create a new service account for philosophy,
share only the folder with it as Viewer, and re-run `configure_local.py` here
with the new key. No code changes needed.
