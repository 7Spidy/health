# health-sync

Every morning at 07:10 IST a GitHub Action pulls WHOOP (official API v2) and Platewise
daily totals and upserts one row per date into the **Health Daily** Notion database
(Life OS 2027 → Health). A Claude scheduled task reads it at 08:00 IST for a short daily
note, and at 09:00 IST on Saturday for the weekly review.

```
WHOOP API v2 ─┐
              ├─> GitHub Action (07:10 IST, last 3 days) ─> Notion: Health Daily ─> Claude (daily + Saturday)
Platewise  ───┘   /api/sync/daily-totals
```

## One-time setup

**Keep this repo private.** GitHub turns off scheduled workflows in public repos after
60 days without commits. A private repo also keeps your health code out of view. One run
a day uses about 1 minute of the 2,000 free minutes a month.

1. **WHOOP app.** At developer.whoop.com create an app. Scopes: `read:recovery read:sleep
   read:cycles read:workout read:profile read:body_measurement offline`. Redirect URL:
   `http://localhost:8765/callback`. Note the Client ID and Secret.
2. **Platewise.** In Vercel → platewise → Settings → Environment Variables add:
   - `PLATEWISE_SYNC_TOKEN`: a random string, at least 32 characters (`openssl rand -hex 32`)
   - `SYNC_USER_EMAIL`: your login email
   Then deploy the branch that adds `api/sync/daily-totals.js`.
3. **Notion.** At notion.so/profile/integrations create an internal integration
   (read + update + insert content). Open the **Health** page → ••• → Connections → add it.
4. **GitHub PAT.** Create a fine-grained token, this repo only, permission
   *Secrets: Read and write*. The job needs it because WHOOP rotates the refresh token
   on every use, and the new one has to be saved back to the repo secret.
5. **Repo secrets** (Settings → Secrets and variables → Actions):
   `WHOOP_CLIENT_ID`, `WHOOP_CLIENT_SECRET`, `GH_PAT`, `PLATEWISE_URL`,
   `PLATEWISE_SYNC_TOKEN`, `NOTION_TOKEN`.
6. **First WHOOP token**, on your laptop:
   ```bash
   pip install -r requirements.txt
   WHOOP_CLIENT_ID=... WHOOP_CLIENT_SECRET=... python -m health_sync.auth --set-secret 7Spidy/health
   ```
   (Without the `gh` CLI, drop `--set-secret` and paste the printed token into the
   `WHOOP_REFRESH_TOKEN` secret.)
7. **Backfill.** Actions → Health sync → Run workflow → days `62`. After that it runs on
   its own and syncs the last 3 days each morning, so late-scored sleep corrects itself.

## If it breaks

- **WHOOP 400/401 on refresh**: the refresh token chain broke (for example a run failed
  between refresh and save). Rerun step 6.
- **Platewise 401**: the token in Vercel and in the repo secret differ.
- **Notion 404**: the integration isn't connected to the Health page.
- A WHOOP failure doesn't block the food sync, and the reverse is also true. The run is
  marked failed so GitHub emails you.

## Data rules

- Sleep, recovery, HRV and RHR on date D come from the sleep that ended on D's morning
  (as in the WHOOP app). Strain, workouts and food are from day D.
- Zone minutes use WHOOP's heart-rate-reserve zones, summed over workouts. Pilates
  (daily physio) is counted as **Physio min** and left out of the zone totals.
- Days with no meals logged get `Meals logged = 0` and empty nutrient fields, so
  averages skip them.
- The job never writes **Daily note**. That column belongs to Claude.

## Dev

```bash
pip install -r requirements.txt pytest && pytest -q
python -m health_sync.main --days 3 --dry-run   # needs the env vars; prints rows
```
