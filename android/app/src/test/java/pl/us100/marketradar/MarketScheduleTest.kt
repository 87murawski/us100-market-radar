package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZonedDateTime

class MarketScheduleTest {
    private fun warsaw(y: Int, m: Int, d: Int, h: Int, min: Int): Instant =
        ZonedDateTime.of(y, m, d, h, min, 0, 0, MarketSchedule.WARSAW).toInstant()

    private fun ny(y: Int, m: Int, d: Int, h: Int, min: Int): Instant =
        ZonedDateTime.of(y, m, d, h, min, 0, 0, MarketSchedule.NEW_YORK).toInstant()

    @Test
    fun monday0018WarsawIsOpen() {
        // Exact scenario reported by the user: Monday 2026-12-28 00:18 Warsaw (Sunday 18:18 ET)
        val now = warsaw(2026, 12, 28, 0, 18)
        assertTrue(MarketSchedule.isMarketOpen(now))
        val fresh = MarketSchedule.evaluateStatus(now, now.minusSeconds(600))
        assertTrue(fresh.open)
        assertFalse(fresh.stale)
        assertEquals("NA ŻYWO", fresh.badgeApp)
    }

    @Test
    fun staleDataDuringOpenMarketIsNotClosed() {
        val now = warsaw(2026, 12, 28, 0, 18)
        val oldTrade = warsaw(2026, 12, 23, 19, 14)
        val status = MarketSchedule.evaluateStatus(now, oldTrade)
        assertTrue(status.open)
        assertTrue(status.stale)
        assertEquals("STARE DANE", status.badgeApp)
    }

    @Test
    fun sunday2332WarsawBeforeOpenIsClosed() {
        val now = warsaw(2026, 12, 27, 23, 32)
        assertFalse(MarketSchedule.isMarketOpen(now))
        val status = MarketSchedule.evaluateStatus(now, now.minusSeconds(600))
        assertFalse(status.open)
        assertEquals("ZAMKNIĘTY", status.badgeApp)
    }

    @Test
    fun dailyBreakAndWeekendAndHolidays() {
        // Weekday daily maintenance break 17:00-18:00 ET
        assertFalse(MarketSchedule.isMarketOpen(ny(2026, 12, 29, 17, 15)))
        assertTrue(MarketSchedule.isMarketOpen(ny(2026, 12, 29, 18, 5)))
        // Regular session 15:25 Warsaw (09:25 ET)
        assertTrue(MarketSchedule.isMarketOpen(warsaw(2026, 12, 28, 15, 25)))
        // Summer DST (July): 17:30 EDT closed, 18:05 EDT open
        assertFalse(MarketSchedule.isMarketOpen(ny(2026, 7, 15, 17, 30)))
        assertTrue(MarketSchedule.isMarketOpen(ny(2026, 7, 15, 18, 5)))
        // Friday after 17:00 ET and Saturday
        assertFalse(MarketSchedule.isMarketOpen(ny(2026, 12, 26, 12, 0)))
        assertFalse(MarketSchedule.isMarketOpen(ny(2027, 1, 8, 17, 5)))
        // Christmas full holiday and Dec 24 early close
        assertFalse(MarketSchedule.isMarketOpen(ny(2026, 12, 25, 10, 0)))
        assertFalse(MarketSchedule.isMarketOpen(ny(2026, 12, 24, 13, 30)))
        assertTrue(MarketSchedule.isMarketOpen(ny(2026, 12, 24, 12, 0)))
    }
}
