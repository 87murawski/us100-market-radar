package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

class DirectNewsClientTest {
    @Test
    fun cubaStrikeIsHighImpactAndUnfavorable() {
        val s = DirectNewsClient.score("Stock Market Today: Dow Jones, S&P 500 Futures Fall After Trump Announces US Strike on Cuba")
        assertTrue(s.impact >= 4)
        assertEquals("SPADKOWY", s.direction)
        assertEquals("NIEKORZYSTNA", sentimentLabel(null, s.direction))
    }

    @Test
    fun evergreenAdviceIsDownranked() {
        val s = DirectNewsClient.score("If a Stock Market Crash Hits in 2027, These Healthcare Stocks Have History on Their Side")
        assertTrue(s.impact <= 2)
        assertEquals("NEUTRALNA", sentimentLabel(null, s.direction))
    }

    @Test
    fun parsesRssAndDropsOldItems() {
        val now = Instant.parse("2026-12-28T10:45:00Z")
        val xml = """
            <rss><channel>
            <item><title>Nasdaq 100 futures drop after US strikes Cuba</title><link>https://example.com/a</link><pubDate>Mon, 28 Dec 2026 10:20:00 GMT</pubDate></item>
            <item><title>Old Nasdaq futures story from last week here</title><link>https://example.com/b</link><pubDate>Mon, 21 Dec 2026 10:20:00 GMT</pubDate></item>
            <item><title>Holiday decor of a celebrity home tour</title><link>https://example.com/c</link><pubDate>Mon, 28 Dec 2026 10:30:00 GMT</pubDate></item>
            </channel></rss>
        """.trimIndent()
        val items = DirectNewsClient.parseRss("Test", xml, now.minusSeconds(20 * 3600), now)
        assertEquals(1, items.size)
        assertEquals("Nasdaq 100 futures drop after US strikes Cuba", items[0].title)
    }

    @Test
    fun mergeDedupesAndSortsNewestFirst() {
        val server = listOf(
            NewsItem("s1", "Starsza wiadomość", "", "RYNEK", 3, "NEUTRALNY", "NEUTRALNA", "08:00", "CNBC", "https://a.com/1", 1000L, "Nasdaq 100 futures drop after US strikes Cuba"),
        )
        val direct = listOf(
            NewsItem("live_1", "Duplikat", "", "RYNEK", 3, "NEUTRALNY", "NEUTRALNA", "08:00", "Telefon", "https://b.com/x", 1500L, "Nasdaq 100 futures drop after US strikes Cuba"),
            NewsItem("live_2", "Nowa wiadomość", "", "WAŻNE", 5, "SPADKOWY", "NIEKORZYSTNA", "10:20", "Telefon", "https://b.com/y", 5000L, "Nvidia shares fall 3% premarket after Singapore charges former customer Megaspeed"),
        )
        val merged = RadarData.mergeNews(server, direct)
        assertEquals(listOf("live_2", "s1"), merged.map { it.id })
    }

    @Test
    fun financialJuiceIsAFeedAndPrefixIsStripped() {
        assertTrue(DirectNewsClient.FEEDS.any { it.first == "FinancialJuice" && it.second == "https://www.financialjuice.com/feed.ashx?xy=rss" })
        assertEquals(8, DirectNewsClient.FEEDS.size)
        val now = Instant.parse("2026-12-28T13:40:00Z")
        val xml = """
            <rss><channel>
            <item><title>FinancialJuice: Trump: Cubans told Rubio they want peace - Fox News.</title><link>https://www.financialjuice.com/News/1</link><pubDate>Mon, 28 Dec 2026 13:09:19 GMT</pubDate></item>
            </channel></rss>
        """.trimIndent()
        val items = DirectNewsClient.parseRss("FinancialJuice", xml, now.minusSeconds(20 * 3600), now)
        assertEquals(1, items.size)
        assertEquals("Trump: Cubans told Rubio they want peace - Fox News.", items[0].title)
        assertEquals("FinancialJuice", items[0].source)
    }
}
