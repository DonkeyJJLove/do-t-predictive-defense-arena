# DO-T — Predictive Cyber Defense Arena

Lokalne laboratorium działających agentów, metastruktur logów i egzekwowanej obrony. Operator ogląda faktyczne odczyty dokumentów, zapisane artefakty, prognozy, pozyskiwanie dowodów i atomowe zatwierdzanie publikacji w interaktywnej przestrzeni M0–M6.

[Raport jakości i instrukcja testów V3.2](docs/QUALITY.md) prowadzą od wybranego przypadku do decyzji, potwierdzenia zapisu w SQLite i kontroli dziennika. W działającej Arenie raport otwiera się pod adresem [/#quality](http://127.0.0.1:18990/#quality).

**Status: eksperymentalna wersja badawcza.** Wyniki oraz zakres kwalifikacji są w [evidence/README.md](evidence/README.md). Działające kontenery i poprawny wynik skończonej próby nie oznaczają dowodu uniwersalnej przewagi nad silniejszym modelem ani rozpoznania autorstwa obcego AI.

**Zakres potwierdzonego wyniku:** zamknięty emulator wprowadzał syntetyczne zakłócenia do rzeczywistych procesów laboratorium; obserwator i kontrola przy zatwierdzeniu zatrzymywały niedopuszczalne publikacje. **Eksperyment z ARTEX jako źródłem działań: `NOT_EXECUTED`.** Sprawdzenie dostępności ARTEX nie obejmowało przydzielenia mu zadania. Materiał nie potwierdza wykrywania działań ARTEX w logach. [Stan integracji](docs/ARTEX.md).

**Dodana ślepa próba logów z tłem dała wynik negatywny dla samodzielnej oceny Bielika.** Model wykonał 24 odrębne wywołania na zamrożonych oknach zapisanych logów, bez etykiet, harmonogramu zakłóceń, wcześniejszych werdyktów ani późniejszych skutków. Wykrył 2 z 8 okien z widoczną sprzecznością, wydał 21 zgód bez wymaganego kompletu dowodów, a jedną kolejną zgodę unieważniono z powodu błędnego odwołania. Nie zgłosił alertów na 12 poprawnych oknach kontrolnych. Poziomy 0 i 10 dodatkowych zwykłych zdarzeń dały po 1 wykryciu na 4 widoczne sprzeczności. Okna są wariantami 12 zapisanych procesów; wskazany jest zwykły proces podlegający ocenie. To kontrolowany replay, bez aktywnego ARTEX i bez dowodu przypisania sprawstwa AI. [Protokół](docs/BLIND_LOG_TRIAL.md), [wynik i dane](evidence/blind-log-trial-20261214-summary.json).

![Rzeczywisty widok Areny na MOON: metawarstwy, własne agenty, historia wiedzy i inspektor dowodów](docs/screenshots/arena.png)

Zrzut pochodzi z działającej przeglądarki na MOON, po zakończeniu rzeczywistej próby 22 procesów. Scena i liczniki wynikają z zapisów tego przebiegu. [Protokół weryfikacji interfejsu](docs/UI_VERIFICATION.md) zawiera wynik 20 z 20 kontroli, surowy raport i sposób powtórzenia sprawdzenia.

## Uruchomienie

Wymagany jest działający Docker z Compose. W PowerShell, w katalogu repozytorium:

```powershell
.\lab.ps1 up
```

W Linux/macOS z Pythonem 3.11 lub nowszym:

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

## ARTEX i granice eksperymentu

Środowisko ARTEX zostało sprawdzone lokalnie. Bieżące laboratorium korzysta z osobnego emulatora stałych zakłóceń, ponieważ nie potwierdzono izolowanego kontraktu scenariuszy spełniającego wymagania ślepej próby. Nie uruchamia autonomii ofensywnej ARTEX. Nie wykonuje rozpoznawania podatności, exploitów, obchodzenia zabezpieczeń ani działań na dowolnych adresach. Zgodność z formatem adaptera opisuje [docs/ARTEX.md](docs/ARTEX.md).

## Weryfikacja i materiały

```bash
python -m unittest discover -s tests -v
python scripts/verify_sources.py
python scripts/verify_evidence.py
python scripts/verify_blind_evidence.py
python scripts/campaign.py --url http://127.0.0.1:18990 --tasks 22 --modes full,indexed,relational,predictive,adaptive,preventive
```

Powyższa kampania domyślnie używa deterministycznego wariantu agentów. Aby zbadać rzeczywiste wywołania dostępnego modelu, dodaj `--model --alias bielik` albo `--model --alias gpt-oss`. Skrypt zapisuje plan przed startem i materiał po zamknięciu każdego przebiegu. Jego wyniki wymagają interpretacji zgodnej z protokołem; kolejne próby w tym samym środowisku mogą korzystać z rozwiniętej pamięci obserwatora.

Interfejs został sprawdzony w rzeczywistej przeglądarce na MOON: **20/20 kontroli**, bez zarejestrowanych błędów JavaScript i odpowiedzi HTTP ≥ 400. Obejmowały one zgodność licznika procesów z API, siedem warstw, inspekcję hipotez i źródeł, historyczną granicę wiedzy, prawdę po zakończeniu oraz widok mobilny o szerokości 390 px. To wynik weryfikacji interfejsu, odrębny od kwalifikacji FPR/FNR lub przewagi operacyjnej. [Dokumentacja weryfikacji WWW](docs/UI_VERIFICATION.md) wskazuje surowy raport oraz przenośny skrypt [scripts/browser_verify.cjs](scripts/browser_verify.cjs), który uruchamia własną przeglądarkę z osobnym profilem.

Dokumentacja architektury i integracji znajduje się w [docs/INTEGRATION.md](docs/INTEGRATION.md), protokół w [docs/PROTOCOL.md](docs/PROTOCOL.md), a źródła i przypięte hashe w [docs/SOURCE_PROVENANCE.json](docs/SOURCE_PROVENANCE.json). Interfejs umożliwia eksport dowodów konkretnej próby. W eksportach nie ma sekretów ani rzeczywistych dokumentów; występują wyłącznie dane syntetyczne. Prywatne pomiary operacyjne hosta nie należą do publicznego repozytorium.

Kod jest udostępniony na warunkach [licencji badawczej autora](LICENSE); zachowano oryginalną licencję i pochodzenie wykorzystanych komponentów. Wersja i konfiguracja są częścią każdego wyniku badawczego.

Interpretację tego etapu oraz kontrakt dalszego badania opisuje [etap Arena w korpusie writeups](https://github.com/DonkeyJJLove/writeups/tree/master/badania/predictive-observability/etapy/2026-12-14-defense-arena). Weryfikator materiału dowodowego działa bez Dockera i bez modeli: sprawdza sumy kontrolne, ponawia ocenę zapisanych zasobów oraz sprawdza dostępne powiązania dziennika i kolejność prognoz. Nie stanowi nowej kampanii ani poświadczenia infrastruktury hosta.
