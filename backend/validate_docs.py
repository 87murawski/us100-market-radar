#!/usr/bin/env python3
"""Wersja 1.11: sprawdza docs/*.json przed push i przywraca wersję z origin, jeśli plik jest uszkodzony
(np. znaczniki konfliktu po 'git stash pop' / 'rebase --autostash')."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["docs/radar.json", "docs/history.json", "docs/calendar.json", "docs/notify_state.json", "docs/seen_ids.json"]


def bad(path: Path) -> str | None:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    if any(line.startswith(("<<<<<<<", ">>>>>>>")) or line.rstrip() == "=======" for line in text.splitlines()):
        return "znaczniki konfliktu"
    try:
        json.loads(text)
    except Exception as e:  # noqa
        return f"niepoprawny JSON: {e}"
    return None


def restore(rel: str, ref: str) -> bool:
    r = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        return False
    try:
        json.loads(r.stdout)
    except Exception:
        return False
    (ROOT / rel).write_text(r.stdout, encoding="utf-8")
    return True


def main() -> int:
    ref = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    ok = True
    for rel in FILES:
        why = bad(ROOT / rel)
        if not why:
            continue
        print(f"[validate] {rel}: {why}; przywracam wersję z {ref}")
        if restore(rel, ref):
            subprocess.run(["git", "add", rel], cwd=ROOT)
        else:
            print(f"[validate] {rel}: nie udało się przywrócić poprawnej wersji")
            ok = False
    # po przywróceniu sprawdź ponownie
    for rel in FILES:
        if bad(ROOT / rel):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
