package pl.us100.marketradar

import android.content.Context
import okhttp3.CacheControl
import okhttp3.OkHttpClient
import okhttp3.Request
import java.time.Duration
import java.time.Instant
import java.util.concurrent.TimeUnit

/**
 * Łączy dwa niezależne źródła:
 * 1. Bezpośrednie notowania i trend 15m NQ=F z Yahoo Finance (na telefonie, bez czekania na GitHub Actions).
 * 2. docs/radar.json (polskie wiadomości AI, analiza, historia, kalendarz) + szybki mirror raw.githubusercontent.com
 *    oraz bezpośrednie nagłówki RSS, gdy serwer ma opóźnienie.
 */
object RadarRepository {
    const val PREFS = "radar_prefs"
    const val KEY_URL = "feed_url"
    const val KEY_JSON = "cached_json"
    const val KEY_LIVE_MARKET_JSON = "cached_live_market_json"
    const val KEY_DIRECT_NEWS_JSON = "cached_direct_news_json"
    const val KEY_DIRECT_NEWS_AT = "cached_direct_news_at"
    const val KEY_DIRECT_NEWS_OK = "cached_direct_news_ok"
    const val KEY_FETCHED_AT = "fetched_at"
    const val KEY_ERROR = "last_error"
    const val KEY_HISTORY_JSON = "cached_history_json"
    const val KEY_CALENDAR_JSON = "cached_calendar_json"

    const val DEFAULT_URL = "https://87murawski.github.io/us100-market-radar/radar.json"
    private const val DEFAULT_RAW_URL = "https://raw.githubusercontent.com/87murawski/us100-market-radar/main/docs/radar.json"

    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(12, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            .cache(null)
            .build()
    }

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun getUrl(context: Context): String =
        prefs(context).getString(KEY_URL, DEFAULT_URL)?.trim().orEmpty().ifEmpty { DEFAULT_URL }

    fun setUrl(context: Context, url: String) {
        prefs(context).edit().putString(KEY_URL, url.trim()).apply()
    }

    fun isConfigured(context: Context): Boolean {
        val u = getUrl(context)
        return u.startsWith("http") && !u.contains("TWOJ-LOGIN")
    }

    fun cachedLive(context: Context): LiveMarketSnapshot? {
        val json = prefs(context).getString(KEY_LIVE_MARKET_JSON, null) ?: return null
        return LiveMarketSnapshot.fromJson(json)
    }

    fun cachedDirectNews(context: Context): List<NewsItem> {
        val json = prefs(context).getString(KEY_DIRECT_NEWS_JSON, null) ?: return emptyList()
        return DirectNewsClient.fromJson(json)
    }

    /** Zawsze przelicza status otwarcia rynku CME na bieżącą godzinę z zegara telefonu. */
    const val KEY_RULES_JSON = "cached_rules_json"
    const val KEY_RULES_AT = "cached_rules_at"
    private const val RULES_REFRESH_MS = 30L * 60_000L

    private fun rulesUrls(context: Context): List<String> {
        val u = getUrl(context)
        val q = u.indexOf('?')
        val base = if (q >= 0) u.substring(0, q) else u
        val rules = if (base.endsWith("radar.json")) base.removeSuffix("radar.json") + "news_scoring_rules.json"
        else base.substringBeforeLast('/') + "/news_scoring_rules.json"
        val raw = "https://raw.githubusercontent.com/87murawski/us100-market-radar/main/docs/news_scoring_rules.json"
        return if (u.trim() == DEFAULT_URL) listOf(raw, rules) else listOf(rules)
    }

    /** v1.19: wczytuje zapisane reguły oceny wiadomości z serwera; bez nich zostają reguły wbudowane w aplikację. */
    fun loadCachedRules(context: Context) {
        if (SharedNewsScore.usingRemoteRules()) return
        val saved = prefs(context).getString(KEY_RULES_JSON, null) ?: return
        SharedNewsScore.installRules(saved)
    }

    /** Pobiera reguły z serwera najwyżej raz na 30 minut. Błąd pobierania zostawia ostatnie poprawne reguły. */
    fun refreshRules(context: Context, force: Boolean = false) {
        loadCachedRules(context)
        val last = prefs(context).getLong(KEY_RULES_AT, 0L)
        if (!force && System.currentTimeMillis() - last < RULES_REFRESH_MS) return
        for (url in rulesUrls(context)) {
            try {
                val body = fetchNoCache(url)
                if (SharedNewsScore.installRules(body)) {
                    prefs(context).edit()
                        .putString(KEY_RULES_JSON, body)
                        .putLong(KEY_RULES_AT, System.currentTimeMillis())
                        .apply()
                    return
                }
            } catch (_: Exception) {
            }
        }
        prefs(context).edit().putLong(KEY_RULES_AT, System.currentTimeMillis() - RULES_REFRESH_MS + 5L * 60_000L).apply()
    }

    fun cached(context: Context): RadarData? {
        loadCachedRules(context)
        val now = Instant.now()
        val live = cachedLive(context)
        val directNews = cachedDirectNews(context)
        val json = prefs(context).getString(KEY_JSON, null)
        val base = if (json != null) {
            try { RadarData.parse(json) } catch (_: Exception) { null }
        } else null
        return when {
            base != null -> base.withLiveAndSchedule(live, directNews, now)
            live != null -> RadarData.fromLiveOnly(live, directNews, now)
            else -> null
        }?.withPhoneLabel(phoneNewsLabel(context))
    }

    fun phoneNewsLabel(context: Context): String {
        val at = prefs(context).getLong(KEY_DIRECT_NEWS_AT, 0L)
        if (at <= 0L) return ""
        val ok = prefs(context).getInt(KEY_DIRECT_NEWS_OK, 0)
        return "Telefon pobrał wiadomości: " + MarketSchedule.formatShortPl(Instant.ofEpochMilli(at)) +
            (if (ok > 0) " (" + ok + "/" + DirectNewsClient.FEEDS.size + " źródeł)" else "")
    }

    fun cachedHistory(context: Context): HistoryData? {
        val json = prefs(context).getString(KEY_HISTORY_JSON, null) ?: return null
        return try {
            HistoryData.parse(json)
        } catch (_: Exception) {
            null
        }
    }

    fun historyUrl(context: Context): String {
        val u = getUrl(context)
        val q = u.indexOf('?')
        val base = if (q >= 0) u.substring(0, q) else u
        val suffix = if (q >= 0) u.substring(q) else ""
        val h = if (base.endsWith("radar.json")) base.removeSuffix("radar.json") + "history.json"
        else base.substringBeforeLast('/') + "/history.json"
        return h + suffix
    }

    fun refreshHistory(context: Context): HistoryData? {
        if (!isConfigured(context)) return cachedHistory(context)
        return try {
            val body = fetchNoCache(historyUrl(context))
            val data = HistoryData.parse(body)
            prefs(context).edit().putString(KEY_HISTORY_JSON, body).apply()
            data
        } catch (_: Exception) {
            cachedHistory(context)
        }
    }

    fun cachedCalendar(context: Context): CalendarData? {
        val json = prefs(context).getString(KEY_CALENDAR_JSON, null) ?: return null
        return try {
            CalendarData.parse(json)
        } catch (_: Exception) {
            null
        }
    }

    fun calendarUrl(context: Context): String = historyUrl(context).replace("history.json", "calendar.json")

    fun refreshCalendar(context: Context): CalendarData? {
        if (!isConfigured(context)) return cachedCalendar(context)
        return try {
            val body = fetchNoCache(calendarUrl(context))
            val data = CalendarData.parse(body)
            prefs(context).edit().putString(KEY_CALENDAR_JSON, body).apply()
            data
        } catch (_: Exception) {
            cachedCalendar(context)
        }
    }

    fun lastError(context: Context): String? = prefs(context).getString(KEY_ERROR, null)

    /** Szybkie odświeżenie samej ceny i trendu 15m bezpośrednio z Yahoo Finance (co 30 s przy otwartej aplikacji). */
    /** Gdy świece 5m chwilowo się nie pobrały, zostaw ostatnią znaną strzałkę zamiast ją gubić. */
    private fun keepPreviousMove(context: Context, snap: LiveMarketSnapshot): LiveMarketSnapshot {
        if (snap.moveNowStatus != null) return snap
        val prev = cachedLive(context) ?: return snap
        val st = prev.moveNowStatus ?: return snap
        return snap.copy(moveNowStatus = st, moveNowBarSec = prev.moveNowBarSec)
    }

    fun refreshLivePrice(context: Context): Result<RadarData> {
        val liveRes = LiveMarketClient.fetch().map { keepPreviousMove(context, it) }
        liveRes.onSuccess { snap ->
            prefs(context).edit()
                .putString(KEY_LIVE_MARKET_JSON, snap.toJson())
                .remove(KEY_ERROR)
                .apply()
        }
        val merged = cached(context)
        return if (merged != null) Result.success(merged)
        else Result.failure(liveRes.exceptionOrNull() ?: IllegalStateException("Brak danych NQ=F"))
    }

    /**
     * Pełne odświeżenie: bezpośrednia cena i trend NQ=F + radar.json (z pominięciem cache GitHub Pages)
     * + bezpośrednie nagłówki RSS, gdy radar.json jest starszy niż 10 minut.
     */
    fun refresh(context: Context): Result<RadarData> {
        try {
            refreshRules(context)
        } catch (_: Exception) {
        }
        val liveRes = LiveMarketClient.fetch().map { keepPreviousMove(context, it) }
        liveRes.onSuccess { snap ->
            prefs(context).edit().putString(KEY_LIVE_MARKET_JSON, snap.toJson()).apply()
        }

        var serverErr: String? = null
        val url = getUrl(context)
        if (isConfigured(context)) {
            try {
                val body = fetchNewestRadarJson(url)
                RadarData.parse(body) // walidacja JSON przed zapisem
                prefs(context).edit()
                    .putString(KEY_JSON, body)
                    .putLong(KEY_FETCHED_AT, System.currentTimeMillis())
                    .apply()
            } catch (e: Exception) {
                serverErr = "Nie udało się pobrać wiadomości: " + (e.message ?: e.javaClass.simpleName)
            }
        } else {
            serverErr = "Ustaw adres radar.json w Ustawieniach aplikacji."
        }

        // Wersja 1.6: telefon zawsze sam pobiera najnowsze nagłówki RSS (równolegle, krótkie limity czasu),
        // niezależnie od tego, czy serwer GitHub Actions jest aktualny. Najwyżej raz na 45 s.
        try {
            val lastDirectAt = prefs(context).getLong(KEY_DIRECT_NEWS_AT, 0L)
            if (System.currentTimeMillis() - lastDirectAt >= 45_000L) {
                val res = DirectNewsClient.fetchLatest(context, Instant.now(), maxItems = 25)
                if (res.okFeeds > 0) {
                    // zachowaj wcześniejsze pozycje z telefonu (do 20 h), gdy któryś kanał chwilowo nie odpowiedział
                    val cutoffMs = System.currentTimeMillis() - 20L * 3600_000L
                    val ids = res.items.map { it.id }.toHashSet()
                    val titles = res.items.map { DirectNewsClient.normTitle(it.titleOriginal ?: it.titlePl) }.toHashSet()
                    val previousPhone = cachedDirectNews(context)
                    val previousById = previousPhone.associateBy { it.id }
                    val refreshed = res.items.map { item ->
                        val firstLate = previousById[item.id]?.arrivedLate
                        if (firstLate != null) SharedNewsScore.scorePhone(item.copy(arrivedLate = firstLate)) else item
                    }
                    val kept = previousPhone.filter {
                        (it.publishedAtMs ?: 0L) >= cutoffMs && it.id !in ids &&
                            DirectNewsClient.normTitle(it.titleOriginal ?: it.titlePl) !in titles
                    }
                    val combined = NewsRelevance.filterForDisplay(
                        NewsTopics.uniquePhone(NewsRelevance.filterForDisplay((refreshed + kept).sortedByDescending { it.publishedAtMs ?: 0L }, collapse = false))
                    ).take(30)
                    prefs(context).edit()
                        .putString(KEY_DIRECT_NEWS_JSON, DirectNewsClient.toJson(combined))
                        .putLong(KEY_DIRECT_NEWS_AT, System.currentTimeMillis())
                        .putInt(KEY_DIRECT_NEWS_OK, res.okFeeds)
                        .apply()
                }
            }
        } catch (_: Exception) {
        }

        val errMsg = when {
            liveRes.isFailure && serverErr != null -> serverErr
            liveRes.isFailure -> "Brak połączenia z Yahoo Finance (pokazuję ostatnią cenę)"
            serverErr != null -> serverErr
            else -> null
        }
        if (errMsg != null) {
            prefs(context).edit().putString(KEY_ERROR, errMsg).apply()
        } else {
            prefs(context).edit().remove(KEY_ERROR).apply()
        }

        val merged = cached(context)
        return if (merged != null) Result.success(merged)
        else Result.failure(liveRes.exceptionOrNull() ?: IllegalStateException(errMsg ?: "Brak danych"))
    }

    private fun fetchNewestRadarJson(configuredUrl: String): String {
        if (configuredUrl.trim() != DEFAULT_URL) {
            return fetchNoCache(configuredUrl)
        }
        // Dla domyślnego repo sprawdzamy raw.githubusercontent.com (bez opóźnienia publikacji Pages) oraz GitHub Pages.
        var bestBody: String? = null
        var bestInstant: Instant? = null
        var lastEx: Exception? = null
        for (candidate in listOf(DEFAULT_RAW_URL, configuredUrl)) {
            try {
                val body = fetchNoCache(candidate)
                val parsed = RadarData.parse(body)
                val ts = MarketSchedule.parseIsoInstant(parsed.updatedAtIso)
                if (bestBody == null || (ts != null && (bestInstant == null || ts.isAfter(bestInstant)))) {
                    bestBody = body
                    bestInstant = ts
                }
            } catch (e: Exception) {
                lastEx = e
            }
        }
        return bestBody ?: throw (lastEx ?: IllegalStateException("Brak odpowiedzi serwera"))
    }

    private fun fetchNoCache(url: String): String {
        val sep = if (url.contains("?")) "&" else "?"
        val request = Request.Builder()
            .url(url + sep + "t=" + System.currentTimeMillis())
            .cacheControl(CacheControl.FORCE_NETWORK)
            .header("Cache-Control", "no-cache, no-store")
            .header("Pragma", "no-cache")
            .header("User-Agent", "US100MarketRadar/1.5 (Android)")
            .build()
        client.newCall(request).execute().use { resp ->
            if (!resp.isSuccessful) throw IllegalStateException("Serwer odpowiedział kodem " + resp.code)
            return resp.body?.string() ?: throw IllegalStateException("Pusta odpowiedź serwera")
        }
    }
}
