package pl.us100.marketradar

import okhttp3.CacheControl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

data class Bar15m(
    val timestampSec: Long,
    val high: Double,
    val low: Double,
    val close: Double,
)

data class TrendResult(
    val status: String,
    val basis: String,
    val detail: String,
    val ema5: Double,
    val ema20: Double,
    val ema50: Double,
    val rsi14: Double,
    val atr14: Double,
)

data class LiveMarketSnapshot(
    val price: Double,
    val prevClose: Double,
    val changePct: Double,
    val lastTradeEpochSec: Long,
    val fetchedAtMillis: Long,
    val trendStatus: String,
    val trendBasis: String,
    val trendDetail: String,
    /** Strzałka bieżącego ruchu z 5m (null = nie udało się policzyć, użyj radar.json). */
    val moveNowStatus: String? = null,
    val moveNowBarSec: Long = 0L,
) {
    fun pricePl(): String = formatPlNumber(price, 1)

    fun changePl(marketOpen: Boolean): String {
        val pct = formatPlPct(changePct)
        return if (marketOpen) pct else pct + " · ostatnia sesja"
    }

    fun toJson(): String = JSONObject().apply {
        put("price", price)
        put("prev_close", prevClose)
        put("change_pct", changePct)
        put("last_trade_epoch_sec", lastTradeEpochSec)
        put("fetched_at_millis", fetchedAtMillis)
        put("trend_status", trendStatus)
        put("trend_basis", trendBasis)
        put("trend_detail", trendDetail)
        if (moveNowStatus != null) {
            put("move_now_status", moveNowStatus)
            put("move_now_bar_sec", moveNowBarSec)
        }
    }.toString()

    companion object {
        fun fromJson(json: String): LiveMarketSnapshot? = try {
            val o = JSONObject(json)
            val price = o.optDouble("price", Double.NaN)
            val ts = o.optLong("last_trade_epoch_sec", 0L)
            if (price.isNaN() || ts <= 0L) null else LiveMarketSnapshot(
                price = price,
                prevClose = o.optDouble("prev_close", price),
                changePct = o.optDouble("change_pct", 0.0),
                lastTradeEpochSec = ts,
                fetchedAtMillis = o.optLong("fetched_at_millis", 0L),
                trendStatus = o.optString("trend_status", "KONSOLIDACJA"),
                trendBasis = o.optString("trend_basis", "15m · EMA5/20/50 + RSI"),
                trendDetail = o.optString("trend_detail", ""),
                moveNowStatus = o.optString("move_now_status", "").takeIf { CurrentMove.isValid(it) },
                moveNowBarSec = o.optLong("move_now_bar_sec", 0L),
            )
        } catch (_: Exception) {
            null
        }
    }
}

fun formatPlNumber(value: Double, decimals: Int = 1): String {
    val formatted = String.format(Locale.US, "%,." + decimals + "f", value)
    return formatted.replace(',', ' ').replace('.', ',')
}

fun formatPlPct(value: Double): String {
    val sign = when {
        value > 0.0005 -> "+"
        value < -0.0005 -> "-"
        else -> ""
    }
    return sign + String.format(Locale.US, "%.2f", abs(value)).replace('.', ',') + "%"
}

/**
 * Pobiera bieżące notowania i świece 15m kontraktu NQ=F bezpośrednio z Yahoo Finance na telefonie,
 * niezależnie od opóźnień GitHub Actions. Standardowe darmowe opóźnienie giełdy CME wynosi ok. 10 min.
 */
object LiveMarketClient {
    private val ENDPOINTS = listOf(
        "https://query1.finance.yahoo.com/v8/finance/chart/NQ=F?interval=15m&range=5d&includePrePost=true",
        "https://query2.finance.yahoo.com/v8/finance/chart/NQ=F?interval=15m&range=5d&includePrePost=true",
    )

    private val ENDPOINTS_5M = listOf(
        "https://query1.finance.yahoo.com/v8/finance/chart/NQ=F?interval=5m&range=5d&includePrePost=true",
        "https://query2.finance.yahoo.com/v8/finance/chart/NQ=F?interval=5m&range=5d&includePrePost=true",
    )

    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(12, TimeUnit.SECONDS)
            .cache(null)
            .build()
    }

    private fun get(url: String): String {
        val request = Request.Builder()
            .url(url)
            .cacheControl(CacheControl.FORCE_NETWORK)
            .header("Cache-Control", "no-cache, no-store")
            .header("Pragma", "no-cache")
            .header("User-Agent", "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36")
            .build()
        client.newCall(request).execute().use { resp ->
            if (!resp.isSuccessful) throw IllegalStateException("Yahoo HTTP " + resp.code)
            return resp.body?.string() ?: throw IllegalStateException("Pusta odpowiedź Yahoo")
        }
    }

    fun fetch(nowMillis: Long = System.currentTimeMillis()): Result<LiveMarketSnapshot> {
        var lastError: Exception? = null
        for (baseUrl in ENDPOINTS) {
            try {
                val snap = parseYahooChart(get(baseUrl + "&_t=" + nowMillis), nowMillis)
                return Result.success(withMoveNow(snap, nowMillis))
            } catch (e: Exception) {
                lastError = e
            }
        }
        return Result.failure(lastError ?: IllegalStateException("Nie udało się pobrać NQ=F"))
    }

    /** Dokłada strzałkę bieżącego ruchu ze świec 5m. Błąd 5m nie psuje ceny ani tendencji 15m. */
    fun withMoveNow(snap: LiveMarketSnapshot, nowMillis: Long = System.currentTimeMillis()): LiveMarketSnapshot {
        for (baseUrl in ENDPOINTS_5M) {
            try {
                val move = parseMoveNow(get(baseUrl + "&_t=" + nowMillis), snap.lastTradeEpochSec)
                if (move != null) return snap.copy(moveNowStatus = move.status, moveNowBarSec = move.barSec)
            } catch (_: Exception) {
                // spróbuj drugiego serwera
            }
        }
        return snap
    }

    fun parseMoveNow(json: String, lastTradeSec: Long): CurrentMove.MoveResult? {
        val root = JSONObject(json)
        val result = root.getJSONObject("chart").getJSONArray("result").getJSONObject(0)
        val timestamps = result.optJSONArray("timestamp") ?: return null
        val quote = result.optJSONObject("indicators")?.optJSONArray("quote")?.optJSONObject(0) ?: return null
        val opens = quote.optJSONArray("open")
        val highs = quote.optJSONArray("high")
        val lows = quote.optJSONArray("low")
        val closes = quote.optJSONArray("close") ?: return null
        val bars = ArrayList<CurrentMove.Bar5m>()
        for (i in 0 until timestamps.length()) {
            if (closes.isNull(i)) continue
            val c = closes.optDouble(i, Double.NaN)
            if (c.isNaN()) continue
            fun v(arr: org.json.JSONArray?): Double {
                if (arr == null || arr.isNull(i)) return c
                val x = arr.optDouble(i, c)
                return if (x.isNaN()) c else x
            }
            val o = v(opens)
            bars.add(CurrentMove.Bar5m(timestamps.optLong(i, 0L), o, max(v(highs), c), min(v(lows), c), c))
        }
        val metaTime = result.optJSONObject("meta")?.optLong("regularMarketTime", 0L) ?: 0L
        val ref = if (lastTradeSec > 0L) lastTradeSec else metaTime
        return CurrentMove.computeFromRaw(bars, ref)
    }

    fun parseYahooChart(json: String, nowMillis: Long = System.currentTimeMillis()): LiveMarketSnapshot {
        val root = JSONObject(json)
        val result = root.getJSONObject("chart").getJSONArray("result").getJSONObject(0)
        val meta = result.getJSONObject("meta")

        val timestamps = result.optJSONArray("timestamp")
        val quote = result.optJSONObject("indicators")?.optJSONArray("quote")?.optJSONObject(0)
        val highs = quote?.optJSONArray("high")
        val lows = quote?.optJSONArray("low")
        val closes = quote?.optJSONArray("close")

        val bars = ArrayList<Bar15m>()
        if (timestamps != null && closes != null) {
            val n = timestamps.length()
            for (i in 0 until n) {
                if (closes.isNull(i)) continue
                val c = closes.optDouble(i, Double.NaN)
                if (c.isNaN()) continue
                val h = if (highs != null && !highs.isNull(i)) highs.optDouble(i, c) else c
                val l = if (lows != null && !lows.isNull(i)) lows.optDouble(i, c) else c
                bars.add(Bar15m(timestamps.optLong(i, 0L), if (h.isNaN()) c else h, if (l.isNaN()) c else l, c))
            }
        }

        val regularPrice = meta.optDouble("regularMarketPrice", Double.NaN)
        val price = if (!regularPrice.isNaN() && regularPrice > 0.0) regularPrice
        else bars.lastOrNull()?.close ?: throw IllegalStateException("Brak ceny NQ=F")

        val regularTime = meta.optLong("regularMarketTime", 0L)
        val lastTradeSec = if (regularTime > 0L) regularTime else (bars.lastOrNull()?.timestampSec ?: (nowMillis / 1000L))

        // Ważne: dla range=5d chartPreviousClose to zamknięcie sprzed 5 dni, a previousClose to poprzednia sesja.
        val prevCloseMeta = meta.optDouble("previousClose", Double.NaN)
        val chartPrevMeta = meta.optDouble("chartPreviousClose", Double.NaN)
        val prevClose = when {
            !prevCloseMeta.isNaN() && prevCloseMeta > 0.0 -> prevCloseMeta
            !chartPrevMeta.isNaN() && chartPrevMeta > 0.0 -> chartPrevMeta
            bars.isNotEmpty() -> bars.first().close
            else -> price
        }

        val changePct = if (prevClose > 0.0) (price - prevClose) / prevClose * 100.0 else 0.0

        // Uwzględnij bieżącą cenę w ostatniej świecy 15m, jeśli przesunęła się od jej zamknięcia.
        if (bars.isNotEmpty()) {
            val lastBar = bars.last()
            bars[bars.lastIndex] = lastBar.copy(
                high = max(lastBar.high, price),
                low = min(lastBar.low, price),
                close = price
            )
        }

        val trend = computeTrend(bars, changePct)
        return LiveMarketSnapshot(
            price = price,
            prevClose = prevClose,
            changePct = changePct,
            lastTradeEpochSec = lastTradeSec,
            fetchedAtMillis = nowMillis,
            trendStatus = trend.status,
            trendBasis = trend.basis,
            trendDetail = trend.detail,
        )
    }

    /**
     * Liczy trend 15m (EMA5, EMA20, EMA50, RSI14, ATR14) + reakcję na ruch od otwarcia sesji.
     * Dzięki temu po otwarciu sesji nie pokazuje starego trendu wzrostowego z poprzedniego dnia,
     * gdy cena wyraźnie spada (i odwrotnie), a jednocześnie pokazuje szersze tło EMA20/EMA50.
     */
    fun computeTrend(bars: List<Bar15m>, sessionChangePct: Double = 0.0): TrendResult {
        if (bars.size < 20) {
            return TrendResult("KONSOLIDACJA", "15m · EMA5/20/50 + RSI", "Za mało świec", 0.0, 0.0, 0.0, 50.0, 1.0)
        }
        val closes = bars.map { it.close }
        val e5 = ema(closes, 5)
        val e20 = ema(closes, 20)
        val e50 = ema(closes, 50)
        val r14 = rsi(closes, 14)
        val a14 = atr(bars, 14)

        val last = bars.size - 1
        val c = closes[last]
        val v5 = e5[last]
        val v20 = e20[last]
        val v50 = e50[last]
        val vrsi = r14[last]
        var vatr = a14[last]
        if (vatr.isNaN() || vatr <= 0.0) {
            vatr = bars.takeLast(min(14, bars.size)).map { it.high - it.low }.average()
        }
        vatr = max(vatr, 0.25)

        val prevIdx = max(0, last - 4) // zmiana EMA20 w ciągu ostatniej godziny (4 świece 15m)
        val slope20 = v20 - e20[prevIdx]
        val gap = v20 - v50
        val gapAtr = gap / vatr
        val slopeAtr = slope20 / vatr
        val cVsEma20Atr = (c - v20) / vatr
        val e5VsEma20Atr = (v5 - v20) / vatr

        val near = 0.15 * vatr
        // Szerszy trend 15m (EMA20/EMA50 + RSI)
        var up = gapAtr >= 0.20 && c >= v20 - near && vrsi >= 51.0 && slopeAtr >= -0.05 && sessionChangePct > -0.25
        var down = gapAtr <= -0.20 && c <= v20 + near && vrsi <= 49.0 && slopeAtr <= 0.05 && sessionChangePct < 0.25
        if (!up && c > max(v20, v50) && vrsi >= 60.0 && slopeAtr > 0.15 && gapAtr > 0.0) {
            up = true
        }
        if (!down && c < min(v20, v50) && vrsi <= 40.0 && slopeAtr < -0.15 && gapAtr < 0.0) {
            down = true
        }

        // Szybka reakcja na wyraźny ruch krótkoterminowy / od otwarcia sesji (np. spadek zaraz po 00:00)
        val fastDown = cVsEma20Atr <= -0.35 && vrsi <= 46.0 && (sessionChangePct <= -0.20 || slopeAtr <= -0.25 || e5VsEma20Atr <= -0.25)
        val fastUp = cVsEma20Atr >= 0.35 && vrsi >= 54.0 && (sessionChangePct >= 0.20 || slopeAtr >= 0.25 || e5VsEma20Atr >= 0.25)

        val status = when {
            fastDown -> "SPADKOWY"
            fastUp -> "WZROSTOWY"
            up -> "WZROSTOWY"
            down -> "SPADKOWY"
            else -> "KONSOLIDACJA"
        }
        val rel = when {
            gap > 0.0 -> ">"
            gap < 0.0 -> "<"
            else -> "="
        }
        val detail = when {
            fastDown && gap > 0.0 -> "Cena < EMA20 · RSI " + vrsi.roundToInt() + " (tło: EMA20 > EMA50)"
            fastUp && gap < 0.0 -> "Cena > EMA20 · RSI " + vrsi.roundToInt() + " (tło: EMA20 < EMA50)"
            else -> "EMA20 " + rel + " EMA50 · RSI " + vrsi.roundToInt()
        }
        return TrendResult(status, "15m · EMA5/20/50 + RSI", detail, v5, v20, v50, vrsi, vatr)
    }

    private fun ema(values: List<Double>, span: Int): DoubleArray {
        val alpha = 2.0 / (span + 1.0)
        val out = DoubleArray(values.size)
        var prev = values[0]
        out[0] = prev
        for (i in 1 until values.size) {
            prev = alpha * values[i] + (1.0 - alpha) * prev
            out[i] = prev
        }
        return out
    }

    private fun rsi(closes: List<Double>, period: Int): DoubleArray {
        val n = closes.size
        val out = DoubleArray(n) { 50.0 }
        if (n < 2) return out
        val alpha = 1.0 / period
        var avgGain = 0.0
        var avgLoss = 0.0
        var initialized = false
        for (i in 1 until n) {
            val delta = closes[i] - closes[i - 1]
            val gain = if (delta > 0.0) delta else 0.0
            val loss = if (delta < 0.0) -delta else 0.0
            if (!initialized) {
                avgGain = gain
                avgLoss = loss
                initialized = true
            } else {
                avgGain = alpha * gain + (1.0 - alpha) * avgGain
                avgLoss = alpha * loss + (1.0 - alpha) * avgLoss
            }
            out[i] = if (avgLoss == 0.0) 100.0 else 100.0 - 100.0 / (1.0 + avgGain / avgLoss)
        }
        return out
    }

    private fun atr(bars: List<Bar15m>, period: Int): DoubleArray {
        val n = bars.size
        val out = DoubleArray(n) { Double.NaN }
        if (n == 0) return out
        val alpha = 1.0 / period
        var prevAtr = bars[0].high - bars[0].low
        out[0] = prevAtr
        for (i in 1 until n) {
            val prevClose = bars[i - 1].close
            val tr = max(
                bars[i].high - bars[i].low,
                max(abs(bars[i].high - prevClose), abs(bars[i].low - prevClose))
            )
            prevAtr = alpha * tr + (1.0 - alpha) * prevAtr
            out[i] = prevAtr
        }
        return out
    }
}
