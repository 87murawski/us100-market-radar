package pl.us100.marketradar

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.time.Instant

class RepublishedNews20270102Test {
    private val now = Instant.parse("2027-01-02T13:00:00Z")

    private fun phone(i: Int, title: String): NewsItem = SharedNewsScore.scorePhone(
        NewsItem(
            id = "live_$i", titlePl = "Wiadomość po polsku $i", summaryPl = "", category = "RYNEK",
            impact = 3, direction = "NEUTRALNY", sentimentPl = "NEUTRALNA", timePl = "",
            source = "Telefon · CNBC", url = "https://example.com/$i",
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

    @Test fun phoneHidesRepublishedNewsAndKeepsCorrectLabels() {
        val remote = listOf(File("../../docs/news_scoring_rules.json"), File("../docs/news_scoring_rules.json"))
            .first { it.exists() }.readText()
        assertTrue(SharedNewsScore.installRules(remote))
        val old = "Federal Reserve raises interest rates for the 1st time since 2023"
        val cases = listOf(
            "US Drops Its Biggest Non-Nuclear Bomb in Escalating Iran War" to "NIEKORZYSTNA",
            "US Launches Missile and Drone Strikes in Iran, Trump Says" to "NIEKORZYSTNA",
            "US military drops 'mother of all bombs' on IRGC-held Iranian island" to "NIEKORZYSTNA",
            "Wall Street Rallies to Close Shortened Week as AI Stocks Rebound Despite Nvidia Drag" to "KORZYSTNA",
            "Canada futures flat on New Year’s Eve, caps 11.4% annual gain" to "NEUTRALNA",
        )
        var blocked = listOf(old, old + " - ABC News", "Federal Reserve podnosi stopy procentowe po raz pierwszy od 2023 roku")
        val audit = System.getenv("RADAR_ANDROID_AUDIT")
        if (audit != null) {
            val radar = org.json.JSONObject(File(audit).readText()).getJSONObject("radar")
            val arr = radar.getJSONArray("suppressed_phone_news")
            blocked = (0 until arr.length()).map { arr.getString(it) }
        }
        val items = listOf(phone(0, old), phone(1, old + " - ABC News")) +
            cases.mapIndexed { i, c -> phone(10 + i, c.first) }
        for (serverTime in listOf(now.minusSeconds(60), now.minusSeconds(3600))) {
            val result = NewsEvents.phoneCandidates(items, serverTime.toString(), now, blocked)
            assertFalse(result.any { (it.titleOriginal ?: "").startsWith(old) })
            cases.forEach { (title, label) ->
                val alreadyHidden = blocked.any { NewsEvents.normalize(it) == NewsEvents.normalize(title) }
                val n = if (alreadyHidden) items.single { it.titleOriginal == title }
                        else result.single { it.titleOriginal == title }
                assertEquals(title, label, NewsEvents.cleanup(listOf(n)).single().sentimentPl)
            }
        }
    }
}
