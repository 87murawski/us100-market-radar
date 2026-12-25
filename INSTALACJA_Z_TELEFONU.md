# US100 Market Radar – instalacja z telefonu (Android)

Ta instrukcja jest napisana dla osoby, która ma tylko telefon z Androidem (np. Xiaomi Mix Flip) i nie korzysta z komputera.
Całość jest darmowa i działa bez Grok Bota, więc po 11 stycznia nic się nie wyłączy.

Czas: około 30–40 minut. Najwygodniej otwierać strony GitHuba w Chrome z włączoną opcją **„Wersja na komputer”** (menu ⋮ w Chrome).

---

## Co dostajesz

- **Aplikację US100 Market Radar** z ciemnym wyglądem: cena US100 (NQ=F · nie XTB), tendencja **WZROSTOWY / SPADKOWY / KONSOLIDACJA**, najważniejsze informacje po polsku i analiza AI.
- **Widżet na ekran główny** w tym samym stylu.
- **Natychmiastowe powiadomienia push** (aplikacja ntfy) o ważnych newsach (wpływ 4/5 lub 5/5).
- **Podgląd WWW** pod adresem GitHub Pages, który możesz otworzyć w Chrome.

Dane odświeża darmowy „silnik” na GitHubie co około 10 minut w dni robocze.

---

## Krok 1. Konto GitHub

1. Wejdź na https://github.com i załóż darmowe konto (albo zaloguj się).
2. Zapamiętaj swój **login** – będzie w adresie strony z danymi.

## Krok 2. Klucz Gemini (Google AI Studio)

1. Wejdź na https://aistudio.google.com/apikey i zaloguj się tym samym kontem Google, na którym masz Gemini Pro.
2. Kliknij **Create API key** i skopiuj klucz. Zachowaj go tylko dla siebie.

Bez klucza system też działa, ale nagłówki zostają w oryginalnym języku (opis pod nimi jest po polsku), a ocena wpływu jest liczona prostymi regułami. Z kluczem newsy są tłumaczone na naturalny polski i oceniane przez AI.

## Krok 3. Temat powiadomień ntfy

1. Zainstaluj ze sklepu Google Play darmową aplikację **ntfy**.
2. Wymyśl własną, trudną do zgadnięcia nazwę tematu, np. `us100-radar-k7p2x9` (litery, cyfry, myślniki; bez polskich znaków). Kto zna nazwę tematu, może czytać Twoje powiadomienia, dlatego nie używaj prostych nazw typu „us100”.
3. W aplikacji ntfy kliknij **+**, wpisz tę nazwę i zasubskrybuj.

## Krok 4. Repozytorium z projektem

1. Rozpakuj plik `us100-market-radar.zip` w aplikacji **Pliki** (przytrzymaj plik → Rozpakuj).
2. Na GitHubie kliknij **+** → **New repository**.
   - Nazwa: `us100-market-radar`
   - Zaznacz **Public** (darmowe GitHub Pages działa dla publicznych repozytoriów).
   - Zaznacz **Add a README file** i kliknij **Create repository**.
3. Wgraj pliki projektu. Są dwa sposoby:

**Sposób A – przez przeglądarkę (bez dodatkowych aplikacji):**
   - W repozytorium kliknij **Add file** → **Upload files**.
   - Wgraj naraz pliki z jednego folderu, a potem powtórz dla kolejnych folderów. GitHub na telefonie nie zawsze zachowuje strukturę folderów, dlatego jeśli po wgraniu plik trafił do głównego folderu, otwórz go, kliknij ołówek i w polu nazwy dopisz ścieżkę, np. zmień `update_radar.py` na `backend/update_radar.py`.
   - Foldery, które muszą powstać: `backend/`, `docs/`, `android/` (z podfolderami) oraz `.github/workflows/`.
   - Pliki workflow muszą nazywać się dokładnie `.github/workflows/update-radar.yml` i `.github/workflows/build-apk.yml`.

**Sposób B – przez Termux (pewniejszy, zachowuje foldery):**
   1. Zainstaluj **Termux** (najlepiej z F-Droid).
   2. W GitHubie: zdjęcie profilu → **Settings** → **Developer settings** → **Personal access tokens** → **Tokens (classic)** → **Generate new token**, zaznacz **repo** i **workflow**, skopiuj token.
   3. W Termux wpisz po kolei (zamień LOGIN i TOKEN):
      ```
      termux-setup-storage
      pkg install git unzip -y
      cd ~/storage/downloads
      unzip us100-market-radar.zip -d ~/radar
      cd ~/radar/us100-market-radar
      git init -b main
      git add .
      git commit -m "US100 Market Radar"
      git remote add origin https://LOGIN:TOKEN@github.com/LOGIN/us100-market-radar.git
      git pull --rebase origin main
      git push -u origin main
      ```
   4. Jeśli git poprosi o nazwę i e-mail, wpisz:
      `git config --global user.name "LOGIN"` oraz `git config --global user.email "LOGIN@users.noreply.github.com"`, a potem ponów commit.

## Krok 5. Sekrety (klucz Gemini i temat ntfy)

W repozytorium: **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.

| Nazwa | Wartość |
|---|---|
| `GEMINI_API_KEY` | klucz z Google AI Studio |
| `NTFY_TOPIC` | Twoja nazwa tematu ntfy, np. `us100-radar-k7p2x9` |

Opcjonalnie w zakładce **Variables** możesz dodać `GEMINI_MODEL`, np. `gemini-2.5-flash`.

## Krok 6. GitHub Pages (adres z danymi)

1. **Settings** → **Pages**.
2. W sekcji **Build and deployment**: Source = **Deploy from a branch**, Branch = **main**, folder = **/docs**. Kliknij **Save**.
3. Po 1–2 minutach pojawi się adres: `https://LOGIN.github.io/us100-market-radar/`
4. Adres danych dla aplikacji to: `https://LOGIN.github.io/us100-market-radar/radar.json`

## Krok 7. Pierwsza aktualizacja danych

1. Zakładka **Actions**. Jeśli GitHub pyta, włącz workflow.
2. Po lewej wybierz **Aktualizacja US100 Market Radar** → **Run workflow** → **Run workflow**.
3. Po około 1–2 minutach odśwież stronę. Zielony znaczek oznacza sukces.
4. Otwórz `https://LOGIN.github.io/us100-market-radar/` – zobaczysz ciemny podgląd radaru. Plik `radar.json` może pojawić się na Pages z opóźnieniem do kilku minut.

Od tej pory aktualizacja uruchamia się sama co około 10 minut od poniedziałku do piątku.

## Krok 8. Zbudowanie i pobranie aplikacji (APK)

1. **Actions** → **Budowanie APK US100 Market Radar** → **Run workflow**. Jeśli zmieniałeś pliki w folderze `android/`, budowanie startuje samo.
2. Po około 3–5 minutach wejdź w repozytorium → **Releases** → **US100 Market Radar - najnowszy APK** i pobierz **US100-Market-Radar.apk**.
3. Otwórz pobrany plik. Android zapyta o zgodę na instalowanie aplikacji z tego źródła (Chrome / Pliki) – zezwól i kliknij **Zainstaluj**. Jeśli HyperOS pokaże ostrzeżenie, wybierz instalację mimo to (to Twoja własna aplikacja zbudowana z tego kodu).

## Krok 9. Połączenie aplikacji z danymi

1. Otwórz aplikację **US100 Market Radar**.
2. Pojawi się okno **Ustawienia** (później otworzysz je ikoną ⚙ w prawym górnym rogu).
3. Wklej adres: `https://LOGIN.github.io/us100-market-radar/radar.json`
4. Kliknij **Zapisz i odśwież**.

## Krok 10. Widżet na ekranie głównym

1. Przytrzymaj palec na pustym miejscu ekranu głównego → **Widżety**.
2. Znajdź **US100 Market Radar** i przeciągnij go na ekran.
3. Przytrzymaj widżet, aby zmienić jego rozmiar (w poziomie i w pionie). Najlepiej wygląda w rozmiarze około 4×4.
4. Dotknięcie **⟳** odświeża dane od razu. Dotknięcie widżetu otwiera aplikację z pełną listą informacji.

## Krok 11. Xiaomi Mix Flip / HyperOS – ważne ustawienia

HyperOS bardzo agresywnie usypia aplikacje w tle. Żeby widżet odświeżał się w tle, a powiadomienia ntfy przychodziły natychmiast, ustaw dla **obu** aplikacji: **US100 Market Radar** oraz **ntfy**:

1. **Autostart w tle**: Ustawienia → **Aplikacje** → **Uprawnienia** → **Autostart w tle** → włącz dla **US100 Market Radar** i **ntfy**.
2. **Oszczędzanie baterii**: przytrzymaj ikonę aplikacji → **Informacje o aplikacji** → **Oszczędzanie baterii** → wybierz **Bez ograniczeń** (dla obu aplikacji).
3. **Powiadomienia**: w informacjach o aplikacji **ntfy** włącz wszystkie powiadomienia i zezwól na wyświetlanie na ekranie blokady.
4. W widoku ostatnich aplikacji przytrzymaj kartę **ntfy** i wybierz kłódkę (zablokuj), żeby system jej nie zamykał.
5. Na zewnętrznym (małym) ekranie Mix Flip widżety mogą być ograniczone przez HyperOS – widżet najlepiej dodać na ekranie wewnętrznym. Jeśli go zmniejszysz, pokaże mniej informacji, ale nadal cenę i tendencję.

Nazwy menu mogą się minimalnie różnić zależnie od wersji HyperOS.

---

## Jak czytać radar

- **NA ŻYWO** (zielony) – kontrakty na Nasdaq 100 są handlowane. **ZAMKNIĘTY** (szary) – weekend, święto lub przerwa techniczna; pokazywana jest cena ostatniego zamknięcia.
- **US100 (NQ=F · nie XTB)** – cena kontraktu futures NQ=F z Yahoo Finance. Może się trochę różnić od ceny US100 na XTB.
- **TENDENCJA** – liczona ze świec 15-minutowych: EMA20, EMA50 i RSI14.
  - **WZROSTOWY** (zielony), **SPADKOWY** (czerwony), **KONSOLIDACJA** (żółty).
- **WAŻNE / RYNEK / MAKRO** – rodzaj informacji. **Wpływ: X/5** – jak mocno news może ruszyć US100.
- To nie są sygnały kupna ani sprzedaży i nie jest to rekomendacja inwestycyjna.

## Gdy coś nie działa

- **Aplikacja pokazuje „Ustaw adres radar.json”** – wpisz adres w ⚙ Ustawieniach.
- **„Serwer odpowiedział kodem 404”** – sprawdź, czy Pages jest włączone z folderem /docs i czy workflow aktualizacji zakończył się sukcesem.
- **Brak powiadomień** – sprawdź, czy sekret `NTFY_TOPIC` ma dokładnie tę samą nazwę co temat w aplikacji ntfy, i czy ustawienia HyperOS z kroku 11 są włączone.
- **Newsy po angielsku** – brakuje sekretu `GEMINI_API_KEY` albo darmowy limit Gemini został chwilowo wyczerpany. System wtedy działa w trybie zapasowym i sam wróci do AI.
- **Dane starsze niż godzina w dzień roboczy** – w zakładce Actions sprawdź, czy uruchomienia nie kończą się błędem. GitHub wyłącza harmonogram w repozytoriach bez aktywności przez 60 dni – wtedy wystarczy kliknąć **Run workflow**.
