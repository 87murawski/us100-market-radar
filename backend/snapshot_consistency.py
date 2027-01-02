#!/usr/bin/env python3
"""Końcowe uzgodnienie całego publikowanego zestawu danych, bez Gemini i bez sieci."""
from __future__ import annotations

import copy
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import analysis_concrete as ac
import health_check as hc
import macro_release

SENTIMENT = {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}


class InconsistentSnapshot(RuntimeError):
    pass


def norm(s):
    return str(s or "").replace("\u00a0", " ").replace("\u202f", " ")


def canonical_quote(m: dict, f: dict, u) -> str:
    pl_number, pl_pct = u.pl_number, u.pl_pct
    src = str(f["price_source"])
    name = src.split(" (")[0]
    change = float(m.get("change_pct") or 0.0)
    day = pl_pct(change) + ac.change_suffix(m)
    out = name + ": " + pl_number(float(m["price"]), 1) + " (" + day + ")"
    if " (" in src:
        out += ", " + src.split(" (", 1)[1].rstrip(")")
    return out + ", nie XTB"


def strong_trend(trend: dict, market: dict) -> bool:
    return bool(
        trend.get("edge_strong")
        and trend.get("confirmed", True)
        and trend.get("status") in ("WZROSTOWY", "SPADKOWY")
        and not market.get("data_stale")
        and market.get("data_ok") is not False
    )


def check(radar: dict, u=None) -> list[str]:
    """Read-only gate for the exact JSON that is about to be published."""
    if u is None:
        import update_radar as u
    problems = []
    if not isinstance(radar, dict):
        return ["niepoprawny zestaw danych"]
    m = radar.get("market")
    t = radar.get("trend")
    a = radar.get("analysis")
    news = radar.get("news")
    if not all(isinstance(x, dict) for x in (m, t, a)) or not isinstance(news, list):
        return ["brak ceny, tendencji, analizy lub listy wiadomości"]

    updated = hc.parse(radar.get("updated_at"))
    if updated is None:
        problems.append("brak czasu aktualizacji")
    text = a.get("text_pl")
    if not isinstance(text, str) or not text.strip():
        problems.append("brak analizy")
        text = ""

    price = hc.finite(m.get("price"))
    change = hc.finite(m.get("change_pct"))
    if price is None or price < 0:
        problems.append("niepoprawna cena")
    elif price > 0:
        symbol = m.get("symbol") or "NQ=F"
        label = str(m.get("label") or "")
        if symbol not in label or "nie XTB" not in label:
            problems.append("cena bez prawidłowego oznaczenia źródła i nie XTB")
        displayed = u.pl_number(price, 1)
        if norm(m.get("price_pl")) != displayed:
            problems.append("zapis ceny różni się od wartości ceny")
        if change is None:
            problems.append("niepoprawna zmiana dzienna")
        else:
            shown_change = str(m.get("change_pl") or "").split(" · ", 1)[0]
            if shown_change != u.pl_pct(change):
                problems.append("zapis zmiany dziennej różni się od jej wartości")
            qqq = m.get("change_from") == "QQQ"
            ref = str(m.get("change_reference") or "")
            if ref and not str(m.get("change_pl") or "").endswith(" · " + ref):
                problems.append("zmiana dzienna ma inny podpis")
            if qqq != ("QQQ" in ref) and ref:
                problems.append("zmiana dzienna ma inne źródło")
            prev_close = hc.finite(m.get("prev_close"))
            if not qqq and prev_close and prev_close > 0:
                if abs((price / prev_close - 1) * 100 - change) > 0.03:
                    problems.append("zmiana dzienna nie wynika z ceny")
            basis = m.get("change_basis")
            if isinstance(basis, dict) and not qqq:
                bp = hc.finite(basis.get("price"))
                if bp and abs(bp - price) > 0.011:
                    problems.append("podstawa zmiany dziennej pochodzi z innej ceny")

        snap = a.get("snapshot") if isinstance(a.get("snapshot"), dict) else {}
        if snap.get("updated_at") != radar.get("updated_at"):
            problems.append("analiza nie pochodzi z tej aktualizacji")
        quote = snap.get("quote_pl")
        body = ac.strip_time_prefix(text)
        if change is not None:
            expected = symbol + ": " + displayed + " (" + u.pl_pct(change) + (
                ac.change_suffix(m) + ")")
            expected_alt = (symbol + " na żywo: " + displayed + " (" + u.pl_pct(change) + (
                ac.change_suffix(m) + ")"))
            start = expected_alt if body.startswith(symbol + " na żywo:") else expected
            if not body.startswith(start):
                problems.append("cena lub zmiana w analizie różni się od wyświetlanej")
        if not isinstance(quote, str) or not quote or not body.startswith(quote):
            problems.append("analiza nie zaczyna się od notowania z tej aktualizacji")
        else:
            tail = body[len(quote):]
            if tail and not tail.startswith((".", ";")):
                problems.append("niepoprawny początek analizy")
            if not quote.endswith(", nie XTB"):
                problems.append("analiza bez oznaczenia nie XTB")

        sig = a.get("facts_sig") if isinstance(a.get("facts_sig"), dict) else {}
        sp = hc.finite(sig.get("price"))
        if sp is None or abs(sp - price) > 0.011:
            problems.append("dane analizy odnoszą się do innej ceny")
        if sig.get("price_symbol") != symbol:
            problems.append("dane analizy odnoszą się do innego instrumentu")
        if m.get("price_provider") and sig.get("price_provider") != m.get("price_provider"):
            problems.append("dane analizy odnoszą się do innego dostawcy ceny")
        if sig.get("trend") != t.get("status"):
            problems.append("dane analizy odnoszą się do innej tendencji")

        own = hc.unquoted(macro_release.without_release_sentence(a).get("text_pl") or "").lower()
        import re
        up = re.search(r"(?:tendencj\w*|trend\w*)\s+(?:jest\s+)?(?:15m\s+(?:jest\s+)?)?(?:umiarkowanie\s+)?wzrostow|przewagę\s+mają\s+kupując", own)
        down = re.search(r"(?:tendencj\w*|trend\w*)\s+(?:jest\s+)?(?:15m\s+(?:jest\s+)?)?(?:umiarkowanie\s+)?spadkow|przewagę\s+mają\s+sprzedając", own)
        st = t.get("status")
        if (st == "SPADKOWY" and up) or (st == "WZROSTOWY" and down) or (
                st in ("KONSOLIDACJA", "BRAK PRZEWAGI") and (up or down)):
            problems.append("analiza przeczy tendencji")
        edge = re.search(r"(?:kupując|sprzedając)\w*\s+mają\s+(?:\w+\s+)?przewagę|przewagę\s+mają\s+(?:kupując|sprzedając)", own)
        if edge and not snap.get("trend_strong"):
            problems.append("analiza podaje niepotwierdzoną przewagę")
    else:
        if m.get("data_ok") is not False:
            problems.append("brak ceny bez oznaczenia błędu danych")
        if "brak" not in text.lower():
            problems.append("analiza nie informuje o braku ceny")

    times = []
    ids = set()
    for n in news:
        if not isinstance(n, dict):
            problems.append("niepoprawna wiadomość")
            continue
        nid = n.get("id")
        if nid:
            if nid in ids:
                problems.append("powtórzona wiadomość")
            ids.add(nid)
        if hc.countdown(n):
            et = hc.countdown_time(n)
            checked = hc.parse((radar.get("health") or {}).get("prepublish_at")) or updated
            if et is None or (checked and et <= checked):
                problems.append("nieaktualne przypomnienie makro")
        else:
            if u.title_needs_translation(n):
                problems.append("wiadomość bez tłumaczenia na polski")
        d = n.get("direction")
        if d not in SENTIMENT or n.get("sentiment_pl") != SENTIMENT.get(d):
            problems.append("niezgodna ocena wiadomości")
        import summary_consistency
        problems.extend(summary_consistency.problems([n]))
        pt = hc.parse(n.get("published_at"))
        times.append(pt.timestamp() if pt else float("-inf"))
    if any(times[i] < times[i + 1] for i in range(len(times) - 1)):
        problems.append("wiadomości nie są ułożone od najnowszych")
    if (radar.get("meta") or {}).get("news_count") != len(news):
        problems.append("niezgodna liczba wiadomości")
    return list(dict.fromkeys(problems))


def require(radar: dict, u=None) -> None:
    problems = check(radar, u)
    if problems:
        raise InconsistentSnapshot("Zablokowano publikację niespójnych danych: " + "; ".join(problems))



def polish_analysis_text(text):
    """Usuwa podpisany spadek po czasowniku i powtórzony opis źródła ceny."""
    import health_check as hc
    import re
    if not isinstance(text, str) or not text:
        return text
    text = hc.normalize_text(text)
    # Pierwszy opis ceny już zawiera źródło. Dalsze identyczne opisy są zbędne,
    # także gdy Gemini umieściło w nich dodatkowe nawiasy.
    first = re.search(r"(?:NQ=F|\^NDX|QQQ).*?nie XTB", text)
    if not first:
        return text
    # Zachowaj część początkową do końca pierwszego oznaczenia ceny.
    start = first.end()
    closing = re.match(r"\)", text[start:])
    if closing:
        start += 1

    pattern = re.compile(
        r"\s*\((NQ=F|\^NDX|QQQ)(?:[^()]|\([^()]*\))*?nie XTB(?:[^()]|\([^()]*\))*\)")

    def clean(m):
        symbol = m.group(1)
        group = m.group(0)
        # Pozostaw oznaczenie innego instrumentu; jego usunięcie zmieniłoby znaczenie poziomu.
        initial = re.match(r"(?:NQ=F|\^NDX|QQQ)", first.group(0))
        if initial and symbol != initial.group(0):
            inner = group.strip()[1:-1]
            return " (" + inner.replace("(", "").replace(")", "") + ")"
        return ""

    initial_symbol = re.match(r"(?:NQ=F|\^NDX|QQQ)", first.group(0))
    inner_source = re.compile(
        r"(?<=[%)\d]),\s*(?:" + re.escape(initial_symbol.group(0)) + r")\s*"
        r"(?:\([^()]*\)|[^(),])*?(?:,\s*|\s+)?nie XTB(?=\))")

    def clean_outside(s):
        s = pattern.sub(clean, s)
        return inner_source.sub("", s)

    def outside_quotes(s):
        parts = re.split(r"(„[^”]*”)", s)
        return "".join(p if p.startswith("„") and p.endswith("”") else clean_outside(p) for p in parts)

    result = ac.preserve_analysis_dates(text[:start] + outside_quotes(text[start:]))
    # Początkowe notowanie podaje już cenę zamknięcia. Zachowaj tylko dodatkowe
    # informacje z kolejnego zdania, jeśli powtarza tę samą cenę i procent.
    price = re.search(r"(?:NQ=F|\^NDX|QQQ)(?: na żywo)?:\s*([\d\s]+(?:[,.]\d+)?)\s*\(([-+]?\d+(?:[,.]\d+)?%)", result)
    if price:
        value = re.escape(price.group(1).strip())
        pct = re.escape(price.group(2))
        duplicate = re.compile(
            r"(?P<sep>\.\s+)(?:Kontrakty\s+)?(?:NQ=F|\^NDX|QQQ)\s+"
            r"(?:zakończyły|zakończył|zakończyło)\s+sesję\s+na\s+poziomie\s+"
            + value + r"\s*\(" + pct + r"\)\s*(?:,\s*(?P<rest>[^„”]*?))?\.(?=\s|$)"
        )

        def shorten(m):
            rest = (m.group("rest") or "").strip()
            if not rest:
                return "."
            r = re.fullmatch(
                r"(?:ze|z)\s+szczytem\s+(?:na\s+)?(.+?)\s+i\s+(?:z\s+)?dołkiem\s+(?:na\s+)?(.+)",
                rest, flags=re.I)
            if r:
                return ". W tej sesji maksimum wyniosło " + r.group(1) + ", a minimum " + r.group(2) + "."
            return m.group(0)
        result = duplicate.sub(shorten, result, count=1)
    return result.replace("W warunkach nieczynnych kontraktów CME, przy braku", "Kontrakty CME są teraz nieczynne. Przy braku")


def finalize(u, radar: dict, now: datetime, *, facts=None, inputs=None, calendar=None) -> dict:
    import news_events

    radar = copy.deepcopy(radar)
    m = radar.setdefault("market", {})
    t = radar.setdefault("trend", {})
    health = radar.setdefault("health", {})
    fixes = health.setdefault("auto_fixes", [])

    news = []
    ids, titles = set(), set()
    for original in radar.get("news") or []:
        if not isinstance(original, dict):
            continue
        n = dict(original)
        if hc.countdown(n):
            et = hc.countdown_time(n)
            if et is None or et <= now:
                continue
        if not hc.countdown(n) and u.title_needs_translation(n):
            continue
        if not hc.countdown(n):
            import news_quality_evening
            if not news_events.special(n) and not n.get("macro_actual") and news_quality_evening.noise_reason(news_events.title(n)):
                continue
            news_events.correct(n)
            news_quality_evening.correct(n)
        d = n.get("direction")
        if d not in SENTIMENT:
            d = "NEUTRALNY"
            n["direction"] = d
        n["sentiment_pl"] = SENTIMENT[d]
        import summary_consistency
        summary_consistency.normalize(n)
        import news_group_periods
        if not news_events.special(n):
            news_group_periods.restore_details(n)
            if isinstance(n.get("title_pl"), str):
                n["title_pl"] = news_group_periods.polish(news_events.title(n), n["title_pl"], headline=True)
        if not hc.countdown(n) and not news_events.special(n):
            import news_20270102
            news_20270102.correct(n)
            d = n.get("direction")
            if d in SENTIMENT:
                n["sentiment_pl"] = SENTIMENT[d]
        nid = n.get("id")
        title = hc.normalize_key(n.get("title_pl"))
        if (nid and nid in ids) or (title and title in titles):
            continue
        if nid:
            ids.add(nid)
        if title:
            titles.add(title)
        news.append(n)
    radar["news"] = u.sort_news_newest(news)
    radar.setdefault("meta", {})["news_count"] = len(radar["news"])
    health["prepublish_at"] = now.astimezone(hc.WARSAW).isoformat(timespec="seconds")

    price = hc.finite(m.get("price"))
    hm = f"{now.astimezone(hc.WARSAW):%H:%M}"
    if not price or price <= 0:
        radar["analysis"] = {
            "text_pl": f"({hm}) Brak aktualnych danych rynkowych. Brak wyraźnej przewagi.",
            "source": "fallback", "generated_at_pl": hm,
            "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "concrete": False,
        }
    else:
        m["price_pl"] = u.pl_number(price, 1)
        change = hc.finite(m.get("change_pct"))
        if change is not None:
            old_change = str(m.get("change_pl") or "")
            suffix = m.get("change_reference")
            if not suffix and " · " in old_change:
                suffix = old_change.split(" · ", 1)[1]
            m["change_pl"] = u.pl_pct(change) + (" · " + str(suffix) if suffix else "")

        symbol = m.get("symbol") or "NQ=F"
        label = str(m.get("label") or "")
        if symbol not in label or "nie XTB" not in label:
            m["label"] = f"US100 ({symbol} · nie XTB)"

        basis = m.get("change_basis")
        if isinstance(basis, dict) and m.get("change_from") != "QQQ":
            bp = hc.finite(basis.get("price"))
            ref = hc.finite(basis.get("reference"))
            if bp and abs(bp-price) > 0.011 and basis.get("symbol") == symbol and ref and ref > 0 and change is not None:
                if abs((price / ref - 1) * 100 - change) <= 0.03:
                    basis["price"] = price

        fm = dict(m)
        if m.get("last_trade_ts"):
            fm["last_trade_time"] = datetime.fromtimestamp(float(m["last_trade_ts"]), tz=timezone.utc)

        restored = "odrzucono nieprawdopodobny skok ceny" in fixes
        args = dict(inputs or {})
        if restored or (facts and facts.get("price_symbol") and facts.get("price_symbol") != symbol):
            args = {}
        final_trend = dict(t)
        # Preserve legacy tendency rules when edge_strong was not supplied.
        if "edge_strong" not in final_trend and facts and "trend_strong" in facts and not restored:
            final_trend["edge_strong"] = bool(facts.get("trend_strong"))
        if m.get("data_stale") or m.get("data_ok") is False:
            final_trend["edge_strong"] = False

        if args.get("day_range_times"):
            fm["day_range_times"] = dict(args["day_range_times"])

        kwargs = {
            "price_bars_1m": args.get("price_bars_1m") or [],
            "price_bars_15m": args.get("price_bars_15m") or [],
            "level_bars_15m": args.get("level_bars_15m") or [],
            "level_last_price": t.get("close_15m"),
            "qqq_bars_1m": args.get("qqq_bars_1m") or [],
            "calendar": calendar or {},
            "prev_analysis": None,
        }
        f = ac.build_facts(fm, final_trend, radar["news"], now, **kwargs)
        # Without original bars, retain only levels calculated for this same instrument.
        if not inputs and facts and not restored and facts.get("price_symbol") == symbol:
            for key in ("move_30m_pts", "move_60m_pts", "move_30m_pct", "move_60m_pct"):
                if m.get("market_open") is False:
                    omitted = bool(facts.get("omit_recent_moves", True))
                    f["omit_recent_moves"] = omitted
                    if omitted:
                        f.pop(key, None)
                        continue
                if key in facts:
                    f[key] = facts[key]
            if m.get("market_open") is False:
                f["omit_recent_moves"] = bool(facts.get("omit_recent_moves", True))
            f["support"] = [dict(x) for x in facts.get("support") or [] if x.get("level") and float(x["level"]) < price]
            f["resistance"] = [dict(x) for x in facts.get("resistance") or [] if x.get("level") and float(x["level"]) > price]

        quote = canonical_quote(m, f, u)
        sig = ac.facts_sig(f)
        old = radar.get("analysis") if isinstance(radar.get("analysis"), dict) else {}
        warning = old.get("health_warning_pl")
        base = hc.strip_warning(old)
        base = dict(base)
        old_quote = base.pop("gemini_quote_pl", None)
        if old_quote:
            txt = ac.strip_time_prefix(str(base.get("text_pl") or ""))
            if txt.startswith(old_quote + ". "):
                prefix = f"({base.get('generated_at_pl')}) " if base.get("generated_at_pl") else ""
                base["text_pl"] = prefix + txt[len(old_quote) + 2:]
        base.pop("snapshot", None)

        old_sig = base.get("facts_sig") or {}
        same = (
            base.get("source") == "gemini"
            and base.get("concrete")
            and hc.finite(old_sig.get("price")) is not None
            and u.pl_number(float(old_sig["price"]), 1) == m["price_pl"]
            and old_sig.get("price_symbol") == symbol
            and old_sig.get("trend") == f.get("trend")
            and (not m.get("price_provider") or old_sig.get("price_provider") == m.get("price_provider"))
            and old_sig.get("selected_news") == sig.get("selected_news")
            and not restored
            and facts is not None
            and hc.finite(facts.get("change_pct")) is not None
            and u.pl_pct(float(facts["change_pct"])) == u.pl_pct(float(change or 0.0))
        )
        # A cached Gemini analysis is reusable only while all quoted values remain current.
        generated = hc.parse(base.get("generated_at"))
        run_start = hc.parse(radar.get("updated_at"))
        if same and (generated is None or run_start is None or generated < run_start):
            same = (
                generated is not None
                and old.get("gemini_quote_pl") == quote
                and 0 <= (now - generated).total_seconds() <= 30 * 60
            )

        keep = False
        if same:
            candidate = dict(base)
            original_prefix = ""
            original_text = str(candidate.get("text_pl") or "")
            import re
            match = re.match(r"^\(\d{2}:\d{2}\)\s*", original_text)
            if match:
                original_prefix = match.group(0)
            candidate["text_pl"] = original_prefix + quote + ". " + original_text[len(original_prefix):]
            candidate["gemini_quote_pl"] = quote
            candidate["facts_sig"] = sig
            check_f = dict(f)
            known = set()
            for n in radar["news"]:
                for k in ("published_at", "release_published_at"):
                    pt = hc.parse(n.get(k))
                    if pt:
                        known.add(pt.astimezone(hc.WARSAW).strftime("%H:%M"))
            check_f["_known_news_times"] = sorted(known)
            issues = hc.analysis_issues(candidate, check_f, m, final_trend, calendar, now)
            keep = not issues
            if keep and (f.get("omit_recent_moves") or m.get("market_open") is False):
                own = hc.unquoted(str(candidate.get("text_pl") or ""))
                if f.get("omit_recent_moves") and re.search(
                        r"\bostatnio\b|\bw ostatnich\s+\d+\s+min|\b(?:30|60)\s*min(?:ut\w*)?\b.{0,20}\bpkt|"
                        r"\bpkt\s+w\s+(?:30|60)\s*min", own, re.I):
                    keep = False

        def deterministic():
            body = hc.normalize_text(ac.strip_arrow_mentions(ac.fallback_concrete(f)))
            # Replace the price part with the exact published strings, avoiding double rounding.
            old_day = u.pl_pct(f["change_pct"]) + ac.change_suffix(f)
            src = str(f["price_source"])
            original = src.split(" (")[0] + ": " + u.pl_number(f["price"], 1) + " (" + old_day + ")"
            if " (" in src:
                original += ", " + src.split(" (", 1)[1].rstrip(")")
            original += ", nie XTB"
            body = ac.strip_time_prefix(body)
            if body.startswith(original):
                body = quote + body[len(original):]
            else:
                body = quote + ". " + ac._edge_sentence(f)
                macros = f.get("macro_next_60m") or []
                if macros:
                    body += " W ciągu 60 min makro: " + ", ".join(
                        str(e["title_pl"]) + " o " + e["time_pl"] for e in macros) + "."
            result = {
                "text_pl": f"({hm}) {body}",
                "source": "fallback",
                "generated_at_pl": hm,
                "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
                "concrete": True,
                "analysis_version": ac.ANALYSIS_VERSION,
                "facts_sig": sig,
                "refresh_reason": "dane publikowanej aktualizacji",
                "verified_levels": [round(float(x), 2) for x in ac.level_values(f)],
            }
            if old.get("macro_release_pl"):
                result = macro_release.add_release_sentence(result, {
                    "sentence": old["macro_release_pl"],
                    "event_id": old.get("macro_release_event")})
            return result

        analysis = candidate if keep else deterministic()
        if not keep and isinstance(old_sig, dict) and old_sig.get("price") is not None:
            old_price = hc.finite(old_sig.get("price"))
            if old_price is not None and u.pl_number(old_price, 1) != m["price_pl"]:
                fixes.append("uzgodniono analizę z ceną publikowanej aktualizacji")
        analysis["snapshot"] = {
            "updated_at": radar.get("updated_at"),
            "quote_pl": quote,
            "trend_strong": bool(f.get("trend_strong")),
        }
        if warning and warning not in analysis["text_pl"]:
            analysis["text_pl"] += " " + warning
            analysis["health_warning_pl"] = warning
        if isinstance(analysis.get("text_pl"), str):
            analysis["text_pl"] = polish_analysis_text(analysis["text_pl"])
        radar["analysis"] = analysis

        problems = check(radar, u)
        if problems and keep:
            replacement = deterministic()
            replacement["text_pl"] = polish_analysis_text(replacement["text_pl"])
            replacement["snapshot"] = analysis["snapshot"]
            if warning:
                replacement["text_pl"] += " " + warning
                replacement["health_warning_pl"] = warning
            radar["analysis"] = replacement

    require(radar, u)
    return radar


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "docs" / "radar.json"
    try:
        radar = json.loads(path.read_text(encoding="utf-8"))
        require(radar)
    except Exception as exc:
        print(f"[prepublish] {exc}", file=sys.stderr)
        return 1
    print("[prepublish] Cena, analiza, tendencja i wiadomości są spójne.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
