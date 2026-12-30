#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kalendarz makroekonomiczny istotny dla US100 (docs/calendar.json).

Źródła (darmowe, bez klucza):
- Forex Factory (nfs.faireconomy.media/ff_calendar_thisweek.json) - bieżący tydzień, USD, wpływ High/Medium,
  z prognozą i poprzednim odczytem; dodatkowo próba pobrania następnego tygodnia.
- BEA (apps.bea.gov/API/signup/release_dates.json) - PKB oraz dochody i wydatki osobiste (PCE), bilans handlowy.
- Census Bureau (kalendarz wskaźników) - sprzedaż detaliczna.
- Rezerwa Federalna (fomccalendars.htm) - decyzje FOMC (drugi dzień posiedzenia, 14:00 czasu Nowy Jork).
- Harmonogram BLS 2027 (CPI, raport z rynku pracy, PPI, JOLTS) - oficjalne daty publikacji,
  wpisane z opublikowanego harmonogramu, bo bls.gov blokuje pobieranie automatyczne.

Godziny są przeliczane na czas polski przez zoneinfo (uwzględnia zmianę czasu w USA i w Polsce).
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.error
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

WARSAW = ZoneInfo("Europe/Warsaw")
NEW_YORK = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

PL_WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]

# Święta, w które amerykańska giełda akcji (NYSE/Nasdaq) jest zamknięta.
US_MARKET_HOLIDAYS = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04",
    "2028-09-04", "2028-11-23", "2028-12-25",
}

# BLS 2027: (miesiąc, dzień). Godzina 08:30 czasu Nowy Jork, JOLTS 10:00.
BLS_2027 = {
    "cpi": [(1, 13), (2, 11), (3, 10), (4, 13), (5, 12), (6, 10), (7, 14), (8, 11), (9, 14), (10, 14), (11, 10), (12, 10)],
    "nfp": [(1, 8), (2, 5), (3, 5), (4, 2), (5, 7), (6, 4), (7, 2), (8, 6), (9, 3), (10, 8), (11, 5), (12, 3)],
    "ppi": [(1, 14), (2, 12), (3, 12), (4, 14), (5, 13), (6, 11), (7, 15), (8, 10), (9, 10), (10, 15), (11, 12), (12, 15)],
    "jolts": [(1, 5), (5, 4), (6, 2), (8, 3), (10, 5)],
}
# Census 2027: sprzedaż detaliczna, 08:30 czasu Nowy Jork.
RETAIL_2027 = [(1, 15), (2, 17), (3, 16), (4, 16), (5, 14), (6, 16), (7, 16), (8, 16), (9, 16), (10, 15), (11, 16), (12, 15)]

# (wzorzec tytułu FF, nazwa PL, ważność, przypomnienie)
FF_RULES = [
    (r"^CPI m/m|^CPI y/y", "Inflacja CPI", "wysoka"),
    (r"^Core CPI", "Inflacja bazowa CPI", "wysoka"),
    (r"Non-Farm Employment Change", "Raport z rynku pracy (NFP)", "wysoka"),
    (r"^Unemployment Rate", "Stopa bezrobocia", "wysoka"),
    (r"Federal Funds Rate|FOMC Statement", "Decyzja Fed w sprawie stóp procentowych", "wysoka"),
    (r"FOMC Press Conference", "Konferencja prasowa Fed", "wysoka"),
    (r"FOMC Meeting Minutes", "Protokół z posiedzenia Fed (FOMC)", "wysoka"),
    (r"^Core PCE Price Index", "Inflacja PCE (ulubiona miara Fed)", "wysoka"),
    (r"^PPI m/m|^Core PPI", "Inflacja PPI (ceny producentów)", "średnia"),
    (r"Advance GDP|Prelim GDP|Final GDP|^GDP", "PKB", "wysoka"),
    (r"Retail Sales m/m|^Core Retail Sales", "Sprzedaż detaliczna", "wysoka"),
    (r"^ISM Manufacturing PMI", "ISM przemysł", "wysoka"),
    (r"^ISM Services PMI", "ISM usługi", "wysoka"),
    (r"Unemployment Claims", "Wnioski o zasiłek dla bezrobotnych", "średnia"),
    (r"^JOLTS Job Openings", "Wolne miejsca pracy (JOLTS)", "średnia"),
    (r"Fed Chair.*Testif|Chair Powell Testifies", "Wystąpienie szefa Fed w Kongresie", "wysoka"),
    (r"^ADP Non-Farm", "Raport ADP z rynku pracy", "średnia"),
    (r"Consumer Sentiment|Consumer Confidence", "Nastroje konsumentów", "średnia"),
    (r"Flash Manufacturing PMI|Flash Services PMI", "PMI (wstępny)", "średnia"),
    (r"Average Hourly Earnings m/m", "Średnie zarobki godzinowe", "średnia"),
    (r"Chicago PMI", "Chicago PMI", "średnia"),
    (r"Crude Oil Inventories", "Zapasy ropy w USA (EIA)", "średnia"),
    (r"Pending Home Sales", "Sprzedaż domów w toku", "średnia"),
    (r"Existing Home Sales", "Sprzedaż domów na rynku wtórnym", "średnia"),
    (r"New Home Sales", "Sprzedaż nowych domów", "średnia"),
    (r"Durable Goods Orders|Core Durable Goods", "Zamówienia na dobra trwałe", "średnia"),
    (r"Empire State Manufacturing", "Indeks NY Empire State", "średnia"),
    (r"Philly Fed Manufacturing", "Indeks Philly Fed", "średnia"),
    (r"Richmond Manufacturing", "Indeks Richmond Fed", "średnia"),
    (r"CB Consumer Confidence", "Zaufanie konsumentów (CB)", "średnia"),
    (r"Prelim UoM Consumer Sentiment|Revised UoM Consumer Sentiment", "Nastroje konsumentów (UoM)", "średnia"),
    (r"S&P/CS Composite-20 HPI", "Ceny domów S&P/Case-Shiller", "średnia"),
    (r"ISM Manufacturing Prices|ISM Services Prices", "Ceny płacone ISM", "średnia"),
    (r"Natural Gas Storage", "Zapasy gazu w USA (EIA)", "średnia"),
    (r"30-y Bond Auction|10-y Bond Auction", "Aukcja obligacji skarbowych USA", "średnia"),
]


def log(*a):
    print("[calendar]", *a, flush=True)


def _get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def is_us_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in US_MARKET_HOLIDAYS


def _event(title_pl: str, when_utc: datetime, importance: str, source: str, forecast: str = "", previous: str = "", key: str = "") -> dict:
    w = when_utc.astimezone(WARSAW)
    eid = hashlib.sha1(f"{key or title_pl}|{when_utc.strftime('%Y-%m-%dT%H:%M')}".encode()).hexdigest()[:12]
    return {
        "id": eid,
        "title_pl": title_pl,
        "time_utc": when_utc.astimezone(timezone.utc).isoformat(timespec="minutes"),
        "time_pl": w.isoformat(timespec="minutes"),
        "date": w.date().isoformat(),
        "hour_pl": w.strftime("%H:%M"),
        "date_pl": f"{PL_WEEKDAYS[w.weekday()]}, {w.strftime('%d.%m.%Y')}",
        "importance": importance,
        "reminder": importance == "wysoka",
        "forecast": forecast or "",
        "previous": previous or "",
        "source": source,
    }


def _ny(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=NEW_YORK).astimezone(timezone.utc)


def from_forexfactory(status: list) -> list:
    out = []
    for name in ("thisweek", "nextweek"):
        url = f"https://nfs.faireconomy.media/ff_calendar_{name}.json"
        try:
            data = json.loads(_get(url).decode("utf-8"))
            status.append(f"ForexFactory {name}: {len(data)}")
        except urllib.error.HTTPError as e:
            # wersja 1.12: plik następnego tygodnia bywa niepublikowany (HTTP 404) - to nie jest błąd,
            # kolejne dni uzupełniają oficjalne harmonogramy (BLS, BEA, Census, Fed).
            if name == "nextweek" and e.code == 404:
                status.append("ForexFactory nextweek: jeszcze nieopublikowany (oficjalne harmonogramy)")
            else:
                status.append(f"ForexFactory {name}: niedostępny (HTTP {e.code})")
            continue
        except Exception as e:  # noqa
            status.append(f"ForexFactory {name}: niedostępny ({type(e).__name__})")
            continue
        for e in data:
            if e.get("country") != "USD":
                continue
            title = str(e.get("title") or "")
            impact = str(e.get("impact") or "")
            if impact not in ("High", "Medium", "Low"):
                if not (impact == "Holiday" and re.search(r"holiday", title, re.I)):
                    continue
            try:
                when = datetime.fromisoformat(e["date"]).astimezone(timezone.utc)
            except Exception:
                continue
            if impact == "Holiday":
                out.append(_event("Święto w USA: " + title.replace("Bank Holiday", "dzień wolny od handlu"), when, "święto", "Forex Factory", key="holiday:" + title))
                continue
            for pat, pl, imp in FF_RULES:
                if re.search(pat, title, re.I):
                    # średni wpływ tylko dla wybranych; reguły już zawężają listę
                    if impact in ("Medium", "Low") and imp == "wysoka" and not re.search(r"FOMC Meeting Minutes", title):
                        imp = "średnia"
                    label = pl
                    m = re.search(r"\((.*?)\)|\b(q/q|m/m|y/y)\b", title)
                    out.append(_event(label, when, imp, "Forex Factory", str(e.get("forecast") or ""), str(e.get("previous") or ""), key=pl))
                    break
    return out


def from_bea(status: list) -> list:
    out = []
    try:
        data = json.loads(_get("https://apps.bea.gov/API/signup/release_dates.json").decode("utf-8"))
        status.append("BEA: ok")
    except Exception as e:  # noqa
        status.append(f"BEA: błąd {type(e).__name__}")
        return out
    mapping = {
        "Gross Domestic Product": ("PKB", "wysoka"),
        "Personal Income and Outlays": ("Dochody i wydatki osobiste oraz inflacja PCE", "wysoka"),
        "U.S. International Trade in Goods and Services": ("Bilans handlowy USA", "średnia"),
    }
    for k, (pl, imp) in mapping.items():
        v = data.get(k) or {}
        for ds in v.get("release_dates", []) if isinstance(v, dict) else []:
            try:
                when = datetime.fromisoformat(ds).astimezone(timezone.utc)
            except Exception:
                continue
            out.append(_event(pl, when, imp, "BEA", key=pl))
    return out


def from_census(status: list) -> list:
    out = []
    try:
        raw = _get("https://www.census.gov/economic-indicators/calendar-listview.html").decode("utf-8", errors="ignore")
        status.append("Census: ok")
    except Exception as e:  # noqa
        status.append(f"Census: błąd {type(e).__name__}")
        raw = ""
    if raw:
        text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", re.sub(r"<script.*?</script>", " ", raw, flags=re.S))))
        pat = re.compile(r"Advance Monthly Sales for Retail and Food Services \| \| \| ([A-Z][a-z]+ \d{1,2}, \d{4}) \| \| (\d{1,2}:\d{2} [AP]M)")
        for m in pat.finditer(text):
            try:
                d = datetime.strptime(m.group(1), "%B %d, %Y").date()
                t = datetime.strptime(m.group(2), "%I:%M %p").time()
            except Exception:
                continue
            out.append(_event("Sprzedaż detaliczna", _ny(d, t.hour, t.minute), "wysoka", "Census Bureau", key="Sprzedaż detaliczna"))
    have = {e["date"] for e in out}
    for mo, dd in RETAIL_2027:
        d = date(2027, mo, dd)
        if d.isoformat() not in have:
            out.append(_event("Sprzedaż detaliczna", _ny(d, 8, 30), "wysoka", "Census Bureau (harmonogram 2027)", key="Sprzedaż detaliczna"))
    return out


_MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}


def parse_fed_calendar(raw: str) -> list:
    """Decyzja i konferencja prasowa tylko w drugim dniu posiedzenia FOMC.
    Daty typu "(Released December 30, 2026)" to wyłącznie publikacje protokołu."""
    out = []
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))
    months = "|".join(_MONTHS)
    short = {m[:3].lower(): i for m, i in _MONTHS.items()}
    month_pat = r"(?:" + months + r"|[A-Z][a-z]{2}/[A-Z][a-z]{2})"
    meeting_re = re.compile(r"\b(" + month_pat + r")\s+(\d{1,2})\s*[-–—]\s*(\d{1,2})\*?")
    released_re = re.compile(r"\(\s*Released\s+(" + months + r")\s+(\d{1,2}),\s*(\d{4})\s*\)", re.I)
    headings = list(re.finditer(r"\b(\d{4}) FOMC Meetings\b", text))
    sections = []
    for idx, h in enumerate(headings):
        year = int(h.group(1))
        if year not in (2026, 2027, 2028):
            continue
        end = headings[idx + 1].start() if idx + 1 < len(headings) else len(text)
        note = text.find("Note:", h.end(), end)
        if note >= 0:
            end = note
        sections.append((year, text[h.end():end]))

    # Zapowiedź pierwszego posiedzenia kolejnego roku jest tylko w sekcji Note.
    for year in (2026, 2027, 2028):
        if any(y == year for y, _ in sections):
            continue
        m = re.search(r"Note:\s*A two-day meeting is scheduled for\s+(" + months +
                      r")\s+(\d{1,2})\s*[-–—]\s*(\d{1,2}),\s*" + str(year), text)
        if m:
            sections.append((year, f"{m.group(1)} {m.group(2)}-{m.group(3)}"))

    for year, block in sections:
        matches = list(meeting_re.finditer(block))
        for idx, m in enumerate(matches):
            mon = m.group(1)
            end_month = mon.split("/")[-1]
            mo = _MONTHS.get(end_month) or short.get(end_month[:3].lower())
            if not mo:
                continue
            dyear = year + 1 if "/" in mon and mon.split("/")[0].lower().startswith("dec") else year
            try:
                d = date(dyear, mo, int(m.group(3)))
            except ValueError:
                continue
            seg_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(block)
            seg = block[m.end():seg_end]
            # Np. 26-27.10.2027: posiedzenie strategiczne bez decyzji o stopach.
            if re.search(r"Monetary Policy Strategy Meeting", seg, re.I) and not re.search(r"\bStatement:", seg):
                rel = released_re.search(seg)
                if not rel:
                    continue
            else:
                out.append(_event("Decyzja Fed w sprawie stóp procentowych", _ny(d, 14, 0), "wysoka",
                                  "Rezerwa Federalna", key="Decyzja Fed w sprawie stóp procentowych"))
                out.append(_event("Konferencja prasowa Fed", _ny(d, 14, 30), "średnia",
                                  "Rezerwa Federalna", key="Konferencja prasowa Fed"))
                rel = released_re.search(seg)
            md = None
            source = "Rezerwa Federalna (3 tygodnie po posiedzeniu)"
            if rel:
                rmon = next(v for k, v in _MONTHS.items() if k.lower() == rel.group(1).lower())
                try:
                    md = date(int(rel.group(3)), rmon, int(rel.group(2)))
                    source = "Rezerwa Federalna"
                except ValueError:
                    md = None
            if md is None:
                # Protokół z posiedzenia FOMC ukazuje się 3 tygodnie po decyzji, o 14:00 czasu Nowy Jork.
                md = d + timedelta(days=21)
            out.append(_event("Protokół z posiedzenia Fed (FOMC)", _ny(md, 14, 0), "wysoka", source,
                              key="Protokół z posiedzenia Fed (FOMC)"))
    return out


def from_fed(status: list) -> list:
    try:
        raw = _get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").decode("utf-8", errors="ignore")
        status.append("Fed: ok")
    except Exception as e:  # noqa
        status.append(f"Fed: błąd {type(e).__name__}")
        return []
    return parse_fed_calendar(raw)


# Wpisy wytworzone przez stary parser, który brał datę publikacji protokołu z 30.12.2026
# za dzień decyzji Fed. Usuwane także z zapisanego wcześniej kalendarza.
FALSE_FED_EVENT_IDS = {"2ea8ed57b5ba", "51fd1ab41ed5", "be6f5bc759f1"}


def remove_false_fed_events(cal):
    if not isinstance(cal, dict) or not isinstance(cal.get("events"), list):
        return cal, False
    kept = [e for e in cal["events"]
            if not (isinstance(e, dict) and str(e.get("source") or "").startswith("Rezerwa Federalna")
                    and e.get("id") in FALSE_FED_EVENT_IDS)]
    if len(kept) == len(cal["events"]):
        return cal, False
    fixed = dict(cal)
    fixed["events"] = kept
    return fixed, True


def weekly_claims(now: datetime, days_ahead: int = 45) -> list:
    """Cotygodniowe wnioski o zasiłek dla bezrobotnych: czwartek 08:30 czasu Nowy Jork.
    Gdy czwartek jest świętem, publikacja zwykle przesuwa się na środę."""
    out = []
    d = now.astimezone(NEW_YORK).date() - timedelta(days=3)
    end = d + timedelta(days=days_ahead + 4)
    while d <= end:
        if d.weekday() == 3:
            rel = d
            if d.isoformat() in US_MARKET_HOLIDAYS or d.isoformat() in ("2026-11-26", "2027-11-25"):
                rel = d - timedelta(days=1)
            out.append(_event("Wnioski o zasiłek dla bezrobotnych", _ny(rel, 8, 30), "średnia",
                              "Departament Pracy USA (publikacja co czwartek)", key="Wnioski o zasiłek dla bezrobotnych"))
        d += timedelta(days=1)
    return out


def weekly_eia_crude(now: datetime, days_ahead: int = 45) -> list:
    """Cotygodniowe zapasy ropy w USA (EIA): środa 10:30 czasu Nowy Jork (16:30 PL).
    Gdy w poniedziałek, wtorek lub środę przypada święto w USA, publikacja przesuwa się na czwartek 11:00 ET."""
    out = []
    d = now.astimezone(NEW_YORK).date() - timedelta(days=3)
    end = d + timedelta(days=days_ahead + 4)
    while d <= end:
        if d.weekday() == 2:  # środa
            mon = d - timedelta(days=2)
            tue = d - timedelta(days=1)
            shifted = any(x.isoformat() in US_MARKET_HOLIDAYS for x in (mon, tue, d))
            rel = d + timedelta(days=1) if shifted else d
            hh, mm = (11, 0) if shifted else (10, 30)
            if rel.isoformat() not in US_MARKET_HOLIDAYS:
                out.append(_event("Zapasy ropy w USA (EIA)", _ny(rel, hh, mm), "średnia",
                                  "EIA (publikacja co środę)", key="Zapasy ropy w USA (EIA)"))
        d += timedelta(days=1)
    return out


def from_bls_schedule() -> list:
    out = []
    names = {
        "cpi": ("Inflacja CPI", "wysoka", 8, 30),
        "nfp": ("Raport z rynku pracy (NFP)", "wysoka", 8, 30),
        "ppi": ("Inflacja PPI (ceny producentów)", "średnia", 8, 30),
        "jolts": ("Wolne miejsca pracy (JOLTS)", "średnia", 10, 0),
    }
    for k, lst in BLS_2027.items():
        pl, imp, hh, mm = names[k]
        for mo, dd in lst:
            out.append(_event(pl, _ny(date(2027, mo, dd), hh, mm), imp, "BLS (harmonogram 2027)", key=pl))
    # CPI zawiera też inflację bazową o tej samej godzinie - łączymy w jedno wydarzenie.
    return out


# ISM 2027, oficjalny kalendarz ISM. Oba raporty o 10:00 czasu Nowy Jork.
ISM_2027 = {
    "ISM przemysł": [5, 1, 1, 1, 3, 1, 1, 2, 1, 1, 1, 1],
    "ISM usługi": [7, 3, 3, 5, 3, 3, 6, 4, 3, 5, 3, 3],
}

HOLIDAY_NAMES = {
    (1, 1): "Nowy Rok",
    (12, 25): "Boże Narodzenie",
    (12, 24): "Boże Narodzenie (dzień wolny)",
    (7, 4): "Święto Niepodległości USA",
    (6, 19): "Juneteenth",
}


def official_fallbacks(now: datetime, days_ahead: int = 45) -> list:
    out = []
    for title, days in ISM_2027.items():
        for mo, dd in enumerate(days, 1):
            out.append(_event(title, _ny(date(2027, mo, dd), 10, 0), "wysoka",
                              "ISM (harmonogram 2027)", key=title))
    today = now.astimezone(NEW_YORK).date()
    for offset in range(-3, days_ahead + 2):
        d = today + timedelta(days=offset)
        if d.isoformat() in US_MARKET_HOLIDAYS and d.weekday() < 5:
            name = HOLIDAY_NAMES.get((d.month, d.day), "giełdy NYSE i Nasdaq zamknięte")
            out.append(_event("Święto w USA: " + name, _ny(d, 8, 0), "święto",
                              "NYSE/Nasdaq (kalendarz świąt)", key="holiday:" + d.isoformat()))
    return out


def build_calendar(now: datetime, days_ahead: int = 45, keep_past_days: int = 2) -> dict:
    status: list = []
    events = []
    events += from_forexfactory(status)
    events += from_bea(status)
    events += from_census(status)
    events += from_fed(status)
    events += from_bls_schedule()
    events += weekly_claims(now, days_ahead)
    events += weekly_eia_crude(now, days_ahead)
    holiday_days = {e["date"] for e in events if e.get("importance") == "święto"}
    for e in official_fallbacks(now, days_ahead):
        if e["importance"] == "święto" and e["date"] in holiday_days:
            continue
        events.append(e)

    lo = now - timedelta(days=keep_past_days)
    hi = now + timedelta(days=days_ahead)
    # deduplikacja: ta sama nazwa i ta sama godzina (różne źródła)
    merged: dict = {}
    for e in events:
        t = datetime.fromisoformat(e["time_utc"])
        if not (lo <= t <= hi):
            continue
        k = (e["title_pl"], e["time_utc"])
        # decyzja Fed: FF może podać inną nazwę, ale klucz jest nazwą PL
        if k in merged:
            old = merged[k]
            if not old.get("forecast") and e.get("forecast"):
                old["forecast"] = e["forecast"]
            if not old.get("previous") and e.get("previous"):
                old["previous"] = e["previous"]
            if e["source"] == "Forex Factory":
                old["source"] = "Forex Factory"
            if e["importance"] == "wysoka":
                old["importance"] = "wysoka"
                old["reminder"] = True
            continue
        merged[k] = e
    # FF "Core PCE" i BEA "PCE" o tej samej godzinie
    lst = sorted(merged.values(), key=lambda e: e["time_utc"])
    drop = set()
    for a in lst:
        for b in lst:
            if a is b or a["time_utc"] != b["time_utc"]:
                continue
            if a["title_pl"].startswith("Inflacja PCE") and b["title_pl"].startswith("Dochody i wydatki"):
                drop.add(id(b))
                if a.get("forecast") == "" and b.get("forecast"):
                    a["forecast"] = b["forecast"]
    lst = [e for e in lst if id(e) not in drop]
    # święta: zostaw tylko dni robocze USA
    return {
        "schema": 1,
        "updated_at": now.astimezone(WARSAW).isoformat(timespec="seconds"),
        "updated_label": f"Kalendarz zaktualizowany: {now.astimezone(WARSAW).strftime('%d.%m.%Y %H:%M')} (czas PL)",
        "timezone": "Europe/Warsaw",
        "note": "Godziny w czasie polskim. Przypomnienie ok. 15 minut przed wydarzeniami o wysokiej ważności.",
        "sources": status,
        "events": lst,
    }


def retain_unavailable_calendar(fresh: dict, previous: dict, now: datetime) -> dict:
    """Zachowuje wcześniej zapisane wydarzenia ze źródeł, które teraz nie odpowiadają."""
    if not isinstance(fresh, dict) or not isinstance(previous, dict):
        return fresh
    sources = [str(s) for s in fresh.get("sources") or []]
    failed = []
    for s in sources:
        low = s.lower()
        bad = "niedostępny" in low or ": błąd" in low or ": blad" in low
        if not bad:
            continue
        if s.startswith("ForexFactory"):
            failed.append("Forex Factory")
        elif s.startswith("BEA:"):
            failed.append("BEA")
        elif s.startswith("Census:"):
            failed.append("Census Bureau")
        elif s.startswith("Fed:"):
            failed.append("Rezerwa Federalna")
    if not failed:
        return fresh
    previous, _ = remove_false_fed_events(previous)
    out = dict(fresh)
    events = list(fresh.get("events") or [])
    keys = {(e.get("title_pl"), e.get("time_utc")) for e in events if isinstance(e, dict)}
    restored = 0
    for e in previous.get("events") or []:
        if not isinstance(e, dict) or e.get("id") in FALSE_FED_EVENT_IDS:
            continue
        source = str(e.get("source") or "")
        if not any(source.startswith(f) for f in failed):
            continue
        try:
            t = datetime.fromisoformat(e.get("time_utc") or e.get("time_pl"))
        except (TypeError, ValueError):
            continue
        if t.tzinfo is None or not (now - timedelta(days=2) <= t <= now + timedelta(days=45)):
            continue
        key = (e.get("title_pl"), e.get("time_utc"))
        if e.get("importance") == "święto" and any(
                x.get("importance") == "święto" and x.get("date") == e.get("date") for x in events):
            continue
        if key not in keys:
            events.append(dict(e))
            keys.add(key)
            restored += 1
    events.sort(key=lambda e: str(e.get("time_utc") or ""))
    out["events"] = events
    if restored:
        out["retained_from_previous"] = restored
    return out
