#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Powiadomienia czasowe US100 Market Radar (GitHub Actions):

1. Podsumowanie w dni sesyjne ok. 15:15 czasu polskiego (przed otwarciem USA o 15:30):
   tendencja rynku + najważniejsze wiadomości, po polsku. Raz dziennie.
2. Przypomnienie ok. 15 minut przed ważnym wydarzeniem makro z docs/calendar.json. Raz na wydarzenie.

Tryby:
  --mode check  : wyślij tylko to, co jest należne w tej chwili (używane przez zwykłą aktualizację co 10 min)
  --mode wait   : czekaj (sleep) do najbliższych terminów dnia i wyślij punktualnie
                  (osobny workflow startuje rano, więc opóźnienia harmonogramu GitHub nie przesuwają wysyłki)

Stan wysyłek: docs/notify_state.json (żeby nie wysłać dwa razy).
RADAR_DRY_RUN=1 albo --dry-run : niczego nie wysyła, tylko wypisuje, co by wysłał.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur  # noqa: E402
import calendar_feed as cf  # noqa: E402

DOCS = ur.DOCS
STATE_PATH = DOCS / "notify_state.json"
CAL_PATH = DOCS / "calendar.json"
WARSAW = ur.WARSAW

SUMMARY_H, SUMMARY_M = 15, 15
SUMMARY_LATE_MIN = 15      # po 15:35 nie wysyłamy już spóźnionego podsumowania
REMIND_BEFORE_MIN = 15
REMIND_LATE_MIN = 5        # przypomnienie najpóźniej 5 min przed publikacją; później pomijamy


def log(*a):
    print("[timed]", *a, flush=True)


def sync_from_remote() -> None:
    """W trybie czekania repozytorium mogło się zmienić (inna wysyłka zapisała stan) - pobierz aktualny stan."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    import subprocess
    try:
        subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", os.environ.get("GITHUB_REF_NAME", "main")],
                       cwd=str(ur.ROOT), capture_output=True, text=True, timeout=60)
    except Exception as e:  # noqa
        log("git pull nie powiódł się:", e)


def load_state() -> dict:
    s = ur.load_json(STATE_PATH, {}) or {}
    if not isinstance(s, dict):
        s = {}
    s.setdefault("summary_sent", {})
    s.setdefault("reminders_sent", {})
    return s


def send_text(topic: str, title: str, body: str, priority: str = "high", tags: str = "chart_with_upwards_trend") -> bool:
    server = (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    url = f"{server}/{urllib.parse.quote(topic)}"
    headers = {
        "Title": "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode("ascii") + "?=",
        "Priority": priority,
        "Tags": tags,
        "Content-Type": "text/plain; charset=utf-8",
        "User-Agent": ur.UA,
    }
    try:
        req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            return 200 <= resp.status < 300
    except Exception as e:  # noqa
        log("ntfy błąd:", e)
        return False


def refresh_radar_snapshot() -> dict:
    """Świeże dane do podsumowania: pobierz NQ=F i policz tendencję; newsy z ostatniego radar.json."""
    radar = ur.load_json(ur.RADAR_PATH, {}) or {}
    try:
        market = ur.fetch_market()
        trend = ur.compute_trend(market["m15"])
        radar = dict(radar)
        radar["_fresh_trend"] = trend
        radar["_fresh_market"] = {
            "price_pl": ur.pl_number(market["price"], 1),
            "change_pl": ur.pl_pct(market["change_pct"]),
        }
    except Exception as e:  # noqa
        log("Nie udało się odświeżyć danych rynkowych, używam radar.json:", e)
    return radar


def build_summary(radar: dict, cal: dict, now: datetime) -> tuple[str, str]:
    trend = radar.get("_fresh_trend") or radar.get("trend") or {}
    market = radar.get("_fresh_market") or radar.get("market") or {}
    st = trend.get("status") or "KONSOLIDACJA"
    detail = trend.get("detail") or ""
    lines = [f"Tendencja 15m (NQ=F, nie XTB): {st}" + (f" ({detail})" if detail else "")]
    if market.get("price_pl"):
        lines.append(f"Cena NQ=F: {market.get('price_pl')} ({market.get('change_pl', '')})".replace(" ()", ""))
    news = [n for n in (radar.get("news") or []) if isinstance(n, dict)]
    news = [n for n in news if not ur._is_clickbait_item(n)] or news
    news = sorted(news, key=lambda n: (n.get("impact") or 0), reverse=True)
    picked, keys = [], []
    for n in news:
        key = set(re.findall(r"\w{5,}", (n.get("title_pl") or "").lower()))
        if any(len(key & k) >= 2 for k in keys):
            continue
        picked.append(n)
        keys.append(key)
        if len(picked) == 3:
            break
    news = picked
    if news:
        lines.append("")
        lines.append("Najważniejsze wiadomości:")
        for n in news:
            sent = n.get("sentiment_pl") or ur.sentiment_label(n.get("direction"))
            lines.append(f"• {n.get('title_pl', '')} [{sent.lower()}, wpływ {n.get('impact', '?')}/5]")
    analysis = ((radar.get("analysis") or {}).get("text_pl") or "").strip()
    if analysis:
        lines.append("")
        lines.append("Analiza: " + analysis)
    today = now.astimezone(WARSAW).date().isoformat()
    todays = [e for e in (cal.get("events") or []) if e.get("date") == today and e.get("importance") != "święto"]
    if todays:
        lines.append("")
        lines.append("Kalendarz dziś: " + "; ".join(f"{e['hour_pl']} {e['title_pl']}" for e in todays[:5]))
    lines.append("")
    lines.append("Sprawdź cenę i sygnał na wykresie TradingView / w XTB. To nie jest rekomendacja.")
    return "US100 przed otwarciem USA · 15:15", "\n".join(lines)


def due_events(cal: dict, now: datetime, state: dict) -> list:
    out = []
    for e in cal.get("events") or []:
        if not e.get("reminder"):
            continue
        try:
            t = datetime.fromisoformat(e["time_utc"])
        except Exception:
            continue
        remind_at = t - timedelta(minutes=REMIND_BEFORE_MIN)
        if remind_at <= now <= t - timedelta(minutes=REMIND_LATE_MIN) and e["id"] not in state["reminders_sent"]:
            out.append(e)
    return out


def summary_due(now: datetime, state: dict) -> bool:
    w = now.astimezone(WARSAW)
    if not cf.is_us_trading_day(w.date()):
        return False
    start = w.replace(hour=SUMMARY_H, minute=SUMMARY_M, second=0, microsecond=0)
    if not (start <= w <= start + timedelta(minutes=SUMMARY_LATE_MIN)):
        return False
    return w.date().isoformat() not in state["summary_sent"]


def process(now: datetime, dry: bool, allow_summary: bool = True) -> bool:
    sync_from_remote()
    state = load_state()
    cal = ur.load_json(CAL_PATH, {}) or {}
    topic = (os.environ.get("NTFY_TOPIC") or "").strip()
    changed = False
    stamp = now.isoformat(timespec="seconds")

    for e in due_events(cal, now, state):
        t = datetime.fromisoformat(e["time_pl"])
        mins = max(0, int(round((datetime.fromisoformat(e["time_utc"]) - now).total_seconds() / 60.0)))
        title = f"US100: za {mins} min – {e['title_pl']}"
        body = f"{e['title_pl']}\nPublikacja: {e['date_pl']}, {e['hour_pl']} (czas PL)"
        extra = []
        if e.get("forecast"):
            extra.append("prognoza: " + e["forecast"])
        if e.get("previous"):
            extra.append("poprzednio: " + e["previous"])
        if extra:
            body += "\n" + ", ".join(extra)
        body += "\nWażne dane mogą mocno ruszyć US100 – uważaj na zmienność."
        if dry or not topic:
            log("(bez wysyłki) przypomnienie:", title)
            ok = True
        else:
            ok = send_text(topic, title, body, "high", "alarm_clock")
        if ok:
            state["reminders_sent"][e["id"]] = stamp
            changed = True

    if allow_summary and summary_due(now, state):
        radar = refresh_radar_snapshot()
        title, body = build_summary(radar, cal, now)
        if dry or not topic:
            log("(bez wysyłki) podsumowanie:", title)
            log(body)
            ok = True
        else:
            ok = send_text(topic, title, body, "high", "bell")
        if ok:
            state["summary_sent"][now.astimezone(WARSAW).date().isoformat()] = stamp
            changed = True

    if changed and not dry:
        cutoff = now - timedelta(days=21)
        for key in ("summary_sent", "reminders_sent"):
            kept = {}
            for k, v in state[key].items():
                try:
                    if datetime.fromisoformat(v) >= cutoff:
                        kept[k] = v
                except Exception:
                    pass
            state[key] = kept
        state["updated_at"] = stamp
        ur.save_json(STATE_PATH, state)
    return changed


def upcoming_targets(now: datetime, cal: dict, state: dict) -> list:
    """Terminy wysyłki (UTC) jeszcze przed nami, do końca dzisiejszego dnia PL."""
    w = now.astimezone(WARSAW)
    end = w.replace(hour=23, minute=0, second=0, microsecond=0)
    targets = []
    if cf.is_us_trading_day(w.date()) and w.date().isoformat() not in state["summary_sent"]:
        s = w.replace(hour=SUMMARY_H, minute=SUMMARY_M, second=0, microsecond=0)
        if now <= s + timedelta(minutes=SUMMARY_LATE_MIN) and s <= end:
            targets.append(max(s, now))
    for e in cal.get("events") or []:
        if not e.get("reminder") or e["id"] in state["reminders_sent"]:
            continue
        try:
            t = datetime.fromisoformat(e["time_utc"])
        except Exception:
            continue
        r = t - timedelta(minutes=REMIND_BEFORE_MIN)
        if t.astimezone(WARSAW) > end:
            continue
        if now <= t - timedelta(minutes=REMIND_LATE_MIN):
            targets.append(max(r, now))
    return sorted(set(targets))


def refresh_calendar(now: datetime) -> dict:
    try:
        cal = cf.build_calendar(now)
        if cal.get("events"):
            ur.save_json(CAL_PATH, cal)
            return cal
    except Exception as e:  # noqa
        log("Kalendarz: błąd", repr(e))
    return ur.load_json(CAL_PATH, {}) or {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["check", "wait"], default="check")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-wait-min", type=int, default=330)
    args = ap.parse_args()
    dry = args.dry_run or os.environ.get("RADAR_DRY_RUN") == "1"
    now = datetime.now(timezone.utc)
    refresh_calendar(now)
    if args.mode == "check":
        process(now, dry)
        return 0

    deadline = time.monotonic() + args.max_wait_min * 60
    while True:
        now = datetime.now(timezone.utc)
        state = load_state()
        cal = ur.load_json(CAL_PATH, {}) or {}
        process(now, dry)
        state = load_state() if not dry else state
        targets = [t for t in upcoming_targets(now, cal, state) if t > now + timedelta(seconds=30)]
        if not targets:
            log("Brak kolejnych terminów na dziś.")
            return 0
        wait = (targets[0] - now).total_seconds()
        if time.monotonic() + wait > deadline:
            log(f"Następny termin za {wait/60:.0f} min – poza limitem oczekiwania, kończę.")
            return 0
        log(f"Czekam {wait/60:.1f} min do {targets[0].astimezone(WARSAW).strftime('%H:%M')} PL")
        time.sleep(max(1.0, wait))


if __name__ == "__main__":
    sys.exit(main())
