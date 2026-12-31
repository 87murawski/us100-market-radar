package pl.us100.marketradar

import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import java.net.URLDecoder
import java.time.Instant
import java.time.ZoneId
import java.time.ZonedDateTime

class Version113Test {
    private fun at(h: Int, m: Int, day: Int = 28, month: Int = 12, year: Int = 2026, zone: ZoneId = MarketSchedule.WARSAW): Instant =
        ZonedDateTime.of(year, month, day, h, m, 0, 0, zone).toInstant()

    @After fun cleanup() { LiveMarketClient.testTransport = null }

    private fun chart(symbol: String, ts: Long, price: Double, prev: Double, interval: String): String {
        val step = if (interval == "1m") 60L else 900L
        val times = JSONArray()
        val closes = JSONArray()
        for (i in 0 until 60) {
            times.put(ts - (59 - i) * step)
            closes.put(price + (i - 59) * 0.01)
        }
        val meta = JSONObject().put("symbol", symbol).put("regularMarketPrice", price)
            .put("regularMarketTime", ts).put("previousClose", prev).put("chartPreviousClose", prev - 500)
        val quote = JSONObject().put("open", closes).put("high", closes).put("low", closes).put("close", closes)
        val result = JSONObject().put("meta", meta).put("timestamp", times)
            .put("indicators", JSONObject().put("quote", JSONArray().put(quote)))
        return JSONObject().put("chart", JSONObject().put("result", JSONArray().put(result))).toString()
    }

    private fun fetch(now: Instant, qqqFresh: Boolean = true, nqAge: Long = 600): LiveMarketSnapshot {
        val t = now.epochSecond
        LiveMarketClient.testTransport = { url ->
            val decoded = URLDecoder.decode(url, "UTF-8")
            if (decoded.contains("interval=1d")) {
                val sym = listOf("QQQ", "^NDX", "NQ=F").firstOrNull { decoded.contains("/chart/$it?") }
                    ?: throw IllegalStateException("Unexpected URL")
                val prev = when (sym) { "QQQ" -> 680.0; "^NDX" -> 28003.51; else -> 28184.75 }
                val day = now.atZone(MarketSchedule.NEW_YORK).toLocalDate()
                val times = JSONArray()
                val closes = JSONArray()
                for (i in 0..14) {
                    times.put(day.minusDays(i.toLong()).atStartOfDay(MarketSchedule.NEW_YORK).toEpochSecond())
                    closes.put(prev)
                }
                val q = JSONObject().put("close", closes)
                val result = JSONObject().put("meta", JSONObject().put("symbol", sym))
                    .put("timestamp", times).put("indicators", JSONObject().put("quote", JSONArray().put(q)))
                JSONObject().put("chart", JSONObject().put("result", JSONArray().put(result))).toString()
            } else {
            val interval = if (decoded.contains("interval=1m")) "1m" else "15m"
            when {
                decoded.contains("/chart/NQ=F?") -> chart("NQ=F", t - nqAge, 28161.0, 28184.75, interval)
                decoded.contains("/chart/QQQ?") -> chart("QQQ", t - if (qqqFresh) 30 else 3600, 678.0, 680.0, interval)
                decoded.contains("/chart/^NDX?") -> chart("^NDX", t - 10, 27924.63, 28003.51, interval)
                else -> throw IllegalStateException("Unexpected URL")
            }
            }
        }
        return LiveMarketClient.fetch(now.toEpochMilli()).getOrThrow()
    }

    private fun server(label: String, ts: Long): RadarData {
        val m = JSONObject().put("label", label).put("price_pl", "27 924,6").put("last_trade_ts", ts)
            .put("change_pct", -0.28).put("change_pl", "-0,28% · dzisiaj")
        return RadarData.parse(JSONObject().put("updated_at", "").put("market", m)
            .put("trend", JSONObject()).put("news", JSONArray()).toString())
    }

    private fun assertFutures(now: Instant, trend: String, qqqFresh: Boolean = true) {
        val snap = fetch(now, qqqFresh)
        val data = RadarData.fromLiveOnly(snap, emptyList(), now)
        assertEquals(28161.0, snap.price, 0.001)
        assertEquals("US100 (NQ=F · opóźnienie ok. 10 min · nie XTB)", data.priceLabel)
        assertEquals("OTWARTY", data.status)
        assertTrue(data.marketOpen)
        assertFalse(data.priceStale)
        assertEquals(trend, snap.trendSource)
        val expectedMove = now.epochSecond - if (trend == "QQQ") 30 else 600
        assertEquals(expectedMove, snap.moveNowBarSec)
        if (trend == "QQQ") {
            assertEquals("-0,29% · zmiana QQQ vs zamknięcie QQQ", data.changePl)
        } else {
            assertEquals("-0,08% · vs poprzednie rozliczenie NQ=F", data.changePl)
        }
        if (qqqFresh) {
            assertTrue(data.liveQqqLabel.startsWith("QQQ na żywo:"))
            assertTrue(data.liveQqq15mLabel.startsWith("15 min:"))
        } else {
            assertEquals("", data.liveQqqLabel)
        }
        val restored = LiveMarketSnapshot.fromJson(snap.toJson())!!
        assertEquals(snap.changeReference, restored.changeReference)
    }

    @Test fun afterCashClose2230() {
        assertFutures(at(22, 30), "QQQ")
        assertFutures(at(22, 0), "QQQ")
    }

    @Test fun dailyBreak2330() {
        val now = at(23, 30)
        val data = RadarData.fromLiveOnly(fetch(now, nqAge = 31 * 60), emptyList(), now)
        assertEquals(MarketSchedule.NQ_CLOSED_LABEL, data.priceLabel)
        assertEquals("PRZERWA", data.status)
        assertFalse(data.marketOpen)
        assertFalse(data.priceStale)
    }

    @Test fun reopened0011() = assertFutures(at(0, 11, day = 29), "QQQ")

    @Test fun overnight0300() {
        assertFutures(at(3, 0, day = 29), "NQ=F", qqqFresh = false)
        assertFutures(at(3, 0, day = 29), "NQ=F", qqqFresh = true)
    }

    @Test fun premarket1525() = assertFutures(at(15, 25, day = 29), "QQQ")

    @Test fun regularSession1600() {
        val now = at(16, 0, day = 29)
        val snap = fetch(now)
        val data = RadarData.fromLiveOnly(snap, emptyList(), now)
        assertEquals(27924.63, snap.price, 0.001)
        assertEquals("US100 (^NDX · na żywo · nie XTB)", data.priceLabel)
        assertEquals("NA ŻYWO", data.status)
        assertEquals("^NDX", snap.trendSource)
        assertEquals("", data.liveQqqLabel)
    }

    @Test fun weekendAndHoliday() {
        for (now in listOf(at(12, 0, day = 26), at(23, 59, day = 27), at(16, 0, day = 1, month = 1, year = 2027))) {
            val data = RadarData.fromLiveOnly(fetch(now, qqqFresh = false, nqAge = 7200), emptyList(), now)
            assertEquals(MarketSchedule.NQ_CLOSED_LABEL, data.priceLabel)
            assertEquals("ZAMKNIĘTY", data.status)
            assertFalse(data.priceStale)
        }
        assertFutures(at(0, 11, day = 28), "NQ=F", qqqFresh = false)
    }

    @Test fun staleQqqFallsBackToFutures() = assertFutures(at(22, 30), "NQ=F", qqqFresh = false)

    @Test fun futuresOverrideOldIndexCloseEvenWithEarlierTimestamp() {
        val now = at(22, 2)
        val snap = fetch(now)
        val old = server("US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)", at(22, 0).epochSecond)
        val merged = old.withLiveAndSchedule(snap, emptyList(), now)
        assertEquals(MarketSchedule.NQ_DELAYED_LABEL, merged.priceLabel)
        assertEquals(snap.pricePl(), merged.pricePl)
        assertEquals("OTWARTY", merged.status)

        val later = at(0, 11, day = 29)
        val cachedOld = LiveMarketSnapshot(
            price = 27924.63, prevClose = 28003.51, changePct = -0.28,
            lastTradeEpochSec = at(22, 0).epochSecond, fetchedAtMillis = 0,
            trendStatus = "KONSOLIDACJA", trendBasis = "", trendDetail = "",
            priceLabel = "US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)",
        )
        val freshServer = server(MarketSchedule.NQ_DELAYED_LABEL, later.epochSecond - 600)
        assertEquals(MarketSchedule.NQ_DELAYED_LABEL, freshServer.withLiveAndSchedule(cachedOld, emptyList(), later).priceLabel)
        assertEquals("STARE DANE", old.withLiveAndSchedule(null, emptyList(), later).status)
    }

    @Test fun delayedQuotesAreNotStaleButOldQuotesAre() {
        val now = at(3, 0, day = 29)
        for (age in listOf(10L, 15L, 20L, 25L)) {
            val data = RadarData.fromLiveOnly(fetch(now, qqqFresh = false, nqAge = age * 60), emptyList(), now)
            assertFalse(data.priceStale)
            assertEquals("OTWARTY", data.status)
        }
        val stale = RadarData.fromLiveOnly(fetch(now, qqqFresh = false, nqAge = 26 * 60), emptyList(), now)
        assertTrue(stale.priceStale)
        assertEquals("STARE DANE", stale.status)
        val previous = at(22, 59)
        assertFalse(MarketSchedule.evaluateStatus(at(0, 5, day = 29), previous).stale)
        assertTrue(MarketSchedule.evaluateStatus(at(0, 20, day = 29), previous).stale)
    }

    @Test fun daylightSavingUsesNewYork() {
        fun ny(h: Int, m: Int, month: Int, day: Int, year: Int) = at(h, m, day, month, year, MarketSchedule.NEW_YORK)
        for (d in listOf(Triple(3, 17, 2027), Triple(7, 14, 2027))) {
            assertFutures(ny(16, 30, d.first, d.second, d.third), "QQQ")
            val pause = ny(17, 30, d.first, d.second, d.third)
            assertEquals("PRZERWA", RadarData.fromLiveOnly(fetch(pause), emptyList(), pause).status)
            assertFutures(ny(18, 11, d.first, d.second, d.third), "QQQ")
        }
    }

    @Test fun missingPreviousCloseDoesNotUseFiveDayReference() {
        val now = at(3, 0, day = 29)
        val root = JSONObject(chart("NQ=F", now.epochSecond - 600, 101.0, 100.0, "15m"))
        val meta = root.getJSONObject("chart").getJSONArray("result").getJSONObject(0).getJSONObject("meta")
        meta.remove("previousClose")
        meta.put("regularMarketChangePercent", 1.0)
        val snap = LiveMarketClient.parseYahooChart(root.toString(), now.toEpochMilli())
        assertEquals(100.0, snap.prevClose, 0.001)
        assertEquals(1.0, snap.changePct, 0.001)
    }
}
