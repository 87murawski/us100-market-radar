package pl.us100.marketradar

import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import java.net.URLDecoder
import java.time.ZonedDateTime

class ReferenceClose20261231Test {
    @After fun cleanup() {
        LiveMarketClient.testTransport = null
        LiveMarketClient.testCnbcReference = false
    }

    private fun at(y: Int, mo: Int, d: Int, h: Int, m: Int = 0) =
        ZonedDateTime.of(y, mo, d, h, m, 0, 0, MarketSchedule.NEW_YORK).toInstant()

    private val daily = mapOf(
        "QQQ" to listOf("2026-12-29" to 674.72, "2026-12-30" to 669.63, "2026-12-31" to 670.10),
        "^NDX" to listOf("2026-12-29" to 27755.77, "2026-12-30" to 27555.18, "2026-12-31" to 27600.0),
        "NQ=F" to listOf("2026-12-29" to 28020.75, "2026-12-30" to 27819.25, "2026-12-31" to 27860.0),
    )

    private fun chart(symbol: String, ts: Long, isDaily: Boolean): String {
        val times = JSONArray()
        val closes = JSONArray()
        val price = when (symbol) { "QQQ" -> 667.98; "^NDX" -> 27500.0; else -> 27717.75 }
        if (isDaily) {
            for ((d, c) in daily.getValue(symbol)) {
                val p = d.split("-").map { it.toInt() }
                times.put(at(p[0], p[1], p[2], 0).epochSecond)
                closes.put(c)
            }
        } else {
            for (i in 0 until 60) {
                times.put(ts - (59 - i) * 60)
                closes.put(price)
            }
        }
        val stale = daily.getValue(symbol)[0].second
        val meta = JSONObject().put("symbol", symbol).put("regularMarketPrice", price)
            .put("regularMarketTime", ts).put("previousClose", stale).put("chartPreviousClose", stale)
        val q = JSONObject().put("open", closes).put("high", closes).put("low", closes).put("close", closes)
        val result = JSONObject().put("meta", meta).put("timestamp", times)
            .put("indicators", JSONObject().put("quote", JSONArray().put(q)))
        return JSONObject().put("chart", JSONObject().put("result", JSONArray().put(result))).toString()
    }

    private fun install(ts: Long, yahooDaily: Boolean = true, cnbcMismatch: Boolean = false) {
        LiveMarketClient.testCnbcReference = true
        LiveMarketClient.testTransport = { url ->
            val u = URLDecoder.decode(url, "UTF-8")
            if (u.contains("cnbc.com")) {
                val sym = when {
                    u.contains("symbol=.NDX") -> "^NDX"
                    u.contains("symbol=@ND.1") -> "NQ=F"
                    else -> "QQQ"
                }
                val bars = JSONArray()
                for ((d, c) in daily.getValue(sym)) {
                    bars.put(JSONObject().put("tradeTime", d.replace("-", "") + "000000")
                        .put("close", (if (cnbcMismatch) c * 0.99 else c).toString()))
                }
                JSONObject().put("barData", JSONObject().put("priceBars", bars)).toString()
            } else {
                val sym = listOf("QQQ", "^NDX", "NQ=F").firstOrNull { u.contains("/chart/$it?") }
                    ?: throw IllegalStateException(u)
                val isDaily = u.contains("interval=1d")
                if (isDaily && !yahooDaily) throw IllegalStateException("daily unavailable")
                chart(sym, ts, isDaily)
            }
        }
    }

    @Test fun premarketAndPostmarketUseDatedClose() {
        for ((time, expected) in listOf(
            at(2026, 12, 30, 17) to 674.72,
            at(2026, 12, 31, 4, 0) to 669.63,
            at(2026, 12, 31, 9, 25) to 669.63,
            at(2026, 12, 31, 17) to 669.63,
        )) {
            install(time.epochSecond)
            val s = LiveMarketClient.fetch(time.toEpochMilli()).getOrThrow()
            assertEquals("QQQ", s.trendSource)
            assertEquals((667.98 / expected - 1) * 100, s.changePct, 0.00001)
            assertEquals(s.changePct, s.liveQqqChangePct!!, 0.00001)
        }
    }

    @Test fun regularSessionUsesNdxClose() {
        val time = at(2026, 12, 31, 10)
        install(time.epochSecond)
        val s = LiveMarketClient.fetch(time.toEpochMilli()).getOrThrow()
        assertEquals(27555.18, s.prevClose, 0.00001)
    }

    @Test fun holidayWeekendAndOvernightUseCorrectDailyReferences() {
        val c = LiveMarketClient
        for (time in listOf(
            at(2027, 1, 1, 10), at(2027, 1, 2, 10),
            at(2027, 1, 3, 19), at(2027, 1, 4, 5),
        )) {
            assertEquals(670.10, c.dailyReference(chart("QQQ", time.epochSecond, true), "QQQ", time.toEpochMilli())!!, 0.00001)
            install(time.epochSecond, yahooDaily = false)
            val s = c.fetch(time.toEpochMilli()).getOrThrow()
            if (LiveMarketClient.usSessionPhase(time.toEpochMilli()) == "closed_day") {
                // QQQ z dziennego testu ma świeży czas, ale w dzień zamknięty telefon używa NQ=F.
                assertEquals("NQ=F", s.trendSource)
                assertEquals(27860.0, s.prevClose, 0.00001)
            }
        }
        val night = at(2026, 12, 31, 1)
        install(night.epochSecond)
        val s = c.fetch(night.toEpochMilli()).getOrThrow()
        assertTrue(s.changePct.isFinite())
    }

    @Test fun disagreeingSourcesFailPhoneFetch() {
        val time = at(2026, 12, 31, 5)
        install(time.epochSecond, cnbcMismatch = true)
        assertTrue(LiveMarketClient.fetch(time.toEpochMilli()).isFailure)
    }

    @Test fun phoneScoresGeopoliticalOilJumpAsUnfavorable() {
        assertEquals("SPADKOWY", SharedNewsScore.direction(
            "Oil prices jump over 5% on reports Trump is considering new strikes on Iran"))
        assertEquals("SPADKOWY", SharedNewsScore.direction(
            "Ceny ropy rosną ponad 5% wobec doniesień o rozważaniu przez Trumpa ataków na Iran"))
    }
}
