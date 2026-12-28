package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZonedDateTime

class Version112Test {
    private fun qqqJson(lastSec: Long, closes: List<Double>): String {
        val ts = closes.indices.joinToString(",") { (lastSec - (closes.size - 1 - it) * 60L).toString() }
        val c = closes.joinToString(",") { it.toString() }
        return "{\"chart\":{\"result\":[{\"meta\":{\"regularMarketPrice\":678.67,\"regularMarketTime\":1798491600,\"previousClose\":680.84},\"timestamp\":[" + ts +
            "],\"indicators\":{\"quote\":[{\"open\":[" + c + "],\"high\":[" + c + "],\"low\":[" + c + "],\"close\":[" + c + "]}]}}]}}"
    }

    @Test
    fun qqqLiveChangeVsPreviousCloseAndLast15Minutes() {
        val last = 1798497021L
        val closes = MutableList(20) { 680.0 }
        closes[4] = 679.5 // 15 minut przed ostatnią świecą
        closes[19] = 678.0
        val json = qqqJson(last, closes)
        val res = LiveMarketClient.qqqLiveChange(json, 680.84, LiveMarketClient.BarQuote(last, 678.0))!!
        assertEquals((678.0 - 680.84) / 680.84 * 100.0, res.first, 0.001)
        assertEquals((678.0 - 679.5) / 679.5 * 100.0, res.second!!, 0.001)
        assertNull(LiveMarketClient.qqqLiveChange(json, 0.0, LiveMarketClient.BarQuote(last, 678.0)))
    }

    @Test
    fun liveQqqLabelIsPolishAndMarkedNotXtb() {
        val snap = LiveMarketSnapshot(
            price = 27924.6, prevClose = 28003.5, changePct = -0.28,
            lastTradeEpochSec = 1798491600L, fetchedAtMillis = 0L,
            trendStatus = "WZROSTOWY", trendBasis = "Trend na żywo: QQQ 23:30", trendDetail = "",
            priceLabel = "US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)",
            liveQqqChangePct = -0.3, liveQqqTimeSec = 1798497021L, liveQqqChange15mPct = 0.05,
        )
        assertEquals("QQQ na żywo: -0,30% (23:30) · nie XTB", snap.liveQqqLabel())
        assertEquals("15 min: +0,05%", snap.liveQqq15mLabel())
        val back = LiveMarketSnapshot.fromJson(snap.toJson())!!
        assertEquals(snap.liveQqqLabel(), back.liveQqqLabel())
        assertEquals(0.05, back.liveQqqChange15mPct!!, 1e-9)
    }

    @Test
    fun serverLiveQqqShownAfterCloseAndHiddenWhenPriceLive() {
        val now = ZonedDateTime.of(2026, 12, 28, 23, 31, 0, 0, MarketSchedule.WARSAW).toInstant()
        val ts = now.minusSeconds(60).epochSecond
        val json = "{\"updated_at\":\"2026-12-28T23:30:00+01:00\",\"market\":{\"label\":\"US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)\",\"price_pl\":\"27 924,6\",\"last_trade_ts\":1798491600," +
            "\"live_qqq\":{\"change_pct\":-0.3,\"time_ts\":" + ts + ",\"label\":\"QQQ na żywo: -0,30% (23:30) · nie XTB\",\"change_15m_label\":\"15 min: +0,01%\"}},\"trend\":{},\"news\":[]}"
        val data = RadarData.parse(json).withLiveAndSchedule(null, emptyList(), now)
        assertEquals("QQQ na żywo: -0,30% (23:30) · nie XTB", data.liveQqqLabel)
        assertEquals("PRZERWA", data.status)

        val liveJson = json.replace("zamknięcie sesji 22:00", "na żywo")
        val day = ZonedDateTime.of(2026, 12, 28, 17, 0, 0, 0, MarketSchedule.WARSAW).toInstant()
        assertEquals("", RadarData.parse(liveJson).withLiveAndSchedule(null, emptyList(), day).liveQqqLabel)
    }

    @Test
    fun phoneLiveQqqOverridesServer() {
        val now = ZonedDateTime.of(2026, 12, 28, 23, 31, 0, 0, MarketSchedule.WARSAW).toInstant()
        val json = "{\"updated_at\":\"2026-12-28T23:00:00+01:00\",\"market\":{\"label\":\"US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)\",\"last_trade_ts\":1798491600," +
            "\"live_qqq\":{\"change_pct\":-0.1,\"time_ts\":" + now.minusSeconds(1500).epochSecond + ",\"label\":\"QQQ na żywo: -0,10% (23:05) · nie XTB\"}},\"trend\":{},\"news\":[]}"
        val live = LiveMarketSnapshot(
            price = 27924.6, prevClose = 28003.5, changePct = -0.28, lastTradeEpochSec = 1798491600L,
            fetchedAtMillis = now.toEpochMilli(), trendStatus = "WZROSTOWY", trendBasis = "x", trendDetail = "",
            priceLabel = "US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)",
            liveQqqChangePct = -0.42, liveQqqTimeSec = now.minusSeconds(30).epochSecond,
        )
        val data = RadarData.parse(json).withLiveAndSchedule(live, emptyList(), now)
        assertEquals("QQQ na żywo: -0,42% (23:30) · nie XTB", data.liveQqqLabel)
        assertTrue(data.liveQqqFromPhone)
    }

    @Test
    fun dailyBreakIsPrzerwaButWeekendAndHolidayStayClosed() {
        fun ny(y: Int, m: Int, d: Int, h: Int, min: Int) = ZonedDateTime.of(y, m, d, h, min, 0, 0, MarketSchedule.NEW_YORK).toInstant()
        // poniedziałek 23:30 PL = 17:30 ET: przerwa dobowa
        assertEquals("PRZERWA", MarketSchedule.evaluateStatus(ny(2026, 12, 28, 17, 30), null).badgeWidget)
        // po przerwie rynek znowu otwarty
        assertEquals("NA ŻYWO", MarketSchedule.evaluateStatus(ny(2026, 12, 28, 18, 5), ny(2026, 12, 28, 18, 4)).badgeWidget)
        // piątek wieczorem, sobota, niedziela przed otwarciem
        assertEquals("ZAMKNIĘTY", MarketSchedule.evaluateStatus(ny(2027, 1, 1, 17, 30), null).badgeWidget)
        assertEquals("ZAMKNIĘTY", MarketSchedule.evaluateStatus(ny(2026, 12, 26, 17, 30), null).badgeWidget)
        assertEquals("ZAMKNIĘTY", MarketSchedule.evaluateStatus(ny(2026, 12, 27, 17, 30), null).badgeWidget)
        // święto
        assertEquals("ZAMKNIĘTY", MarketSchedule.evaluateStatus(ny(2026, 12, 25, 17, 30), null).badgeWidget)
    }

    @Test
    fun trumpEnemyDuplicatesCollapse() {
        val a = "Dow Jones Futures Fall: Trump Says This Is Our 'Most Dangerous Enemy'; Amazon, SpaceX, Visa Near Buy Points"
        val b = "Futures Fall; This Is Our 'Biggest Enemy,' Trump Says"
        assertTrue(NewsTextTools.sameEvent(a, b))
        assertEquals("fedenemy", NewsTextTools.storyKey(b))
        assertTrue(!NewsTextTools.sameEvent("US strikes Cuba", "Israel strikes Gaza"))
    }
}
