package pl.us100.marketradar

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class Version119Test {
    private val now = Instant.parse("2026-12-31T07:05:00Z")

    private fun radar(price: String, label: String, analysis: String, tradeSec: Long): RadarData {
        val root = JSONObject()
        root.put("updated_at", "2026-12-31T06:46:04Z")
        val market = JSONObject()
        market.put("price_pl", price)
        market.put("label", label)
        market.put("change_pl", "-0,22%")
        market.put("change_pct", -0.22)
        market.put("market_open", true)
        market.put("status", "OTWARTY")
        market.put("last_trade_ts", tradeSec)
        root.put("market", market)
        root.put("trend", JSONObject())
        root.put("news", org.json.JSONArray())
        val analysisObj = JSONObject()
        analysisObj.put("text_pl", analysis)
        root.put("analysis", analysisObj)
        return RadarData.parse(root.toString())
    }

    private fun live(price: Double, label: String, tradeSec: Long) = LiveMarketSnapshot(
        price = price,
        prevClose = price,
        changePct = -0.16,
        lastTradeEpochSec = tradeSec,
        fetchedAtMillis = now.toEpochMilli(),
        trendStatus = "KONSOLIDACJA",
        trendBasis = "15m",
        trendDetail = "",
        priceLabel = label,
    )

    @Test fun newerPhoneQuotePrefixesAnalysisWithBothPricesAndTime() {
        val base = radar(
            "27 733,2",
            "US100 (NQ=F · nie XTB)",
            "(07:46) NQ=F: 27 733,2 (-0,22% dziś). Tendencja 15m jest umiarkowanie spadkowa.",
            Instant.parse("2026-12-31T06:46:04Z").epochSecond,
        )
        val shown = base.withLiveAndSchedule(
            live(27751.0, "US100 (NQ=F · nie XTB)", Instant.parse("2026-12-31T06:46:54Z").epochSecond),
            emptyList(),
            now,
        )
        assertEquals("27 751,0", shown.pricePl)
        assertTrue(shown.analysisPl, shown.analysisPl.startsWith("Uwaga: analiza z 07:46 dotyczy ceny 27 733,2 (NQ=F) z serwera. U góry jest cena 27 751,0 (NQ=F) pobrana przez telefon."))
        assertTrue(shown.analysisPl.contains("(07:46) NQ=F: 27 733,2"))
        assertEquals("27 733,2", shown.serverPricePl)
    }

    @Test fun sameDisplayedPriceLeavesAnalysisUnchanged() {
        val analysis = "(07:46) NQ=F: 27 751,0 (-0,16% dziś)."
        val base = radar("27 751,0", "US100 (NQ=F · nie XTB)", analysis, Instant.parse("2026-12-31T06:46:04Z").epochSecond)
        val shown = base.withLiveAndSchedule(
            live(27751.0, "US100 (NQ=F · nie XTB)", Instant.parse("2026-12-31T06:46:54Z").epochSecond),
            emptyList(),
            now,
        )
        assertEquals(analysis, shown.analysisPl)
    }

    @Test fun serverPriceKeptWhenPhoneQuoteIsOlder() {
        val analysis = "(07:46) NQ=F: 27 751,0 (-0,16% dziś)."
        val base = radar("27 751,0", "US100 (NQ=F · nie XTB)", analysis, Instant.parse("2026-12-31T06:50:00Z").epochSecond)
        val shown = base.withLiveAndSchedule(
            live(27733.2, "US100 (NQ=F · nie XTB)", Instant.parse("2026-12-31T06:40:00Z").epochSecond),
            emptyList(),
            now,
        )
        assertEquals("27 751,0", shown.pricePl)
        assertEquals(analysis, shown.analysisPl)
    }

    private fun phone(title: String) = SharedNewsScore.scorePhone(
        NewsItem(
            id = "live_x", titlePl = title, summaryPl = "", category = "MAKRO", impact = 3,
            direction = "NEUTRALNY", sentimentPl = "NEUTRALNA", timePl = "", source = "Telefon · FinancialJuice",
            url = "https://example.com/x", publishedAtMs = now.toEpochMilli(), titleOriginal = title,
        )
    )

    @Test fun bundledRulesMatchBackendFedDirection() {
        val uncertain = phone("Fed minutes: big uncertainty whether lower energy prices and moderation in AI investment will help lower inflation")
        assertEquals("NEUTRALNY", uncertain.direction)
        assertEquals("NEUTRALNA", uncertain.sentimentPl)
        val hawk = phone("Fed December meeting minutes show strong lean to more rate hikes")
        assertEquals("SPADKOWY", hawk.direction)
        assertEquals("NIEKORZYSTNA", hawk.sentimentPl)
        val dove = phone("Fed minutes signal dovish shift and rate cuts")
        assertEquals("WZROSTOWY", dove.direction)
        assertEquals("KORZYSTNA", dove.sentimentPl)
        val hawkWall = phone("Gold and silver extend losses as hawkish Fed minutes sink Wall Street, crude oil tumbles")
        assertEquals("SPADKOWY", hawkWall.direction)
    }

    @Test fun remoteRulesAreUsedOnlyWhenValidAndNotOlder() {
        val bundled = Version119Test::class.java.classLoader!!
            .getResourceAsStream("news_scoring_rules.json")!!.bufferedReader().readText()
        assertTrue(SharedNewsScore.bundledRulesVersion() >= 2)
        assertFalse(SharedNewsScore.installRules("{"))
        assertFalse(SharedNewsScore.installRules("{\"patterns\":{}}"))
        val older = JSONObject(bundled)
        older.put("rules_version", 1)
        assertFalse(SharedNewsScore.installRules(older.toString()))
        assertFalse(SharedNewsScore.usingRemoteRules())
        assertTrue(SharedNewsScore.installRules(bundled))
        assertTrue(SharedNewsScore.usingRemoteRules())
        assertEquals("NEUTRALNA", phone("Fed minutes: big uncertainty whether lower energy prices and moderation in AI investment will help lower inflation").sentimentPl)
    }
}
