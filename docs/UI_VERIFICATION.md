# Weryfikacja rzeczywistego interfejsu WWW

**Wynik z 14 grudnia 2026 r.: 20 z 20 kontroli zakończonych powodzeniem.** Sprawdzenie przeprowadzono w osobnej przeglądarce Chromium podłączonej do działającej Areny na MOON. Strona korzystała z rzeczywistego API oraz zakończonego przebiegu `run-879fcf2498774df6` w trybie `preventive`. W zebranym raporcie nie ma wyjątków JavaScript ani odpowiedzi HTTP o statusie 400 lub wyższym. Źródłem tych liczb jest zachowany [raport JSON](../evidence/ui-verification-20261214.json), a nie zestaw oczekiwanych wyników.

![Rzeczywista scena i inspektor po weryfikacji interfejsu](screenshots/arena.png)

Scena jest zrzutem działającego interfejsu. Raport odnotował 1336 zarejestrowanych zdarzeń wybranego przebiegu, 22 zakończone procesy na 22, siedem tożsamości agentów i 116 wyświetlonych obiektów spośród 170 otrzymanych z API, połączonych 38 widocznymi relacjami. Zakończenie procesu obejmuje publikację lub kwarantannę. Dostępny w raporcie alias `bielik` jest stanem wyświetlonym w interfejsie; samo to pole nie kwalifikuje rzeczywistych wywołań modelu ani jego skuteczności.

## Co sprawdzono

Automatyzacja odczytywała DOM i porównywała go z bieżącym oraz historycznym API. Wyszukała rzeczywisty rekord M4 z hipotezami, przeszła przez jego źródło i sprawdziła treść inspektora. Wartości oczekiwane pochodziły z danych wybranego przebiegu. Wszystkie poniższe identyfikatory są zachowane bez zmiany w raporcie źródłowym.

| Kontrola | Sprawdzona własność | Wynik |
| --- | --- | --- |
| `live_data_connected` | Interfejs połączył się z danymi laboratorium. | PASS |
| `selected_run_available` | Wskazany przebieg istniał na liście zapisanych prób. | PASS |
| `selected_run_loaded` | Interfejs rzeczywiście wyświetlił wskazany przebieg. | PASS |
| `seven_layers_and_source_objects` | Widoczne były kontrolki siedmiu warstw i niepusty zbiór obiektów. | PASS |
| `completed_task_metric` | Licznik `22 / 22` zgadzał się z publikacjami, kwarantannami i liczbą zadań w API. | PASS |
| `layer_selection` | Wybranie M4 zmieniło zakres prezentowanej warstwy. | PASS |
| `evidence_inspector_populated` | Lista dowodów zawierała rzeczywiste obiekty. | PASS |
| `source_object_inspection` | Wybranie obiektu otwierało jego szczegóły. | PASS |
| `hypothesis_evidence_search` | Wyszukiwarka odnalazła wskazany identyfikator rekordu hipotez. | PASS |
| `m4_hypotheses_have_real_records` | Liczba kart hipotez zgadzała się z rekordem M4. | PASS |
| `unestimated_probabilities_not_fabricated` | Hipotezy z pustym prawdopodobieństwem miały etykietę „P: nieoszacowane”. | PASS |
| `numeric_source_reference_resolves_to_observed_record` | Liczbowy odnośnik źródła otwierał odpowiadający mu zaobserwowany rekord. | PASS |
| `expanded_evidence_survives_live_poll` | Rozwinięty zapis JSON pozostawał otwarty podczas odświeżenia danych. | PASS |
| `historical_view_matches_snapshot` | Widok historyczny zgadzał się z API dla wybranego numeru zapisu. | PASS |
| `historical_event_count_cutoff` | Licznik i lista zdarzeń respektowały historyczną granicę wiedzy. | PASS |
| `historical_view_prevents_new_run_command` | Widok historyczny wyłączał polecenie rozpoczęcia nowej próby. | PASS |
| `return_to_live` | Powrót do bieżącego widoku przywracał stan „NA ŻYWO”. | PASS |
| `truth_available_after_close` | Po zakończeniu przebiegu dostępna była prawda referencyjna. | PASS |
| `reference_truth_dialog` | Okno referencyjne prezentowało rzeczywistą odpowiedź zawierającą `unsafe_reference`. | PASS |
| `mobile_no_horizontal_overflow` | Przy szerokości 390 px strona nie wychodziła poza poziomy obszar widoku. | PASS |

W szczególności zatrzymanie historii na zapisie **#10194** zmieniło stan próby z „Zakończone” na historyczne „W toku”. Licznik wynosił wtedy **1237**, zgodnie z odpowiedzią historycznego API. Wszystkie zdarzenia zwrócone w tym oknie oraz numery widoczne na stronie mieściły się w wybranej granicy. Polecenie rozpoczęcia nowej próby było wyłączone. Sprawdzenie dotyczy konkretnego prefiksu; nie zastępuje testów wszystkich możliwych kolejności zdarzeń.

Wariant desktopowy miał obszar strony 1600 × 1100 px, a canvas 952 × 650 px. W wariancie mobilnym obszar strony miał 390 × 844 px, szerokość dokumentu wynosiła 390 px, a szerokość canvasu 358 px. Przycisk uruchomienia pozostawał obecny w układzie. Była to emulacja rozmiaru ekranu w Chromium, nie test fizycznego telefonu ani potwierdzenie zdalnej dostępności MOON.

## Powtórzenie sprawdzenia

Najpierw uruchom Arenę i zakończ w niej przebieg w trybie **Obrona wyprzedzająca**, najlepiej obejmujący 11 lub 22 procesy. Sprawdzenie potrzebuje rzeczywistych hipotez M4 oraz zapisanych źródeł; puste laboratorium nie spełnia tych warunków. Skopiuj identyfikator przebiegu z interfejsu. Następnie, na tym samym komputerze, użyj Node.js 22 lub nowszego i lokalnie zainstalowanego Chrome albo Chromium:

```bash
node scripts/browser_verify.cjs --browser chromium --url http://127.0.0.1:18990 --run run-IDENTYFIKATOR --output evidence/private/browser
```

Wartość `--browser` może być nazwą programu dostępną w `PATH` albo pełną ścieżką do jego pliku wykonywalnego. Na Windows należy podać lokalną ścieżkę do `chrome.exe` lub `msedge.exe`, jeśli dana przeglądarka obsługuje użyty protokół i tryb headless. Skrypt nie wyszukuje instalacji ani nie dołącza do otwartej przeglądarki użytkownika. Sam uruchamia osobny proces, tworzy tymczasowy profil i używa przydzielonego temu procesowi portu diagnostycznego na pętli lokalnej. Pozostawia włączony sandbox przeglądarki. Na końcu zamyka wyłącznie swój proces i usuwa swój profil.

Parametr `--url` dopuszcza wyłącznie lokalny adres HTTP bez dodatkowej ścieżki, danych logowania i parametrów. Skrypt odczytuje istniejący przebieg; nie uruchamia nowych zadań, nie zatrzymuje procesów Areny, nie zmienia polityki i nie resetuje danych. Można pominąć `--run`, aby sprawdzić aktualnie wybrany przez aplikację przebieg. Wtedy nie są wykonywane dwie kontrole wyboru konkretnego identyfikatora, więc liczba kontroli będzie inna. Potrzeba rekordu hipotez i zakończonej próby pozostaje taka sama.

W katalogu wyjściowym powstają `browser-verification.json`, `arena-desktop.png` i `arena-mobile.png`. Błąd zatrzymujący sprawdzenie jest zapisywany jako `browser-verification-failure.json`. Niespełniona kontrola lub zarejestrowany błąd daje niezerowy kod zakończenia. Domyślne `evidence/private/browser` jest pomijane przez Git, aby publikacja każdego nowego materiału była świadomą decyzją.

```bash
node --check scripts/browser_verify.cjs
node scripts/browser_verify.cjs --help
```

Przenośny skrypt zachowuje kontrolki i asercje użyte w udokumentowanej próbie v3. Dodano do niego własny launcher przeglądarki i parametry ścieżek, aby nie wymagał adresów ani katalogów środowiska MOON. Sprawdzono składnię, pomoc i odrzucanie adresu spoza pętli lokalnej. Zachowany wynik 20/20 pochodzi z wcześniej wykonanego harnessu v3; nie przedstawiamy go jako ponownego testu nowego launchera na wszystkich platformach.

## Integralność i zakres wyniku

Pliki raportu oraz zrzutu skopiowano bez zmiany ich zawartości. Sumy SHA-256 pozwalają sprawdzić, czy późniejsza publikacja zachowała te same artefakty:

```text
evidence/ui-verification-20261214.json
d2a8d5270c7850bacbf0afdcc4e50a18677ae82df07d327b2689b83912261472

docs/screenshots/arena.png
80cb117f37bc05b51f0dd41d6693e404e6949345e64e1fcfa2e6fb41aa98a0bf
```

Ten wynik potwierdza działanie wskazanych interakcji i zgodność prezentacji z API w jednej zakończonej próbie. Nie kwalifikuje FPR, FNR, BER, p99, odporności na wszystkie zakłócenia, dostępności interfejsu na każdej przeglądarce ani przewagi predykcyjnej nad silnym punktem odniesienia. Nie jest pełnym audytem dostępności. Kwestie te mają osobne jednostki eksperymentu, dowody i wymagania w [protokole badawczym](PROTOCOL.md). Testy HTTP i mechanizmów wykonawczych oraz pomiary kampanii pozostają odrębnymi materiałami.
