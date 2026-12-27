package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZonedDateTime

class LiveMarketClientTest {
    @Test
    fun fastDropAfterOpenOverridesOldBullishEma50() {
        val bars = ArrayList<Bar15m>()
        var price = 28000.0
        for (i in 0 until 55) {
            price += 5.0
            bars.add(Bar15m(1700000000L + i * 900L, price + 10.0, price - 10.0, price))
        }
        val drops = listOf(28220.0, 28175.0, 28140.0)
        for ((idx, p) in drops.withIndex()) {
            bars.add(Bar15m(1700000000L + (55 + idx) * 900L, p + 15.0, p - 15.0, p))
        }
        val trend = LiveMarketClient.computeTrend(bars, sessionChangePct = -0.46)
        assertEquals("SPADKOWY", trend.status)
        assertTrue(trend.detail.contains("Cena < EMA20"))
    }

    @Test
    fun parsesPreviousCloseNot5DayChartPreviousClose() {
        val closes = (0 until 60).joinToString(",") { (28100.0 + it * 2.0).toString() }
        val ts = (0 until 60).joinToString(",") { (1798350000L + it * 900L).toString() }
        val json = "{\"chart\":{\"result\":[{\"meta\":{\"regularMarketPrice\":28153.5,\"regularMarketTime\":1798413170,\"previousClose\":28272.5,\"chartPreviousClose\":28177.5},\"timestamp\":[" + ts + "],\"indicators\":{\"quote\":[{\"high\":[" + closes + "],\"low\":[" + closes + "],\"close\":[" + closes + "]}]}}]}}"
        val snap = LiveMarketClient.parseYahooChart(json, 1798413770000L)
        assertEquals(28153.5, snap.price, 0.01)
        assertEquals(28272.5, snap.prevClose, 0.01)
        assertEquals(-0.4209, snap.changePct, 0.01)
        assertEquals("28 153,5", snap.pricePl())
        assertEquals("-0,42%", snap.changePl(true))
    }

    @Test
    fun mergesLivePriceOverStaleRadarJsonAndMarksNewsStale() {
        val oldJson = "{\"updated_at\":\"2026-12-27T23:32:36+01:00\",\"updated_time_pl\":\"23:32\",\"market\":{\"price_pl\":\"28 246,5\",\"change_pct\":-0.09,\"market_open\":false,\"status\":\"ZAMKNIĘTY\"},\"trend\":{\"status\":\"WZROSTOWY\",\"basis\":\"15m\",\"detail\":\"EMA20 > EMA50\"},\"news\":[],\"analysis\":{\"text_pl\":\"Stara analiza\"}}"
        val base = RadarData.parse(oldJson)
        val now = ZonedDateTime.of(2026, 12, 28, 0, 25, 0, 0, MarketSchedule.WARSAW).toInstant()
        val live = LiveMarketSnapshot(
            price = 28139.25,
            prevClose = 28272.5,
            changePct = -0.471,
            lastTradeEpochSec = now.minusSeconds(600).epochSecond,
            fetchedAtMillis = now.toEpochMilli(),
            trendStatus = "SPADKOWY",
            trendBasis = "15m · EMA5/20/50 + RSI",
            trendDetail = "Cena < EMA20 · RSI 37 (tło: EMA20 > EMA50)",
        )
        val merged = base.withLiveAndSchedule(live, emptyList(), now)
        assertTrue(merged.marketOpen)
        assertFalse(merged.priceStale)
        assertEquals("NA ŻYWO", merged.status)
        assertEquals("SPADKOWY", merged.trendStatus)
        assertEquals("28 139,3", merged.pricePl)
        assertTrue(merged.newsStale)
    }
}
