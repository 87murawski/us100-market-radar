package pl.us100.marketradar

import org.json.JSONObject
import java.time.Instant

fun sentimentLabel(sentiment: String?, direction: String?): String {
    val s = (sentiment ?: "").uppercase().trim()
    if (s == "KORZYSTNA" || s == "NIEKORZYSTNA" || s == "NEUTRALNA") return s
    return when ((direction ?: "").uppercase().trim()) {
        "WZROSTOWY" -> "KORZYSTNA"
        "SPADKOWY" -> "NIEKORZYSTNA"
        else -> "NEUTRALNA"
    }
}

fun sentimentText(label: String): String = when (label) {
    "KORZYSTNA" -> "▲ korzystna dla US100"
    "NIEKORZYSTNA" -> "▼ niekorzystna dla US100"
    else -> "● neutralna dla US100"
}

data class NewsItem(
    val id: String,
    val titlePl: String,
    val summaryPl: String,
    val category: String,
    val impact: Int,
    val direction: String,
    val sentimentPl: String,
    val timePl: String,
    val source: String,
    val url: String,
    val publishedAtMs: Long? = null,
    val titleOriginal: String? = null,
    val serverVerified: Boolean = false,
    val arrivedLate: Boolean? = null,
)

data class RadarData(
    val updatedAtIso: String,
    val updatedLabel: String,
    val updatedTimePl: String,
    val priceLabel: String,
    val pricePl: String,
    val changePl: String,
    val changePct: Double,
    val marketOpen: Boolean,
    val status: String,
    val priceStale: Boolean = false,
    val newsStale: Boolean = false,
    val isLivePrice: Boolean = false,
    val lastTradeEpochSec: Long? = null,
    val priceFreshnessPl: String = "",
    val newsFreshnessPl: String = "",
    val statusReasonPl: String = "",
    val trendStatus: String,
    val trendBasis: String,
    val trendDetail: String,
    /** Strzałka bieżącego ruchu "teraz" (5m): WZROSTOWY / SPADKOWY / KONSOLIDACJA, puste = brak danych (starszy JSON). */
    val moveNowStatus: String = "",
    val news: List<NewsItem>,
    val analysisPl: String,
    val aiSource: String,
    val phoneNewsLabel: String = "",
    /** Wersja 1.12: "QQQ na żywo: -0,42% (15:24) · nie XTB", gdy pokazana cena nie jest na żywo; puste = nie pokazuj. */
    val liveQqqLabel: String = "",
    val liveQqqChangePct: Double = 0.0,
    /** "15 min: -0,10" ; puste = brak. */
    val liveQqq15mLabel: String = "",
    /** Skąd pochodzi żywa zmiana: true = policzona na telefonie w tym odświeżeniu. */
    val liveQqqFromPhone: Boolean = false,
    val liveQqqTimeSec: Long? = null,
    val healthStatus: String = "",
    val healthMessagePl: String = "",
    val healthCheckedAt: String = "",
    val indexCloseFallback: Boolean = false,
    val suppressedPhoneNews: List<String> = emptyList(),
    /** Cena z radar.json, zanim telefon podmienił ją na własne, nowsze notowanie. */
    val serverPricePl: String = "",
    val serverPriceLabel: String = "",
) {
    /**
     * v1.19: gdy telefon pokazuje własne, nowsze notowanie, analiza z serwera opisuje inną cenę.
     * Wtedy analiza dostaje wyraźną informację, jakiej ceny i godziny dotyczy, żeby nie przeczyła po cichu cenie u góry.
     */
    private fun alignAnalysisWithDisplayedPrice(
        analysis: String,
        useLive: Boolean,
        serverPrice: String,
        serverLabel: String,
        shownPrice: String,
        shownLabel: String,
        updatedAtIso: String,
    ): String {
        if (!useLive || analysis.isBlank()) return analysis
        val a = priceValue(serverPrice) ?: return analysis
        val b = priceValue(shownPrice) ?: return analysis
        val serverSymbol = priceSymbol(serverLabel)
        val shownSymbol = priceSymbol(shownLabel)
        if (kotlin.math.abs(a - b) < 0.05 && serverSymbol == shownSymbol) return analysis
        if (analysis.startsWith("Uwaga: analiza")) return analysis
        val stamp = Regex("^\\((\\d{2}:\\d{2})\\)").find(analysis.trim())?.groupValues?.get(1)
            ?: MarketSchedule.parseIsoInstant(updatedAtIso)?.let {
                it.atZone(MarketSchedule.WARSAW).toLocalTime().toString().take(5)
            }
        val when_ = if (stamp != null) " z " + stamp else ""
        val serverName = if (serverSymbol.isNotEmpty()) " (" + serverSymbol + ")" else ""
        val shownName = if (shownSymbol.isNotEmpty()) " (" + shownSymbol + ")" else ""
        return "Uwaga: analiza" + when_ + " dotyczy ceny " + serverPrice + serverName +
            " z serwera. U góry jest cena " + shownPrice + shownName + " pobrana przez telefon. " + analysis.trim()
    }

    private fun priceValue(s: String): Double? {
        val t = s.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
        return t.toDoubleOrNull()
    }

    private fun priceSymbol(label: String): String = when {
        label.contains("^NDX") -> "^NDX"
        label.contains("NQ=F") -> "NQ=F"
        label.contains("QQQ") -> "QQQ"
        else -> ""
    }

    fun withPhoneLabel(label: String): RadarData = if (label.isBlank()) this else copy(phoneNewsLabel = label)

    /** Łączy dane z radar.json z bezpośrednim notowaniem z telefonu oraz aktualnym zegarem CME. */
    fun withLiveAndSchedule(
        live: LiveMarketSnapshot?,
        directNews: List<NewsItem> = emptyList(),
        now: Instant = Instant.now(),
    ): RadarData {
        val serverPriceSec = lastTradeEpochSec
        val futuresOpen = MarketSchedule.isMarketOpen(now)
        val regular = LiveMarketClient.usSessionPhase(now.toEpochMilli()) == "regular"
        val serverIsNdx = priceLabel.contains("^NDX")
        val liveIsNdx = live?.priceLabel?.contains("^NDX") == true
        // Wersja 1.13: wybór źródła według bieżącej sesji ma pierwszeństwo przed samym czasem notowania.
        // Opóźnione NQ=F zaraz po 16:00 ET ma starszy czas niż zamknięcie ^NDX.
        val serverCloseFallback = indexCloseFallback && serverIsNdx && !regular
        val useLive = when {
            live == null -> false
            serverCloseFallback -> futuresOpen && !liveIsNdx && live.priceLabel.contains("NQ=F") &&
                now.epochSecond - live.lastTradeEpochSec in -300L..1500L
            futuresOpen && !regular && serverIsNdx && !liveIsNdx -> true
            futuresOpen && !regular && !serverIsNdx && liveIsNdx -> false
            futuresOpen && regular && liveIsNdx && !serverIsNdx &&
                now.epochSecond - live.lastTradeEpochSec <= 5 * 60 -> true
            futuresOpen && regular && !liveIsNdx && serverIsNdx &&
                serverPriceSec != null && now.epochSecond - serverPriceSec <= 5 * 60 -> false
            else -> serverPriceSec == null || live.lastTradeEpochSec >= serverPriceSec
        }
        val effectivePriceSec = if (useLive) live!!.lastTradeEpochSec else serverPriceSec
        val priceInstant = effectivePriceSec?.let { Instant.ofEpochSecond(it) }
            ?: MarketSchedule.parseIsoInstant(updatedAtIso)

        val chosenLabel = if (useLive && live!!.priceLabel.isNotBlank()) live.priceLabel else priceLabel
        val closeShown = serverCloseFallback && !useLive
        val effectivePriceLabel = when {
            chosenLabel.contains("NQ=F") && futuresOpen -> {
                val age = priceInstant?.let { ((now.epochSecond - it.epochSecond) / 60L).coerceAtLeast(0L) }
                val cnbc = chosenLabel.contains("CNBC") || chosenLabel.contains("Stooq")
                val provider = if (chosenLabel.contains("CNBC")) "CNBC · " else if (chosenLabel.contains("Stooq")) "Stooq · " else ""
                when {
                    age == null -> "US100 (NQ=F · " + provider + "brak czasu notowania · nie XTB)"
                    age > MarketSchedule.PRICE_STALE_MINUTES -> "US100 (NQ=F · " + provider + "dane sprzed " + age + " min · nie XTB)"
                    cnbc || age > 15L || age < 5L -> "US100 (NQ=F · " + provider + "dane sprzed " + age + " min · nie XTB)"
                    else -> MarketSchedule.NQ_DELAYED_LABEL
                }
            }
            chosenLabel.contains("NQ=F") && !futuresOpen -> MarketSchedule.NQ_CLOSED_LABEL
            else -> chosenLabel
        }
        val mStatus = if (closeShown && futuresOpen) {
            val updated = MarketSchedule.parseIsoInstant(updatedAtIso)
            val serverAge = updated?.let { (now.epochSecond - it.epochSecond) / 60L }
            val old = serverAge == null || serverAge > 35L || status == "STARE DANE" || priceStale
            MarketStatus(
                open = true, stale = old,
                badgeApp = if (old) "STARE DANE" else "OTWARTY",
                badgeWidget = if (old) "STARE DANE" else "OTWARTY",
                reasonPl = if (old) "Serwer nie odświeżył danych" else "Ostatnie zamknięcie ^NDX; brak świeżych danych kontraktów",
                priceAgeMinutes = priceInstant?.let { ((now.epochSecond - it.epochSecond) / 60L).coerceAtLeast(0L) },
            )
        } else if (chosenLabel.contains("^NDX") && futuresOpen && !regular) {
            // Stary zapis z poprzedniej wersji: zamknięcie indeksu, choć kontrakty już handlują.
            MarketSchedule.evaluateStatus(now, priceInstant).copy(
                stale = true, badgeApp = "STARE DANE", badgeWidget = "STARE DANE",
                reasonPl = "Rynek otwarty, brak świeżego notowania NQ=F",
            )
        } else MarketSchedule.evaluateStatus(now, priceInstant)
        val priceFresh = if (closeShown && mStatus.open && !mStatus.stale && priceInstant != null)
            "^NDX " + MarketSchedule.formatShortPl(priceInstant, now) + " (zamknięcie)"
        else MarketSchedule.formatPriceFreshnessPl(now, priceInstant, mStatus, useLive)
        val newsInstant = MarketSchedule.parseIsoInstant(updatedAtIso)
        val (newsFresh, isNewsStale) = MarketSchedule.formatNewsFreshnessPl(now, newsInstant, mStatus.open)

        val phoneCandidates = NewsEvents.phoneCandidates(directNews, updatedAtIso, now, suppressedPhoneNews)
        val serverAndCached = NewsEvents.phoneCandidates(news, updatedAtIso, now, suppressedPhoneNews)
        val mergedNews = NewsEvents.cleanup(
            mergeNews(serverAndCached, phoneCandidates, serverFresh(updatedAtIso, now))
        )

        val effectivePricePl = if (useLive) live!!.pricePl() else pricePl
        val effectiveChangePct = if (useLive) live!!.changePct else changePct
        val rawChangePl = if (useLive) live!!.changePl(mStatus.open) else changePl
        val effectiveChangePl = if (chosenLabel.contains("NQ=F") && !rawChangePl.contains("vs ")) {
            // Zapis z poprzedniej wersji aplikacji lub serwera.
            val pct = formatPlPct(if (useLive) live!!.changePct else changePct)
            pct + " · vs poprzednia sesja NQ=F"
        } else rawChangePl
        val effectiveTrendStatus = if (useLive) live!!.trendStatus else trendStatus
        val effectiveTrendBasis = if (useLive) live!!.trendBasis else trendBasis
        val effectiveTrendDetail = if (useLive) live!!.trendDetail else trendDetail
        val liveMove = if (useLive) live!!.moveNowStatus else null
        val effectiveMove = if (!liveMove.isNullOrBlank()) liveMove else moveNowStatus
        val effectiveTimePl = priceInstant?.let { MarketSchedule.formatShortPl(it, now) } ?: updatedTimePl
        // wersja 1.12: żywa zmiana QQQ - z telefonu, a gdy telefon jej nie ma, z radar.json (jeśli świeża)
        val priceIsLive = effectivePriceLabel.contains("na żywo")
        var liveLabel = ""
        var livePct = 0.0
        var live15 = ""
        var liveFromPhone = false
        if (!priceIsLive) {
            if (useLive && live!!.liveQqqLabel().isNotBlank()) {
                liveLabel = live.liveQqqLabel()
                livePct = live.liveQqqChangePct ?: 0.0
                live15 = live.liveQqq15mLabel()
                liveFromPhone = true
            } else if (liveQqqLabel.isNotBlank() && serverLiveQqqFresh(now)) {
                liveLabel = liveQqqLabel
                livePct = liveQqqChangePct
                live15 = liveQqq15mLabel
            }
        }

        val compactFooter = if (closeShown && mStatus.open && !mStatus.stale) {
            priceFresh + " · " + newsFresh
        } else if (mStatus.open && !mStatus.stale) {
            "Cena " + effectiveTimePl + " · " + newsFresh
        } else {
            priceFresh + " · " + newsFresh
        }

        val shownAnalysis = alignAnalysisWithDisplayedPrice(
            analysisPl, useLive, pricePl, priceLabel, effectivePricePl, effectivePriceLabel, updatedAtIso,
        )

        return copy(
            analysisPl = shownAnalysis,
            serverPricePl = pricePl,
            serverPriceLabel = priceLabel,
            updatedLabel = compactFooter,
            updatedTimePl = effectiveTimePl,
            priceLabel = effectivePriceLabel,
            pricePl = effectivePricePl,
            changePl = effectiveChangePl,
            changePct = effectiveChangePct,
            marketOpen = mStatus.open,
            status = if (mStatus.open && !mStatus.stale && chosenLabel.contains("NQ=F")) "OTWARTY" else mStatus.badgeApp,
            liveQqqLabel = liveLabel,
            liveQqqChangePct = livePct,
            liveQqq15mLabel = live15,
            liveQqqFromPhone = liveFromPhone,
            priceStale = mStatus.stale,
            newsStale = isNewsStale,
            isLivePrice = useLive,
            lastTradeEpochSec = effectivePriceSec,
            priceFreshnessPl = priceFresh,
            newsFreshnessPl = newsFresh,
            statusReasonPl = mStatus.reasonPl,
            trendStatus = effectiveTrendStatus,
            trendBasis = effectiveTrendBasis,
            trendDetail = effectiveTrendDetail,
            moveNowStatus = effectiveMove,
            news = mergedNews,
        )
    }

    /** Serwerowa żywa zmiana QQQ jest aktualna, jeśli jej świeca ma najwyżej 15 minut. */
    private fun serverLiveQqqFresh(now: Instant): Boolean {
        val ts = liveQqqTimeSec ?: return true
        val age = DurationAge.minutes(ts, now)
        return age <= 15
    }

    companion object {
        /** Czyta trend.move_now.status z radar.json; starszy JSON bez tego pola daje pusty tekst. */
        fun parseMoveNow(trend: JSONObject): String {
            val mv = trend.optJSONObject("move_now")
            val st = (mv?.optString("status", "") ?: trend.optString("move_now_status", "")).uppercase().trim()
            return if (CurrentMove.isValid(st)) st else ""
        }

        fun serverFresh(updatedAtIso: String, now: Instant): Boolean {
            val updated = MarketSchedule.parseIsoInstant(updatedAtIso) ?: return false
            val age = now.toEpochMilli() - updated.toEpochMilli()
            return age >= -5L * 60_000L && age < 15L * 60_000L
        }

        /** Scala wiadomości z serwera i telefonu według wydarzenia, zachowując pierwsze źródło. */
        fun mergeNews(server: List<NewsItem>, direct: List<NewsItem>): List<NewsItem> =
            mergeNews(server, direct, false)

        fun mergeNews(server: List<NewsItem>, direct: List<NewsItem>, serverIsFresh: Boolean): List<NewsItem> {
            val all = server + direct
            val base = server.filter { !NewsTextTools.isPhoneItem(it) }
            var phone = all.filter { NewsTextTools.isPhoneItem(it) }
            if (serverIsFresh) {
                phone = phone.filterNot { SharedNewsScore.isAggregator(it.source, it.url) }
            }
            // Zachowaj dotychczasowe porządkowanie wiadomości pochodzących wyłącznie z serwera.
            val shownServer = NewsRelevance.filterForDisplay(NewsTextTools.dedupeNews(sortNewest(base)))
            if (phone.isEmpty()) return shownServer.take(30)
            val shownPhone = NewsRelevance.filterForDisplay(phone, collapse = false)
            return NewsTopics.merge(shownServer, shownPhone, base).take(30)
        }

        private fun sortNewest(list: List<NewsItem>): List<NewsItem> {
            // stabilne sortowanie: bez daty zostają na końcu w dotychczasowej kolejności
            return list.sortedByDescending { it.publishedAtMs ?: 0L }
        }

        fun fromLiveOnly(live: LiveMarketSnapshot, directNews: List<NewsItem>, now: Instant = Instant.now()): RadarData {
            val base = RadarData(
                updatedAtIso = "",
                updatedLabel = "",
                updatedTimePl = "",
                priceLabel = live.priceLabel,
                pricePl = live.pricePl(),
                changePl = live.changePl(true),
                changePct = live.changePct,
                marketOpen = true,
                status = "NA ŻYWO",
                lastTradeEpochSec = live.lastTradeEpochSec,
                trendStatus = live.trendStatus,
                trendBasis = live.trendBasis,
                trendDetail = live.trendDetail,
                moveNowStatus = live.moveNowStatus ?: "",
                news = mergeNews(emptyList(), directNews),
                analysisPl = "",
                aiSource = "",
            )
            return base.withLiveAndSchedule(live, emptyList(), now)
        }

        fun parse(json: String): RadarData {
            val root = JSONObject(json)
            val m = root.optJSONObject("market") ?: JSONObject()
            val t = root.optJSONObject("trend") ?: JSONObject()
            val a = root.optJSONObject("analysis") ?: JSONObject()
            val meta = root.optJSONObject("meta") ?: JSONObject()
            val arr = root.optJSONArray("news")
            val news = ArrayList<NewsItem>()
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val n = arr.optJSONObject(i) ?: continue
                    news.add(
                        NewsItem(
                            id = n.optString("id"),
                            titlePl = n.optString("title_pl", n.optString("title_original")),
                            summaryPl = n.optString("summary_pl"),
                            category = n.optString("category", "RYNEK"),
                            impact = n.optInt("impact", 2),
                            direction = n.optString("direction", "NEUTRALNY"),
                            sentimentPl = sentimentLabel(n.optString("sentiment_pl"), n.optString("direction", "NEUTRALNY")),
                            timePl = n.optString("time_pl"),
                            source = n.optString("source"),
                            url = n.optString("url"),
                            publishedAtMs = MarketSchedule.parseIsoInstant(n.optString("published_at"))?.toEpochMilli(),
                            titleOriginal = n.optString("title_original").ifBlank { null },
                            serverVerified = n.optBoolean("server_verified", false),
                        )
                    )
                }
            }
            val open = m.optBoolean("market_open", false)
            val lq = m.optJSONObject("live_qqq")
            val lqLabel = lq?.optString("label", "") ?: ""
            val lqPct = lq?.optDouble("change_pct", 0.0) ?: 0.0
            val lq15 = lq?.optString("change_15m_label", "") ?: ""
            val lqTs = lq?.optLong("time_ts", 0L)?.takeIf { it > 0L }
            val tradeTs = m.optLong("last_trade_ts", 0L).takeIf { it > 0L }
            return RadarData(
                updatedAtIso = root.optString("updated_at", ""),
                updatedLabel = root.optString("updated_label", ""),
                updatedTimePl = root.optString("updated_time_pl", ""),
                priceLabel = m.optString("label", "US100 (NQ=F · nie XTB)"),
                pricePl = m.optString("price_pl", "—"),
                changePl = m.optString("change_pl", ""),
                changePct = m.optDouble("change_pct", 0.0),
                marketOpen = open,
                status = m.optString("status", if (open) "NA ŻYWO" else "ZAMKNIĘTY"),
                lastTradeEpochSec = tradeTs,
                trendStatus = t.optString("status", "KONSOLIDACJA"),
                trendBasis = t.optString("basis", "15m · EMA20/50 + RSI"),
                trendDetail = t.optString("detail", ""),
                moveNowStatus = parseMoveNow(t),
                news = news,
                analysisPl = a.optString("text_pl", ""),
                aiSource = meta.optString("ai", ""),
                liveQqqLabel = lqLabel,
                liveQqqChangePct = if (lqPct.isNaN()) 0.0 else lqPct,
                liveQqq15mLabel = lq15,
                liveQqqTimeSec = lqTs,
                healthStatus = root.optJSONObject("health")?.optString("status", "") ?: "",
                healthMessagePl = root.optJSONObject("health")?.optString("message_pl", "") ?: "",
                healthCheckedAt = root.optJSONObject("health")?.optString("checked_at", "") ?: "",
            indexCloseFallback = m.optBoolean("index_close_fallback", false),
            suppressedPhoneNews = root.optJSONArray("suppressed_phone_news")?.let { blocked ->
                (0 until blocked.length()).mapNotNull { i -> blocked.optString(i).takeIf { it.isNotBlank() } }
            } ?: emptyList(),
            )
        }
    }
}

private object DurationAge {
    fun minutes(epochSec: Long, now: Instant): Long {
        val diff = now.epochSecond - epochSec
        return if (diff < 0) 0L else diff / 60L
    }
}
