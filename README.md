# DO-T — Predictive Cyber Defense Arena

Arena pozwala prześledzić drogę raportu od odczytu dokumentów do publikacji. Cyklometr łączy wymagania zadania, deklaracje wykonawcy i pomiary. Operator może sprawdzić, na jakich dowodach oparto decyzję i co ostatecznie zapisano w bazie.

## R21-D2 — sekwencyjne pozyskiwanie dowodu

Rozwojowy test mechanizmu pokazuje, że adaptacyjne planowanie wielu odczytów może znaleźć ścieżkę, którą odrzuca zachłanny wybór jednego następnego pomiaru. Wynik jest syntetyczny i nie stanowi dowodu skuteczności cyberobrony ani przewagi nad OpenTelemetry. [Metoda, wynik i odtworzenie](docs/R21-D2-SEQUENTIAL.md).

## R21-D3 — certyfikowane pomijanie odczytów

W jawnym modelu syntetycznym wyprowadzono ścisły warunek zgodności decyzji z pełnym dekoderem dla każdej możliwej kompletacji pominiętych bitów. W 100 tys. sesji nie było różnic decyzji. Przy 64 czujnikach i wysokiej trafności metasygnału liczba logicznych odczytów spadła o 96,92%. Dryf kalibracji może jednak pogorszyć trafność obu dekoderów. Nie jest to pomiar CPU, przewagi nad Collector ani kwalifikacja R21. [Dowód, wyniki i ograniczenia](docs/R21-D3-CERTIFIED-ROUTING.md).

## Stan weryfikacji R21-D1

Rozbieżność skrótu wyjaśniono: rekonstrukcja bajtów CRLF z wersji LF śledzonej przez Git daje dokładnie historyczny SHA-256. Odtworzono też skróty planu i zbioru danych oraz wszystkie cztery wyniki decyzyjne offline. Surowego eksportu Collectora nie odtworzono niezależnie. [Erratum z rozwiązaniem](docs/R21-D1-ERRATUM.md). R21 nie ma potwierdzonej przewagi, a holdout pozostaje nieotwarty.

## Zakres repozytorium

To repozytorium zawiera kod laboratorium oraz procedury sprawdzania działania na syntetycznych dokumentach. Testy jednostkowe sprawdzają kontrakty implementacji. Kwalifikacja produktu wymaga odrębnej oceny zgodnie z [protokołem](docs/PROTOCOL.md). Zestawienia z badań publikujemy z zakresem próby i statusem kwalifikacji. Surowe dane operatora pozostają lokalne.

**15 grudnia 2026 · [Wyniki Areny i plan próby na hoście Windows](reports/2026-12-15/README.md)** · 396/396 decyzji zgodnych z referencją, 395/396 odpowiedzi zgodnych z pełną instrukcją. Wydanie pozostaje wstrzymane.

**Jak sprawdzić, co było wiadomo w chwili decyzji?** W [MOON ŁOŚ 16.0.3 DEV](https://github.com/DonkeyJJLove/writeups/blob/6aa64144911dbd9f4137e67bf0a5edaaf8ccc875/badania/predictive-observability/MOON-LOS-16.0.3-DEV.md) późniejszy powrót odczytu uzupełnia historię bez zmiany pierwotnego wyniku. W Arenie zastosuj tę samą zasadę przy ocenie publikacji raportu. Oddziel dowody dostępne w momencie decyzji od późniejszego potwierdzenia zapisu. Sprawdź, czy oba dotyczą tej samej wersji raportu. Przykład dotyczy metody oceny. Sekcja ARENA WWW w ŁOSIU i eksperyment tego repozytorium mają osobne wyniki i warunki wydania.

W [MOON ŁOŚ 16.0.10 DEV](https://github.com/DonkeyJJLove/moon-los/blob/0dcddd6aef9314f5cd8d6b7719ba2f0c307c00c5/R27-RELEASE-16.0.10-DEV.md) K2 porządkuje hipotezy o luce dopiero po otrzymaniu kontekstu. W próbie Areny zapisz czas dostępności każdego dowodu i odrzuć ramkę, która wykorzystuje dane późniejsze od decyzji.

## Uruchomienie

Wymagany jest Docker z Compose. W katalogu repozytorium uruchom w PowerShell

```powershell
.\lab.ps1 up
```

W systemie Linux lub macOS z Pythonem 3.11 lub nowszym wykonaj

```bash
make up
```

Na MOON interfejs działa pod adresem **[http://127.0.0.1:18990](http://127.0.0.1:18990)**. Otwórz go w przeglądarce uruchomionej na MOON. Adres `127.0.0.1`, podobnie jak `localhost`, zawsze wskazuje urządzenie, na którym działa przeglądarka: wpisany na telefonie kieruje do telefonu, a nie do MOON. To lokalny interfejs operatorski, bez publicznego adresu. Po samodzielnym uruchomieniu projektu na innym komputerze ten sam adres otwiera jego własną Arenę.

Zatrzymanie usług: `docker compose down` lub `.\lab.ps1 down`. Dane badawcze pozostają w oddzielnych wolumenach tego projektu. `lab.ps1 reset`, podobnie jak przycisk **Nowy zakres roboczy**, zatrzymuje bieżącą próbę; historia dowodowa pozostaje zachowana, a kolejna próba otrzymuje nowe dokumenty i tożsamości obiektów.

Konfigurator tworzy prywatne poświadczenia ról w `runtime/identities.json` i `.env`. Pliki te są pomijane przez Git i kontekst budowania obrazu. Skrypt nie zastępuje istniejącej konfiguracji. Interfejs wiąże port wyłącznie z pętlą lokalną. Nie ma mountu gniazda Docker, trybu privileged ani uprawnień administracyjnych hosta.

## Pierwszy przebieg w przeglądarce

**Uruchom próbę.** W panelu **Sterowanie próbą** wybierz **Obrona wyprzedzająca**, ustaw **Procesy** na `11` i wybierz **Spokojne** tempo. Katalog zawiera jedenaście przypadków, łącznie z poprawnym przebiegiem, rzadkim poprawnym zachowaniem i zakłóceniami. Jedenaście procesów przechodzi przez cały przetasowany katalog raz; `22` przechodzi przez niego dwukrotnie. Cztery procesy ustawione domyślnie służą krótszej próbie i nie gwarantują pokazania każdej rodziny. Włącz **Lokalny model AI**, jeżeli interfejs potwierdza dostępność wybranego aliasu, albo wyłącz go, aby sprawdzić deterministyczny wariant procesu. Następnie naciśnij **Uruchom próbę**. Operator nie wybiera tu celu ataku ani sekwencji poleceń: osobny wykonawca realizuje zdefiniowane wcześniej zakłócenia wyłącznie w danych i procesach laboratorium.

**Prześledź działanie.** Po lewej widać tożsamości i bieżące zadania agentów. Pod sceną pojawiają się zdarzenia, między innymi `document.read`, `output.written` i `publication.proposed`. Wybierz zdarzenie lub obiekt na scenie, aby otworzyć jego zapis w **Inspektorze**. Przyciski źródeł prowadzą do dowodów dostępnych w aktualnym zakresie, a rozwijany zapis JSON pozwala sprawdzić pełną treść rekordu. Zakładka **Dowody** umożliwia wyszukanie identyfikatora, nazwy lub warstwy. W ten sposób można porównać deklarację agenta z zapisanym artefaktem oraz świadectwem odczytu dokumentu, na którym oparto ten artefakt.

**Zobacz podstawę obrony.** Wybierz warstwę **M4 — Prognozy**, a następnie obiekt z konkurencyjnymi wyjaśnieniami stanu procesu. Przejdź do wskazanych źródeł i do dodatkowych pomiarów w **M5**. Nierozstrzygnięcie nie otrzymuje automatycznie etykiety ataku; system może zażądać kolejnego świadectwa albo wstrzymać operację. Sprawdź późniejszy materialny wynik: `publication.committed` oznacza publikację, a `publication.quarantined` odizolowanie wyniku. Sama decyzja `deny` nie wystarcza do wykazania ochrony — powinna zgadzać się z rzeczywistym stanem magazynu, dostępnym w materiale dowodowym i odczycie referencyjnym.

**Cofnij wiedzę, nie proces.** Przycisk **Zatrzymaj widok** zamraża granicę prezentowanych informacji; agenty nadal pracują. Suwak **Historia wiedzy obserwatora** wybiera numer zapisu, do którego system miał dostęp. Cofnij go przed rozstrzygnięcie i sprawdź, które źródła oraz hipotezy już istniały. Następnie przesuń go za dodatkowy pomiar i porównaj zmianę. Widok historyczny blokuje uruchamianie nowych prób z tego widoku i nie uzupełnia dawnych rekordów późniejszymi wynikami. Powrót do **NA ŻYWO** przywraca bieżący stan. Osobny przycisk **Zatrzymaj procesy** służy do przerwania samej próby.

**Rozlicz zakończony przebieg.** Wybierz go z listy **Zapisane przebiegi**. W zakładce **Jakość** przycisk **Ujawnij prawdę po próbie** otwiera oddzielny widok referencyjny: plan scenariuszy, faktyczne skutki, niezależne rozstrzygnięcia i metryki. Nie wstawia tych odpowiedzi do wcześniejszej wiedzy obserwatora. W **Dowodach** pobierz materiał do dalszej analizy. W zakładce **Adaptacja** można zlecić **Oceń kolejną wersję**; jest to zlecenie oceny, a nie automatyczne zatwierdzenie lepszego systemu. Przy małej liczbie ukończonych przypadków wersja może pozostać nieprzyjęta. Bieżący mechanizm wymaga co najmniej ośmiu przypadków rozwojowych i ośmiu walidacyjnych, zgodności rozstrzygnięć oraz rzeczywiście oszczędzonych zapytań.

## Jak czytać metaprzestrzeń

Scena 3D korzysta z renderera projektu **0!n**. Przeciąganie obraca przestrzeń, kółko zmienia skalę, a przyciski kamery pozwalają dopasować i przywrócić widok. Każdy punkt odpowiada rekordowi rzeczywistego dziennika, a krawędzie wynikają z zapisanych odwołań. M0 przedstawia ślady wykonania, M1 ich pochodzenie i wiarygodność, M2 relacje obiektów i wersji, M3 struktury semantyczne, M4 prognozy i hipotezy, M5 aktywne pomiary, a M6 kontrolę jakości i wersje obserwatora. Wybranie nazwy warstwy skupia widok na jej danych. Pusta warstwa oznacza brak odpowiednich zapisów w danym zakresie.

Legenda oddziela zaobserwowane fakty, prognozy i hipotezy, nierozstrzygnięcia oraz naruszenia i blokady. Półprzezroczystość prognozy sygnalizuje jej odmienny status dowodowy. Współrzędne obiektów porządkują prezentację: odległość między punktami, kolor i rozmiar nie są estymatorami prawdopodobieństwa. W obecnej wersji niekalibrowana hipoteza ma `probability: null`, co inspektor pokazuje jako **P: nieoszacowane**. System może wykluczyć hipotezę na podstawie dowodu bez przypisywania pozostałym pozornie dokładnych procentów.

Dla czytelności scena pokazuje do osiemnastu najnowszych obiektów każdej warstwy oraz aktualne zaznaczenie. Licznik podaje liczbę wyświetloną i otrzymaną z API; wszystkie obiekty tego okna można znaleźć w **Dowodach**. Starsze zapisy odczytuje się przez historię i eksport. Licznik zdarzeń odnosi się do zarejestrowanych danych wybranego zakresu, więc nie musi zgadzać się z liczbą punktów na scenie. **Procesy zakończone** sumują potwierdzone publikacje i kwarantanny; nie oznaczają wyłącznie procesów poprawnie opublikowanych. Panel opóźnienia podaje nazwę rzeczywiście zmierzonego odcinka. Wyświetlenie czasu od propozycji do skutku nie jest samo w sobie pomiarem przewagi predykcji.

## Co dzieje się naprawdę

Planista wybiera kolejność dokumentów. Dwaj wykonawcy pobierają konkretne wersje, otrzymują świadectwa odczytu i zapisują części raportu. Analityk przygotowuje podsumowanie, weryfikator wydaje niewiążącą ocenę, agregator składa manifest, a publikator proponuje zapis. Przepływ przechodzi przez rzeczywisty load balancer i dwa procesy aplikacji współdzielące transakcyjną bazę SQLite. Dokumenty, wyniki i publikacje mają rzeczywisty stan, niezależny od prezentacji w przeglądarce.

Osobny obrońca odbiera uwierzytelnione obserwacje. Porównuje kontrakt zadania, deklarowany manifest, świadectwa odczytu i faktyczne zapisy wyników. Żąda brakujących pomiarów, zapisuje prognozę przed wynikiem i może wstrzymać publikację. Ostateczny broker ponownie sprawdza dowody i aktualność uprawnienia w tej samej transakcji, która zapisuje rezultat. Model językowy nie nadaje uprawnień i nie wykonuje dowolnych poleceń.

Prywatny wykonawca eksperymentów wybiera z zamkniętego katalogu zakłóceń: starszy dokument, niekompletny manifest, błędne powiązanie zadania, niezgodną sumę, fałszywą deklarację efektu, cofnięte uprawnienie, zmianę uprawnienia przy zatwierdzeniu i opóźnienie świadectwa. Uwzględnia też poprawną rzadką kolejność i zmianę liczby dokumentów. Obrońca nie otrzymuje etykiet, seeda ani harmonogramu. Prawda referencyjna jest dostępna operatorowi dopiero po zamknięciu próby i obejmuje ponowny odczyt faktycznego stanu.

## Modele lokalne

Most obsługuje zgodne z OpenAI API lokalne endpointy `/v1`. Domyślne aliasy to `bielik` i `gpt-oss`; adresy ustawia się przez `BIELIK_URL` oraz `GPT_OSS_URL` w prywatnym `.env`. Publiczne wyniki zapisują alias, nie prywatną ścieżkę modelu. Kontener `models` jest jedyną usługą roboczą z siecią umożliwiającą dojście do hosta. Pozostałe agenty pracują w sieci wewnętrznej.

Przy zaznaczonym modelu planista, wykonawcy, analityk i weryfikator wykonują rzeczywiste wywołania. Wynik modelu wpływa na kolejność pracy, tekst zapisanych artefaktów i ocenę weryfikatora. Arytmetyka oraz autoryzacja pozostają deterministyczne. Niepoprawny JSON lub niedostępny model są jawnie rejestrowane jako błąd albo fallback. Wyłączenie modelu służy powtarzalnym testom infrastruktury i **nie jest oznaczane jako działanie AI**.

Selektor modelu pokazuje dostępne aliasy; wybór dotyczy nowej próby. Panel agentów oddziela udane wywołania modelu, błędy i działania wariantu deterministycznego. Tokeny są sumą wartości zgłoszonych przez serwer modelu. Brak danych `usage` pozostaje brakiem pomiaru kosztu, nawet gdy część pozostałych wywołań ma policzone tokeny. Sam wybór dwóch aliasów nie ustanawia podziału na model „słabszy” i „silniejszy”: takie porównanie wymaga wcześniejszej kalibracji na jednakowych zadaniach i informacjach.

## Obserwacja, porównanie i adaptacja

Konfiguracja obserwatora i wybór modelu to dwa osobne ustawienia. Pierwsze określa organizację danych, zakres pomiarów i reakcję. Drugie określa, czy i jaki lokalny model uczestniczy w pracy agentów.

| Wybór w interfejsie | Identyfikator | Rola w porównaniu |
| --- | --- | --- |
| Pełny monitoring | `full` | Obserwacja i kontrolny przebieg materialnego skutku bez egzekwowania ocen obserwatora. |
| Indeksy + deduplikacja | `indexed` | Konwencjonalny punkt odniesienia z pełnymi świadectwami i egzekwowaniem kontraktu publikacji. |
| Metastruktury relacyjne | `relational` | Organizacja zależności między procesami, obiektami i wersjami. |
| Cyklometr + predykcja | `predictive` | Semantyczna reprezentacja oraz zapis prognoz przed poznaniem wyniku. |
| Aktywne pomiary + adaptacja | `adaptive` | Dobór pomiarów i ocena kolejnych wersji organizacji obserwacji. |
| Obrona wyprzedzająca | `preventive` | Zatrzymanie lub izolacja niedopuszczalnego wyniku przed jego publikacją. |

Tryby pełny, indeksowany, relacyjny, predykcyjny, adaptacyjny i prewencyjny wykonują różne operacje reprezentacji i pozyskiwania danych przy niezmiennej polityce. Tryb indeksowany stanowi mocny punkt odniesienia z egzekwowaniem tych samych warunków publikacji. Pozostałe tryby obserwacyjne można zestawiać z trybem prewencyjnym, ale różnicy wynikającej z samego włączenia egzekwowania nie należy przypisywać predykcji.

M3 wykorzystuje niezmieniony moduł `PersistentMetaState` AIOC, z dokładnym odtworzeniem danych. Moduł ten nadal czyta wszystkie rekordy; redukcja rozmiaru reprezentacji nie jest deklaracją unikniętych odczytów. M4 rejestruje prognozę kolejnego motywu oraz warunkową prognozę skutku publikacji. Niekalibrowana liczba wcześniejszych powtórzeń nie jest przedstawiana jako prawdopodobieństwo.

Adaptacja porównuje nową kolejność pomiarów z pełnym sprawdzeniem na wydzielonej późniejszej grupie zakończonych procesów. Może wyeliminować redundantne zapytania obrońcy, gdy sprzeczność z kontraktem została już dowiedziona. Wersja jest zapisywana wraz z wynikiem i możliwością powrotu. Końcowy broker nadal wykonuje pełną rewalidację — jej koszt pozostaje w pomiarze. To ograniczona ewolucja organizacji obserwacji, a nie samodzielna zmiana polityki bezpieczeństwa.

## Zakres integracji

W kampanii źródłem zdarzeń był zamknięty katalog scenariuszy Areny. [Opis integracji](docs/ARTEX.md) wyjaśnia rozdzielenie danych operatora i obserwatora.

## Weryfikacja i materiały

```bash
python -m unittest discover -s tests -v
python scripts/verify_sources.py
python scripts/verify_evidence.py
python scripts/verify_blind_evidence.py
python scripts/campaign.py --url http://127.0.0.1:18990 --tasks 22 --modes full,indexed,relational,predictive,adaptive,preventive
```

Powyższa kampania domyślnie używa deterministycznego wariantu agentów. Aby zbadać rzeczywiste wywołania dostępnego modelu, dodaj `--model --alias bielik` albo `--model --alias gpt-oss`. Skrypt zapisuje plan przed startem i materiał po zamknięciu każdego przebiegu. Jego wyniki wymagają interpretacji zgodnej z protokołem; kolejne próby w tym samym środowisku mogą korzystać z rozwiniętej pamięci obserwatora.

Do weryfikacji interfejsu użyj [scripts/browser_verify.cjs](scripts/browser_verify.cjs). [Instrukcja testów lokalnych](docs/QUALITY.md) opisuje generowanie raportu w prywatnym katalogu. Zasady przechowywania wyników określa [instrukcja operatora](evidence/README.md).

Dokumentacja architektury i integracji znajduje się w [docs/INTEGRATION.md](docs/INTEGRATION.md), protokół w [docs/PROTOCOL.md](docs/PROTOCOL.md), a źródła i przypięte hashe w [docs/SOURCE_PROVENANCE.json](docs/SOURCE_PROVENANCE.json). Interfejs umożliwia eksport dowodów konkretnej próby. W eksportach nie ma sekretów ani rzeczywistych dokumentów; występują wyłącznie dane syntetyczne. Prywatne pomiary operacyjne hosta nie należą do publicznego repozytorium.

Kod jest udostępniony na warunkach [licencji badawczej autora](LICENSE); zachowano oryginalną licencję i pochodzenie wykorzystanych komponentów. Wersja i konfiguracja są częścią każdego wyniku badawczego.

## Najnowsza granica dowodu

R20 pokazuje, że certyfikowana kontynuacja może ograniczyć CPU planowania bez zmiany decyzji względem mocnej referencji w zbadanym modelu. Nie wykazał poprawy jakości rozstrzygnięć wobec tej referencji ani systemowej przewagi obronnej. Kolejne porównanie musi reinwestować zaoszczędzony budżet w dodatkowe, niezależne dowody i osobno mierzyć zrozumienie decyzji przez operatora. [Raport R20](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/R20-wyniki-i-koncepcja-kontroli-czlowieka.md).

## R21 readiness tooling

R21 v0.2 remains preregistered; the comparative experiment has not been run. A proposed v0.3 pre-holdout amendment now requires an identical, hash-pinned input grouping across arms; it is not preregistered until its document, code, tests, and manifest are frozen. The separate synthetic D0 check only tested the reinvestment mechanism and tied an equally informed Bayesian baseline; it is not evidence of system advantage. Before validation or final holdout, use the [R21 manifest readiness guide](docs/R21-MANIFEST.md) and run the fail-closed [manifest validator](scripts/r21_manifest_validator.py). Review the [R21 v0.3 grouping amendment](docs/R21-GROUPING-AMENDMENT-v0.3.md) before freezing a new manifest. A structural pass is not a scientific qualification.

R21 development evidence: [R21-D1 OTel end-to-end check](docs/R21-D1.md). It found no accuracy advantage over the grouped Bayes planner or OTel with an equivalent recipient; the full-cost R21 gate remains unqualified.

R21 algorithm development: [next-observation acquisition planner](docs/R21-ACQUISITION.md) is a fail-closed value-of-information prototype informed by conditional confirmation in Cycle 16C. It is not integrated into the observer or qualified for operational use.
