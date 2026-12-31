package pl.us100.marketradar

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.time.Instant

class MiddayCleanupTest {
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
            "Cybersecurity stocks extend rally as Google, Anthropic incidents spark alarm" to "SPADKOWY",
            "Cybersecurity Stocks Climb After Google AI Code Theft Highlights Attack Risks" to "SPADKOWY",
            "CrowdStrike, Cyber Stocks Rally as Hacks Spread, Nvidia Slips: Stock Market Today" to "SPADKOWY",
            "Turkey expects US to start lifting sanctions, restrictions as Russian-made S-400s removed" to "NEUTRALNY",
            "Turkey says US must lift sanctions, restrictions after removal of S-400 systems" to "NEUTRALNY",
            "Stock Futures and Treasurys Weaken as Oil Prices Climb on Last Day of 2026" to "SPADKOWY",
            "U.S. Stock Futures Slip as Oil Jumps on Last Day of 2026" to "SPADKOWY",
            "Oil futures: Crude rebounds on report US considering strikes on Iran" to "SPADKOWY",
            "FTSE 100 beats Wall Street as London’s blue chips head for sixth successive annual gain" to "NEUTRALNY",
            "Copper Futures, Mining Stocks Surge On New Trump Tariff" to "SPADKOWY",
            "Wall Street Rallies to Close Shortened Week as AI Stocks Rebound Despite Nvidia Drag" to "WZROSTOWY",
            "Cybersecurity Stocks Run Following Google Cyber Attack" to "SPADKOWY",
            "Can Cybersecurity Stocks Repeat Their Scare Rally in 2027?" to "NEUTRALNY",
            "Hindustan Copper share price jumps nearly 10% after Trump imposes tariffs on copper imports; MCX copper futures surge 9%" to "SPADKOWY",
            "Google says attacker stole code of Gemini AI models in cyber breach" to "SPADKOWY",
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

    @Test fun serverSuppressionHidesPhoneForumAndDuplicate() {
        val forum = "\$SPDR S&P 500 ETF (SPY.US)\$ Please. Why do you just drop without ever rebounding. Seriously bro."
        val duplicate = "Turkey expects US to start lifting sanctions, restrictions as Russian-made S-400s removed"
        val keep = "U.S. Stock Futures Slip as Oil Jumps on Last Day of 2026"
        val items = listOf(phone(1, forum), phone(2, duplicate), phone(3, keep))
        val stale = "2026-12-31T10:00:00Z"
        val out = NewsEvents.phoneCandidates(items, stale, now, listOf(forum, duplicate))
        assertEquals(listOf(keep), out.map { it.titleOriginal })
    }
}
