"""Zgodność podsumowania wiadomości z jej ostatecznym kierunkiem."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

UP = "WZROSTOWY"
DOWN = "SPADKOWY"
NEUTRAL = "NEUTRALNY"
LABELS = {UP: "KORZYSTNA", DOWN: "NIEKORZYSTNA", NEUTRAL: "NEUTRALNA"}

MARKET = (
    r"(?:us100|nasdaq\w*|s&p|indeks\w*|kontrakt\w*|akcj\w*|giełd\w*|ryn\w*|"
    r"wycen\w*|nastroj\w*|sentyment\w*|sektor\w*|spół\w*|inwestor\w*|wall street)"
)

DOWN_RE = re.compile(
    r"\bniekorzystn\w*|"
    r"\bnegatywn\w*\s+(?:\w+\s+){0,2}(?:wpły\w*|wpłyn\w*|oddzia\w*|odbij\w*|cią[żz]\w*|skutk\w*|sygnał\w*)|"
    r"\bnegatywn\w*\s+(?:dla|na)\b|"
    r"\b(?:jest|są|będzie|to|ma|mają|oznacza\w*)\s+(?:(?:bardzo|potencjalnie|wyraźnie)\s+)?negatywn\w*|"
    r"\bwpły\w*\s+negatywnie|"
    r"\bpresj\w*\s+spadkow\w*|"
    r"\b(?:wywier\w*|wywoł\w*|tworz\w*|zwiększ\w*|powoduj\w*|generuj\w*)\s+(?:\w+\s+){0,3}presj\w*\s+na\s+(?:\w+\s+){0,2}" + MARKET + r"|"
    r"\b(?:znajduj\w*\s+się|są|jest)\s+pod\s+presją|"
    r"\buderz\w*\s+w\b|"
    r"\b(?:obniż\w*|obniżaj\w*|pogarsz\w*|pogorsz\w*|osłab\w*|redukuj\w*|zmniejsz\w*)\s+(?:\w+\s+){0,3}"
    r"(?:nastroj\w*|sentyment\w*|wycen\w*|apetyt\w*|indeks\w*|popyt\w*\s+na\s+akcje)|"
    r"\b(?:hamuj\w*|zatrzym\w*|tłum\w*)\s+(?:\w+\s+){0,2}(?:wzrost\w*|zapał\w*|optymizm\w*|nastroj\w*)|"
    r"\bszkod\w*\b|\bszkodz\w*\b|"
    r"\bciąż\w*\s+(?:na\s+)?(?:\w+\s+){0,2}" + MARKET + r"|"
    r"\bobciąż\w*\s+(?:\w+\s+){0,2}" + MARKET + r"|"
    r"\bciąg\w*\s+w\s+dół|\bściąg\w*\s+w\s+dół|"
    r"\b(?:podnos\w*|nasil\w*|zwiększ\w*|reduk\w*)\s+(?:\w+\s+){0,2}awersj\w*|"
    r"\b(?:redukuj\w*|obniż\w*|zmniejsz\w*|tłum\w*)\s+(?:\w+\s+){0,2}apetyt\w*|"
    r"\b(?:ryzyk\w*|obaw\w*)\s+głębsz\w*\s+korekty|"
    r"\b(?:wywoł\w*|powoduj\w*|napędz\w*|prowokuj\w*|nasil\w*|przyspiesz\w*)\s+(?:\w+\s+){0,3}"
    r"(?:spadk\w*|wyprzedaż\w*|przecen\w*|korekt\w*)|"
    r"\b(?:presj\w*|obaw\w*)\b.{0,45}\b(?:wyprzedaż\w*|przecen\w*)|"
    r"\bzagraż\w*\s+wzrostom|"
    r"\bkosztem\s+(?:\w+\s+){0,2}(?:rynku|sektora|technologiczn\w*|indeksu|akcji)|"
    r"\bsprzyj\w*\s+spadkom|"
    r"\bzmusz\w*\s+rynki\s+do\s+redukcji\s+ryzyka|"
    r"\bpotęguj\w*\s+obawy|"
    r"\b(?:sprowadz\w*|sprowadzi\w*)\b.{0,30}\bniższ\w*\s+poziom",
    re.I)

UP_RE = re.compile(
    r"\bkorzystn\w*|"
    r"\bpozytywn\w*\s+(?:\w+\s+){0,2}(?:wpły\w*|wpłyn\w*|oddzia\w*|odbij\w*|skutk\w*|sygnał\w*|impuls\w*)|"
    r"\bpozytywn\w*\s+(?:dla|na)\b|"
    r"\b(?:jest|są|będzie|to|ma|mają|oznacza\w*)\s+(?:(?:bardzo|potencjalnie|wyraźnie)\s+)?pozytywn\w*|"
    r"\bwpły\w*\s+pozytywnie|"
    r"\bpresj\w*\s+wzrostow\w*|"
    r"\b(?:wspier\w*|wspomag\w*|popraw\w*|wzmacn\w*|umacn\w*)\s+(?:\w+\s+){0,2}"
    r"(?:wzrost\w*|akcj\w*|indeks\w*|nasdaq\w*|us100|wycen\w*|nastroj\w*|sentyment\w*|apetyt\w*|rynek|rynki|popyt\w*|inwestycj\w*)|"
    r"\bsprzyj\w*\s+(?:\w+\s+){0,2}(?:wzrost\w*|akcj\w*|inwestor\w*|ryn\w*|nastroj\w*|indeks\w*|us100|nasdaq\w*)|"
    r"\b(?:zwiększ\w*|pobudz\w*|podnos\w*)\s+(?:\w+\s+){0,2}(?:apetyt\w*|optymizm\w*|nastroj\w*)|"
    r"\b(?:wywoł\w*|powoduj\w*|napędz\w*|przyspiesz\w*|pobudz\w*)\s+(?:\w+\s+){0,3}(?:wzrost\w*\s+(?:akcji|indeks\w*|giełd\w*|us100|nasdaq\w*)|hoss\w*|rajd\w*)|"
    r"\b(?:zmniejsz\w*|ogranicz\w*|łagodz\w*|łagodzi\w*|redukuj\w*|usuw\w*|obniż\w*)\s+(?:\w+\s+){0,2}"
    r"(?:obaw\w*|awersj\w*|niepewność|ryzyka|ryzyko)|"
    r"\b(?:zapowiad\w*|sygnaliz\w*|oznacz\w*)\s+(?:\w+\s+){0,2}wzrost\w*|"
    r"\b(?:wzrost\w*|zysk\w*)\s+(?:dla|na)\s+us100",
    re.I)

# Zaprzeczenie dotyczy tylko tego samego członu zdania.
CLAUSE = re.compile(r"[.!?;]+(?:\s+|$)|,|\b(?:ale|lecz|jednak|natomiast|choć|chociaż|mimo że)\b", re.I)
NEGATION = re.compile(
    r"\b(?:nie|brak|bez|trudno|niejasne|niepewne)\s+(?:(?:jest|są|było|będzie|będą|być|ma|mają|mieć|"
    r"musi|muszą|może|mogą|powinno|oznacza\w*|wskazuj\w*|przynos\w*|przynies\w*|"
    r"bezpośrednio|bezpośredniego|istotnie|istotnego|wyraźnie|wyraźnego|jednoznacznie|"
    r"jednoznaczneg[oa]|koniecznie|automatycznie|na razie|jeszcze|to|żadn\w*|pewnego)\s+){0,5}$",
    re.I)

GEO = re.compile(
    r"\b(?:iran\w*|israel\w*|izrael\w*|houth\w*|huthi\w*|saudi\w*|saudyj\w*|riyadh|rijad\w*|"
    r"yemen\w*|jemen\w*|middle east|blisk\w* wschod\w*|bliskim wschodzie|hormuz\w*|ormuz\w*|"
    r"ukrain\w*|russia\w*|rosj\w*|cuba|kub\w*|china|chin\w*|war|wojn\w*|missile\w*|pocisk\w*|"
    r"geopolit\w*|geopolity\w*)\b", re.I)


def assertions(summary) -> set[str]:
    if not isinstance(summary, str) or not summary.strip():
        return set()
    text = summary.replace("\u00a0", " ").replace("\u202f", " ")
    found: set[str] = set()
    for clause in CLAUSE.split(text):
        if not clause:
            continue
        clause = re.sub(r"\s+", " ", clause).strip()
        for direction, pattern in ((DOWN, DOWN_RE), (UP, UP_RE)):
            for m in pattern.finditer(clause):
                prefix = clause[:m.start()]
                if NEGATION.search(prefix):
                    continue
                if direction == UP and re.search(r"\bapetyt\w*\s+na\s+(?:ryzyk\w*)", m.group(), re.I):
                    continue
                # "zmniejsza presję..." opisuje ulgę, ale "zmniejsza ryzyko" samo nie musi być oceną indeksu.
                found.add(direction)
    return found


def conflict(n: dict) -> bool:
    if not isinstance(n, dict):
        return False
    effects = assertions(n.get("summary_pl"))
    if not effects:
        return False
    d = n.get("direction")
    label = str(n.get("sentiment_pl") or "").upper()
    if any(effect != d for effect in effects):
        return True
    if label in LABELS.values() and label != LABELS.get(d):
        return True
    return False


def replacement(n: dict, original: str) -> str:
    d = n.get("direction")
    import news_cleanup_midday
    rule = news_cleanup_midday.matched(str(n.get("title_original") or ""))
    if rule and rule.get("name") in {
        "strike_deal_failed", "strike_deal_positive", "oil_annual_recap",
        "oil_futures_rise_us100", "oil_futures_fall_us100", "tariff_limited_or_unclear_scope"
    } and rule.get("direction") == d:
        return news_cleanup_midday.SUMMARIES[rule["name"]]
    if d == DOWN:
        return "Wiadomość jest niekorzystna dla US100."
    if d == UP:
        return "Wiadomość jest korzystna dla US100."
    original_title = str(n.get("title_original") or "")
    if re.search(r"\bintercept\w*\b.*\bmissile|\bmissile\b.*\bintercept", original_title, re.I) and GEO.search(original_title):
        return "Przechwycono pocisk. Napięcie regionalne trwa, ale na razie nie ma bezpośredniego wpływu na US100."
    if re.search(r"\bhouth\w*\b", original_title, re.I) and re.search(r"\bevacuat\w*\b", original_title, re.I):
        return "Houthi żądają ewakuacji. Napięcie regionalne trwa, ale na razie nie ma bezpośredniego wpływu na US100."
    if re.search(r"\bde-?escalat\w*\b", original, re.I) or re.search(r"deeskalac", original, re.I):
        return "Informacja dotyczy możliwej deeskalacji; na razie nie wskazuje jednoznacznego kierunku dla US100."
    title = " ".join(str(n.get(k) or "") for k in ("title_original", "title_pl", "category"))
    regional = re.search(
        r"blisk\w* wschod\w*|middle east|iran\w*|israel\w*|izrael\w*|houth\w*|saudi\w*|saudyj\w*|riyadh|rijad\w*|"
        r"yemen\w*|jemen\w*|hormuz|ormuz|ukrain\w*|russia\w*|rosj\w*", title, re.I)
    tension = re.search(
        r"missile|pocisk|attack|ataka|uderz|houth|\bwar\b|wojn|strike|conflict|konflikt|evacuation|ewakuac|military|wojsk|napięci|eskalac",
        title + " " + original, re.I)
    if regional and (tension or n.get("category") == "GEOPOLITYKA" or re.search(r"blisk\w* wschod", original, re.I)):
        return "Wiadomość wskazuje na napięcie regionalne, które na razie nie ma bezpośredniego wpływu na US100."
    return "Wiadomość nie wskazuje obecnie jednoznacznego kierunku dla US100."


def normalize(n: dict) -> bool:
    """Zachowuje kierunek wyznaczony przez reguły i poprawia sprzeczne podsumowanie."""
    if not conflict(n):
        return False
    d = n.get("direction")
    if d not in LABELS:
        return False
    n["sentiment_pl"] = LABELS[d]
    if not conflict(n):
        return True
    original = str(n.get("summary_pl") or "")
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", original):
        if not sentence.strip():
            continue
        effects = assertions(sentence)
        if effects and any(e != d for e in effects):
            continue
        sentence = sentence.strip()
        if sentence[-1] not in ".!?":
            sentence += "."
        kept.append(sentence)
    # Użyteczny opis faktów zostaje; usuniętą ocenę zastępuje ocena zgodna z etykietą.
    repl = replacement(n, original)
    if kept and d == NEUTRAL:
        # Pozostały opis nie powinien ponownie sugerować kierunku, a końcowa neutralna ocena wyjaśnia etykietę.
        repl = " ".join(kept + [repl])
    elif kept:
        if any(assertions(s) == {d} for s in kept):
            repl = " ".join(kept)
        else:
            repl = " ".join(kept + [repl])
    n["summary_pl"] = repl
    return True


def history_items(history: dict):
    if not isinstance(history, dict):
        return
    for n in history.get("items") or []:
        if isinstance(n, dict):
            yield n
    for day in history.get("days") or []:
        if isinstance(day, dict):
            for n in day.get("items") or []:
                if isinstance(n, dict):
                    yield n


def problems(items) -> list[str]:
    return [
        "podsumowanie wiadomości przeczy jej kierunkowi: " + str(n.get("id") or n.get("title_pl") or "")
        for n in items or [] if conflict(n)
    ]


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "docs" / "history.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
            raise ValueError("niepoprawna historia")
        errors = problems(history_items(doc))
        if errors:
            raise ValueError("; ".join(errors))
    except Exception as exc:
        print(f"[prepublish] {path.name}: {exc}", file=sys.stderr)
        return 1
    print(f"[prepublish] {path.name}: podsumowania i kierunki są zgodne.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
