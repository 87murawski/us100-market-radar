package pl.us100.marketradar

import kotlin.math.abs
import kotlin.math.max

/**
 * Wersja 1.10: strzałka bieżącego ruchu ("teraz") na świecach 1m ze źródła na żywo
 * (QQQ w pre-markecie, sesji i po sesji; ^NDX gdy QQQ niedostępne; NQ=F tylko w nocy).
 *
 * - Okno: ostatnie 25 świec 1m (ok. 25 min), razem z bieżącą, jeszcze niezamkniętą świecą.
 * - Ruch kierunkowy, gdy zmiana netto obejmuje większość zakresu okna, droga ceny jest w miarę prosta,
 *   nachylenie regresji jest wyraźne, a zamknięcie leży w skrajnej części zakresu. Inaczej konsolidacja.
 * - Potwierdzenie: zwykła zmiana dopiero, gdy nowy stan utrzyma się na 2 kolejnych świecach 1m.
 * - Minimalny czas: po zmianie strzałka zostaje ok. 6 min, żeby nie mrugała przy drobnych ruchach.
 * - Ostry ruch: gdy cena zmieniła się o co najmniej 0,25% w ostatnich 10 min, strzałka zmienia się od razu
 *   (bez potwierdzenia i bez minimalnego czasu), więc zjazd po 15:30 jest widoczny w ciągu 1-2 minut.
 *
 * Ta sama logika jest w backend/update_radar.py (compute_move_now).
 */
object CurrentMove {
    const val UP = "WZROSTOWY"
    const val DOWN = "SPADKOWY"
    const val FLAT = "KONSOLIDACJA"
    const val LABEL = "teraz"
    const val BASIS = "1m · ostatnie 25 min"

    const val WINDOW = 25
    const val MIN_BARS = 8
    const val BAR_SEC = 60L
    const val SESSION_GAP_SEC = 2 * 3600L
    const val CONFIRM_BARS = 2
    const val MIN_HOLD_BARS = 6
    const val SHARP_PCT = 0.25
    const val SHARP_LOOKBACK_MIN = 10
    const val MIN_DIRECTION_RATIO = 0.40
    const val MIN_EFFICIENCY = 0.20
    const val MIN_SLOPE_RATIO = 0.35

    data class Bar5m(
        val timestampSec: Long,
        val open: Double,
        val high: Double,
        val low: Double,
        val close: Double,
    )

    data class MoveResult(
        val status: String,
        val barSec: Long,
        val rangeHigh: Double,
        val rangeLow: Double,
    )

    fun isValid(status: String?): Boolean = status == UP || status == DOWN || status == FLAT

    /** Wersja 1.10: zostawia także bieżącą świecę, żeby nagły ruch był widoczny od razu. */
    fun closedOnly(bars: List<Bar5m>, lastTradeSec: Long): List<Bar5m> {
        return bars.filter { it.timestampSec > 0L }
            .sortedBy { it.timestampSec }
            .distinctBy { it.timestampSec }
    }

    fun segment(bars: List<Bar5m>): List<Bar5m> {
        var start = 0
        for (i in 1 until bars.size) {
            if (bars[i].timestampSec - bars[i - 1].timestampSec > SESSION_GAP_SEC) start = i
        }
        return if (bars.size - start >= MIN_BARS) bars.subList(start, bars.size) else bars
    }

    fun rawState(seg: List<Bar5m>): String {
        var hi = Double.NEGATIVE_INFINITY
        var lo = Double.POSITIVE_INFINITY
        for (b in seg) {
            hi = max(hi, b.high)
            lo = kotlin.math.min(lo, b.low)
        }
        val rng = hi - lo
        if (rng <= 0.0) return FLAT
        val net = seg.last().close - seg.first().open
        var path = 0.0
        for (k in 1 until seg.size) path += abs(seg[k].close - seg[k - 1].close)
        val eff = if (path > 0.0) abs(net) / path else 0.0
        val n = seg.size
        val mx = (n - 1) / 2.0
        var my = 0.0
        for (b in seg) my += b.close
        my /= n
        var num = 0.0
        var den = 0.0
        for (x in 0 until n) {
            num += (x - mx) * (seg[x].close - my)
            den += (x - mx) * (x - mx)
        }
        val slope = if (den > 0.0) num / den * (n - 1) else 0.0
        val pos = (seg.last().close - lo) / rng
        if (abs(net) / rng >= MIN_DIRECTION_RATIO && eff >= MIN_EFFICIENCY && abs(slope) / rng >= MIN_SLOPE_RATIO) {
            if (net > 0.0 && slope > 0.0 && pos >= 0.55) return UP
            if (net < 0.0 && slope < 0.0 && pos <= 0.45) return DOWN
        }
        return FLAT
    }

    /** Zmiana ceny w % od świecy sprzed ok. [minutes] minut do świecy [i]. */
    fun changePct(bars: List<Bar5m>, i: Int, minutes: Int = SHARP_LOOKBACK_MIN): Double {
        val tRef = bars[i].timestampSec - minutes * 60L
        var ref: Bar5m? = null
        for (k in i downTo 0) {
            if (bars[k].timestampSec <= tRef) {
                ref = bars[k]
                break
            }
        }
        if (ref == null || ref.close <= 0.0) return 0.0
        return (bars[i].close - ref.close) / ref.close * 100.0
    }

    fun breakout(bars: List<Bar5m>, i: Int): String? = null

    fun compute(input: List<Bar5m>): MoveResult? {
        val bars = segment(closedOnly(input, 0L))
        if (bars.size < MIN_BARS) return null
        var state: String? = null
        var pending: String? = null
        var pendingCount = 0
        var held = 999
        for (i in bars.indices) {
            if (i + 1 < MIN_BARS) continue
            val seg = bars.subList(max(0, i - WINDOW + 1), i + 1)
            var cand = rawState(seg)
            val sharp = changePct(bars, i)
            var override = false
            if (sharp <= -SHARP_PCT) {
                cand = DOWN
                override = true
            } else if (sharp >= SHARP_PCT) {
                cand = UP
                override = true
            }
            if (state == null) {
                state = cand
            } else if (cand == state) {
                pending = null
                pendingCount = 0
            } else {
                if (pending == cand) pendingCount++ else {
                    pending = cand
                    pendingCount = 1
                }
                val need = if (override) 1 else CONFIRM_BARS
                val hold = if (override) 0 else MIN_HOLD_BARS
                if (pendingCount >= need && held >= hold) {
                    state = cand
                    pending = null
                    pendingCount = 0
                    held = 0
                }
            }
            held++
        }
        val last = bars.size - 1
        val win = bars.subList(max(0, last - WINDOW + 1), bars.size)
        return MoveResult(
            status = state ?: FLAT,
            barSec = bars[last].timestampSec,
            rangeHigh = win.maxOf { it.high },
            rangeLow = win.minOf { it.low },
        )
    }

    fun computeFromRaw(bars: List<Bar5m>, lastTradeSec: Long): MoveResult? = compute(closedOnly(bars, lastTradeSec))
}
