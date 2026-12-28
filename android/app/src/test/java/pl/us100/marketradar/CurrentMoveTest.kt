package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

class CurrentMoveTest {
    private val warsaw = ZoneId.of("Europe/Warsaw")

    private fun fixture(): List<CurrentMove.Bar5m> {
        val text = javaClass.classLoader!!.getResourceAsStream("qqq_1m_20261228.csv")!!.bufferedReader().readText()
        return text.lines().drop(1).filter { it.isNotBlank() }.map { line ->
            val p = line.split(",")
            CurrentMove.Bar5m(p[0].toLong(), p[1].toDouble(), p[2].toDouble(), p[3].toDouble(), p[4].toDouble())
        }
    }

    private fun until(bars: List<CurrentMove.Bar5m>, hour: Int, minute: Int): List<CurrentMove.Bar5m> =
        bars.filter {
            val z = Instant.ofEpochSecond(it.timestampSec).atZone(warsaw)
            z.dayOfMonth == 28 && z.monthValue == 12 && (z.hour < hour || (z.hour == hour && z.minute <= minute))
        }

    private fun statusAt(hour: Int, minute: Int): String? = CurrentMove.compute(until(fixture(), hour, minute))?.status

    @Test
    fun preopenBounceAnd1525AreUpOrConsolidation() {
        for (hm in listOf(15 to 5, 15 to 10, 15 to 15, 15 to 20, 15 to 25)) {
            val st = statusAt(hm.first, hm.second)
            assertTrue("stan " + hm + " = " + st, st == CurrentMove.UP || st == CurrentMove.FLAT)
        }
    }

    @Test
    fun dropAfterOpenTurnsArrowDownBy1535() {
        assertEquals(CurrentMove.DOWN, statusAt(15, 35))
        for (hm in listOf(15 to 38, 15 to 40, 15 to 42, 15 to 45)) {
            assertEquals("stan " + hm, CurrentMove.DOWN, statusAt(hm.first, hm.second))
        }
    }

    @Test
    fun formingBarIsIncluded() {
        val base = until(fixture(), 15, 34)
        val dropClose = base.last().close * 0.996
        val forming = CurrentMove.Bar5m(base.last().timestampSec + 60, base.last().close, base.last().close, dropClose, dropClose)
        val during = CurrentMove.compute(base + forming)
        assertNotNull(during)
        assertEquals(forming.timestampSec, during!!.barSec)
    }

    @Test
    fun syntheticTrendAndRange() {
        val t0 = 1798000200L - (1798000200L % 60L)
        val up = (0 until 40).map { k ->
            val o = 100.0 + k * 0.2
            CurrentMove.Bar5m(t0 + k * 60L, o, o + 0.05, o - 0.02, o + 0.15)
        }
        assertEquals(CurrentMove.UP, CurrentMove.compute(up)!!.status)
        val down = (0 until 40).map { k ->
            val o = 100.0 - k * 0.2
            CurrentMove.Bar5m(t0 + k * 60L, o, o + 0.02, o - 0.05, o - 0.15)
        }
        assertEquals(CurrentMove.DOWN, CurrentMove.compute(down)!!.status)
        assertNull(CurrentMove.compute(up.take(5)))
    }
}
