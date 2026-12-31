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
    /** Etykieta wyświetlanej ceny, np. US100 (^NDX · na żywo · nie XTB). */
    val priceLabel: String = "US100 (NQ=F · nie XTB)",
    /** Źródło tendencji i strzałki: ^NDX, QQQ albo NQ=F. */
    val trendSource: String = "NQ=F",
    /** Wersja 1.12: żywa zmiana QQQ (%) względem poprzedniego zamknięcia, gdy wyświetlana cena nie jest na żywo. */
    val liveQqqChangePct: Double? = null,
    /** Czas ostatniej świecy QQQ (epoch s). */
    val liveQqqTimeSec: Long = 0L,
    /** Zmiana QQQ w ostatnich 15 minutach (%), null gdy brak danych. */
    val liveQqqChange15mPct: Double? = null,
    /** Wersja 1.13: punkt odniesienia zmiany procentowej. */
    val changeReference: String = "",
) {
    /** "QQQ na żywo: -0,42% (15:24) · nie XTB" albo pusty tekst. */
    fun liveQqqLabel(): String {
        val pct = liveQqqChangePct ?: return ""
        if (liveQqqTimeSec <= 0L) return ""
        val t = java.time.Instant.ofEpochSecond(liveQqqTimeSec).atZone(java.time.ZoneId.of("Europe/Warsaw"))
        return "QQQ na żywo: " + formatPlPct(pct) + " (" + "%02d:%02d".format(t.hour, t.minute) + ") · nie XTB"
    }

    fun liveQqq15mLabel(): String {
        val pct = liveQqqChange15mPct ?: return ""
        return "15 min: " + formatPlPct(pct)
    }

    fun pricePl(): String = formatPlNumber(price, 1)

    fun changePl(marketOpen: Boolean): String {
        val pct = formatPlPct(changePct)
        if (trendSource == "QQQ" && changeReference == MarketSchedule.NDX_CHANGE_REF) {
            return pct + " · " + MarketSchedule.QQQ_CHANGE_REF
        }
        if (changeReference.isNotBlank()) return pct + " · " + changeReference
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
        put("price_label", priceLabel)
        put("trend_source", trendSource)
        if (changeReference.isNotBlank()) put("change_reference", changeReference)
        if (liveQqqChangePct != null) {
            put("live_qqq_change_pct", liveQqqChangePct)
            put("live_qqq_time_sec", liveQqqTimeSec)
            if (liveQqqChange15mPct != null) put("live_qqq_change_15m_pct", liveQqqChange15mPct)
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
                priceLabel = o.optString("price_label", "US100 (NQ=F · nie XTB)").ifBlank { "US100 (NQ=F · nie XTB)" },
                trendSource = o.optString("trend_source", "NQ=F").ifBlank { "NQ=F" },
                changeReference = o.optString("change_reference", ""),
                liveQqqChangePct = if (o.has("live_qqq_change_pct")) o.optDouble("live_qqq_change_pct").takeIf { !it.isNaN() } else null,
                liveQqqTimeSec = o.optLong("live_qqq_time_sec", 0L),
                liveQqqChange15mPct = if (o.has("live_qqq_change_15m_pct")) o.optDouble("live_qqq_change_15m_pct").takeIf { !it.isNaN() } else null,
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

    /** Podmiana pobierania danych w testach jednostkowych. */
    internal var testTransport: ((String) -> String)? = null

    private fun get(url: String): String {
        testTransport?.let { return it(url) }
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

    private fun chartUrl(symbol: String, interval: String, range: String): List<String> {
        val sym = java.net.URLEncoder.encode(symbol, "UTF-8")
        return listOf("query1", "query2").map {
            "https://$it.finance.yahoo.com/v8/finance/chart/$sym?interval=$interval&range=$range&includePrePost=true"
        }
    }

    private fun getAny(urls: List<String>, nowMillis: Long): String {
        var last: Exception? = null
        for (u in urls) {
            try {
                return get(u + "&_t=" + nowMillis)
            } catch (e: Exception) {
                last = e
            }
        }
        throw last ?: IllegalStateException("Brak odpowiedzi Yahoo")
    }

    data class ChartMeta(val price: Double, val timeSec: Long, val prevClose: Double, val changePct: Double)

    fun chartMeta(json: String): ChartMeta? {
        return try {
            val meta = JSONObject(json).getJSONObject("chart").getJSONArray("result").getJSONObject(0).getJSONObject("meta")
            val price = meta.optDouble("regularMarketPrice", Double.NaN)
            val time = meta.optLong("regularMarketTime", 0L)
            val prev = meta.optDouble("previousClose", Double.NaN).let {
                if (!it.isNaN() && it > 0.0) it else meta.optDouble("chartPreviousClose", Double.NaN)
            }
            if (price.isNaN() || price <= 0.0 || time <= 0L) null
            else {
                val chg = if (!prev.isNaN() && prev > 0.0) (price - prev) / prev * 100.0 else 0.0
                ChartMeta(price, time, if (prev.isNaN()) price else prev, chg)
            }
        } catch (_: Exception) {
            null
        }
    }

    fun parseBars1m(json: String): List<CurrentMove.Bar5m> {
        val result = JSONObject(json).getJSONObject("chart").getJSONArray("result").getJSONObject(0)
        val timestamps = result.optJSONArray("timestamp") ?: return emptyList()
        val quote = result.optJSONObject("indicators")?.optJSONArray("quote")?.optJSONObject(0) ?: return emptyList()
        val opens = quote.optJSONArray("open")
        val highs = quote.optJSONArray("high")
        val lows = quote.optJSONArray("low")
        val closes = quote.optJSONArray("close") ?: return emptyList()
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
            bars.add(CurrentMove.Bar5m(timestamps.optLong(i, 0L), v(opens), max(v(highs), c), min(v(lows), c), c))
        }
        return bars
    }

    private fun hhmm(epochSec: Long): String {
        val z = java.time.Instant.ofEpochSecond(epochSec).atZone(java.time.ZoneId.of("Europe/Warsaw"))
        return "%02d:%02d".format(z.hour, z.minute)
    }

    // ---- Wersja 1.11: wybór źródła według fazy sesji USA (czas Nowy Jork) ----
    private val US_CASH_HOLIDAYS = setOf(
        "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03",
        "2026-09-07", "2026-11-26", "2026-12-25",
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
        "2027-09-06", "2027-11-25", "2027-12-24",
        "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04",
        "2028-09-04", "2028-11-23", "2028-12-25",
    )
    private val US_CASH_EARLY_CLOSE = setOf("2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24")

    /** "regular" 09:30-16:00 ET, "pre" 04:00-09:30 ET, "post" 16:00-20:00 ET, "overnight", "closed_day". */
    fun usSessionPhase(nowMillis: Long): String {
        val ny = java.time.Instant.ofEpochMilli(nowMillis).atZone(java.time.ZoneId.of("America/New_York"))
        val day = ny.toLocalDate().toString()
        val dow = ny.dayOfWeek
        if (dow == java.time.DayOfWeek.SATURDAY || dow == java.time.DayOfWeek.SUNDAY || day in US_CASH_HOLIDAYS) return "closed_day"
        val m = ny.hour * 60 + ny.minute
        val closeM = if (day in US_CASH_EARLY_CLOSE) 13 * 60 else 16 * 60
        return when {
            m >= 4 * 60 && m < 9 * 60 + 30 -> "pre"
            m >= 9 * 60 + 30 && m < closeM -> "regular"
            m >= closeM && m < 20 * 60 -> "post"
            else -> "overnight"
        }
    }

    data class BarQuote(val lastBarSec: Long, val lastBarClose: Double)

    /** Ostatnia świeca z wykresu (także pre-market / after-hours). */
    fun lastBar(json: String): BarQuote? {
        val bars = parseBars1m(json)
        val b = bars.lastOrNull() ?: return null
        return BarQuote(b.timestampSec, b.close)
    }

    /**
     * Wersja 1.13:
     * - sesja USA (09:30-16:00 ET): cena, tendencja i strzałka z ^NDX na żywo,
     * - poza sesją USA, gdy CME handluje: cena NQ=F z etykietą opóźnienia,
     * - pre-market (także 15:25 PL) i po sesji (16:00-20:00 ET): tendencja i strzałka z QQQ na żywo;
     *   świeżość QQQ według ostatniej świecy 1m (regularMarketTime QQQ stoi na zamknięciu sesji),
     * - w nocy, gdy QQQ nie handluje: NQ=F.
     * W przerwie, weekend i święta: ostatnie notowanie NQ=F.
     */
    private val referenceCache = java.util.concurrent.ConcurrentHashMap<String, Pair<Long, Double>>()

    private fun referenceDay(symbol: String, nowMillis: Long): java.time.LocalDate {
        val ny = java.time.Instant.ofEpochMilli(nowMillis).atZone(java.time.ZoneId.of("America/New_York"))
        var d = ny.toLocalDate()
        val futures = symbol == "NQ=F"
        if (!futures || ny.hour < 18) d = d.minusDays(1)
        val holidays = if (futures) CME_REFERENCE_HOLIDAYS else US_CASH_HOLIDAYS
        while (d.dayOfWeek == java.time.DayOfWeek.SATURDAY || d.dayOfWeek == java.time.DayOfWeek.SUNDAY ||
            d.toString() in holidays) {
            d = d.minusDays(1)
        }
        return d
    }

    private val CME_REFERENCE_HOLIDAYS = setOf(
        "2026-01-01", "2026-04-03", "2026-12-25",
        "2027-01-01", "2027-03-26", "2027-12-24",
    )

    /** Zamknięcie z dokładnej sesji; metadane previousClose Yahoo mogą być opóźnione o jedną sesję. */
    fun dailyReference(json: String, symbol: String, nowMillis: Long, cnbc: Boolean = false): Double? {
        return try {
            val root = JSONObject(json)
            val expected = referenceDay(symbol, nowMillis)
            var found: Double? = null
            if (cnbc) {
                val bars = root.optJSONObject("barData")?.optJSONArray("priceBars") ?: return null
                val key = expected.toString().replace("-", "")
                for (i in 0 until bars.length()) {
                    val b = bars.optJSONObject(i) ?: continue
                    if (b.optString("tradeTime", "").take(8) == key) {
                        val c = b.optString("close", "").replace(",", "").toDoubleOrNull()
                        if (c != null && c.isFinite() && c > 0.0) found = c
                    }
                }
            } else {
                val result = root.getJSONObject("chart").getJSONArray("result").getJSONObject(0)
                val meta = result.optJSONObject("meta")
                val got = meta?.optString("symbol", symbol) ?: symbol
                if (got != symbol) return null
                val ts = result.optJSONArray("timestamp") ?: return null
                val closes = result.getJSONObject("indicators").getJSONArray("quote").getJSONObject(0).getJSONArray("close")
                for (i in 0 until minOf(ts.length(), closes.length())) {
                    if (closes.isNull(i)) continue
                    val d = java.time.Instant.ofEpochSecond(ts.getLong(i))
                        .atZone(java.time.ZoneId.of("America/New_York")).toLocalDate()
                    val c = closes.optDouble(i, Double.NaN)
                    if (d == expected && c.isFinite() && c > 0.0) found = c
                }
            }
            found
        } catch (_: Exception) {
            null
        }
    }

    fun withDailyReference(json: String, reference: Double): String {
        val root = JSONObject(json)
        val meta = root.getJSONObject("chart").getJSONArray("result").getJSONObject(0).getJSONObject("meta")
        meta.put("previousClose", reference)
        meta.put("chartPreviousClose", reference)
        return root.toString()
    }

    private fun fetchDailyReference(symbol: String, nowMillis: Long): Double {
        val day = referenceDay(symbol, nowMillis)
        val key = symbol + "|" + day
        val testing = testTransport != null
        if (!testing) {
            val cached = referenceCache[key]
            if (cached != null && nowMillis - cached.first in 0L..300_000L) return cached.second
        }
        var yahoo: Double? = null
        try {
            val daily = getAny(chartUrl(symbol, "1d", "1mo"), nowMillis)
            yahoo = dailyReference(daily, symbol, nowMillis)
        } catch (_: Exception) {}
        var cnbc: Double? = null
        val cs = when (symbol) { "^NDX" -> ".NDX"; "NQ=F" -> "@ND.1"; else -> symbol }
        // Potwierdź niezależnie, również gdy Yahoo nie zwróciło potrzebnej świecy.
        if (!testing || yahoo == null || testCnbcReference) {
            try {
                val url = "https://ts-api.cnbc.com/harmony/app/charts/1M.json?symbol=" +
                    java.net.URLEncoder.encode(cs, "UTF-8") + "&_t=" + nowMillis
                cnbc = dailyReference(get(url), symbol, nowMillis, cnbc = true)
            } catch (_: Exception) {}
        }
        val y = yahoo
        val c = cnbc
        if (y != null && c != null) {
            val tolerance = if (symbol == "NQ=F") 0.0005 else 0.0001
            if (kotlin.math.abs(y - c) > maxOf(0.011, c * tolerance)) {
                throw IllegalStateException("Niezgodne poprzednie zamknięcie " + symbol)
            }
        }
        val value = y ?: c ?: throw IllegalStateException("Brak potwierdzonego poprzedniego zamknięcia " + symbol)
        if (!testing) referenceCache[key] = Pair(nowMillis, value)
        return value
    }

    internal var testCnbcReference: Boolean = false

    fun fetch(nowMillis: Long = System.currentTimeMillis()): Result<LiveMarketSnapshot> {
        var lastError: Exception? = null
        var nq: LiveMarketSnapshot? = null
        val references = mutableMapOf<String, Result<Double>>()
        fun corrected(symbol: String, json: String): String {
            val ref = references.getOrPut(symbol) { runCatching { fetchDailyReference(symbol, nowMillis) } }.getOrThrow()
            return withDailyReference(json, ref)
        }
        for (baseUrl in ENDPOINTS) {
            try {
                nq = parseYahooChart(corrected("NQ=F", get(baseUrl + "&_t=" + nowMillis)), nowMillis)
                break
            } catch (e: Exception) {
                lastError = e
            }
        }
        if (nq == null) return Result.failure(lastError ?: IllegalStateException("Nie udało się pobrać NQ=F"))
        val futuresOpen = MarketSchedule.isMarketOpen(java.time.Instant.ofEpochMilli(nowMillis))
        nq = nq.copy(
            priceLabel = if (futuresOpen) MarketSchedule.NQ_DELAYED_LABEL else MarketSchedule.NQ_CLOSED_LABEL,
            trendSource = "NQ=F",
            trendBasis = if (futuresOpen) "Trend: NQ=F (opóźnienie ok. 10 min) · 15m" else "Trend: NQ=F (ostatnie notowanie) · 15m",
            changeReference = nq.changeReference.ifBlank { MarketSchedule.NQ_CHANGE_REF },
        )

        val nowSec = nowMillis / 1000L
        val phase = usSessionPhase(nowMillis)
        var qqq1: String? = null
        var ndx1: String? = null
        try { qqq1 = getAny(chartUrl("QQQ", "1m", "1d"), nowMillis) } catch (_: Exception) {}
        try { ndx1 = getAny(chartUrl("^NDX", "1m", "1d"), nowMillis) } catch (_: Exception) {}
        val qqqMeta = qqq1?.let { json -> runCatching { chartMeta(corrected("QQQ", json)) }.getOrNull() }
        val ndxMeta = ndx1?.let { json -> runCatching { chartMeta(corrected("^NDX", json)) }.getOrNull() }
        val qqqLast = qqq1?.let { runCatching { lastBar(it) }.getOrNull() }
        val ndxLast = ndx1?.let { runCatching { lastBar(it) }.getOrNull() }
        val qqqLive = qqqLast != null && nowSec - qqqLast.lastBarSec <= 8 * 60
        val ndxLive = ndxMeta != null && (
            nowSec - ndxMeta.timeSec <= 5 * 60 || (ndxLast != null && nowSec - ndxLast.lastBarSec <= 5 * 60))

        var snap = nq
        var moveBars: List<CurrentMove.Bar5m>? = null
        try {
            if (phase == "regular" && ndxLive && ndxMeta != null) {
                val ndx15 = corrected("^NDX", getAny(chartUrl("^NDX", "15m", "5d"), nowMillis))
                val trendSnap = parseYahooChart(ndx15, nowMillis)
                val bars = if (qqqLive && qqq1 != null) parseBars1m(qqq1) else parseBars1m(ndx1!!)
                moveBars = bars
                snap = trendSnap.copy(
                    price = ndxMeta.price,
                    prevClose = ndxMeta.prevClose,
                    changePct = ndxMeta.changePct,
                    lastTradeEpochSec = ndxLast?.lastBarSec ?: ndxMeta.timeSec,
                    trendBasis = "Trend na żywo: ^NDX " + hhmm(ndxLast?.lastBarSec ?: ndxMeta.timeSec),
                    priceLabel = "US100 (^NDX · na żywo · nie XTB)",
                    trendSource = "^NDX",
                    changeReference = MarketSchedule.NDX_CHANGE_REF,
                )
            } else if ((phase == "pre" || phase == "post" || phase == "regular") && qqqLive && qqq1 != null && qqqLast != null) {
                val qqq15 = corrected("QQQ", getAny(chartUrl("QQQ", "15m", "5d"), nowMillis))
                val trendSnap = parseYahooChart(qqq15, nowMillis)
                moveBars = parseBars1m(qqq1)
                val prev = qqqMeta?.prevClose ?: 0.0
                val qchg = if (prev > 0.0) (qqqLast.lastBarClose - prev) / prev * 100.0 else (qqqMeta?.changePct ?: 0.0)
                // trend QQQ liczony na ostatniej świecy z handlu rozszerzonego, nie na cenie zamknięcia
                val qTrend = recomputeWithLivePrice(qqq15, qqqLast.lastBarClose, qchg, nowMillis) ?: trendSnap
                val phasePl = when (phase) { "pre" -> " (przed sesją)"; "post" -> " (po sesji)"; else -> "" }
                snap = nq.copy(
                    changePct = qchg,
                    changeReference = MarketSchedule.QQQ_CHANGE_REF,
                    trendStatus = qTrend.trendStatus,
                    trendDetail = qTrend.trendDetail + " · QQQ " + formatPlPct(qchg) + phasePl,
                    trendBasis = "Trend na żywo: QQQ " + hhmm(qqqLast.lastBarSec),
                    trendSource = "QQQ",
                )
            }
        } catch (_: Exception) {
            snap = nq
            moveBars = null
        }

        if (moveBars == null) {
            try {
                moveBars = parseBars1m(getAny(chartUrl("NQ=F", "1m", "1d"), nowMillis))
            } catch (_: Exception) {
                moveBars = null
            }
        }
        val move = moveBars?.let { CurrentMove.compute(it) }
        if (move != null) snap = snap.copy(moveNowStatus = move.status, moveNowBarSec = move.barSec)
        // wersja 1.12: gdy pokazana cena nie jest na żywo (NQ=F opóźnione albo zamknięcie ^NDX),
        // dołącz żywą zmianę QQQ, jeśli QQQ ma świeżą świecę 1m (pre-market, po sesji, czasem w nocy).
        if (!snap.priceLabel.contains("na żywo") && qqqLive && qqq1 != null && qqqLast != null) {
            val live = runCatching { qqqLiveChange(qqq1, qqqMeta?.prevClose ?: 0.0, qqqLast) }.getOrNull()
            if (live != null) {
                snap = snap.copy(liveQqqChangePct = live.first, liveQqqTimeSec = qqqLast.lastBarSec, liveQqqChange15mPct = live.second)
            }
        }
        return Result.success(snap)
    }

    /**
     * Wersja 1.12: zmiana QQQ względem poprzedniego zamknięcia sesji oraz zmiana z ostatnich 15 minut.
     * Zwraca (zmiana %, zmiana 15 min %) albo null.
     */
    fun qqqLiveChange(qqq1mJson: String, prevClose: Double, last: BarQuote): Pair<Double, Double?>? {
        if (prevClose <= 0.0 || last.lastBarClose <= 0.0) return null
        val chg = (last.lastBarClose - prevClose) / prevClose * 100.0
        val bars = parseBars1m(qqq1mJson)
        val target = last.lastBarSec - 15 * 60
        var ref: CurrentMove.Bar5m? = null
        for (b in bars) {
            if (b.timestampSec <= target) ref = b else break
        }
        val chg15 = if (ref != null && target - ref.timestampSec <= 10 * 60 && ref.close > 0.0) {
            (last.lastBarClose - ref.close) / ref.close * 100.0
        } else null
        return chg to chg15
    }

    /** Liczy trend 15m z wykresu, podstawiając bieżącą cenę (np. QQQ po sesji) do ostatniej świecy. */
    private fun recomputeWithLivePrice(json: String, livePrice: Double, changePct: Double, nowMillis: Long): LiveMarketSnapshot? {
        return try {
            val base = parseYahooChart(json, nowMillis)
            val root = JSONObject(json)
            val result = root.getJSONObject("chart").getJSONArray("result").getJSONObject(0)
            val timestamps = result.optJSONArray("timestamp") ?: return base
            val quote = result.optJSONObject("indicators")?.optJSONArray("quote")?.optJSONObject(0) ?: return base
            val closes = quote.optJSONArray("close") ?: return base
            val highs = quote.optJSONArray("high")
            val lows = quote.optJSONArray("low")
            val bars = ArrayList<Bar15m>()
            for (i in 0 until timestamps.length()) {
                if (closes.isNull(i)) continue
                val c = closes.optDouble(i, Double.NaN)
                if (c.isNaN()) continue
                val h = if (highs != null && !highs.isNull(i)) highs.optDouble(i, c) else c
                val l = if (lows != null && !lows.isNull(i)) lows.optDouble(i, c) else c
                bars.add(Bar15m(timestamps.optLong(i, 0L), if (h.isNaN()) c else h, if (l.isNaN()) c else l, c))
            }
            if (bars.isEmpty() || livePrice <= 0.0) return base
            val lb = bars.last()
            bars[bars.lastIndex] = lb.copy(high = max(lb.high, livePrice), low = min(lb.low, livePrice), close = livePrice)
            val t = computeTrend(bars, changePct)
            base.copy(trendStatus = t.status, trendDetail = t.detail)
        } catch (_: Exception) {
            null
        }
    }

    /** Zgodność: strzałka jest już liczona w fetch(). */
    fun withMoveNow(snap: LiveMarketSnapshot, nowMillis: Long = System.currentTimeMillis()): LiveMarketSnapshot = snap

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
        val isFutures = meta.optString("symbol", "") == "NQ=F"
        val yahooChange = meta.optDouble("regularMarketChangePercent", Double.NaN)
        val derivedPrev = if (isFutures && yahooChange.isFinite() && yahooChange > -100.0)
            price / (1.0 + yahooChange / 100.0) else Double.NaN
        val prevClose = when {
            !prevCloseMeta.isNaN() && prevCloseMeta > 0.0 -> prevCloseMeta
            derivedPrev.isFinite() && derivedPrev > 0.0 -> derivedPrev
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
            changeReference = if (isFutures) {
                if ((!prevCloseMeta.isNaN() && prevCloseMeta > 0.0) || (derivedPrev.isFinite() && derivedPrev > 0.0))
                    MarketSchedule.NQ_CHANGE_REF else "vs wcześniejsze notowanie NQ=F"
            } else "",
        )
    }

    /**
     * Liczy trend 15m (EMA5, EMA20, EMA50, RSI14, ATR14) + reakcję na ruch od otwarcia sesji.
     * Dzięki temu po otwarciu sesji nie pokazuje starego trendu wzrostowego z poprzedniego dnia,
     * gdy cena wyraźnie spada (i odwrotnie), a jednocześnie pokazuje szersze tło EMA20/EMA50.
     */
    fun computeTrend(bars: List<Bar15m>, sessionChangePct: Double = 0.0): TrendResult {
        if (bars.size < 20) {
            return TrendResult("BRAK PRZEWAGI", "15m · EMA5/20/50 + RSI", "Za mało świec", 0.0, 0.0, 0.0, 50.0, 1.0)
        }
        val closes = bars.map { it.close }
        val e5 = ema(closes, 5)
        val e20 = ema(closes, 20)
        val e50 = ema(closes, 50)
        val r14 = rsi(closes, 14)
        val a14 = atr(bars, 14)

        val n = bars.size
        val start = max(0, n - 30)
        var state = "BRAK PRZEWAGI"
        var pending: String? = null
        var pendingCount = 0

        for (i in start until n) {
            val ci = closes[i]
            val v20i = e20[i]
            val v50i = e50[i]
            val vrsii = r14[i]
            var vatri = a14[i]
            if (vatri.isNaN() || vatri <= 0.0) {
                val lo = max(0, i - 13)
                vatri = bars.subList(lo, i + 1).map { it.high - it.low }.average()
            }
            vatri = max(vatri, 0.25)
            val prevIdx = max(0, i - 4)
            val slope20i = v20i - e20[prevIdx]
            val gapAtri = (v20i - v50i) / vatri
            val slopeAtri = slope20i / vatri
            val cVsEma20Atri = (ci - v20i) / vatri
            val isLast = (i == n - 1)
            val chg = if (isLast) sessionChangePct else 0.0

            var candUp = gapAtri >= 0.30 && ci >= v20i && vrsii >= 55.0 && slopeAtri >= 0.0
            var candDown = gapAtri <= -0.30 && ci <= v20i && vrsii <= 45.0 && slopeAtri <= 0.0
            if (isLast) {
                if (kotlin.math.abs(chg) < 0.15) {
                    candUp = false
                    candDown = false
                }
                if (chg <= -0.15) candUp = false
                if (chg >= 0.15) candDown = false
            }

            val sharpDown =
                (cVsEma20Atri <= -0.70 && vrsii <= 42.0 && gapAtri <= 0.0 && (!isLast || chg <= -0.20)) ||
                (isLast && cVsEma20Atri <= -1.20 && vrsii <= 40.0 && chg <= -0.40) ||
                (isLast && chg <= -0.50 && ci < v20i && vrsii <= 44.0)
            val sharpUp =
                (cVsEma20Atri >= 0.70 && vrsii >= 58.0 && gapAtri >= 0.0 && (!isLast || chg >= 0.20)) ||
                (isLast && cVsEma20Atri >= 1.20 && vrsii >= 60.0 && chg >= 0.40 && gapAtri >= 0.0) ||
                (isLast && chg >= 0.50 && ci > v20i && vrsii >= 56.0 && gapAtri >= 0.0)

            when (state) {
                "WZROSTOWY" -> {
                    val holdUp = gapAtri >= 0.15 && ci >= v20i - 0.15 * vatri && vrsii >= 48.0 && (!isLast || chg >= 0.10)
                    if (sharpDown) {
                        state = "SPADKOWY"; pending = null; pendingCount = 0
                    } else if (!holdUp) {
                        state = "BRAK PRZEWAGI"; pending = null; pendingCount = 0
                    }
                }
                "SPADKOWY" -> {
                    val holdDown = gapAtri <= -0.15 && ci <= v20i + 0.15 * vatri && vrsii <= 52.0 && (!isLast || chg <= -0.10)
                    if (sharpUp) {
                        state = "WZROSTOWY"; pending = null; pendingCount = 0
                    } else if (!holdDown) {
                        state = "BRAK PRZEWAGI"; pending = null; pendingCount = 0
                    }
                }
                else -> {
                    if (sharpDown) {
                        state = "SPADKOWY"; pending = null; pendingCount = 0
                    } else if (sharpUp) {
                        state = "WZROSTOWY"; pending = null; pendingCount = 0
                    } else {
                        val cand = when {
                            candUp -> "WZROSTOWY"
                            candDown -> "SPADKOWY"
                            else -> null
                        }
                        if (cand == null) {
                            pending = null; pendingCount = 0
                        } else if (cand == pending) {
                            pendingCount += 1
                            if (pendingCount >= 2) {
                                state = cand; pending = null; pendingCount = 0
                            }
                        } else {
                            pending = cand; pendingCount = 1
                        }
                    }
                }
            }
        }

        val last = n - 1
        val c = closes[last]
        val v5 = e5[last]
        val v20 = e20[last]
        val v50 = e50[last]
        val vrsi = r14[last]
        var vatr = a14[last]
        if (vatr.isNaN() || vatr <= 0.0) {
            vatr = bars.takeLast(min(14, n)).map { it.high - it.low }.average()
        }
        vatr = max(vatr, 0.25)

        val status = guardTrendStatus(state, v20, v50, c, vrsi, sessionChangePct)
        val gap = v20 - v50
        val rel = when {
            gap > 0.0 -> ">"
            gap < 0.0 -> "<"
            else -> "="
        }
        val detail = when {
            status == "SPADKOWY" && gap > 0.0 && c < v20 -> "Cena < EMA20 · RSI " + vrsi.roundToInt() + " (tło: EMA20 > EMA50)"
            status == "WZROSTOWY" && gap < 0.0 && c > v20 -> "Cena > EMA20 · RSI " + vrsi.roundToInt() + " (tło: EMA20 < EMA50)"
            else -> "EMA20 " + rel + " EMA50 · RSI " + vrsi.roundToInt()
        }
        return TrendResult(status, "15m · EMA5/20/50 + RSI", detail, v5, v20, v50, vrsi, vatr)
    }

    /**
     * Wersja 1.10/1.14: nie pokazuj WZROSTOWY w wyraźnie spadkowy dzień tylko dlatego, że cena wyszła nad EMA20.
     */
    fun guardTrendStatus(
        status: String,
        ema20: Double,
        ema50: Double,
        close: Double,
        rsi14: Double,
        sessionChangePct: Double,
    ): String {
        var st = if (status == "KONSOLIDACJA") "BRAK PRZEWAGI" else status
        if (ema20 < ema50 && sessionChangePct <= -0.3 && st == "WZROSTOWY") {
            st = if (close < ema20 || rsi14 <= 46.0) "SPADKOWY" else "BRAK PRZEWAGI"
        }
        if (ema20 > ema50 && sessionChangePct >= 0.3 && st == "SPADKOWY") {
            st = "BRAK PRZEWAGI"
        }
        if (sessionChangePct <= -0.5 && close < ema20) {
            st = "SPADKOWY"
        }
        if (sessionChangePct >= 0.5 && close > ema20 && st == "SPADKOWY" && ema20 > ema50) {
            st = "BRAK PRZEWAGI"
        }
        return st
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
