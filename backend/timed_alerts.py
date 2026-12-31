#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Powiadomienia czasowe US100 Market Radar (GitHub Actions) - dostarczane przez ntfy:

1. Podsumowanie w dni sesyjne o 15:15 czasu polskiego (przed otwarciem USA o 15:30):
   tendencja rynku + najważniejsze wiadomości, po polsku. Raz dziennie.
2. Przypomnienie 15 minut przed ważnym wydarzeniem makro z docs/calendar.json
   (także wieczorne wydarzenia Fed, np. 20:00 PL). Raz na wydarzenie.

Jak to działa (odporne na opóźnienia i pominięte starty GitHub Actions):
- Każdy alert jest wcześniej ZAPLANOWANY na serwerze ntfy (nagłówek "Delay" z czasem Unix
  oraz nagłówek "Sequence-ID"). ntfy dostarcza go punktualnie, nawet jeśli GitHub nic wtedy nie uruchomi.
- Kolejne uruchomienia podmieniają zaplanowane podsumowanie świeższą treścią (ten sam Sequence-ID
  zastępuje poprzednią zaplanowaną wiadomość - sprawdzone na ntfy.sh). Podmiana kończy się
  REFRESH_STOP_SEC przed dostawą, żeby podmiana nie przyszła już po dostarczeniu (wtedy byłaby duplikatem).
- Przypomnienia mają stałą treść, więc są planowane raz, do 3 dni naprzód (limit ntfy).
- Jeśli alert nie został zaplanowany, a jego termin już minął (w oknie spóźnienia), jest wysyłany od razu,
  ale dopiero po sprawdzeniu w pamięci podręcznej ntfy, że nie został już dostarczony.
- Przed każdą decyzją stan jest pobierany z GitHuba, a po każdej zmianie od razu zapisywany
  (funkcja commit_cb), więc równoległe workflow nie wysyłają duplikatów i nie trzymają stanu godzinami.
- Skrypt nigdy długo nie czeka (koniec trybu "czekania" przez wiele godzin).

Stan: docs/notify_state.json.
RADAR_DRY_RUN=1 albo --dry-run : niczego nie wysyła i nie zapisuje, tylko wypisuje plan.
--now ISO : udawany bieżący czas (tylko do testów na sucho).
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur  # noqa: E402
import calendar_feed as cf  # noqa: E402

DOCS = ur.DOCS
STATE_PATH = DOCS / "notify_state.json"
CAL_PATH = DOCS / "calendar.json"
WARSAW = ur.WARSAW

SUMMARY_H, SUMMARY_M = 15, 15
SUMMARY_LATE_MIN = 15      # po 15:30 nie wysyłamy już spóźnionego podsumowania
REMIND_BEFORE_MIN = 15
REMIND_LATE_MIN = 5        # przypomnienie najpóźniej 5 min przed publikacją; później pomijamy

MAX_SCHEDULE_AHEAD = timedelta(hours=71)   # limit ntfy to 3 dni; zapas na opóźnienia zegara
MIN_SCHEDULE_AHEAD = timedelta(seconds=30)  # limit ntfy to 10 s
REFRESH_WINDOW = timedelta(hours=3)  # w ostatnich 3 h przed 15:15 treść jest odświeżana częściej
REFRESH_EARLY_EVERY = timedelta(minutes=30)  # wcześniej (np. od rana) odświeżamy najwyżej co 30 min
REFRESH_STOP_SEC = 120     # nie podmieniaj zaplanowanego podsumowania później niż 2 min przed dostawą
KEEP_DAYS = 21


def log(*a):
    print("[timed]", *a, flush=True)


def _has_conflicts(data: bytes) -> bool:
    for line in data.decode("utf-8", errors="replace").splitlines():
        if line.startswith(("<<<<<<<", ">>>>>>>")) or line.rstrip() == "=======":
            return True
    return False


def restore_sync_conflicts(saved: dict) -> list:
    """Zachowaj dane wygenerowane w tym uruchomieniu, jeśli synchronizacja zostawiła konflikt."""
    restored = []
    for path, data in saved.items():
        if path.exists() and _has_conflicts(path.read_bytes()):
            path.write_bytes(data)
            restored.append(path)
            log("Konflikt synchronizacji: zachowano świeże dane", path.name)
    return restored


def sync_from_remote() -> None:
    """Pobierz aktualny stan z GitHuba (inny workflow mógł już zaplanować alert)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    import subprocess
    saved = {}
    for name in ("radar.json", "history.json", "calendar.json", "index.html", "seen_ids.json", "notify_state.json"):
        path = DOCS / name
        try:
            data = path.read_bytes()
            if not _has_conflicts(data):
                saved[path] = data
        except OSError:
            pass
    try:
        subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", os.environ.get("GITHUB_REF_NAME", "main")],
                       cwd=str(ur.ROOT), capture_output=True, text=True, timeout=60)
    except Exception as e:  # noqa
        log("git pull nie powiódł się:", e)
    finally:
        restored = restore_sync_conflicts(saved)
        if STATE_PATH in restored:
            try:
                remote = subprocess.run(["git", "show", "HEAD:docs/notify_state.json"],
                                        cwd=str(ur.ROOT), capture_output=True, text=True, timeout=30)
                if remote.returncode == 0:
                    merged = merge_states(json.loads(remote.stdout), json.loads(saved[STATE_PATH]))
                    ur.save_json(STATE_PATH, merged)
            except Exception as e:  # noqa
                log("Nie udało się scalić stanu powiadomień:", e)


def load_state() -> dict:
    s = ur.load_json(STATE_PATH, {}) or {}
    if not isinstance(s, dict):
        s = {}
    for k in ("summary_sent", "reminders_sent", "summary_sched", "reminders_sched"):
        if not isinstance(s.get(k), dict):
            s[k] = {}
    return s


def merge_states(a: dict, b: dict) -> dict:
    """Suma dwóch stanów (przy konflikcie zapisu): wpis obecny w którymkolwiek zostaje."""
    out = {}
    for k in ("summary_sent", "reminders_sent", "summary_sched", "reminders_sched"):
        m = {}
        for src in (a, b):
            v = (src or {}).get(k)
            if isinstance(v, dict):
                for kk, vv in v.items():
                    if kk not in m:
                        m[kk] = vv
                    elif isinstance(m[kk], dict) and isinstance(vv, dict):
                        # nowsza podmiana wygrywa
                        if str(vv.get("updated_at", "")) > str(m[kk].get("updated_at", "")):
                            m[kk] = vv
        out[k] = m
    ups = [str((x or {}).get("updated_at", "")) for x in (a, b)]
    if any(ups):
        out["updated_at"] = max(ups)
    return out


def _server() -> str:
    return (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")


def _headers(title: str, priority: str, tags: str) -> dict:
    h = {
        "Title": "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode("ascii") + "?=",
        "Priority": priority,
        "Tags": tags,
        "Content-Type": "text/plain; charset=utf-8",
        "User-Agent": ur.UA,
    }
    token = os.environ.get("NTFY_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def publish(topic: str, title: str, body: str, priority: str, tags: str, seq: str,
            deliver_at: datetime | None = None) -> bool:
    """Wyślij (deliver_at=None) albo zaplanuj wiadomość ntfy z danym Sequence-ID."""
    url = f"{_server()}/{urllib.parse.quote(topic)}"
    headers = _headers(title, priority, tags)
    headers["Sequence-ID"] = seq
    if deliver_at is not None:
        headers["Delay"] = str(int(deliver_at.timestamp()))
    try:
        req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            if not (200 <= resp.status < 300):
                return False
            try:
                data = json.loads(resp.read().decode("utf-8") or "{}")
            except Exception:  # noqa
                data = {}
            if deliver_at is not None and data:
                # serwer powinien potwierdzić zaplanowany czas; jeśli dostarczył od razu, nie uznajemy za zaplanowane
                t = data.get("time")
                if isinstance(t, (int, float)) and abs(t - deliver_at.timestamp()) > 120:
                    log("ntfy nie przyjął planowanego czasu (time=", t, ")")
                    return False
            return True
    except Exception as e:  # noqa
        log("ntfy błąd:", e)
        return False


def send_text(topic: str, title: str, body: str, priority: str = "high", tags: str = "chart_with_upwards_trend") -> bool:
    return publish(topic, title, body, priority, tags, seq="")


def fetch_known_sequences(topic: str) -> set | None:
    """Sequence-ID wiadomości zaplanowanych lub już dostarczonych (pamięć podręczna ntfy). None = nie udało się sprawdzić."""
    url = f"{_server()}/{urllib.parse.quote(topic)}/json?poll=1&sched=1&since=all"
    headers = {"User-Agent": ur.UA}
    token = os.environ.get("NTFY_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            text = resp.read().decode("utf-8")
    except Exception as e:  # noqa
        log("ntfy poll błąd:", e)
        return None
    seqs, deleted = set(), set()
    for line in text.splitlines():
        try:
            m = json.loads(line)
        except Exception:  # noqa
            continue
        sid = m.get("sequence_id")
        if not sid:
            continue
        if m.get("event") == "message":
            seqs.add(sid)
        elif m.get("event") == "message_delete":
            deleted.add(sid)
    return seqs - deleted


def refresh_radar_snapshot() -> dict:
    """Świeże dane do podsumowania z tym samym zweryfikowanym punktem odniesienia co w aplikacji."""
    import reference_close
    radar = ur.load_json(ur.RADAR_PATH, {}) or {}
    nested = reference_close.enabled()
    try:
        now = ur.now_utc()
        if nested:
            # Harmonogram jest odświeżany na końcu głównej aktualizacji: użyj właśnie zapisanych,
            # zweryfikowanych danych, jeśli pochodzą z tego samego dnia.
            updated = _parse(radar.get("updated_at")) if radar.get("updated_at") else None
            if (updated and 0 <= (now - updated).total_seconds() <= 15 * 60
                    and not reference_close.offline_check(radar)
                    and (radar.get("market") or {}).get("price")):
                m = radar["market"]
                radar = dict(radar)
                radar["_fresh_trend"] = radar.get("trend") or {}
                radar["_fresh_market"] = {
                    "price_pl": m.get("price_pl"),
                    "change_pl": m.get("change_pl"),
                }
                return radar
        else:
            reference_close.start(ur, now, radar)
        market = ur.fetch_market()
        live = ur.apply_realtime_sources(market, now)
        trend = live.get("trend_obj")
        if trend is None:
            trend = ur.compute_trend(market["m15"], market["change_pct"], market["price"])
        check = dict(market)
        if not ur.displayed_price_is_live(market):
            check["live_qqq"] = ur.qqq_live_change(live.get("qqq"), now)
        problems, _ = reference_close.validate(ur, check, trend, now)
        if problems:
            raise reference_close.ReferenceError_("; ".join(problems))
        radar = dict(radar)
        radar["_fresh_trend"] = trend
        change = ur.pl_pct(market["change_pct"])
        if market.get("change_reference"):
            change += " · " + market["change_reference"]
        radar["_fresh_market"] = {
            "price_pl": ur.pl_number(market["price"], 1),
            "change_pl": change,
        }
    except Exception as e:  # noqa
        log("Nie udało się odświeżyć danych rynkowych, używam radar.json:", e)
        radar = dict(ur.load_json(ur.RADAR_PATH, {}) or {})
        m = dict(radar.get("market") or {})
        if reference_close.offline_check(radar):
            # Nie wysyłaj niepotwierdzonej zmiany procentowej.
            m["change_pl"] = "zmiana dzienna niepotwierdzona"
            radar["market"] = m
            t = dict(radar.get("trend") or {})
            t.update(status=ur.TREND_NEUTRAL if hasattr(ur, "TREND_NEUTRAL") else "BRAK PRZEWAGI", detail="")
            radar["trend"] = t
            radar["analysis"] = {"text_pl": "Brak potwierdzonych danych o zmianie dziennej. BRAK PRZEWAGI."}
    finally:
        if not nested:
            reference_close.stop()
    return radar


def build_summary(radar: dict, cal: dict, now: datetime, day: str | None = None) -> tuple[str, str]:
    trend = radar.get("_fresh_trend") or radar.get("trend") or {}
    cal, _ = cf.remove_false_fed_events(cal)
    market = radar.get("_fresh_market") or radar.get("market") or {}
    st = trend.get("status") or "KONSOLIDACJA"
    detail = trend.get("detail") or ""
    trend_src = trend.get("source") or market.get("symbol") or "nieznane źródło"
    price_src = market.get("symbol") or "nieznane źródło"
    lines = [f"Tendencja 15m ({trend_src}, nie XTB): {st}" + (f" ({detail})" if detail else "")]
    if market.get("price_pl"):
        lines.append(f"Cena {price_src}: {market.get('price_pl')} ({market.get('change_pl', '')})".replace(" ()", ""))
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
    today = day or now.astimezone(WARSAW).date().isoformat()
    todays = [e for e in (cal.get("events") or []) if e.get("date") == today and e.get("importance") != "święto"]
    if todays:
        lines.append("")
        lines.append("Kalendarz dziś: " + "; ".join(f"{e['hour_pl']} {e['title_pl']}" for e in todays[:5]))
    lines.append("")
    lines.append("Sprawdź cenę i sygnał na wykresie TradingView / w XTB. To nie jest rekomendacja.")
    return "US100 przed otwarciem USA · 15:15", "\n".join(lines)



def reminder_text(e: dict, mins: int = REMIND_BEFORE_MIN) -> tuple[str, str]:
    title = f"US100: za {mins} min – {e['title_pl']}"
    body = f"{e['title_pl']}\nPublikacja: {e['date_pl']}, {e['hour_pl']} (czas PL)"
    extra = []
    if e.get("forecast") and str(e["forecast"]).strip().lower() not in ("-", "--", "–", "n/a", "none", "brak"):
        extra.append("prognoza: " + e["forecast"])
    if e.get("previous"):
        extra.append("poprzednio: " + e["previous"])
    if extra:
        body += "\n" + ", ".join(extra)
    body += "\nWażne dane mogą mocno ruszyć US100 – uważaj na zmienność."
    return title, body


def summary_seq(day: str) -> str:
    return "us100s" + day.replace("-", "")


def reminder_seq(eid: str) -> str:
    return "us100r" + re.sub(r"[^A-Za-z0-9_-]", "", str(eid))[:40]


def summary_time(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, SUMMARY_H, SUMMARY_M, tzinfo=WARSAW).astimezone(timezone.utc)


def next_summary_target(now: datetime) -> tuple[str, datetime] | None:
    """Najbliższe podsumowanie 15:15 PL, którego okno spóźnienia jeszcze nie minęło."""
    d = now.astimezone(WARSAW).date()
    for i in range(0, 8):
        dd = d + timedelta(days=i)
        if not cf.is_us_trading_day(dd):
            continue
        t = summary_time(dd)
        if now <= t + timedelta(minutes=SUMMARY_LATE_MIN):
            return dd.isoformat(), t
    return None


def _parse(ts) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ts))
    except Exception:  # noqa
        return None


class Planner:
    def __init__(self, now: datetime, dry: bool, commit_cb=None):
        self.now = now
        self.dry = dry
        self.commit_cb = commit_cb
        self.topic = (os.environ.get("NTFY_TOPIC") or "").strip()
        self.state = load_state()
        self.known: set | None = None
        self.known_loaded = False
        self.actions: list[str] = []

    # --- pomocnicze ---
    def known_sequences(self) -> set | None:
        if not self.known_loaded:
            self.known_loaded = True
            self.known = fetch_known_sequences(self.topic) if self.topic else set()
        return self.known

    def save(self, what: str) -> None:
        if self.dry:
            return
        cutoff = self.now - timedelta(days=KEEP_DAYS)
        for key in ("summary_sent", "reminders_sent"):
            kept = {}
            for k, v in self.state[key].items():
                t = _parse(v)
                if t is None or t.tzinfo is None or t >= cutoff:
                    kept[k] = v
            self.state[key] = kept
        for key in ("summary_sched", "reminders_sched"):
            kept = {}
            for k, v in self.state[key].items():
                t = _parse((v or {}).get("deliver_at")) if isinstance(v, dict) else None
                if t is None or t >= cutoff:
                    kept[k] = v
            self.state[key] = kept
        self.state["updated_at"] = self.now.isoformat(timespec="seconds")
        ur.save_json(STATE_PATH, self.state)
        if self.commit_cb:
            try:
                self.commit_cb(what)
            except Exception as e:  # noqa
                log("Zapis stanu w repozytorium nie powiódł się:", repr(e))

    def pl(self, t: datetime) -> str:
        return t.astimezone(WARSAW).strftime("%a %d.%m %H:%M")

    # --- przypomnienia ---
    def handle_reminders(self, cal: dict) -> None:
        st = self.state
        cal, _ = cf.remove_false_fed_events(cal)
        for e in cal.get("events") or []:
            if not e.get("reminder"):
                continue
            eid = str(e.get("id"))
            t = _parse(e.get("time_utc"))
            if t is None:
                continue
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            r = t - timedelta(minutes=REMIND_BEFORE_MIN)
            latest = t - timedelta(minutes=REMIND_LATE_MIN)
            if self.now > latest:
                continue
            if eid in st["reminders_sent"]:
                continue
            seq = reminder_seq(eid)
            if eid in st["reminders_sched"]:
                continue  # już zaplanowane na serwerze ntfy
            title, body = reminder_text(e)
            if r - self.now >= MIN_SCHEDULE_AHEAD:
                if r - self.now > MAX_SCHEDULE_AHEAD:
                    continue  # za daleko dla ntfy; zaplanujemy przy późniejszym uruchomieniu
                known = self.known_sequences()
                if known is not None and seq in known:
                    log("Przypomnienie już jest na serwerze ntfy:", e["title_pl"])
                    st["reminders_sched"][eid] = {"seq": seq, "deliver_at": r.isoformat(timespec="seconds"),
                                                  "updated_at": self.now.isoformat(timespec="seconds")}
                    self.save("przypomnienie już zaplanowane")
                    continue
                if self.dry or not self.topic:
                    ok = True
                else:
                    ok = publish(self.topic, title, body, "high", "alarm_clock", seq, deliver_at=r)
                msg = f"{'PLAN ' if self.dry else ''}zaplanuj przypomnienie na {self.pl(r)} PL: {e['title_pl']} ({e['date_pl']} {e['hour_pl']})"
                log(("(bez wysyłki) " if self.dry else "") + msg, "" if ok else "- BŁĄD")
                self.actions.append(msg + ("" if ok else " - BŁĄD"))
                if ok:
                    st["reminders_sched"][eid] = {"seq": seq, "deliver_at": r.isoformat(timespec="seconds"),
                                                  "updated_at": self.now.isoformat(timespec="seconds")}
                    self.save("zaplanowane przypomnienie")
            elif self.now >= r or r - self.now < MIN_SCHEDULE_AHEAD:
                # termin planowania minął albo jest za blisko: wyślij od razu, jeśli jeszcze w oknie
                if self.now < r - timedelta(seconds=0) and r - self.now >= MIN_SCHEDULE_AHEAD:
                    continue
                known = self.known_sequences()
                if known is not None and seq in known:
                    log("Przypomnienie już dostarczone/zaplanowane w ntfy, pomijam:", e["title_pl"])
                    st["reminders_sent"][eid] = self.now.isoformat(timespec="seconds")
                    self.save("przypomnienie już w ntfy")
                    continue
                if known is None and self.topic and not self.dry:
                    log("Nie można sprawdzić ntfy - nie wysyłam natychmiast, spróbuję przy następnym uruchomieniu.")
                    continue
                mins = max(0, int(round((t - self.now).total_seconds() / 60.0)))
                title, body = reminder_text(e, mins)
                if self.dry or not self.topic:
                    ok = True
                else:
                    ok = publish(self.topic, title, body, "high", "alarm_clock", seq)
                msg = f"wyślij teraz przypomnienie: {e['title_pl']}"
                log(("(bez wysyłki) " if self.dry else "") + msg, "" if ok else "- BŁĄD")
                self.actions.append(msg + ("" if ok else " - BŁĄD"))
                if ok:
                    st["reminders_sent"][eid] = self.now.isoformat(timespec="seconds")
                    self.save("wysłane przypomnienie")

    # --- podsumowanie 15:15 ---
    def handle_summary(self, cal: dict) -> None:
        st = self.state
        nxt = next_summary_target(self.now)
        if not nxt:
            return
        day, target = nxt
        if day in st["summary_sent"]:
            return
        seq = summary_seq(day)
        sched = st["summary_sched"].get(day)
        stamp = self.now.isoformat(timespec="seconds")

        if self.now < target - MIN_SCHEDULE_AHEAD:
            if target - self.now > MAX_SCHEDULE_AHEAD:
                return
            if sched:
                if (target - self.now).total_seconds() < REFRESH_STOP_SEC:
                    return
                # Wersja 1.6.1: treść odświeżają też wcześniejsze uruchomienia (rano), żeby podsumowanie nie zostało
                # z treścią z chwili pierwszego zaplanowania (np. z poprzedniego wieczoru). Wcześniej najwyżej co 30 min,
                # w ostatnich 3 h co 8 min (limit wiadomości ntfy).
                prev = _parse(sched.get("updated_at")) if isinstance(sched, dict) else None
                min_gap = timedelta(minutes=8) if target - self.now <= REFRESH_WINDOW else REFRESH_EARLY_EVERY
                if prev is not None and self.now - prev < min_gap:
                    return
                # podmień treść świeższymi danymi (ten sam Sequence-ID zastępuje zaplanowaną wiadomość)
                radar = refresh_radar_snapshot() if not self.dry else (ur.load_json(ur.RADAR_PATH, {}) or {})
                title, body = build_summary(radar, cal, self.now, day)
                if self.dry or not self.topic:
                    ok = True
                else:
                    ok = publish(self.topic, title, body, "high", "bell", seq, deliver_at=target)
                msg = f"odśwież zaplanowane podsumowanie {day} (dostawa {self.pl(target)} PL)"
                log(("(bez wysyłki) " if self.dry else "") + msg, "" if ok else "- BŁĄD")
                self.actions.append(msg + ("" if ok else " - BŁĄD"))
                if ok:
                    st["summary_sched"][day] = {"seq": seq, "deliver_at": target.isoformat(timespec="seconds"), "updated_at": stamp}
                    self.save("odświeżone podsumowanie")
                return
            known = self.known_sequences()
            if known is not None and seq in known:
                log("Podsumowanie już zaplanowane na serwerze ntfy:", day)
                st["summary_sched"][day] = {"seq": seq, "deliver_at": target.isoformat(timespec="seconds"), "updated_at": stamp}
                self.save("podsumowanie już zaplanowane")
                return
            radar = refresh_radar_snapshot() if not self.dry else (ur.load_json(ur.RADAR_PATH, {}) or {})
            title, body = build_summary(radar, cal, self.now, day)
            if self.dry or not self.topic:
                ok = True
            else:
                ok = publish(self.topic, title, body, "high", "bell", seq, deliver_at=target)
            msg = f"zaplanuj podsumowanie {day} na {self.pl(target)} PL"
            log(("(bez wysyłki) " if self.dry else "") + msg, "" if ok else "- BŁĄD")
            self.actions.append(msg + ("" if ok else " - BŁĄD"))
            if ok:
                st["summary_sched"][day] = {"seq": seq, "deliver_at": target.isoformat(timespec="seconds"), "updated_at": stamp}
                self.save("zaplanowane podsumowanie")
            return

        # tuż przed terminem albo po terminie (w oknie spóźnienia)
        if sched:
            if self.now >= target:
                st["summary_sent"][day] = stamp
                self.save("podsumowanie dostarczone przez ntfy")
            return
        if self.now < target:
            # mniej niż 30 s przed 15:15 - wyślemy przy najbliższym uruchomieniu po 15:15, jeśli trzeba
            return
        known = self.known_sequences()
        if known is not None and seq in known:
            log("Podsumowanie już jest w ntfy, pomijam:", day)
            st["summary_sent"][day] = stamp
            self.save("podsumowanie już w ntfy")
            return
        if known is None and self.topic and not self.dry:
            log("Nie można sprawdzić ntfy - nie wysyłam natychmiast, spróbuję przy następnym uruchomieniu.")
            return
        radar = refresh_radar_snapshot() if not self.dry else (ur.load_json(ur.RADAR_PATH, {}) or {})
        title, body = build_summary(radar, cal, self.now, day)
        if self.dry or not self.topic:
            ok = True
        else:
            ok = publish(self.topic, title, body, "high", "bell", seq)
        msg = f"wyślij teraz spóźnione podsumowanie {day}"
        log(("(bez wysyłki) " if self.dry else "") + msg, "" if ok else "- BŁĄD")
        self.actions.append(msg + ("" if ok else " - BŁĄD"))
        if ok:
            st["summary_sent"][day] = stamp
            self.save("wysłane podsumowanie")


def process(now: datetime, dry: bool, allow_summary: bool = True, commit_cb=None) -> bool:
    sync_from_remote()
    cal = ur.load_json(CAL_PATH, {}) or {}
    if commit_cb is None and not dry and os.environ.get("GITHUB_ACTIONS") == "true":
        commit_cb = git_commit_state
    p = Planner(now, dry, commit_cb)
    p.handle_reminders(cal)
    if allow_summary:
        p.handle_summary(cal)
    return bool(p.actions)


def refresh_calendar(now: datetime, dry: bool = False) -> dict:
    try:
        cal = cf.build_calendar(now)
        cal = cf.retain_unavailable_calendar(cal, ur.load_json(CAL_PATH, {}) or {}, now)
        if cal.get("events"):
            if not dry:
                ur.save_json(CAL_PATH, cal)
            return cal
    except Exception as e:  # noqa
        log("Kalendarz: błąd", repr(e))
    saved, changed = cf.remove_false_fed_events(ur.load_json(CAL_PATH, {}) or {})
    if changed and not dry:
        ur.save_json(CAL_PATH, saved)
    return saved


def main() -> int:
    if len(sys.argv) == 5 and sys.argv[1] == "--merge-state":
        a = ur.load_json(Path(sys.argv[2]), {}) or {}
        b = ur.load_json(Path(sys.argv[3]), {}) or {}
        ur.save_json(Path(sys.argv[4]), merge_states(a, b))
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["check", "wait", "schedule"], default="schedule")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--now", default="", help="udawany czas ISO (tylko z --dry-run)")
    ap.add_argument("--no-refresh-calendar", action="store_true")
    ap.add_argument("--commit", action="store_true", help="zapisz stan w repozytorium od razu po każdej zmianie")
    args = ap.parse_args()
    dry = args.dry_run or os.environ.get("RADAR_DRY_RUN") == "1"
    if args.now:
        if not dry:
            log("--now działa tylko z --dry-run")
            return 2
        now = datetime.fromisoformat(args.now)
        if now.tzinfo is None:
            now = now.replace(tzinfo=WARSAW)
        now = now.astimezone(timezone.utc)
    else:
        now = datetime.now(timezone.utc)
    if args.no_refresh_calendar or args.now:
        cal = ur.load_json(CAL_PATH, {}) or {}
    else:
        cal = refresh_calendar(now, dry)
    log("Czas:", now.astimezone(WARSAW).strftime("%Y-%m-%d %H:%M:%S"), "PL;", "kalendarz:", len(cal.get("events") or []), "wydarzeń")
    cb = git_commit_state if not dry else None
    sync_from_remote()
    p = Planner(now, dry, cb)
    p.handle_reminders(cal)
    p.handle_summary(cal)
    if not p.actions:
        log("Brak nowych działań.")
    return 0


def git_commit_state(what: str) -> None:
    """Commit + push docs/notify_state.json od razu; przy konflikcie scal stany (suma wpisów)."""
    import subprocess
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    root = str(ur.ROOT)
    branch = os.environ.get("GITHUB_REF_NAME", "main")

    def run(*a, check=False):
        return subprocess.run(list(a), cwd=root, capture_output=True, text=True, timeout=120)

    run("git", "config", "user.name", "github-actions[bot]")
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    local = load_state()
    for attempt in range(1, 7):
        run("git", "add", "docs/notify_state.json")
        run("git", "commit", "-m", f"Stan powiadomień US100: {what} [skip ci]")
        run("git", "fetch", "origin", branch)
        rb = run("git", "rebase", "--autostash", f"origin/{branch}")
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "validate_docs.py"), f"origin/{branch}"], cwd=root, timeout=60)
        if rb.returncode != 0:
            # konflikt: scal notify_state.json, pozostałe pliki - wersja z repozytorium + nasze zmiany nie dotyczą ich
            run("git", "rebase", "--abort")
            # zachowaj niezacommitowane zmiany innych plików (np. radar.json)
            run("git", "stash", "push", "--include-untracked", "-m", "timed-state")
            remote_raw = run("git", "show", f"origin/{branch}:docs/notify_state.json").stdout
            try:
                remote = json.loads(remote_raw) if remote_raw.strip() else {}
            except Exception:  # noqa
                remote = {}
            run("git", "reset", "--hard", f"origin/{branch}")
            merged = merge_states(remote, local)
            st = run("git", "stash", "pop")
            if st.returncode != 0:
                log("Nie udało się przywrócić lokalnych zmian po scaleniu stanu.")
            # wersja 1.11: konflikt przy stash pop zostawia znaczniki w docs/*.json - przywróć wersję z repozytorium
            subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "validate_docs.py"), f"origin/{branch}"], cwd=root, timeout=60)
            ur.save_json(STATE_PATH, merged)
            run("git", "add", "docs/notify_state.json")
            run("git", "commit", "-m", f"Stan powiadomień US100: {what} (scalono) [skip ci]")
        ps = run("git", "push", "origin", f"HEAD:{branch}")
        if ps.returncode == 0:
            log("Stan zapisany w repozytorium.")
            return
        log(f"Push stanu nie powiódł się (próba {attempt}), ponawiam.")
    log("Nie udało się zapisać stanu w repozytorium.")


if __name__ == "__main__":
    sys.exit(main())
