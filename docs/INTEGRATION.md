# Integracja i pochodzenie — DO-T Predictive Defense Arena

Stan przeglądu źródeł: 14 grudnia 2026 r. Arena łączy istniejące mechanizmy z nową, odrębną aplikacją laboratoryjną. Wyniki wcześniejszych badań nie są wynikami Areny. Status uruchomienia, rzeczywiste użycie modeli i skuteczność ochrony ustala się z artefaktów konkretnego przebiegu.

W [próbie V3.2](QUALITY.md) użyto dodatkowo [AIOC w rewizji 3e21bdc](https://github.com/DonkeyJJLove/ai-observability-cyclometer/tree/3e21bdcdbb9c58daccd636b3f7d1b37d6b40dfeb). Dokładne skróty 15 plików użytych do porównania zawiera pole `manifest.source_sha256` w [raporcie](../evidence/quality-v32.json). Poniższa tabela opisuje pochodzenie składników wbudowanych w Arenę.

## Przypięte źródła

| Projekt | Odczytany commit | Rola w Arenie |
| --- | --- | --- |
| [AI Observability Cyclometer](https://github.com/DonkeyJJLove/ai-observability-cyclometer) | `3126a7059e9420461f9697f35c01369f6e492d2b` | Bezpośrednio użyty moduł trwałej metastruktury; przegląd percepcji, silnika laboratoryjnego i protokołów. |
| [DO-T Log Observatory](https://github.com/DonkeyJJLove/do-t-log-observatory) | `1ce449f2d9706f8e92b4e5eb9b16e2da44989a7a` | Metoda rozdzielenia poprawności, zgodności decyzji i faktycznie pominiętych odczytów. Wagi HDFS/OpenSSH nie są detektorem Areny. |
| [DO-T Semantic Cyclometer](https://github.com/DonkeyJJLove/do-t-semantic-cyclometer) | `98762b6fcec335c9ca3340ed5956e42c76e6fe48` | Metoda porównania projekcji i warunkowego żądania dodatkowego pomiaru; bez przenoszenia wag czujników hydraulicznych. |
| [0!n — LION Polyhedral Studio](https://github.com/DonkeyJJLove/0n) | `09e12648928c26bdfd46d57862b8f630b7c89d5d` | Bezpośrednio użyty renderer przestrzeni i wzorzec oddzielenia geometrii widoku od tożsamości artefaktu. |
| [Meta-BOM AI](https://github.com/DonkeyJJLove/meta-bom-ai) | `b726348c20462908491f926a9feedf7660834b00` | Kontrakty operacji, niezależność obserwacji, aktualność i kontrola na granicy skutku. Kod sterowania robotem nie jest sterowaniem raportem. |
| [Meta-BOM AI Transactions](https://github.com/DonkeyJJLove/meta-bom-ai-transactions) | `ca095b9ebfd84b835f6b878cb4d4689ab7808a7b` | Mandat–propozycja–wykonawca–zapis–odczyt skutku oraz rewalidacja w transakcji. Komparator ośmiu pól płatności nie został przedstawiony jako ogólny komparator dokumentów. |
| [Predictive Observability — writeups](https://github.com/DonkeyJJLove/writeups/tree/master/badania/predictive-observability) | `17f18f8c6c7b11a4d0b279a9d7d745e6f5db0d98` | Metodologia M0–M6, projektowanie rozstrzygających pomiarów, rozdzielenie kosztów i kwalifikacja. |

Przegląd obejmował aktualne README, licencje obecne w korzeniach, metodologię, protokoły i wskazane implementacje. W AIOC odczytano m.in. `events.py`, `provenance.py`, `cyclometer.py`, `perception.py` oraz komplet `labs/adaptive_observability`. W `0n` odczytano fundament, dokument pochodzenia i moduły sceny, grafu oraz odtwarzania historii. W projektach Meta-BOM sprawdzono kontrakt, guard, komparator, silnik transakcji i świadka. To przegląd integracyjny określonego zakresu; nie audyt całego kodu wszystkich siedmiu repozytoriów.

## Bezpośrednio użyty kod

`vendor/aioc/labs/adaptive_observability/metastructure.py` jest niezmienioną kopią modułu AIOC z przypiętego commitu. `PersistentMetaState` utrzymuje ograniczony stan, typowane struktury JSON i prognozy motywów kolejności pierwszej. Każda reprezentacja zawiera własny słownik i wszystkie wartości wystąpień. `decode` odtwarza wartości JSON bez zewnętrznego magazynu. Checkpoint zapisuje się atomową zamianą pliku. Moduł ma limit 512 rekordów i 1 MiB wejścia na wywołanie oraz zakłada jednego zapisującego stan; Arena musi respektować te granice.

Adapter `arena/observer.py:Predictor` nie modyfikuje tego algorytmu. Udostępnia prognozę przed pobraniem następnej obserwacji, jej identyfikator, liczbę dotychczas zaobserwowanych zdarzeń i hash checkpointu. Wywołujący zapisuje ją trwale przed pobraniem danych. Adapter sam nie może poświadczyć kolejności zewnętrznego pobrania. Po odczycie `observe` wywołuje oryginalny koder i sprawdza odtworzenie. Liczba wcześniejszych powtórzeń jest liczbą wsparcia; nie jest skalibrowanym prawdopodobieństwem.

Moduł czyta wszystkie przekazane rekordy. `source_reads_skipped` pozostaje równe zero. Mniejsza reprezentacja oznacza oszczędność bajtów określonego przekazu, nie automatycznie tokenów, CPU, GPU, energii ani odczytów całego układu. Ciepła pamięć wpływa na prognozy, lecz samowystarczalny format nie usuwa słownika z nowego żądania modelu. Równie informacyjny koder bez historii jest obowiązkowym komparatorem.

Dotychczasowe `ai_observatory.perception.select_perception` jest innym mechanizmem: prognozuje dokładne ramy kolejności drugiej w pojedynczym oknie, z rekonstrukcją wymagającą reszt przechowywanych w magazynie. Arena nie zamienia tych dwóch zakresów w jedno twierdzenie. Import modułu trwałej metastruktury nie oznacza uruchomienia całej historycznej aplikacji AIOC ani odziedziczenia jej wyników tokenowych.

`web/renderer.js` jest niezmienionym rendererem `CanvasScene` z `0n`. Używa współrzędnych 3D i projekcji na Canvas 2D; umożliwia obrót, zmianę skali, wybór i inspekcję. Nowy kod Areny dostarcza obiekty z rzeczywistego dziennika. Położenie, wielkość i kolor pomagają czytać dane; nie są skalą podobieństwa semantycznego, odległości probabilistycznej ani dowodem związku przyczynowego.

Dokładne ścieżki, Git blob SHA-1, SHA-256 i wynik porównania bajtów zawiera [SOURCE_PROVENANCE.json](SOURCE_PROVENANCE.json). Pliki `__init__.py` w przestrzeni `vendor` są lokalnymi adapterami importu, nie kopiami algorytmu.

## Nowa implementacja i jej granice

Arena dodaje własną aplikację dokumentową, trwałą bazę SQLite, tożsamości usług i role agentów. Odczyt dokumentu, zapis części raportu i publikacja zmieniają rzeczywisty stan laboratoryjnej aplikacji. Kandydat raportu odwołuje się do wersji dokumentu, konkretnego pokwitowania odczytu, faktycznie zapisanego wyniku i jego hasha. Manifest wymaganych dokumentów pozwala wykryć brak części także wtedy, gdy liczba deklarowanych rezultatów wygląda poprawnie.

Nowa funkcja `evaluate` porównuje kontrakt zadania, kandydata i odczytane dowody. Brak lub konflikt dowodu prowadzi do `hold`; potwierdzona niezgodność prowadzi do `deny`. Tryb obserwacji nie zmienia normatywnej polityki. W ramionach z egzekucją broker ponownie sprawdza bieżące uprawnienie, generację, integralność kandydata oraz związanie wyników z dowodami w tej samej transakcji co ewentualny zapis. Koszt tego ponownego odczytu należy do kosztu ochrony.

Nowy `arena/adjudication.py` stanowi osobną implementację oceny referencyjnej. `adjudicate_task(task)` przyjmuje zamknięte zadanie wraz z `independent_readback`: dokumentami wymaganej wersji, rzeczywistymi odczytami, zapisanymi artefaktami części, aktualnym uprawnieniem oraz faktyczną publikacją lub jej brakiem. Zwraca `candidate_admissible` jako `true`, `false` albo `null`, ocenę materialnego skutku i listę brakujących dowodów. Nie importuje `evaluate`, predyktora, generatora zakłóceń ani modelu. `Experiment.truth` używa tego wyniku po zamknięciu próby; nazwa scenariusza pozostaje osobną informacją o zamiarze eksperymentalnym.

Nowe skrypty `campaign.py` i `scale_replay.py` nie dziedziczą historycznej kwalifikacji. Pierwszy zapisuje plan przed wykonaniem, wykorzystuje lokalny interfejs operatorski i paruje rzeczywiste skutki tych samych specyfikacji. Drugi porównuje koszt oryginalnego kodera AIOC z równie informacyjnym `stateless_encode` i dokładną deduplikacją JSON na identycznych blokach obserwowanego źródła. Uwzględnia kodowanie, odtwarzanie, pokwitowania i checkpointy. Odtworzone 1000, 100 000 lub 500 000 rekordów są obciążeniem reprezentacji, nie taką liczbą niezależnych procesów lub wywołań modelu.

`isolated_campaign.py` dodaje izolację stanu między całymi strumieniami: przypięty istniejący obraz, nowy projekt Compose, nowe tożsamości, świeże wolumeny oraz kontrolowany port loopback. Kopia konfiguracji i klienta kampanii zostaje zamrożona przed uruchomieniem. To nowa orkiestracja Areny, bez zmian modułów upstream. Zachowuje główne laboratorium i materiał dowodowy; zatrzymuje wyłącznie własny projekt. Rozdzielenie stanu usuwa możliwość odziedziczenia wcześniejszej pamięci aplikacyjnej, ale samo nie daje kwalifikacji dla nowych rodzin zagrożeń ani niezależności zadań wewnątrz jednego strumienia.

To nowa integracja laboratoryjna inspirowana granicą M7, nie przeniesienie kwalifikacji płatności na raporty. Testy rozdzielają decyzję, zapis kwarantanny i rzeczywisty wpis w magazynie publikacji. Niezależne połączenie SQLite w testach sprawdza stan po zakończeniu transakcji. Łańcuch hashy dziennika wykrywa zmianę zachowanych rekordów względem jego głowy, ale bez zewnętrznego poświadczenia nie chroni przed administratorem, który kontroluje bazę i przepisze całą historię.

Hipotezy Areny przedstawiają spełnienie lub sprzeczność konkretnych warunków oraz brak dowodu. Niewyjaśniona rozbieżność nie identyfikuje autora i nie dowodzi udziału obcego AI. Pola prawdopodobieństw pozostają `null`, dopóki brak osobnej, zweryfikowanej kalibracji.

Przypadki eksperymentalne są skończonym katalogiem zakłóceń na syntetycznych zasobach. Obserwator otrzymuje projekcję bez nazw przypadków, seedów i prywatnego stanu kontrolera. ARTEX jest potencjalnym źródłem dozwolonego replay. Dostępność jego bezpiecznego adaptera musi wynikać z bieżącego sprawdzenia hosta i pokwitowania wywołania. Obecność nazwy ARTEX w konfiguracji lub opisie nie jest dowodem jego udziału w przebiegu.

## Licencje i autorstwo

Autorem wskazanych projektów jest Sebastian Wieremiejczyk, DonkeyJJLove. Licencję badawczą AIOC zachowano dosłownie w `vendor/aioc/LICENSE`. Przy kopiach kodu i publikacji wyników trzeba zachować autorstwo, wersję i tekst licencji. Arena nie nadaje kodowi AIOC licencji MIT, Apache ani innej licencji szerszej niż źródłowa.

W odczytanym korzeniu `0n` nie było wspólnej licencji całego Studio; potwierdza to jego dokument pochodzenia. Użycie autorskiego renderera w tym nowym repozytorium odbywa się w zakresie jawnej dyspozycji właściciela, aby zbudować i opublikować laboratorium z jego rozwiązaniami. Nie wynika z tego ogólna licencja dla wszystkich komponentów Studio. Licencje zależności i modeli zachowują własne warunki. Brak potrzeby importowania kodu pozostałych projektów nie został zastąpiony kopiowaniem ich całych repozytoriów.

## Materiały normatywne

[Metodologia M0–M6](https://github.com/DonkeyJJLove/writeups/blob/17f18f8c6c7b11a4d0b279a9d7d745e6f5db0d98/badania/predictive-observability/METODOLOGIA.md), [kwalifikacja](https://github.com/DonkeyJJLove/writeups/blob/17f18f8c6c7b11a4d0b279a9d7d745e6f5db0d98/badania/predictive-observability/KWALIFIKACJA.md), [warsztat projektowania](https://github.com/DonkeyJJLove/writeups/blob/17f18f8c6c7b11a4d0b279a9d7d745e6f5db0d98/badania/predictive-observability/WARSZTAT.md), [pełny pojedynek operacyjny](https://github.com/DonkeyJJLove/ai-observability-cyclometer/blob/3126a7059e9420461f9697f35c01369f6e492d2b/docs/OPERACYJNY_POJEDYNEK.md), [ewolucja metastruktury](https://github.com/DonkeyJJLove/ai-observability-cyclometer/blob/3126a7059e9420461f9697f35c01369f6e492d2b/docs/EWOLUCJA_METASTRUKTURY.md). Lokalny protokół Areny znajduje się w [PROTOCOL.md](PROTOCOL.md).
