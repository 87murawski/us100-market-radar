package pl.us100.marketradar

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.time.Instant

class AfternoonNewsTest {
    private val now = Instant.parse("2026-12-31T11:30:00Z")

    private fun phone(i: Int, title: String): NewsItem = SharedNewsScore.scorePhone(
        NewsItem(
            id = "live_$i", titlePl = "Wiadomość po polsku $i", summaryPl = "", category = "RYNEK",
            impact = 3, direction = "NEUTRALNY", sentimentPl = "NEUTRALNA", timePl = "",
            source = "Telefon · FinancialJuice", url = "https://example.com/$i",
            publishedAtMs = now.toEpochMilli(), titleOriginal = title,
        )
    )

    @org.junit.Before
    @org.junit.After
    fun resetRemoteRules() {
        val field = SharedNewsScore::class.java.getDeclaredField("remote")
        field.isAccessible = true
        field.set(null, null)
        val cache = SharedNewsScore::class.java.getDeclaredField("cache")
        cache.isAccessible = true
        (cache.get(null) as MutableMap<*, *>).clear()
    }

    @Test fun remoteRulesCorrectPhoneLabels() {
        val remote = listOf(File("../../docs/news_scoring_rules.json"), File("../docs/news_scoring_rules.json"))
            .first { it.exists() }.readText()
        assertTrue(SharedNewsScore.installRules(remote))
        val cases = listOf(
            "World Stocks Fall as New US tariffs Loom, AI Rebound Fizzles" to "SPADKOWY",
            "Oil prices surge on Iran worries, stocks struggle at year-end" to "SPADKOWY",
            "Canada futures flat on New Year’s Eve, caps 11.4% annual gain" to "NEUTRALNY",
            "Wall Street Rallies to Close Shortened Week as AI Stocks Rebound Despite Nvidia Drag" to "WZROSTOWY",
        )
        cases.forEachIndexed { i, (title, expected) ->
            val n = NewsEvents.cleanup(listOf(phone(i, title))).single()
            assertEquals(title, expected, n.direction)
            val label = when (expected) {
                "SPADKOWY" -> "NIEKORZYSTNA"
                "WZROSTOWY" -> "KORZYSTNA"
                else -> "NEUTRALNA"
            }
            assertEquals(title, label, n.sentimentPl)
        }
    }

    @Test fun serverSuppressionHidesForeignAnnualRecap() {
        val canada = "Canada futures flat on New Year’s Eve, caps 11.4% annual gain"
        val keep = "U.S. Stock Futures Slip as Oil Jumps on Last Day of 2026"
        val remaining = NewsEvents.phoneCandidates(
            listOf(phone(1, canada), phone(2, keep)),
            "2026-12-31T10:00:00Z", now, listOf(canada))
        assertEquals(listOf(keep), remaining.map { it.titleOriginal })
    }
    @Test fun remoteRulesDistinguishContinuedClaims() {
        val remote = listOf(File("../../docs/news_scoring_rules.json"), File("../docs/news_scoring_rules.json"))
            .first { it.exists() }.readText()
        assertTrue(SharedNewsScore.installRules(remote))
        val continued = SharedNewsScore.parseMacro("US Continued Jobless Claims Actual 1.637M (Forecast 1.6545M, Previous 1.652M)")
        val initial = SharedNewsScore.parseMacro("US Initial Jobless Claims Actual 188k (Forecast 190k, Previous 181k)")
        assertEquals("Osoby nadal pobierające zasiłek dla bezrobotnych (USA)", continued?.label)
        assertEquals("Wnioski o zasiłek dla bezrobotnych (USA)", initial?.label)
    }
}
