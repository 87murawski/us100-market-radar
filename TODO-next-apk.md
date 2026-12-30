# Do następnej wersji APK

- android/app/src/main/java/pl/us100/marketradar/LiveMarketClient.kt: przed sesją i po sesji USA telefon przypisuje changeReference = MarketSchedule.NDX_CHANGE_REF ("vs zamknięcie ^NDX"), choć zmiana procentowa jest liczona z QQQ. Zmienić ten opis na "zmiana QQQ vs zamknięcie QQQ", zgodnie z backendem. Cena ^NDX w trakcie sesji może pozostać z opisem ^NDX. Dane pobrane z serwera aplikacja wyświetla już z poprawnym opisem.
