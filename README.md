# US100 Market Radar

Darmowa aplikacja Android + widżet na ekran główny + backend w chmurze dla osoby handlującej US100 na XTB (czas polski, język polski).

**Instrukcja krok po kroku z telefonu:** [INSTALACJA_Z_TELEFONU.md](INSTALACJA_Z_TELEFONU.md)

## Jak to działa

1. **GitHub Actions** (`.github/workflows/update-radar.yml`) co ok. 10 minut (pon.–pt.) uruchamia `backend/update_radar.py`.
2. Skrypt pobiera **NQ=F** (kontrakt futures na Nasdaq 100, **nie cena XTB**) – świece 15m i dzienne – i liczy tendencję: EMA20, EMA50, RSI14, ATR14 → **WZROSTOWY / SPADKOWY / KONSOLIDACJA**.
3. Pobiera newsy z darmowych kanałów RSS (Investing.com, CNBC, MarketWatch, Yahoo Finance, Google News, Federal Reserve), usuwa duplikaty i odsiewa clickbait.
4. **Google AI Studio (Gemini)** tłumaczy nagłówki na polski, nadaje kategorię (WAŻNE / RYNEK / MAKRO), wpływ 1–5, kierunek i pisze 2-zdaniową **ANALIZĘ AI**. Bez klucza lub przy błędzie działa tryb zapasowy na regułach – feed nigdy się nie psuje.
5. Wynik trafia do `docs/radar.json` i `docs/index.html`, publikowanych przez **GitHub Pages**.
6. Nowe newsy z wpływem ≥ 4/5 wysyłają push przez **ntfy.sh** (temat w sekrecie `NTFY_TOPIC`). Pierwsze uruchomienie nie wysyła starych newsów.
7. Aplikacja i widżet (Kotlin, Jetpack Compose, Jetpack Glance, WorkManager) pobierają `radar.json`. Adres wpisuje się w Ustawieniach aplikacji (⚙).
8. APK buduje `.github/workflows/build-apk.yml` i publikuje jako `US100-Market-Radar.apk` w wydaniu `latest-apk`.

## Struktura

```
backend/update_radar.py      silnik danych, newsów, AI i push
backend/requirements.txt
docs/radar.json              dane dla aplikacji i widżetu
docs/index.html              podgląd WWW w stylu widżetu
docs/seen_ids.json           pamięć wysłanych powiadomień
android/                     projekt aplikacji i widżetu
.github/workflows/           automatyczne aktualizacje i budowanie APK
```

## Sekrety i zmienne

| Nazwa | Typ | Opis |
|---|---|---|
| `GEMINI_API_KEY` | secret | darmowy klucz Google AI Studio (opcjonalny) |
| `NTFY_TOPIC` | secret | nazwa tematu ntfy (opcjonalna) |
| `GEMINI_MODEL` | variable | np. `gemini-2.5-flash` (opcjonalna) |

## Uruchomienie lokalne

```
pip install -r backend/requirements.txt
python backend/update_radar.py
```

Budowanie APK: `cd android && ./gradlew assembleDebug` (JDK 17, Android SDK 35).

Uwaga: cena NQ=F może różnić się od ceny US100 na XTB. Treści nie są rekomendacją inwestycyjną.
