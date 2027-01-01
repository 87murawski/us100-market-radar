package pl.us100.marketradar

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class Version118NewsTest {
    private val now = Instant.now()
    private fun phone(i: Int, title: String, source: String = "FinancialJuice", at: Instant = now.plusSeconds(30)): NewsItem =
        SharedNewsScore.scorePhone(NewsItem(
            id = "live_$i", titlePl = title, summaryPl = "", category = "MAKRO", impact = 3,
            direction = "NEUTRALNY", sentimentPl = "NEUTRALNA", timePl = "", source = "Telefon · $source",
            url = "https://example.com/phone/$i", publishedAtMs = at.toEpochMilli(),
            titleOriginal = title, arrivedLate = false,
        ))

    private fun radar(updated: Instant = now, suppressed: List<String> = emptyList()): RadarData {
        val root = JSONObject(FIXTURE)
        // Zachowaj pierwotny wiek wiadomości z migawki, niezależnie od daty uruchomienia testu.
        val originalUpdate = java.time.OffsetDateTime.parse(root.getString("updated_at")).toInstant()
        val news = root.optJSONArray("news")
        if (news != null) {
            for (i in 0 until news.length()) {
                val item = news.getJSONObject(i)
                for (key in listOf("published_at", "pierwsza_publikacja")) {
                    val value = item.optString(key, "")
                    if (value.isNotBlank()) {
                        val t = java.time.OffsetDateTime.parse(value).toInstant()
                        item.put(key, now.minus(java.time.Duration.between(t, originalUpdate)).toString())
                    }
                }
            }
        }
        root.put("updated_at", updated.toString())
        root.put("suppressed_phone_news", org.json.JSONArray(suppressed))
        return RadarData.parse(root.toString())
    }

    @Test fun freshServerAndNewPhoneHeadlinesUseConsistentRatings() {
        val base = radar()
        val news = listOf(
            phone(0, "FinancialJuice: White House: tariff terms, applicable percentage thresholds to Haiti under section 213a of CBERA effective through Dec. 31, 2028", "FinancialJuice"),
            phone(1, "FinancialJuice: China finance ministry: will not apply 25% tariffs on Canadian sea cucumber, geoduck and other shellfish, some shrimp, prawns, pork and fish", "FinancialJuice"),
            phone(2, "FinancialJuice: China finance ministry: china to keep suspending 25% tariffs on Canadian lobster and crab", "FinancialJuice"),
            phone(3, "Chinese copper stocks surge as U.S. tariff decision lifts metal prices", "Investing.com Stocks"),
            phone(4, "Trump's Cuba strikes raise stakes for Rubio in 2028", "CNBC Top News"),
            phone(5, "Fed signals further interest rate hikes in the US to keep inflation under control", "FinancialJuice"),
            phone(6, "Trump imposes new 25% tariffs on Chinese goods", "CNBC Top News"),
            phone(7, "Trump suspends tariffs on Mexico", "FinancialJuice"),
        )
        val shown = base.withLiveAndSchedule(null, news, now.plusSeconds(60)).news
        val titles = shown.map { it.titleOriginal ?: it.titlePl }
        assertFalse(titles.any { it.contains("Haiti") || it.contains("Canadian") || it.contains("2028") })
        assertFalse(titles.any { it.contains("Chinese copper stocks") })
        assertEquals(1, titles.count { it.contains("copper") })
        assertEquals("NIEKORZYSTNA", shown.first { (it.titleOriginal ?: "").contains("copper") }.sentimentPl)
        assertEquals("NIEKORZYSTNA", shown.first { it.id == "live_5" }.sentimentPl)
        assertEquals("NIEKORZYSTNA", shown.first { it.id == "live_6" }.sentimentPl)
        assertEquals("KORZYSTNA", shown.first { it.id == "live_7" }.sentimentPl)
    }

    @Test fun freshServerDoesNotRestoreOlderPhoneHeadlines() {
        val old = listOf(
            phone(1, "Russian strike temporarily halts gas flows via Ukraine - Operator", at = now.minusSeconds(1200)),
            phone(2, "Kremlin: Russia's aim is not a short-term ceasefire, but a comprehensive settlement.", at = now.minusSeconds(1200)),
        )
        val shown = radar().withLiveAndSchedule(null, old, now).news
        assertTrue(shown.none { NewsTextTools.isPhoneItem(it) })
    }

    @Test fun staleServerStillAllowsCleanPhoneFallback() {
        val at = now.minusSeconds(1800)
        val base = radar(now.minusSeconds(3600), listOf("Nvidia signs new agreement with major cloud provider"))
        val news = listOf(
            phone(1, "White House: tariff terms, applicable percentage thresholds to Haiti under section 213a of CBERA effective through Dec. 31, 2028", at = at),
            phone(2, "China finance ministry: will not apply 25% tariffs on Canadian sea cucumber", at = at),
            phone(3, "Chinese copper stocks surge as U.S. tariff decision lifts metal prices", at = at),
            phone(4, "Nvidia signs new agreement with major cloud provider", at = at),
            phone(5, "Trump imposes new 25% tariffs on Chinese goods", at = at),
            phone(6, "Cybersecurity Stocks Climb After Google AI Code Theft Highlights Attack Risks", at = at),
        )
        val cached = DirectNewsClient.fromJson(DirectNewsClient.toJson(news))
        val shown = base.withLiveAndSchedule(null, cached, now).news
        val ids = shown.map { it.id }
        for (id in listOf("live_1", "live_2", "live_3", "live_4")) assertFalse(id, id in ids)
        assertTrue(ids.toString(), "live_5" in ids)
        assertEquals("NIEKORZYSTNA", shown.first { it.id == "live_5" }.sentimentPl)
        assertEquals(1, shown.count { (it.titleOriginal ?: "").contains("copper") })
    }

    @Test fun phoneOnlyCorrectionsRateNewsRelativeToUs100() {
        val copper = NewsEvents.correct(phone(1, "Chinese copper stocks surge as U.S. tariff decision lifts metal prices"))
        assertEquals("NIEKORZYSTNA", copper.sentimentPl)
        val cyber = NewsEvents.correct(phone(2, "Cybersecurity Stocks Climb After Google AI Code Theft Highlights Attack Risks"))
        assertEquals("NIEKORZYSTNA", cyber.sentimentPl)
        val appeal = NewsEvents.correct(phone(3, "US airlines urge Trump not to impose 10% tariffs on imports of Brazilian airplanes"))
        assertEquals("NEUTRALNA", appeal.sentimentPl)
        assertTrue(appeal.impact <= 2)
        val duplicates = NewsEvents.cleanup(listOf(
            copper,
            phone(4, "US suspends tariffs on copper"),
            phone(5, "Hindustan Copper shares surge 10% as Trump’s tariffs send copper prices soaring"),
        ))
        assertEquals(2, duplicates.size)
    }

    companion object {
        private val FIXTURE = "{\"schema\": 1, \"updated_at\": \"2026-12-31T07:45:02+01:00\", \"market\": {\"symbol\": \"NQ=F\", \"label\": \"US100 (NQ=F · CNBC · notowanie z 07:43, sprzed 2 min · nie XTB)\", \"price\": 27735.5, \"price_pl\": \"27 735,5\", \"prev_close\": 27795.5, \"change_pct\": -0.216, \"change_pl\": \"-0,22% · vs NQ=F na zamknięciu sesji USA\", \"market_open\": true, \"data_stale\": false, \"status\": \"OTWARTY\", \"last_trade_pl\": \"31.12.2026 07:43\", \"last_trade_ts\": 1798699380, \"day_high\": 27884.0, \"day_low\": 27730.75, \"data_ok\": true, \"note\": \"Cena kontraktu futures NQ=F z CNBC: notowanie z 07:43, sprzed 2 min; może różnić się od XTB. Tendencja i strzałka 'teraz' są liczone z NQ=F. Zmiana vs NQ=F na zamknięciu sesji USA: 27 795,50.\", \"live_qqq\": null, \"change_reference\": \"vs NQ=F na zamknięciu sesji USA\", \"delay_minutes\": 2, \"price_provider\": \"CNBC\", \"day_range_source\": \"NQ=F\", \"day_range_provider\": \"CNBC\", \"change_basis\": {\"symbol\": \"NQ=F\", \"price\": 27735.5, \"reference\": 27795.5}, \"futures_feed\": {\"problem\": \"cena NQ=F z Yahoo ma 40 min\", \"attempts\": [\"Yahoo 5m/2d: błąd ValueError\", \"Yahoo 15m/1d query2: błąd ValueError\", \"CNBC 1m: aktualne\", \"CNBC notowanie: aktualne\"], \"resolved_by\": \"CNBC @ND.1 1D\"}}, \"trend\": {\"status\": \"SPADKOWY\", \"basis\": \"Trend: NQ=F (notowanie z 07:43, sprzed 2 min) · 15m\", \"detail\": \"EMA20 < EMA50 · RSI 33\", \"ema5\": 27763.93, \"ema20\": 27789.93, \"ema50\": 27825.87, \"rsi14\": 33.1, \"atr14\": 32.03, \"ema_gap_atr\": -1.122, \"ema20_slope_1h\": -12.68, \"close_15m\": 27735.5, \"strength\": 5, \"confirmed\": true, \"edge_strong\": false, \"interval\": \"15m\", \"source\": \"NQ=F\", \"move_now\": {\"status\": \"SPADKOWY\", \"label\": \"teraz\", \"basis\": \"1m · ostatnie 25 min · NQ=F\", \"bar_ts\": 1798699380, \"range_high\": 27777.75, \"range_low\": 27730.75, \"source\": \"NQ=F\"}}, \"news\": [{\"id\": \"a683c9ab2bb056e2\", \"source\": \"Investing.com Economy\", \"url\": \"https://www.investing.com/news/economy-news/us-to-impose-15-tariff-on-refined-copper-imports-prices-spike-5108453\", \"title_original\": \"U.S. to impose 15% tariff on refined copper imports; prices spike\", \"published_at\": \"2026-12-31T04:59+01:00\", \"time_pl\": \"04:59\", \"title_pl\": \"USA nałożą 15% cło na import rafinowanej miedzi\", \"summary_pl\": \"Nowe cła importowe wprowadzają zmiany w kosztach surowców przemysłowych.\", \"category\": \"RYNEK\", \"impact\": 2, \"direction\": \"SPADKOWY\", \"ai\": \"gemini\", \"pierwsza_publikacja\": \"2026-12-31T04:21+00:00\", \"wplyw_spozniona\": true, \"wplyw\": 2, \"wplyw_pl\": \"niski\", \"wplyw_powod\": \"cła (spóźniona)\", \"sentiment_pl\": \"NIEKORZYSTNA\", \"server_verified\": true}, {\"id\": \"a698ef394ac85972\", \"source\": \"Google News Nasdaq / WSJ\", \"url\": \"https://news.google.com/rss/articles/CBMihwFBVV95cUxPelozd1BBOXhHZElqMEhzU09ld0JRTjFOZnNZeUVCS0lDYWRtTmFKN1pxMmMxR054Y3RRSTBLM1R6eUxYVmllakE1STQ1aUhoa3k1UVRUWVF2NE83SnZEQklWV1hoUkJtR1FGeFpEelpoQ19VelNYMVU2OEltbmFoYkxOZ090LUk?oc=5\", \"title_original\": \"Trump Is Considering New Strikes on Iran\", \"published_at\": \"2026-12-31T03:41+01:00\", \"time_pl\": \"03:41\", \"title_pl\": \"Trump rozważa nowe uderzenia na Iran\", \"summary_pl\": \"Groźba eskalacji geopolitycznej zwiększa napięcia na rynkach surowcowych i finansowych.\", \"category\": \"RYNEK\", \"impact\": 3, \"direction\": \"SPADKOWY\", \"ai\": \"gemini\", \"pierwsza_publikacja\": \"2026-12-31T04:31+00:00\", \"wplyw_spozniona\": true, \"wplyw\": 3, \"wplyw_pl\": \"średni\", \"wplyw_powod\": \"poważny atak wojskowy (spóźniona, agregator)\", \"sentiment_pl\": \"NIEKORZYSTNA\", \"server_verified\": true}, {\"id\": \"7ced932ddeb54976\", \"source\": \"Investing.com Stocks\", \"url\": \"https://www.investing.com/news/stock-market-news/us-airlines-urge-trump-not-to-impose-10-tariffs-on-imports-of-brazilian-airplanes-5108389\", \"title_original\": \"US airlines urge Trump not to impose 10% tariffs on imports of Brazilian airplanes\", \"published_at\": \"2026-12-31T01:30+01:00\", \"time_pl\": \"01:30\", \"title_pl\": \"Amerykańskie linie lotnicze apelują do Trumpa, by nie nakładał 10% ceł na import brazylijskich samolotów\", \"summary_pl\": \"Apel o zmianę ceł nie jest decyzją; kierunek dla US100 pozostaje niepewny.\", \"category\": \"MAKRO\", \"impact\": 2, \"direction\": \"NEUTRALNY\", \"ai\": \"gemini\", \"pierwsza_publikacja\": \"2026-12-31T00:41+00:00\", \"wplyw_spozniona\": false, \"wplyw\": 2, \"wplyw_pl\": \"niski\", \"wplyw_powod\": \"apel dotyczący ceł, bez decyzji\", \"sentiment_pl\": \"NEUTRALNA\", \"server_verified\": true}, {\"id\": \"1fd9ece26a499feb\", \"source\": \"FinancialJuice\", \"url\": \"https://www.financialjuice.com/News/9912307/Saudi-led-coalition-intercepted-ballistic-missile-launched-by-Yemens-Houthis-toward-Riyadh.aspx?xy=rss\", \"title_original\": \"Saudi-led coalition: intercepted ballistic missile launched by Yemen's Houthis toward Riyadh\", \"published_at\": \"2026-12-31T01:29+01:00\", \"time_pl\": \"01:29\", \"title_pl\": \"Koalicja pod wodzą Arabii Saudyjskiej przechwyciła pocisk balistyczny Houthi\", \"summary_pl\": \"Eskalacja konfliktu na Bliskim Wschodzie podnosi napięcia geopolityczne.\", \"category\": \"RYNEK\", \"impact\": 3, \"direction\": \"NEUTRALNY\", \"ai\": \"gemini\", \"pierwsza_publikacja\": \"2026-12-31T00:31+00:00\", \"wplyw_spozniona\": false, \"wplyw\": 3, \"wplyw_pl\": \"średni\", \"wplyw_powod\": \"geopolityka bez eskalacji\", \"sentiment_pl\": \"NEUTRALNA\", \"server_verified\": true}, {\"id\": \"e894565624cccc62\", \"source\": \"Google News Geopolitics / NAI500\", \"url\": \"https://news.google.com/rss/articles/CBMirwFBVV95cUxOdEFFRXM0TGt6NDNLaFJCNWhfdk10WFJoVFRkM1B1QXBtQzlXalF6QlhsOEEzS1lZSVZISS1tRExMYjZEZURDaFVWTmpaWk96NnhRUXM1MG94V3I2V05lWlUwWmRXR3BXUzBWdFNMYjc4NHNhcjBJd2VYVXprTHQyZkVxNzdMb1dZS29HQ1p0anVFU2dIb0tkQ0liWmQ2bHRrdmNsSFBLTTd2UGhENUtJ?oc=5\", \"title_original\": \"Cybersecurity Stocks Climb After Google AI Code Theft Highlights Attack Risks\", \"published_at\": \"2026-12-31T00:04+01:00\", \"time_pl\": \"00:04\", \"title_pl\": \"Akcje spółek cyberbezpieczeństwa rosną po kradzieży kodu w Google AI\", \"summary_pl\": \"Informacja o ryzyku w dużej spółce technologicznej jest niekorzystna dla US100, mimo wzrostu wąskiego sektora.\", \"category\": \"RYNEK\", \"impact\": 2, \"direction\": \"SPADKOWY\", \"ai\": \"gemini\", \"pierwsza_publikacja\": \"2026-12-30T23:08+00:00\", \"wplyw_spozniona\": false, \"sentiment_pl\": \"NIEKORZYSTNA\", \"wplyw\": 2, \"wplyw_pl\": \"niski\", \"wplyw_powod\": \"megaspółka / AI (agregator)\", \"server_verified\": true}, {\"id\": \"57d9c1163f6f51c1\", \"source\": \"FinancialJuice\", \"url\": \"https://www.financialjuice.com/News/9912222/Yemens-Houthis-demand-evacuation-of-commercial-tower-in-Riyadh-military-spokesperson-says-it-is-a-military-target.aspx?xy=rss\", \"title_original\": \"Yemen's Houthis demand evacuation of commercial tower in Riyadh: military spokesperson says it is a military target\", \"published_at\": \"2026-12-30T23:53+01:00\", \"time_pl\": \"30.12 23:53\", \"title_pl\": \"Huti w Jemenie żądają ewakuacji wieżowca komercyjnego w Riadzie\", \"summary_pl\": \"Groźby ataków w Arabii Saudyjskiej zwiększają ryzyko dla stabilności regionu.\", \"category\": \"RYNEK\", \"impact\": 3, \"direction\": \"NEUTRALNY\", \"ai\": \"gemini\", \"pierwsza_publikacja\": \"2026-12-30T22:55+00:00\", \"wplyw_spozniona\": false, \"wplyw\": 3, \"wplyw_pl\": \"średni\", \"wplyw_powod\": \"geopolityka bez eskalacji\", \"sentiment_pl\": \"NEUTRALNA\", \"server_verified\": true}], \"analysis\": {\"text_pl\": \"(07:45) NQ=F: 27 735,5 (-0,22% dziś), CNBC, notowanie z 07:43, sprzed 2 min, nie XTB; ostatnio -43 pkt w 30 min, -45 pkt w 60 min; zakres dnia 27 730,8 (07:30) do 27 884,0 (03:45) według NQ=F. Najbliższe poziomy w skali NQ=F: wsparcie 27 631,0 (lokalny dołek 15m z 30.12 20:30), opór 27 764,5 (lokalny dołek 15m z 00:15 / lokalny dołek 15m z 06:15). Tendencja 15m jest umiarkowanie spadkowa, ale bez wyraźnej przewagi sprzedających (RSI 33). Brak nowych ważnych wiadomości; dalej liczy się utrzymanie 27 631,0 lub wybicie 27 764,5.\", \"source\": \"fallback\", \"generated_at_pl\": \"07:45\", \"generated_at\": \"2026-12-31T06:45:02+00:00\", \"concrete\": true, \"analysis_version\": 8, \"facts_sig\": {\"price\": 27735.5, \"trend\": \"SPADKOWY\", \"move_now\": \"SPADKOWY\", \"price_symbol\": \"NQ=F\", \"headline_ids\": [], \"selected_news\": [\"\"], \"price_provider\": \"CNBC\"}, \"refresh_reason\": \"zmiana wybranej wiadomości\", \"verified_levels\": [27735.5, 27795.5, 27884.0, 27730.75, 27789.9, 27825.9, 27764.5, 27789.9, 27631.0]}, \"suppressed_phone_news\": [\"Anthropic Jumped 13% Before Joining the Nasdaq-100, Then Fell 4.2% on Day One\", \"White House: tariff terms, applicable percentage thresholds to Haiti under section 213a of CBERA effective through Dec. 31, 2028\", \"China finance ministry: will not apply 25% tariffs on Canadian sea cucumber, geoduck and other shellfish, some shrimp, prawns, pork and fish\", \"China finance ministry: china to keep suspending 25% tariffs on Canadian lobster and crab\", \"China finance ministry adjusts tariff measures on certain imported goods from Canada\", \"China commerce ministry: will continue waiving extra tariffs on select Canadian imports under anti-discrimination rules\", \"Vance and Rubio Are Navigating a 2028 Tightrope After U.S. Strike on Cuba\", \"ETF Movement Alert | CSOP 2x Long NVIDIA (07788) Drops Over 4% as Fed Minutes Turn Hawkish, Potentially Heightening Risk of Market Share Erosion for NVIDIA's Custom AI Chips\", \"Chinese copper stocks surge as U.S. tariff decision lifts metal prices\", \"Hindustan Copper shares surge 10%, Hindalco jumps 5% as Trump's tariffs send copper prices soaring\", \"Trump Tariffs Impact: Voltas, Blue Star Lead Losses As AC Stocks Fall After US Copper Tariff Order\", \"Hindustan Copper shares rally 10% as red metal prices soar after Trump slaps 15% tariff on refined copper\", \"Trump's Tariff Jolt: MCX Copper Price Futures Jump 6% As Trump Sets 15% Tariff On Refined Imports\", \"Copper Surges 8.1% After US Announces 15% Import Tariff\", \"Wednesday's Charts – The S&P 500 Slides Further Below Its Key Averages as the 30-Year Yield and Dollar Climb\", \"China extends tariff suspensions on Canadian farm, seafood goods through 2028\", \"Not Nvidia. Not AMD. This Is the AI Computing Stock I'm Eyeing in 2027.\", \"Trump's Cuba strikes raise stakes for Rubio in 2028\", \"Jim Cramer Just Called These 2 Artificial Intelligence (AI) Stocks \\\"Generational Companies.\\\" Nvidia Wasn't One of Them.\", \"The S&P 500 May Have Cooled Off in Recent Months, but One of Warren Buffett's Favorite Market Indicators Is Still Sending an Ominous Warning to Wall Street\", \"China finance ministry: will keep suspending 100% tariffs on Canadian rapeseed meal and peas from Jan 1, 2027 to Dec 31, 2028\", \"Nvidia vs. AMD: My Prediction Is That a \$5,000 Investment in This One Will Be Worth More by Year-End 2027\", \"Nvidia Stock Could Double Next Year. Here's Why I Still Wouldn't Buy It.\", \"Nvidia vs. SpaceX: Here's The Better Artificial Intelligence (AI) Stock to Buy With \$1,000 Right Now\", \"Should You Buy Nvidia Stock Before Jan. 5?\", \"Prediction: Trump's Attacks On Cuba Won't Crash the S&P 500. But They Could Give Rise to This 1 Big Risk.\"]}"
    }
}
