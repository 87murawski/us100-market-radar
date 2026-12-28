package pl.us100.marketradar

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Wersja 1.7: strzałka bieżącego ruchu ("teraz") na świecach 5m NQ=F.
 *
 * - Okno: ostatnie 18 zamkniętych świec 5m (ok. 90 min, czyli 1-2 h).
 * - Ruch kierunkowy, gdy zmiana netto obejmuje większość zakresu okna (|netto| / zakres >= 0,45),
 *   droga ceny jest w miarę prosta (efektywność >= 0,22), nachylenie regresji jest wyraźne
 *   (|nachylenie| / zakres >= 0,42), a zamknięcie leży w skrajnej części zakresu.
 *   W przeciwnym razie konsolidacja (ruch w bok).
 * - Wybicie: w konsolidacji dwie kolejne zamknięte świece 5m zamknięte powyżej szczytu
 *   (poniżej dołka) wcześniejszych świec okna -> od razu ruch w górę (w dół).
 * - Potwierdzenie: inna zmiana dopiero, gdy nowy stan utrzyma się na 2 kolejnych zamkniętych świecach.
 * - Minimalny czas: po zmianie strzałka zostaje co najmniej 4 zamknięte świece (20 min).
 * - Liczona jest wyłącznie na zamkniętych świecach, więc odświeżanie co 30 s jej nie zmienia.
 *
 * Ta sama logika jest w backend/update_radar.py (compute_move_now), żeby radar.json dawał ten sam wynik.
 */
object CurrentMove {
    const val UP = "WZROSTOWY"
    const val DOWN = "SPADKOWY"
    const val FLAT = "KONSOLIDACJA"
    const val LABEL = "teraz"
    const val BASIS = "5m · ostatnie 90 min"

    const val WINDOW = 18
    const val MIN_BARS = 8
    const val BAR_SEC = 300L
    const val SESSION_GAP_SEC = 2 * 3600L
    const val CONFIRM_BARS = 2
    const val MIN_HOLD_BARS = 4
    const val MIN_DIRECTION_RATIO = 0.45
    const val MIN_EFFICIENCY = 0.22
    const val MIN_SLOPE_RATIO = 0.42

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

    /** Zostawia tylko zamknięte świece 5m (świeca zaczynająca się o t jest zamknięta o t + 5 min). */
    fun closedOnly(bars: List<Bar5m>, lastTradeSec: Long): List<Bar5m> {
        val sorted = bars.filter { it.timestampSec > 0L && it.timestampSec % BAR_SEC == 0L }
            .sortedBy { it.timestampSec }
            .distinctBy { it.timestampSec }
        if (sorted.isEmpty() || lastTradeSec <= 0L) return sorted
        val last = sorted.last()
        return if (lastTradeSec < last.timestampSec + BAR_SEC) sorted.dropLast(1) else sorted
    }

    /** Po przerwie dłuższej niż 2 h (weekend, święto) liczy tylko świece po przerwie, jeśli jest ich co najmniej 8. */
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
            lo = min(lo, b.low)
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

    /** Wybicie z zakresu: świece i-1 oraz i zamknięte poza zakresem wcześniejszych świec okna. */
    fun breakout(bars: List<Bar5m>, i: Int): String? {
        if (i < 2) return null
        val from = max(0, i - 1 - WINDOW)
        if (i - 1 - from < MIN_BARS) return null
        var ph = Double.NEGATIVE_INFINITY
        var pl = Double.POSITIVE_INFINITY
        for (k in from until i - 1) {
            ph = max(ph, bars[k].high)
            pl = min(pl, bars[k].low)
        }
        val c1 = bars[i - 1].close
        val c2 = bars[i].close
        if (c1 > ph && c2 > ph) return UP
        if (c1 < pl && c2 < pl) return DOWN
        return null
    }

    /** Odtwarza stan strzałki świeca po świecy, więc telefon i serwer dostają ten sam wynik bez zapamiętywania. */
    fun compute(closedBars: List<Bar5m>): MoveResult? {
        val bars = segment(closedBars)
        if (bars.size < MIN_BARS) return null
        var state: String? = null
        var pending: String? = null
        var pendingCount = 0
        var held = 999
        for (i in bars.indices) {
            if (i + 1 < MIN_BARS) continue
            val seg = bars.subList(max(0, i - WINDOW + 1), i + 1)
            var cand = rawState(seg)
            var breakoutNow = false
            if (state == FLAT) {
                val bo = breakout(bars, i)
                if (bo != null) {
                    cand = bo
                    breakoutNow = true
                }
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
                val need = if (breakoutNow) 1 else CONFIRM_BARS
                if (pendingCount >= need && held >= MIN_HOLD_BARS) {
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
