#!/usr/bin/env python3
"""
Rosehill Online watcher.

Scans every open auction on https://rosehillonline.ca, matches lots against
watchlist.yml, sends push/email alerts, and writes JSON for the dashboard.

Usage:
    python watch.py               # normal run (scrape, alert, write files)
    python watch.py --dry-run     # scrape + match, print alerts instead of sending
    python watch.py --fixture DIR # parse saved HTML instead of hitting the site (testing)

Alert channels (set as environment variables / GitHub Actions secrets):
    NTFY_TOPIC   push notifications via the free ntfy app (https://ntfy.sh)
    NTFY_SERVER  optional, defaults to https://ntfy.sh
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, EMAIL_TO   optional email digest
"""
from __future__ import annotations

import argparse
import json
import os
import re
import smtplib
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml
from bs4 import BeautifulSoup

BASE = "https://rosehillonline.ca"
SITE_TZ = ZoneInfo("America/Toronto")
ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "state" / "seen.json"
OUT_DIR = ROOT / "docs"
USER_AGENT = "RosehillWatch/1.0 (personal keyword alert script; low frequency)"
REQUEST_DELAY = 0.8      # seconds between page requests, to be polite
MAX_PAGES = 200          # hard safety cap per auction
PRUNE_DAYS = 30          # forget lots we haven't seen for this long

EVENT_RE = re.compile(r"/Event/Details/(\d+)/")
LOT_RE = re.compile(r"/Event/LotDetails/(\d+)/")


# --------------------------------------------------------------------------- models

@dataclass
class Lot:
    lot_id: str
    lot_no: str
    title: str
    subtitle: str
    url: str
    img: str
    price: float | None
    min_bid: float | None
    bids: int
    closes_at: str | None          # ISO 8601 with offset
    auction_id: str = ""
    auction_title: str = ""
    watch: list[str] = field(default_factory=list)
    over_budget: bool = False

    @property
    def text(self) -> str:
        return f"{self.title} {self.subtitle}".lower()

    def closes_dt(self) -> datetime | None:
        return datetime.fromisoformat(self.closes_at) if self.closes_at else None


@dataclass
class Auction:
    auction_id: str
    title: str
    url: str
    lots_scanned: int = 0
    status: str = "open"


# --------------------------------------------------------------------------- fetching

class Fetcher:
    def __init__(self, fixture_dir: Path | None = None):
        self.fixture_dir = fixture_dir
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-CA,en;q=0.9"})
        self.requests_made = 0

    def get(self, path: str, params: dict | None = None) -> str:
        if self.fixture_dir:
            return self._fixture(path, params)
        if self.requests_made:
            time.sleep(REQUEST_DELAY)
        url = path if path.startswith("http") else BASE + path
        last_err = None
        for attempt in range(3):
            try:
                r = self.session.get(url, params=params, timeout=30)
                self.requests_made += 1
                if r.status_code in (403, 429, 503) and ("cloudflare" in r.text.lower() or "challenge" in r.text.lower()):
                    raise BlockedError(f"{url} returned {r.status_code} (bot protection)")
                r.raise_for_status()
                if "/Account/LogOn" in r.url:
                    raise BlockedError(f"{url} redirected to login")
                return r.text
            except BlockedError:
                raise
            except Exception as e:  # network hiccup: back off and retry
                last_err = e
                time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"Failed to fetch {url}: {last_err}")

    def _fixture(self, path: str, params: dict | None) -> str:
        if path == "/":
            f = self.fixture_dir / "home.html"
        else:
            m = EVENT_RE.search(path)
            page = (params or {}).get("page", 0)
            f = self.fixture_dir / f"event_{m.group(1)}_p{page}.html"
        return f.read_text(encoding="utf-8") if f.exists() else "<html></html>"


class BlockedError(RuntimeError):
    pass


# --------------------------------------------------------------------------- parsing

def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def to_float(s: str | None) -> float | None:
    if not s:
        return None
    s = re.sub(r"[^\d.]", "", s)
    try:
        return float(s) if s else None
    except ValueError:
        return None


def parse_home(html: str) -> list[Auction]:
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, Auction] = {}
    for a in soup.select('a[href*="/Event/Details/"]'):
        href = a.get("href", "")
        m = EVENT_RE.search(href)
        if not m:
            continue
        aid = m.group(1)
        title = clean(a.get_text())
        path = href.split("?")[0]
        url = path if path.startswith("http") else BASE + path
        if aid not in found:
            found[aid] = Auction(aid, title, url)
        elif len(title) > len(found[aid].title):
            found[aid].title = title
    for au in found.values():
        if not au.title:  # fall back to the URL slug
            au.title = au.url.rstrip("/").split("/")[-1].replace("-", " ")
    return list(found.values())


def parse_lots(html: str, auction: Auction) -> list[Lot]:
    soup = BeautifulSoup(html, "html.parser")
    lots = []
    for panel in soup.select(".panel.listing"):
        a = panel.select_one("h2.title a") or panel.select_one('a[href*="/Event/LotDetails/"]')
        if not a:
            continue
        href = a.get("href", "")
        m = LOT_RE.search(href)
        section = panel.find_parent(attrs={"data-listingid": True})
        lot_id = (section.get("data-listingid") if section else None) or (m.group(1) if m else None)
        if not lot_id:
            continue
        raw_title = clean(a.get_text())
        lot_no, title = "", raw_title
        tm = re.match(r"Lot\s+(\S+)\s*-\s*(.*)", raw_title, re.I)
        if tm:
            lot_no, title = tm.group(1), tm.group(2)
        sub = panel.select_one("h3.subtitle")
        img = panel.select_one("img")
        price_el = panel.select_one(".awe-rt-CurrentPrice.price:not(.ended) .NumberPart") or \
            panel.select_one(".awe-rt-CurrentPrice .NumberPart")
        min_el = panel.select_one(".Bidding_Listing_MinPrice .NumberPart") or \
            panel.select_one(".InlineQuickBid .NumberPart")
        bids_el = panel.select_one(".awe-rt-AcceptedListingActionCount")
        time_el = panel.select_one('[data-epoch="ending"][data-action-time]')
        closes = None
        if time_el:
            try:
                dt = datetime.strptime(time_el["data-action-time"], "%m/%d/%Y %H:%M:%S").replace(tzinfo=SITE_TZ)
                closes = dt.isoformat()
            except ValueError:
                pass
        path = href.split("?")[0]
        lots.append(Lot(
            lot_id=str(lot_id),
            lot_no=lot_no,
            title=title,
            subtitle=clean(sub.get_text()) if sub else "",
            url=path if path.startswith("http") else BASE + path,
            img=(img.get("src") or img.get("data-src") or "") if img else "",
            price=to_float(price_el.get_text()) if price_el else None,
            min_bid=to_float(min_el.get_text()) if min_el else None,
            bids=int(re.sub(r"\D", "", bids_el.get_text()) or 0) if bids_el else 0,
            closes_at=closes,
            auction_id=auction.auction_id,
            auction_title=auction.title,
        ))
    return lots


def scrape(fetcher: Fetcher, now: datetime, log) -> tuple[list[Auction], list[Lot]]:
    auctions = parse_home(fetcher.get("/"))
    log(f"Found {len(auctions)} auctions on the homepage")
    all_lots: list[Lot] = []
    for au in auctions:
        first = parse_lots(fetcher.get(au.url, None), au)
        if not first:
            au.status = "empty"
            log(f"  {au.title}: no lots, skipping")
            continue
        times = [l.closes_dt() for l in first if l.closes_dt()]
        if times and max(times) < now - timedelta(hours=1):
            au.status = "ended"
            log(f"  {au.title}: ended, skipping")
            continue
        lots = list(first)
        page = 1
        while page < MAX_PAGES:
            batch = parse_lots(fetcher.get(au.url, {"page": page}), au)
            if not batch:
                break
            lots.extend(batch)
            page += 1
        au.lots_scanned = len(lots)
        log(f"  {au.title}: {len(lots)} lots across {page} pages")
        all_lots.extend(lots)
    # de-dupe (the site occasionally repeats a lot across page boundaries)
    uniq = {l.lot_id: l for l in all_lots}
    return auctions, list(uniq.values())


# --------------------------------------------------------------------------- matching

def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, (str, int, float)):
        return [str(v)]
    return [str(x) for x in v]


def phrase_matches(phrase: str, text: str) -> bool:
    words = [w for w in re.split(r"\s+", phrase.lower().strip()) if w]
    return bool(words) and all(re.search(r"(?<![a-z0-9])" + re.escape(w), text) for w in words)


def match_lots(lots: list[Lot], watch: list[dict]) -> list[Lot]:
    matched = []
    for lot in lots:
        text = lot.text
        hits, budgets = [], []
        for w in watch:
            loc = w.get("location")
            if loc and loc.lower() not in lot.auction_title.lower():
                continue
            if not any(phrase_matches(p, text) for p in _as_list(w.get("keywords"))):
                continue
            if any(phrase_matches(p, text) for p in _as_list(w.get("exclude"))):
                continue
            hits.append(w.get("name") or _as_list(w.get("keywords"))[0])
            budgets.append(w.get("max_bid"))
        if hits:
            lot.watch = hits
            # over budget only if EVERY matching rule has a max_bid and the price beats all of them
            if lot.price is not None and budgets and all(b is not None for b in budgets):
                lot.over_budget = lot.price > max(float(b) for b in budgets)
            matched.append(lot)
    return matched


# --------------------------------------------------------------------------- alerts

def fmt_close(iso: str | None) -> str:
    if not iso:
        return "closing time unknown"
    dt = datetime.fromisoformat(iso).astimezone(SITE_TZ)
    return dt.strftime("%a %b %-d, %-I:%M %p")


def fmt_price(p: float | None) -> str:
    return f"${p:,.2f}" if p is not None else "n/a"


def lot_line(l: Lot) -> str:
    return f"Lot {l.lot_no}: {l.title} | {fmt_price(l.price)} ({l.bids} bids) | closes {fmt_close(l.closes_at)}"


class Notifier:
    def __init__(self, dry_run: bool):
        self.dry_run = dry_run
        self.topic = os.getenv("NTFY_TOPIC", "").strip()
        self.server = os.getenv("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        self.email_lines: list[str] = []

    def push(self, title: str, message: str, click: str | None = None, tags: list[str] | None = None,
             priority: int = 3):
        self.email_lines.append(f"{title}\n{message}\n{click or ''}\n")
        if self.dry_run or not self.topic:
            print(f"[push] {title} :: {message} :: {click or ''}")
            return
        payload = {"topic": self.topic, "title": title, "message": message,
                   "tags": tags or [], "priority": priority}
        if click:
            payload["click"] = click
            payload["actions"] = [{"action": "view", "label": "Open lot", "url": click}]
        try:
            requests.post(self.server, json=payload, timeout=20).raise_for_status()
        except Exception as e:
            print(f"ntfy push failed: {e}", file=sys.stderr)

    def send_email_digest(self, subject: str):
        host, to = os.getenv("SMTP_HOST"), os.getenv("EMAIL_TO")
        if not (host and to and self.email_lines) or self.dry_run:
            return
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = os.getenv("SMTP_USER", to)
        msg["To"] = to
        msg.set_content("\n".join(self.email_lines))
        try:
            with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=30) as s:
                s.starttls()
                if os.getenv("SMTP_USER"):
                    s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASS", ""))
                s.send_message(msg)
        except Exception as e:
            print(f"email failed: {e}", file=sys.stderr)


def run_alerts(matches: list[Lot], state: dict, settings: dict, now: datetime, notifier: Notifier) -> dict:
    seen = state.setdefault("lots", {})
    remind_h = float(settings.get("closing_reminder_hours", 4))
    notify_new = bool(settings.get("notify_new_matches", True))
    max_indiv = int(settings.get("max_individual_alerts", 5))
    stats = {"new": 0, "reminders": 0}
    first_run = not state.get("initialized")

    new_lots, remind_lots = [], []
    for l in matches:
        rec = seen.get(l.lot_id)
        if rec is None:
            rec = seen[l.lot_id] = {"first_seen": now.isoformat(), "alerted_new": False, "reminded": False}
            if not l.over_budget:
                new_lots.append(l)
        rec["last_seen"] = now.date().isoformat()  # day resolution keeps state commits rare
        rec["watch"] = l.watch
        cd = l.closes_dt()
        if cd and not rec["reminded"] and not l.over_budget and now < cd <= now + timedelta(hours=remind_h):
            remind_lots.append(l)

    # Closing-soon reminders (always individual: these are the ones you act on)
    for l in remind_lots:
        notifier.push(f"Closing soon: {', '.join(l.watch)}", lot_line(l), l.url, ["alarm_clock"], priority=4)
        seen[l.lot_id]["reminded"] = True
        stats["reminders"] += 1

    # New-match alerts
    if notify_new and new_lots:
        if first_run:
            notifier.push("Rosehill Watch is live",
                          f"Found {len(new_lots)} matching lots on the first scan. Open the dashboard to review them.",
                          tags=["white_check_mark"])
        elif len(new_lots) > max_indiv:
            by_watch: dict[str, int] = {}
            for l in new_lots:
                for w in l.watch:
                    by_watch[w] = by_watch.get(w, 0) + 1
            summary = ", ".join(f"{k}: {v}" for k, v in sorted(by_watch.items(), key=lambda x: -x[1]))
            notifier.push(f"{len(new_lots)} new matching lots", summary, tags=["bell"])
        else:
            for l in new_lots:
                notifier.push(f"New match: {', '.join(l.watch)}", lot_line(l), l.url, ["bell"])
    for l in new_lots:
        seen[l.lot_id]["alerted_new"] = True
    stats["new"] = len(new_lots)

    # prune old lots
    cutoff = (now - timedelta(days=PRUNE_DAYS)).date().isoformat()
    for lid in [k for k, v in seen.items() if v.get("last_seen", v["first_seen"])[:10] < cutoff]:
        del seen[lid]
    state["initialized"] = True
    return stats


# --------------------------------------------------------------------------- main

def load_json(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fixture", type=Path)
    ap.add_argument("--now", help="override current time (ISO), for testing")
    args = ap.parse_args()

    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=SITE_TZ)
    cfg = yaml.safe_load((ROOT / "watchlist.yml").read_text()) or {}
    settings, watch = cfg.get("settings") or {}, cfg.get("watch") or []
    state = load_json(STATE_FILE, {})
    notifier = Notifier(args.dry_run)
    log = lambda m: print(m, flush=True)
    errors = []

    fetcher = Fetcher(args.fixture)
    try:
        auctions, lots = scrape(fetcher, now, log)
    except BlockedError as e:
        auctions, lots = [], []
        errors.append(str(e))
    except Exception as e:
        auctions, lots = [], []
        errors.append(f"Scrape failed: {e}")

    if not errors and not lots and any(a.status == "open" for a in auctions):
        errors.append("Auctions are open but no lots were parsed. The site layout may have changed.")
    if not errors and not auctions:
        errors.append("No auctions found on the homepage. The site layout may have changed.")
    if errors:
        # alert at most once every 12h about problems, so a bad day doesn't spam you
        last = state.get("last_error_alert")
        if not last or datetime.fromisoformat(last) < now - timedelta(hours=12):
            notifier.push("Rosehill Watch problem", errors[0][:300], tags=["warning"])
            state["last_error_alert"] = now.isoformat()
        log("ERROR: " + "; ".join(errors))

    open_lots = [l for l in lots if not l.closes_dt() or l.closes_dt() > now - timedelta(minutes=30)]
    matches = match_lots(open_lots, watch)
    stats = run_alerts(matches, state, settings, now, notifier) if not errors else {"new": 0, "reminders": 0}
    notifier.send_email_digest(f"Rosehill Watch: {stats['new']} new, {stats['reminders']} closing soon")
    log(f"{len(open_lots)} open lots, {len(matches)} matches, {stats['new']} new, {stats['reminders']} reminders")

    # ---- write outputs
    state["last_run_date"] = now.date().isoformat()  # changes daily, keeps the schedule alive
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True))

    OUT_DIR.mkdir(exist_ok=True)
    if errors and not lots:
        # keep the last good dashboard data, just flag it as stale
        prev = load_json(OUT_DIR / "matches.json", None)
        if prev:
            prev["errors"] = errors
            prev["stale_since"] = prev.get("stale_since") or now.isoformat()
            (OUT_DIR / "matches.json").write_text(json.dumps(prev, indent=1))
            return 0
    seen = state.get("lots", {})
    matches.sort(key=lambda l: (l.closes_at or "9999", l.lot_no))
    repo = os.getenv("GITHUB_REPOSITORY", "")
    out = {
        "generated_at": now.isoformat(),
        "repo": repo,
        "watch_names": [w.get("name") for w in watch],
        "auctions": [asdict(a) for a in auctions],
        "matches": [dict(asdict(l), first_seen=seen.get(l.lot_id, {}).get("first_seen")) for l in matches],
        "errors": errors,
    }
    (OUT_DIR / "matches.json").write_text(json.dumps(out, indent=1))
    # compact index of every open lot so the dashboard can search all of them
    (OUT_DIR / "lots.json").write_text(json.dumps({
        "generated_at": now.isoformat(),
        "lots": [[l.lot_id, l.lot_no, l.title, l.subtitle, l.price, l.bids, l.closes_at, l.auction_title, l.url, l.img]
                 for l in sorted(open_lots, key=lambda l: (l.closes_at or "", l.lot_no))],
    }, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
