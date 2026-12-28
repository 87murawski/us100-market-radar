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

    private data class Row(val bar: CurrentMove.Bar5m, val expected: String)

    private fun fixture(): List<Row> {
        val text = javaClass.classLoader!!.getResourceAsStream("nq_5m_fixture.csv")!!.bufferedReader().readText()
        return text.lines().drop(1).filter { it.isNotBlank() }.map { line ->
            val p = line.split(",")
            Row(CurrentMove.Bar5m(p[0].toLong(), p[1].toDouble(), p[2].toDouble(), p[3].toDouble(), p[4].toDouble()), p[5])
        }
    }

    private fun stateAt(rows: List<Row>, endInclusive: Int): String? {
        val bars = rows.subList(0, endInclusive + 1).map { it.bar }
        val last = bars.last()
        return CurrentMove.computeFromRaw(bars, last.timestampSec + 300)?.status
    }

    private fun label(rows: List<Row>, i: Int): String {
        val z = Instant.ofEpochSecond(rows[i].bar.timestampSec).atZone(warsaw)
        return "%02d.%02d %02d:%02d".format(z.dayOfMonth, z.monthValue, z.hour, z.minute)
    }

    private fun indexOf(rows: List<Row>, day: Int, hour: Int, minute: Int): Int {
        val idx = rows.indices.firstOrNull {
            val z = Instant.ofEpochSecond(rows[it].bar.timestampSec).atZone(warsaw)
            z.dayOfMonth == day && z.monthValue == 12 && z.hour == hour && z.minute == minute
        }
        assertNotNull("brak świecy $day $hour:$minute", idx)
        return idx!!
    }

    @Test
    fun kotlinMatchesBackendStatesOnRealData() {
        val rows = fixture()
        assertTrue(rows.size > 500)
        var compared = 0
        for (i in rows.indices) {
            if (rows[i].expected.isBlank()) continue
            assertEquals("stan na " + label(rows, i), rows[i].expected, stateAt(rows, i))
            compared++
        }
        assertTrue(compared > 500)
    }

    @Test
    fun todaySidewaysAfterMorningDropIsConsolidation() {
        val rows = fixture()
        // poranny spadek 08:05-09:00 -> strzałka w dół
        for (hm in listOf(8 to 30, 8 to 50, 9 to 0, 9 to 20)) {
            val i = indexOf(rows, 28, hm.first, hm.second)
            assertEquals("poranny spadek " + label(rows, i), CurrentMove.DOWN, stateAt(rows, i))
        }
        // od ok. 09:30 ruch w bok -> konsolidacja, także o 12:55
        for (hm in listOf(9 to 45, 10 to 30, 11 to 0, 11 to 30, 12 to 0, 12 to 30, 12 to 55, 13 to 5)) {
            val i = indexOf(rows, 28, hm.first, hm.second)
            assertEquals("konsolidacja " + label(rows, i), CurrentMove.FLAT, stateAt(rows, i))
        }
    }

    @Test
    fun otherDaysShowAllThreeStates() {
        val rows = fixture()
        val seen = HashSet<String>()
        for (i in rows.indices) {
            val z = Instant.ofEpochSecond(rows[i].bar.timestampSec).atZone(warsaw)
            if (z.dayOfMonth in 22..24) stateAt(rows, i)?.let { seen.add(it) }
        }
        assertTrue(seen.contains(CurrentMove.UP))
        assertTrue(seen.contains(CurrentMove.DOWN))
        assertTrue(seen.contains(CurrentMove.FLAT))
    }

    @Test
    fun formingCandleDoesNotChangeArrow() {
        val rows = fixture()
        val i = indexOf(rows, 28, 12, 50)
        val closed = rows.subList(0, i + 1).map { it.bar }
        val before = CurrentMove.computeFromRaw(closed, closed.last().timestampSec + 300)!!
        // kolejna świeca jeszcze trwa i mocno spada - nie może zmienić strzałki
        val forming = CurrentMove.Bar5m(closed.last().timestampSec + 300, closed.last().close, closed.last().close, 27000.0, 27000.0)
        val during = CurrentMove.computeFromRaw(closed + forming, forming.timestampSec + 60)!!
        assertEquals(before.status, during.status)
        assertEquals(before.barSec, during.barSec)
    }

    @Test
    fun syntheticTrendAndRange() {
        val t0 = 1798000200L - (1798000200L % 300L)
        val up = (0 until 40).map { k ->
            val o = 27000.0 + k * 12.0
            CurrentMove.Bar5m(t0 + k * 300L, o, o + 14.0, o - 3.0, o + 11.0)
        }
        assertEquals(CurrentMove.UP, CurrentMove.compute(up)!!.status)
        val down = (0 until 40).map { k ->
            val o = 28000.0 - k * 12.0
            CurrentMove.Bar5m(t0 + k * 300L, o, o + 3.0, o - 14.0, o - 11.0)
        }
        assertEquals(CurrentMove.DOWN, CurrentMove.compute(down)!!.status)
        val flat = (0 until 40).map { k ->
            val o = 28000.0 + (if (k % 2 == 0) 0.0 else 15.0)
            val c = 28000.0 + (if (k % 2 == 0) 15.0 else 0.0)
            CurrentMove.Bar5m(t0 + k * 300L, o, maxOf(o, c) + 4.0, minOf(o, c) - 4.0, c)
        }
        assertEquals(CurrentMove.FLAT, CurrentMove.compute(flat)!!.status)
        assertNull(CurrentMove.compute(flat.take(5)))
    }

    @Test
    fun breakoutFromRangeTurnsArrowUp() {
        val t0 = 1798000200L - (1798000200L % 300L)
        val bars = ArrayList<CurrentMove.Bar5m>()
        for (k in 0 until 36) {
            val o = 28000.0 + (if (k % 2 == 0) 0.0 else 15.0)
            val c = 28000.0 + (if (k % 2 == 0) 15.0 else 0.0)
            bars.add(CurrentMove.Bar5m(t0 + k * 300L, o, maxOf(o, c) + 4.0, minOf(o, c) - 4.0, c))
        }
        assertEquals(CurrentMove.FLAT, CurrentMove.compute(bars)!!.status)
        var t = bars.last().timestampSec
        for (c in listOf(28060.0, 28095.0, 28130.0)) {
            t += 300L
            val o = bars.last().close
            bars.add(CurrentMove.Bar5m(t, o, c + 3.0, o - 3.0, c))
        }
        assertEquals(CurrentMove.UP, CurrentMove.compute(bars)!!.status)
    }

    @Test
    fun oldRadarJsonWithoutMoveStillParses() {
        val json = "{\"updated_at\":\"2026-12-28T12:00:00+01:00\",\"market\":{\"price_pl\":\"27 985,8\"},\"trend\":{\"status\":\"SPADKOWY\",\"basis\":\"15m\",\"detail\":\"x\"},\"news\":[]}"
        val d = RadarData.parse(json)
        assertEquals("SPADKOWY", d.trendStatus)
        assertEquals("", d.moveNowStatus)
        val json2 = "{\"trend\":{\"status\":\"SPADKOWY\",\"move_now\":{\"status\":\"KONSOLIDACJA\",\"label\":\"teraz\"}},\"news\":[]}"
        assertEquals("KONSOLIDACJA", RadarData.parse(json2).moveNowStatus)
    }
}
