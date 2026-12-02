# Rosehill Watch

Keyword alerts for [rosehillonline.ca](https://rosehillonline.ca) (Burlington and Fort Erie auctions).

Every hour it reads every lot in every open auction, checks them against your `watchlist.yml`, and:

- **pushes a phone alert** when a new matching lot appears
- **pushes a "closing soon" reminder** a few hours before a matched lot closes (default 4h)
- **updates a dashboard** with all your matches, sorted by closing time, plus a search box over every open lot
- **warns you** if the site blocks the checker or changes its layout, so it never fails silently

Tapping an alert opens the lot page so you can watch or bid. It never bids for you.

Runs free on GitHub (Actions + Pages). Nothing to keep running on your computer.

---

## Setup (about 10 minutes)

### 1. Get the phone app for alerts
1. Install **ntfy** ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy) / [iPhone](https://apps.apple.com/app/ntfy/id1625396347)). Free, no account.
2. Tap **+** and subscribe to a topic name that's hard to guess, e.g. `rosehill-hamza-7q4k2x`.
   Anyone who knows the topic name can read it, so treat it like a password.

### 2. Put this code on GitHub
1. Create a new **public** repository called `rosehill-watch` at https://github.com/new
   (public is what makes Actions and Pages free; your watchlist will be visible, your ntfy topic won't be).
2. Click **uploading an existing file**, drag in everything from this folder (including the `.github` folder), and commit.

### 3. Add your topic as a secret
**Settings > Secrets and variables > Actions > New repository secret**
- Name: `NTFY_TOPIC`
- Value: the topic from step 1

### 4. Turn on the dashboard
**Settings > Pages > Build and deployment > Source: GitHub Actions**

### 5. Run it
**Actions** tab > enable workflows if asked > **Rosehill Watch** > **Run workflow**.

After about 2 minutes you'll get a "Rosehill Watch is live" push, and the dashboard will be at:
`https://<your-github-username>.github.io/rosehill-watch/`

Add it to your phone's home screen for an app-like icon.

---

## Editing what you watch

Open `watchlist.yml` on GitHub (there's an **Edit watchlist** link at the bottom of the dashboard) and edit in the browser. Saving it triggers an immediate re-check.

```yaml
- name: Stand mixer
  keywords: ["kitchenaid mixer", "stand mixer"]   # any phrase; all words in a phrase must appear
  exclude: [attachment, bowl only]                 # skip if any of these appear
  max_bid: 120                                     # optional: no pushes once bidding passes this
  location: Burlington                             # optional: only this location's auctions
```

Tips
- Keep keywords specific to cut noise: `"air fryer"` instead of `fryer`.
- Matching uses word starts, so `mixer` also catches `mixers`, but `pan` won't match `japan`.
- Lots over your `max_bid` still appear on the dashboard (tagged *Over budget*), just without pushes.
- Use **Search all lots** on the dashboard to explore before adding a keyword. (Rosehill's own search needs a login; this one doesn't.)

## Settings worth knowing (top of `watchlist.yml`)

| Setting | Default | What it does |
|---|---|---|
| `closing_reminder_hours` | 4 | How early the "closing soon" push fires |
| `notify_new_matches` | true | Turn off to get only closing reminders |
| `max_individual_alerts` | 5 | Above this many new matches in one run, you get one summary push instead |

## Optional: email digest
Add these secrets too: `SMTP_HOST` (`smtp.gmail.com`), `SMTP_PORT` (`587`), `SMTP_USER` (your Gmail), `SMTP_PASS` (a Gmail **app password**, not your normal password), `EMAIL_TO`.

## Good to know
- **Closing times**: the time shown is when that auction *starts* closing (7:00 PM). Lots close one every ~7 seconds in lot order, and any late bid adds 2 minutes, so a high lot number can close an hour or more later.
- **Load on Rosehill**: each run reads ~25 lots per page with a pause between pages (roughly 60 to 80 page loads per hour for two open auctions). It's light, but don't drop the schedule below hourly.
- **If Rosehill blocks GitHub's servers** you'll get a "Rosehill Watch problem" push. Fallback: run it on your own PC (below).
- **GitHub pauses schedules after 60 days with no repo activity.** The checker commits a tiny state update daily to prevent that; if it ever stops, the Actions tab will show a button to re-enable it.

## Running on your own computer instead
```bash
pip install -r requirements.txt
set NTFY_TOPIC=rosehill-hamza-7q4k2x      # Windows (use export on Mac/Linux)
python watch.py                           # one check; schedule hourly with Task Scheduler
python watch.py --dry-run                 # prints alerts instead of sending them
```
Open `docs/index.html` through a local server (`python -m http.server -d docs`) to see the dashboard.

## Files
- `watch.py`: scraper, matcher, alerts
- `watchlist.yml`: what to look for
- `docs/index.html`: dashboard
- `state/seen.json`: which lots you've already been alerted about
- `.github/workflows/watch.yml`: hourly schedule
- `tests/make_fixture.py`: offline test pages (`python tests/make_fixture.py /tmp/fx && python watch.py --dry-run --fixture /tmp/fx`)
