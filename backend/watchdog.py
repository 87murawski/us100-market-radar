"""Nadzór nad samym procesem aktualizacji: awarie workflow i zatrzymanie aktualizacji."""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else None
    except (TypeError, ValueError):
        return None


def consecutive_failures(runs, current_id=None):
    count = 0
    oldest = None
    for r in runs:
        if str(r.get("id")) == str(current_id):
            continue
        c = r.get("conclusion")
        if c in (None, "cancelled", "skipped", "neutral"):
            continue
        if c in ("failure", "timed_out", "startup_failure"):
            count += 1
            oldest = parse(r.get("created_at"))
            continue
        break
    return count + 1, oldest


def workflow_alert_due(runs, current_id, now):
    count, oldest = consecutive_failures(runs, current_id)
    if count == 3:
        return True
    if count > 3 and oldest:
        elapsed = (now - oldest).total_seconds() / 86400
        previous = next((parse(r.get("created_at")) for r in runs
                         if str(r.get("id")) != str(current_id)
                         and r.get("conclusion") not in (None, "cancelled", "skipped", "neutral")), None)
        if previous:
            return int(elapsed) > int((previous - oldest).total_seconds() / 86400)
    return False


def assess(radar, now):
    t = parse((radar or {}).get("updated_at"))
    if t is None:
        return "Nie można odczytać czasu ostatniej aktualizacji US100 Market Radar."
    import update_radar as u
    if not u.schedule_open(now) or not u.schedule_open(now - timedelta(minutes=90)):
        return None
    age = now - t
    if age > timedelta(minutes=90):
        minutes = int(age.total_seconds() // 60)
        return (f"US100 Market Radar nie zaktualizował danych od {minutes} minut. "
                "Sprawdź działania GitHub Actions i harmonogram cron-job.org.")
    return None


def main():
    import health_check as h
    mode = sys.argv[1] if len(sys.argv) > 1 else "watch"
    if os.environ.get("RADAR_DRY_RUN") == "1":
        return 0
    now = datetime.now(timezone.utc)
    topic = (os.environ.get("NTFY_TOPIC") or "").strip()
    state_path = ROOT / "docs" / "watchdog_state.json"
    try:
        state = json.loads(state_path.read_text())
    except Exception:
        state = {}

    def send(msg):
        if not topic:
            return False
        return h.send_health_alert(topic, msg + "\nNie opieraj decyzji na nieaktualnych danych radaru.")

    if mode == "failure":
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        token = os.environ.get("GH_TOKEN", "")
        req = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/actions/workflows/update-radar.yml/runs?per_page=100&branch=main",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "User-Agent": "us100-market-radar"})
        with urllib.request.urlopen(req, timeout=15) as r:
            runs = json.loads(r.read().decode()).get("workflow_runs") or []
        if workflow_alert_due(runs, os.environ.get("GITHUB_RUN_ID"), now):
            send("Aktualizacja US100 Market Radar kilkakrotnie zakończyła się błędem w GitHub Actions. Dane w aplikacji mogą być nieaktualne.")
        return 0

    try:
        radar = json.loads((ROOT / "docs" / "radar.json").read_text())
    except Exception:
        radar = None
    problem = assess(radar, now)
    new = dict(state)
    if problem:
        sent = parse(state.get("sent_at"))
        if sent is None or now - sent >= timedelta(hours=24):
            if send(problem):
                new = {"sent_at": now.isoformat(timespec="seconds")}
    elif state:
        new = {}
    if new != state:
        state_path.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n")
    print("[watchdog]", problem or "aktualizacje są bieżące albo rynek jest zamknięty")
    return 0


if __name__ == "__main__":
    sys.exit(main())
