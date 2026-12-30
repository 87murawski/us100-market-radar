package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Test

class Version114Test {
    @Test
    fun tinyDayChangeReturnsBrakPrzewagi() {
        val bars = (0 until 60).map { i ->
            val c = 27700.0 + i * 2.5
            Bar15m(1700000000L + i * 900L, c + 6.0, c - 6.0, c)
        }
        val tr = LiveMarketClient.computeTrend(bars, sessionChangePct = -0.08)
        assertEquals("BRAK PRZEWAGI", tr.status)
    }

    @Test
    fun singleBarBounceAgainstDownEmaIsBrakPrzewagi() {
        val bars = ArrayList<Bar15m>()
        for (i in 0 until 58) {
            val c = 28000.0 - i * 4.0
            bars.add(Bar15m(1700000000L + i * 900L, c + 6.0, c - 6.0, c))
        }
        bars.add(Bar15m(1700000000L + 58 * 900L, 27816.0, 27804.0, 27810.0))
        bars.add(Bar15m(1700000000L + 59 * 900L, 27851.0, 27839.0, 27845.0))
        val tr = LiveMarketClient.computeTrend(bars, sessionChangePct = 0.25)
        assertEquals("BRAK PRZEWAGI", tr.status)
    }

    @Test
    fun guardBlocksFalseBullishOnDownDay() {
        val st = LiveMarketClient.guardTrendStatus("WZROSTOWY", 99.0, 100.0, 99.5, 55.0, -0.5)
        assertEquals("BRAK PRZEWAGI", st)
    }
}
