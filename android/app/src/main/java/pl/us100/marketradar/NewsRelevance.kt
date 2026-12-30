package pl.us100.marketradar

import java.util.Locale

/**
 * Wersja 1.9: filtr istotności wiadomości dla US100 (ta sama logika co backend/news_filter.py).
 * Zostawia tylko wydarzenia, które realnie mogą poruszyć Nasdaq 100, i odrzuca porady, opinie, listy,
 * pytania, prognozy, pojedyncze spółki spoza czołówki oraz lokalne informacje z zagranicznych rynków.
 */
object NewsRelevance {
    const val MIN_SHOW_IMPACT = 3
    const val EMPTY_NEWS_PL = "Brak nowych ważnych wydarzeń dla US100."

    data class Result(
        val keep: Boolean,
        val impact: Int,
        val direction: String,
        val topic: String,
        val reason: String,
    )

    private fun rx(p: String) = Regex(p, RegexOption.IGNORE_CASE)

    private val ADVICE = rx(
        "(\\?\\s*$|^\\s*(should|is|are|will|can|could|did|do|does|why|how|what|where|which|would|want)\\b|" +
            "should (you|i|investors)|here'?s (why|how|what)|\\bprediction\\b|\\bforecast|\\boutlook|" +
            "stocks? to (buy|watch|own)|\\b\\d+ (\\w+ ){0,3}stocks\\b|stock picks?|top picks|picks (and|for)|price targets?|" +
            "history (says|shows|on)|motley fool|\\bzacks\\b|simply wall|analysts? (say|think|believe|see|expect)|" +
            "wall street pro|expects? \\d+%|could (double|surge|soar|rally|gain|be)|\\bin \\d+ years\\b|by (the end of )?20(2[7-9]|3\\d)|" +
            "what to know|what (it|this) means|things to (know|watch)|\\bscenarios?\\b|games out|op-ed|commentary|opinion:|" +
            "reasons (to|why)|better buy|\\ba buy\\b|investment opportunity|according to (wall street|history)|" +
            "week ahead|need to know|year in review|\\badvice\\b|\\bmy answer\\b|here.s the catch|would recommend|" +
            "\\bexplainer\\b|raises fresh|concerns$|what happens|what comes next|what to watch|\\bdividend|\\betfs?\\b.*\\b(buy|hedge)|" +
            "since (the )?dot-com|from (its )?peak|over (the past )?\\d+ months|this wall street|top market calls|" +
            "biggest (stock )?winner|stock winner|could boost|could change|redraw|real story behind|how one trader|" +
            "\\bper [A-Z]|warns? .{0,30}need|questions whether|what you should|" +
            "santa claus rally or|holiday hype|bull market faces|bull market under pressure|christmas rally shares|" +
            "made all its|while most investors slept|uncomfortable trait|pattern seen in|could another|experts see|" +
            "\\bwarning about\\b|\\$\\d+ billion warning|heading into 2027|in 2027|for 2027|2027 trades|next year|" +
            "key facts:|weekly recap|press digest|file photo|top stories this morning|morning business report|" +
            "analysis-|\\banalysis:|three things|what beijing|how has cuba responded|would china|polymarket|" +
            "why tech stocks were already|on the brink|shape the final trading week|raises fresh|what washington wants|" +
            "echoes of|strategist sees|jefferies says|mizuho|cramer|dan niles|kiyosaki|buffett)"
    )

    private val NON_EVENT = rx(
        "(santa claus|anxious|clippers|ballmer|potato|holiday retail|tax cuts|leverage|pasadena|economists|" +
            "\\b2027\\b|in focus|could back|speculate|retail traders|reshuffles|euv capacity|cargo thieves|deepseek|" +
            "own nvidia|watch export|hottest stock|covid-19 darling|accounting risk|file photo|press digest|key facts|" +
            "weekly recap|\\bgold\\b.{0,30}(fed|rate)|fed.{0,40}\\bgold\\b|forget |new worry|dominate|investors eye|minutes dominate|" +
            "recap|stabili[sz])"
    )

    private val FOREIGN_MARKET = rx(
        "(\\blocal stocks\\b|hong kong|indonesia|singapore stock market|gulf markets|mideast stocks|middle east stocks|" +
            "asian stocks|asia stocks|asian shares|asia shares|european shares|european markets|europe.s open|" +
            "\\bkospi\\b|\\bnifty\\b|\\bsensex\\b|\\bnikkei\\b|shanghai|taiwan index|philippines|manila|\\bdax\\b|\\bftse\\b|" +
            "japan.s|japanese stocks|china stocks|chinese stocks|india.s|indian stocks|\\bbse\\b|emerging-market stocks|" +
            "emerging market stocks|world shares|global stocks|global equity|south korea|\\basx\\b|tsx\\b)"
    )
    private val US_INDEX = rx(
        "(stock futures|equity futures|index futures|futures|nasdaq|s&p|\\bspx\\b|\\bdow\\b|wall street|u\\.?s\\.? stocks|us stocks|" +
            "american stocks|\\bqqq\\b|\\bspy\\b)"
    )
    private val US_FUTURES_MOVE = rx(
        "((stock|equity|index|nasdaq( 100)?|s&p( 500)?|dow( jones)?|u\\.?s\\.?) futures|futures|nasdaq( 100)?|s&p 500|dow jones|wall street|" +
            "u\\.?s\\.? stocks|us stocks|american stocks)\\b.{0,60}\\b(fall|falls|fell|drop|drops|slip|slips|dip|dips|slide|slid|sink|sank|plunge|" +
            "tumble|decline|lower|rise|rises|rose|gain|gains|jump|rally|rebound|higher|climb|falter|weigh)|" +
            "\\b(fall|falls|drop|drops|slip|slips|dip|dips|slide|sink|plunge|rise|rises|gain|gains|jump|rally)\\b.{0,40}(futures|nasdaq|s&p|wall street)"
    )
    private val FED = rx("(\\bfed\\b|federal reserve|\\bfomc\\b|\\bpowell\\b|\\bwarsh\\b|fed chair|rate (cut|hike)s?|interest rates?|fed minutes)")
    private val FED_DECISION = rx("(\\bfed (cuts|hikes|raises|lowers|holds)|fomc (decision|statement)|rate (cut|hike) (decision|announced)|emergency (rate|meeting)|basis points?|\\bbps\\b)")
    private val FOREIGN_CB = rx("(\\brbi\\b|\\becb\\b|bank of japan|\\bboj\\b|bank of england|people.s bank|pboc|reserve bank|japan.s inflation|yen)")
    private val FED_WORDS = rx("\\bfed\\b|federal reserve|fomc|powell|warsh")
    private val MACRO = rx(
        "(\\bcpi\\b|consumer price|\\bpce\\b|payrolls?|jobs report|nonfarm|unemployment rate|jobless claims|\\bgdp\\b|\\bpmi\\b|" +
            "retail sales|ism\\b|consumer confidence|inflation (data|report|gauge|reading)|core inflation)"
    )
    private val MACRO_SURPRISE = rx("(surprise|hotter|cooler|unexpected|shock|jumps?|soars?|plunges?|much (higher|lower) than)")
    private val MILITARY = rx(
        "\\bstrikes?\\b|\\bstruck\\b|military|missiles?|airstrikes?|invasion|invades?|\\bwar\\b|drone|" +
            "attack(s|ed)? (on|against)|\\battack on\\b|us attack|u\\.s\\. attack|strikes on"
    )
    private val GEO_MAJOR_PLACE = rx(
        "(\\bcuba|havana|iran|israel|taiwan|china|chinese|russia|ukraine|north korea|venezuela|saudi|houthi|middle east|" +
            "persian gulf|strait of hormuz|greenland|\\bu\\.?s\\.?\\b|\\bus\\b|trump|pentagon)"
    )
    private val GEO_REACTION = rx(
        "(accuses?|rejects?|responds?|response|condemns?|denounc\\w*|says military ready|airspace|closes? .{0,20}airspace|" +
            "skies over|sovereignty|international law|urges? peace|hold sway|killed|dies|soldiers|terrorist)"
    )
    private val MINOR_GEO = rx(
        "(study says|review details|shortcomings|weapons stocks|kills two|killed|dies|soldiers|airspace|skies over|" +
            "nuclear activities|atomic energy|hold sway|recap|suspicious trading|differences between|real estate|modest|taco|" +
            "bitcoin|btc\\b|polymarket|defence stocks|defense stocks|airline stocks)"
    )
    private val POLICY = rx(
        "(tariffs?|export (curbs?|controls?|restrictions?|bans?|bill)|chip (curbs?|export|ban|restrictions?|bill|war)|" +
            "\\bcurbs?\\b|trade war|trade deal|trade truce|sanctions?|export bill|chip bill|licenses? barred|blacklist)"
    )
    private val POLICY_STRONG = rx("become law|becomes law|takes? effect|impose|announc|new .{0,20}(curbs|tariffs|restrictions)|strict|loom|retaliat|trade war")
    private val OIL = rx("(\\boil\\b|crude|brent|\\bwti\\b|opec)")
    private val OIL_SHOCK = rx("(jump|jumps|surge|surges|spike|spikes|soar|soars|plunge|plunges|shock|skyrocket|tumble|crash|\\bup \\d|\\bdown \\d|\\d+%|\\$\\d+ a barrel)")
    private val MEGA = rx(
        "(\\bnvidia\\b|\\bnvda\\b|\\bapple\\b|\\baapl\\b|\\bmicrosoft\\b|\\bmsft\\b|\\balphabet\\b|\\bgoogle\\b|\\bamazon\\b|\\bmeta\\b|facebook|" +
            "\\btesla\\b|\\btsla\\b|\\bbroadcom\\b|\\bavgo\\b|\\bamd\\b|\\bmicron\\b|\\bnetflix\\b|\\bcostco\\b|\\bpalantir\\b|magnificent (seven|7)|megacaps?|mega-caps?|big tech)"
    )
    private val MEGA_EVENT = rx(
        "(earnings|results|guidance|outlook cut|revenue|profit|forecast cuts?|warns|warning|recall|antitrust|lawsuit|probe|investigation|" +
            "charges?|charged|export|ban|banned|restrict\\w*|tariffs?|deal|acquires?|acquisition|merger|layoffs?|cuts \\d|ceo|resigns?|steps down|" +
            "beats?|miss(es)?|shares|stock)"
    )
    private val MEGA_MINOR = rx("(rises 0\\.\\d%|falls 0\\.\\d%|up 0\\.\\d%|down 0\\.\\d%|\\(dec \\d|reshuffle|organization|euv|capacity)")
    private val SEMIS = rx("(semiconductors?|chip ?(makers?|stocks|shares)|chips?\\b|\\basml\\b|\\btsmc\\b|\\bintel\\b|chip sector|ai stocks|ai chip)")
    private val MOVE = rx(
        "(\\bfall|\\bfell|\\bdrop|slump|\\bsink|sank|plunge|tumble|\\bslide|slid|sliding|selloff|sell-off|sell off|lower|losses|rout\\b|crash|" +
            "rally|rallies|\\bsurge|\\bjump|\\bgains?\\b|\\brise|\\brose|record high|rebound|slip|dip|decline|soar|climb|weigh|hit|hits)"
    )
    private val PCT = rx("(\\d+(?:\\.\\d+)?)\\s?%")
    private val INDEX_PCT = rx(
        "(nasdaq( 100)?|s&p( 500)?|dow( jones)?|futures|stocks)\\b[^.;]{0,25}?(\\d+(?:\\.\\d+)?)\\s?%|" +
            "(\\d+(?:\\.\\d+)?)\\s?%[^.;]{0,15}?\\b(nasdaq|s&p|dow)"
    )
    private val COMPANY_SUBJECT = rx("^\\s*[a-z][\\w.&'-]+( [a-z][\\w.&'-]+)? (shares|stock)\\b")
    private val SIDE_ASSET = rx("^\\s*(gold|bitcoin|btc|crypto|dollar|oil|brent|crude|the dollar|ethereum)")
    private val BEAR = rx(
        "(\\bfall|\\bfell|\\bdrop|slump|\\bsink|sank|plunge|tumble|\\bslide|slid|sliding|selloff|sell-off|sell off|lower|losses|rout\\b|crash|" +
            "slip|slips|dip|dips|decline|falter|weigh|unsettle|jitters|worries|fears?\\b|tariffs?|curbs?\\b|restrictions?|hotter|hawkish|" +
            "strikes?\\b|struck|attacks?\\b|escalat|blockade|rattles?|saps?|sour)"
    )
    private val BULL = rx(
        "(rally|rallies|\\bsurge|\\bjump|\\bgains?\\b|\\brise|\\brose|rising|higher|record high|all-time high|\\bbeats?\\b|cool(s|ing)?\\b|dovish|" +
            "rate cuts?|cuts rates|rebound|bounce|climb|ceasefire|truce|deal reached|optimism|settle[sd]? higher)"
    )
    private val EQUITY_DOWN = rx("(futures|stocks|shares|nasdaq|s&p|dow|equit\\w*)\\b[^.;]{0,40}\\b(fall|fell|drop|slip|dip|slide|sink|plunge|tumble|decline|lower|falter|lose|losses)")
    private val EQUITY_UP = rx("(futures|stocks|shares|nasdaq|s&p|dow|equit\\w*)\\b[^.;]{0,40}\\b(rise|rose|gain|jump|rally|rebound|higher|climb|surge|soar)")

    // --- wersja 1.9: depesze (FinancialJuice) ---
    private val DATA_PRINT = rx("\\bactual\\b.{0,40}\\b(forecast|previous|prior)\\b|\\bactual\\b\\s*[-+]?\\d")
    private val US_MARK = rx("(^|\\b)(us|u\\.s\\.|united states|american)\\b|\\bfed\\b|federal reserve|fomc|powell|warsh")
    private val FOREIGN_ECON = rx(
        "(\\buk\\b|u\\.k\\.|britain|british|euro ?zone|euro area|\\beu\\b|german|germany|france|french|ital(y|ian)|spain|spanish|" +
            "japan|japanese|canada|canadian|australia|australian|china|chinese|swiss|switzerland|\\bsnb\\b|\\brbnz\\b|\\brba\\b|\\bboc\\b|" +
            "\\bboe\\b|\\becb\\b|\\bboj\\b|pboc|new zealand|sweden|norway|korea|india|brazil|mexico|turkey)"
    )
    private val MAJOR_US_PRINT = rx(
        "(\\bcpi\\b|consumer price|\\bpce\\b|payrolls?|nonfarm|non-farm|\\bnfp\\b|unemployment rate|jobless claims|initial claims|" +
            "\\bgdp\\b|retail sales|\\bism\\b|\\bpmi\\b|consumer confidence|consumer sentiment|jolts|durable goods|ppi\\b|producer price|" +
            "fomc|fed (rate )?decision|rate decision)"
    )
    private val FJ_PRODUCT = rx(
        "(interest rate probabil|implied volatil|correlation matrix|currency strength|fjelite|economic outlook -|" +
            "\\bauction\\b.*\\b(bond|note|bill|treasury|bund|gilt|jgb)|\\b(bond|note|bill|treasury)s? auction)"
    )
    private val DEESC = rx(
        "(want(s)? peace|peace talks|peace deal|peace agreement|peace plan|cease-?fire|\\btruce\\b|de-?escalat\\w*|" +
            "ready to talk|engage in talks|talks with (cuba|iran|china|russia|ukraine)|spoke with (cuba|iran|china|russia)|" +
            "talking to (cuban|iranian|chinese|russian)|negotiations? (will )?begin|tariff pause|pause[sd]? (on )?(the )?tariffs?|" +
            "suspend(s|ed)? (the )?tariffs?|tariffs? (paused|suspended|delayed)|trade truce|deal reached)"
    )
    private val DEESC_WEAK = rx("(urges? peace|calls? on|preserve international peace|no extraordinary)")
    private val PRESSER = rx("(press conference|news conference|news briefing|press briefing|to speak at|remarks at)")
    private val MAJOR_ACTOR = rx(
        "(trump|white house|\\bcuba|cuban|havana|rubio|pentagon|china|chinese|iran|russia|ukraine|israel|taiwan|" +
            "\\bfed\\b|federal reserve|powell|warsh|\\bu\\.?s\\.?\\b|\\bus\\b)"
    )

    fun stripWirePrefix(title: String): String =
        Regex("^\\s*financialjuice\\s*:\\s*", RegexOption.IGNORE_CASE).replace(title, "").trim()

    private fun stripSource(title: String): String {
        var t = title.trim()
        t = t.replace(Regex("\\s*\\|[^|]{0,60}$"), "")
        t = t.replace(Regex("\\s+[-–]\\s+[^-–]{2,60}$"), "")
        return t.trim()
    }

    private fun pcts(t: String): List<Double> = PCT.findAll(t).mapNotNull { it.groupValues[1].toDoubleOrNull() }.toList()

    private fun indexPct(t: String): Double {
        var best = 0.0
        for (m in INDEX_PCT.findAll(t)) {
            for (g in listOf(m.groupValues.getOrElse(5) { "" }, m.groupValues.getOrElse(6) { "" })) {
                g.toDoubleOrNull()?.let { if (it > best) best = it }
            }
        }
        return best
    }

    private val NOISE_111 = rx(
        "(fed bids for|\\bfed bids\\b|effective fed funds|secured overnight financing|\\bsofr\\b|" +
            "\\b(ceo|chief executive|cfo|director|insider|executive)\\b.{0,40}\\b(sold|sells|sale of|bought)\\b.{0,30}(stock|shares)|" +
            "sold \\$[\\d.,]+ (million|billion) of stock|" +
            "hasn.t used up its market risk|inflation dilemma|\\bi.m a cpa\\b|" +
            "crypto stocks|bitcoin drops|" +
            "space sector|rocket lab|intuitive machines|" +
            "stock market news for [a-z]{3} \\d|" +
            "\\((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\\.? \\d{1,2}\\)\\s*$|" +
            "equal-weight etf|healthcare stocks have history)"
    )
    private val GEO_KEEP_111 = rx(
        "(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|breaks? (off )?diplomatic|" +
            "constructive dialogue|open to .{0,20}dialogue|willing to .{0,30}dialogue|" +
            "more (us |u\\.s\\. |american )?strikes|not finished|phase one starts|" +
            "orders us diplomats|expel\\w* .{0,20}diplomats)"
    )
    private val GEO_POSITIVE_111 = rx("(constructive dialogue|dialogue with (the )?us|want(s)? peace|peace talks|cease-?fire|de-?escalat)")
    private val GEO_NEGATIVE_111 = rx("(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|more (us |u\\.s\\. |american )?strikes|not finished|phase one starts|orders us diplomats)")

    fun classify(title: String?): Result {
        val raw = Regex("\\s+").replace(stripSource(stripWirePrefix(title ?: "")), " ").trim()
        val t = raw.lowercase(Locale.US).replace("’", "'").replace("‘", "'").replace("wall street journal", "wsj")
        fun drop(reason: String, impact: Int = 1) = Result(false, impact, "NEUTRALNY", "", reason)
        if (t.length < 12) return drop("za krótki")
        // wersja 1.11: kluczowe depesze geopolityczne zawsze zostają
        if (GEO_KEEP_111.containsMatchIn(t) && rx("cuba|cuban|havana|iran|israel|taiwan|china|russia|ukraine|trump|u\\.?s\\.?").containsMatchIn(t)) {
            val dir = when {
                GEO_POSITIVE_111.containsMatchIn(t) && !GEO_NEGATIVE_111.containsMatchIn(t) -> "WZROSTOWY"
                GEO_NEGATIVE_111.containsMatchIn(t) -> "SPADKOWY"
                else -> "NEUTRALNY"
            }
            return Result(true, 4, dir, "geopolityka", "ważna depesza geopolityczna")
        }
        if (NOISE_111.containsMatchIn(t)) return drop("szum bez wpływu na US100")
        var adviceInput = raw.replace("’", "'")
        val dataPrint = DATA_PRINT.containsMatchIn(t)
        if (dataPrint) adviceInput = Regex("\\bforecast\\b", RegexOption.IGNORE_CASE).replace(adviceInput, "prognoza-odczytu")
        if (ADVICE.containsMatchIn(adviceInput) || NON_EVENT.containsMatchIn(t)) return drop("porada/opinia/prognoza/pytanie")

        if (FJ_PRODUCT.containsMatchIn(t)) return drop("wykres/aukcja/produkt bez wpływu na US100")
        val usMark = US_MARK.containsMatchIn(t)
        if (FOREIGN_ECON.containsMatchIn(t) && !usMark &&
            (dataPrint || MACRO.containsMatchIn(t) || rx("interest rate|rate (cut|hike)|inflation|retail sales|\bgdp\b|\bcpi\b|\bpmi\b").containsMatchIn(t))
        ) return drop("drobne dane makro spoza USA")
        if (dataPrint && !usMark) return drop("odczyt danych spoza USA")

        val usIndex = US_INDEX.containsMatchIn(t)
        val foreign = FOREIGN_MARKET.containsMatchIn(t)
        if (foreign && !usIndex) return drop("lokalny rynek zagraniczny")
        val oil = OIL.containsMatchIn(t)
        if (SIDE_ASSET.containsMatchIn(t) && !rx("stocks|futures|nasdaq|s&p|wall street|equit").containsMatchIn(t)) {
            if (!(oil && OIL_SHOCK.containsMatchIn(t) && !rx("stabil|edge|barely").containsMatchIn(t))) {
                return drop("złoto/krypto/waluty bez wpływu na US100")
            }
        }

        val fed = FED.containsMatchIn(t) && !(FOREIGN_CB.containsMatchIn(t) && !FED_WORDS.containsMatchIn(t))
        val macro = MACRO.containsMatchIn(t) && !FOREIGN_CB.containsMatchIn(t) && !rx("holiday retail|visa|mastercard").containsMatchIn(t)
        val geo = MILITARY.containsMatchIn(t) && GEO_MAJOR_PLACE.containsMatchIn(t)
        val policy = POLICY.containsMatchIn(t)
        val mega = MEGA.containsMatchIn(t)
        val semis = SEMIS.containsMatchIn(t)
        val move = MOVE.containsMatchIn(t)
        val companySubject = COMPANY_SUBJECT.containsMatchIn(raw)
        var futMove = US_FUTURES_MOVE.containsMatchIn(t) && usIndex && !companySubject
        if (companySubject && !rx("futures").containsMatchIn(t)) futMove = false
        val idxPct = if ((futMove || usIndex) && !companySubject) indexPct(t) else 0.0
        val bigPct = pcts(t).maxOrNull() ?: 0.0

        var impact = 0
        var topic = ""
        if (futMove) {
            impact = 3; topic = "kontrakty/indeksy USA"
            if (idxPct >= 2.0) impact = 5
            else if (idxPct >= 1.0 || geo || policy) impact = 4
        }
        if (geo) {
            if ((GEO_REACTION.containsMatchIn(t) || MINOR_GEO.containsMatchIn(t)) && !futMove) {
                if (impact == 0) return drop("reakcja dyplomatyczna lub poboczny temat bez wpływu na rynek")
            } else {
                var gi = if (rx("\\bu\\.?s\\.?\\b|\\bus\\b|trump|american").containsMatchIn(t) || futMove) 4 else 3
                if (rx("invasion|invades?|declares war|nuclear (strike|attack|war)").containsMatchIn(t)) gi = 5
                if ((SIDE_ASSET.containsMatchIn(t) || rx("\\boil\\b").containsMatchIn(t)) &&
                    !rx("stocks|nasdaq|s&p|wall street|equit").containsMatchIn(t)
                ) gi = minOf(gi, 3)
                if (gi > impact) { impact = gi; topic = "geopolityka" }
            }
        }
        if (policy) {
            var pi = 3
            if (POLICY_STRONG.containsMatchIn(t) || futMove || (semis && move)) pi = 4
            if (pi > impact) { impact = pi; topic = "cła/eksport" }
        }
        if (fed) {
            var fi = 3
            if (FED_DECISION.containsMatchIn(t)) fi = 5
            if (fi > impact) { impact = fi; topic = "Fed/stopy" }
        }
        if (macro) {
            var mi = 3
            if (MACRO_SURPRISE.containsMatchIn(t) || futMove) mi = 4
            if (mi > impact) { impact = mi; topic = "makro USA" }
        }
        if (oil && OIL_SHOCK.containsMatchIn(t) && !rx("stabil|edge|barely|little changed").containsMatchIn(t)) {
            val oi = if (bigPct >= 4 || rx("shock|soar|plunge|skyrocket").containsMatchIn(t)) 4 else 3
            if (oi > impact) { impact = oi; topic = "ropa" }
        }
        if (rx("military university|seeks nvidia|despite us export").containsMatchIn(t) && impact <= 4 && !futMove) {
            impact = if (impact != 0) minOf(impact, 3) else 0
        }
        if (mega && impact < 4) {
            if (!MEGA_MINOR.containsMatchIn(t) && (move || MEGA_EVENT.containsMatchIn(t))) {
                var mi = 3
                if (move && bigPct >= 3.0 && !rx("in 2026|year|month|week|from").containsMatchIn(t)) mi = 4
                if (mi > impact) { impact = mi; topic = "megaspółka" }
            }
        }
        if (semis && move && impact < 3 && !foreign) { impact = 3; topic = "półprzewodniki" }
        if (semis && move && (bigPct >= 3.0 || rx("crash|plunge|selloff|sell-off|rout").containsMatchIn(t)) && impact < 4) {
            impact = 4; topic = "półprzewodniki"
        }

        val deesc = DEESC.containsMatchIn(t) && MAJOR_ACTOR.containsMatchIn(t) && !DEESC_WEAK.containsMatchIn(t)
        if (deesc && impact < 4) {
            impact = if (rx("trump|\\bu\\.?s\\.?\\b|\\bus\\b|rubio|white house|cuba|iran|china|russia").containsMatchIn(t)) 4 else 3
            topic = "deeskalacja"
        }
        val presser = PRESSER.containsMatchIn(t) && MAJOR_ACTOR.containsMatchIn(t)
        if (presser && impact < 3) { impact = 3; topic = "zapowiedź/konferencja" }
        if (dataPrint && usMark && MAJOR_US_PRINT.containsMatchIn(t) && impact < 3) { impact = 3; topic = "makro USA" }
        if (usMark && MAJOR_US_PRINT.containsMatchIn(t) && !FOREIGN_ECON.containsMatchIn(t) && impact < 3 &&
            !rx("holiday retail").containsMatchIn(t)
        ) { impact = 3; topic = "makro USA" }
        val fedSpeech = rx("(powell|warsh|fed chair|fomc minutes|fed minutes)").containsMatchIn(t) &&
            rx("\\b(says|said|speech|speaks|remarks|minutes|testimony|warns|signals)\\b").containsMatchIn(t)
        if (fedSpeech && impact < 3) { impact = 3; topic = "Fed/stopy" }

        if (impact < MIN_SHOW_IMPACT) return drop("brak realnego wpływu na US100", maxOf(impact, 1))

        var down = EQUITY_DOWN.containsMatchIn(t)
        var up = EQUITY_UP.containsMatchIn(t)
        if (rx("(stocks|shares|futures|equities|markets)\\b.{0,30}under pressure").containsMatchIn(t)) {
            down = true
            up = false
        }
        var direction = when {
            down && !up -> "SPADKOWY"
            up && !down -> "WZROSTOWY"
            down && up -> "NEUTRALNY"
            else -> {
                val bear = BEAR.findAll(t).count()
                val bull = BULL.findAll(t).count()
                if (bear > bull) "SPADKOWY" else if (bull > bear) "WZROSTOWY" else "NEUTRALNY"
            }
        }
        // wersja 1.9: deeskalacja, pokój i wstrzymanie ceł są korzystne dla US100, chyba że indeksy wyraźnie spadają
        if (deesc && !down) direction = "WZROSTOWY"
        if (presser && !deesc && !down && !up) direction = "NEUTRALNY"
        return Result(true, minOf(impact, 5), direction, topic, "ok")
    }

    fun isRelevant(title: String?): Boolean = classify(title).keep

    fun categoryFor(c: Result): String = when {
        c.impact >= 4 -> "WAŻNE"
        c.topic == "Fed/stopy" || c.topic == "makro USA" || c.topic == "cła/eksport" -> "MAKRO"
        else -> "RYNEK"
    }

    private val STORIES = listOf(
        "megaspeed" to rx("megaspeed|singapore (charges|prosecutors)|chip scandal"),
        "cuba-press" to rx("(press conference|news conference|news briefing|press briefing).*(\\bcuba|havana)|(\\bcuba|havana).*(press conference|news conference|news briefing|press briefing)"),
        "cuba-diplomacy" to rx("(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|orders us diplomats)"),
        "cuba-dialogue" to rx("(constructive dialogue|dialogue with (the )?us)"),
        "cuba-escalation" to rx("(more (us |u\\.s\\. |american )?strikes|not finished|phase one starts)"),
        "cuba-peace" to rx("(\\bcuba|havana|cuban).*(" + DEESC.pattern.removePrefix("(").removeSuffix(")") + ")|(" + DEESC.pattern.removePrefix("(").removeSuffix(")") + ").*(\\bcuba|havana|cuban)"),
        "cuba" to rx("\\bcuba|havana"),
        "chipbill" to rx("chip (bill|curbs?|export)|export (curbs?|controls?|restrictions?|bill)|chips? export|ai chip"),
        "fedenemy" to rx("(fed|federal reserve).{0,40}enemy|enemy.{0,40}(fed|federal reserve)"),
    )

    fun storyKey(title: String?): String {
        val t = (title ?: "").lowercase(Locale.US).replace("’", "'")
        for ((k, r) in STORIES) if (r.containsMatchIn(t)) return k
        return ""
    }

    /** Jeden nagłówek na sprawę; zostaje ten o najwyższym wpływie, przy remisie wcześniejszy na liście. */
    fun collapseStories(items: List<NewsItem>): List<NewsItem> {
        val best = HashMap<String, Int>()
        items.forEachIndexed { i, n ->
            val k = storyKey(n.titleOriginal ?: n.titlePl)
            if (k.isEmpty()) return@forEachIndexed
            val cur = best[k]
            if (cur == null || n.impact > items[cur].impact) best[k] = i
        }
        return items.filterIndexed { i, n ->
            val k = storyKey(n.titleOriginal ?: n.titlePl)
            k.isEmpty() || best[k] == i
        }
    }

    /**
     * Filtr dla listy w aplikacji i na widżecie: usuwa nieistotne wiadomości (także z pamięci telefonu
     * i ze starszego radar.json), ustawia ocenę wpływu i kierunek według reguł.
     * Pozycje z telefonu mają oryginalny angielski tytuł; pozycje serwera też, a gdy go brak, oceniamy tytuł polski tylko pod kątem porad.
     */
    fun filterForDisplay(items: List<NewsItem>, collapse: Boolean = true): List<NewsItem> {
        val out = ArrayList<NewsItem>()
        // wersja 1.11: po zamknięciu sesji USA pomijamy poranne nagłówki o handlu przedsesyjnym (także z pamięci telefonu)
        val phase = LiveMarketClient.usSessionPhase(System.currentTimeMillis())
        val dropPremarket = phase == "post" || phase == "overnight" || phase == "closed_day"
        val premarketRx = Regex("pre-?market|premarket|pre-bell|before the bell|przedsesyjn|przed sesją", RegexOption.IGNORE_CASE)
        for (n in items) {
            val promo = n.titleOriginal ?: n.titlePl
            if (rx("\\bstructured\\s+(notes?|products?)\\b|\\bnotes?\\s+(offer\\w*|paying|pay|linked)\\b.{0,80}(return|yield|coupon|%)|\\bautocallable\\b").containsMatchIn(promo)) continue
            val countdown = Regex("^Za \\d+ min \\((\\d{2}):(\\d{2})\\):").find(n.titlePl)
            if (n.id.startsWith("cal_rem_") || countdown != null) {
                val published = n.publishedAtMs
                if (countdown != null && published != null) {
                    val pub = java.time.Instant.ofEpochMilli(published).atZone(MarketSchedule.WARSAW)
                    var event = pub.withHour(countdown.groupValues[1].toInt())
                        .withMinute(countdown.groupValues[2].toInt()).withSecond(0).withNano(0)
                    if (event.isBefore(pub.minusHours(12))) event = event.plusDays(1)
                    val remaining = java.time.Duration.between(java.time.Instant.now(), event.toInstant()).seconds
                    if (remaining <= 0) continue
                    val minutes = maxOf(1L, (remaining + 59) / 60)
                    out.add(n.copy(titlePl = n.titlePl.replaceFirst(Regex("^Za \\d+ min"), "Za " + minutes + " min")))
                    continue
                }
            }
            if (dropPremarket && (premarketRx.containsMatchIn(n.titleOriginal ?: "") || premarketRx.containsMatchIn(n.titlePl))) continue
            val orig = n.titleOriginal?.takeIf { it.isNotBlank() }
            val c = classify(orig ?: n.titlePl)
            if (n.serverVerified && !NewsTextTools.isPhoneItem(n)) {
                // v1.15: serwer już sprawdził ocenę, kierunek i podsumowanie.
                val title = NewsTextTools.fixMarketTranslation(orig, NewsTextTools.fixPolishStrike(orig, n.titlePl))
                out.add(n.copy(titlePl = title, sentimentPl = sentimentLabel(n.sentimentPl, n.direction)))
                continue
            }
            if (!c.keep) {
                // serwer mógł zapisać tylko polski tytuł; polskie porady też odrzucamy, ale nie odrzucamy polskiego newsa tylko dlatego, że reguły są angielskie
                if (orig == null && !isPolishAdvice(n.titlePl) && n.impact >= MIN_SHOW_IMPACT && !NewsTextTools.isPhoneItem(n)) {
                    out.add(n)
                }
                continue
            }
            val title = NewsTextTools.fixMarketTranslation(orig, NewsTextTools.fixPolishStrike(orig, n.titlePl))
            if (NewsTextTools.isPhoneItem(n)) {
                val scored = SharedNewsScore.scorePhone(n.copy(titlePl = title))
                out.add(scored.copy(category = categoryFor(c.copy(impact = scored.impact))))
                continue
            }
            // wersja 1.11: etykieta serwera zostaje, chyba że reguły telefonu są pewne (wyraźny ruch indeksów w tytule)
            val serverLabel = n.sentimentPl?.takeIf { it == "KORZYSTNA" || it == "NIEKORZYSTNA" || it == "NEUTRALNA" }
            val fromPhone = NewsTextTools.isPhoneItem(n)
            val confident = rx("(futures|stocks|shares|nasdaq|s&p|dow|equit\\w*)\\b[^.;]{0,40}\\b(fall|fell|drop|slip|dip|slide|sink|plunge|tumble|decline|lower|rise|rose|gain|jump|rally|rebound|higher)|under pressure|constructive dialogue|diplomatic ties").containsMatchIn((orig ?: n.titlePl).lowercase(Locale.US))
            val label = if (!fromPhone && serverLabel != null && !confident) serverLabel else sentimentLabel(null, c.direction)
            out.add(
                n.copy(
                    titlePl = title,
                    impact = c.impact,
                    direction = c.direction,
                    sentimentPl = label,
                    category = categoryFor(c),
                )
            )
        }
        return if (collapse) collapseStories(out) else out
    }

    private val PL_ADVICE = rx(
        "(czy (powinieneś|warto|kupować)|\\?\\s*$|historia (mówi|pokazuje)|akcje,? które|\\b\\d+ akcji|prognoz|powinieneś kupować|" +
            "pfizer|warto kupić|najlepsze akcje)"
    )

    fun isPolishAdvice(title: String): Boolean = PL_ADVICE.containsMatchIn(title)
}
