"""Sprawdzenie dostępności źródeł kontraktów Nasdaq-100 bez zapisywania danych."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import futures_fallback as ff


def main():
    now = u.now_utc()
    result = {"checked_at": now.astimezone(u.WARSAW).isoformat(timespec="seconds"), "sources": {}}
    jobs = {
        "Yahoo query1 1m/1d": lambda: ff.yahoo_alt(u, "query1", "1m", "1d", now),
        "Yahoo query2 1m/1d": lambda: ff.yahoo_alt(u, "query2", "1m", "1d", now),
        "Yahoo query1 5m/2d": lambda: ff.yahoo_alt(u, "query1", "5m", "2d", now),
        "Yahoo query2 15m/1d": lambda: ff.yahoo_alt(u, "query2", "15m", "1d", now),
        "CNBC @ND.1 świece 1m": lambda: ff._cnbc_chart(u, "1D", now),
        "CNBC @ND.1 notowanie": lambda: ff.cnbc_quote(u, now),
    }
    for name, fn in jobs.items():
        try:
            c = fn()
            result["sources"][name] = {
                "price": c["price"],
                "time": c["time"].astimezone(u.WARSAW).isoformat(timespec="seconds"),
                "age_min": round((now - c["time"]).total_seconds() / 60, 1),
                "bars": len(c.get("bars") or []),
                "fresh": ff.fresh(u, c, now),
            }
        except Exception as e:
            result["sources"][name] = {"error": f"{type(e).__name__}: {e}"}
    try:
        older = ff.cnbc_bars(u, "5D", now)
        from datetime import datetime
        result["sources"]["CNBC @ND.1 5D"] = {
            "bars": len(older),
            "last_time": datetime.fromtimestamp(older[-1]["t"], tz=u.WARSAW).isoformat(timespec="seconds")}
    except Exception as e:
        result["sources"]["CNBC @ND.1 5D"] = {"error": f"{type(e).__name__}: {e}"}
    secondary, attempts = ff.secondary_futures(u, {}, now)
    result["secondary"] = attempts
    result["secondary_selected"] = secondary["detail"] if secondary else None
    print("FUTURES_SOURCE_PROBE " + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
