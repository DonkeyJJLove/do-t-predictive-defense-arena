# Publiczny materiał dowodowy

Ten katalog zawiera wyniki faktycznie wykonanych prób Areny. **Potwierdzono materialną ochronę ograniczonego kontraktu i działanie lokalnych modeli. Nie ustanowiono ogólnej przewagi predykcyjnej reprezentacji, rankingu modeli ani populacyjnych granic błędu.** Interpretacja znajduje się w [raporcie kwalifikacyjnym](../docs/QUALIFICATION.md).

## Zawartość

| Plik | Zakres i właściwa interpretacja |
| --- | --- |
| [campaign-fresh-stream-1-summary.json](campaign-fresh-stream-1-summary.json) | Podstawowa kampania: nowy seed 340113, sześć trybów po 22 zadania, wszystkie końcowe prefiksy obserwatora kompletne. Oddziela 12 wcześniejszych odmów obserwatora od dwóch zatrzymań przez rewalidację przy zapisie. |
| [campaign-fresh-stream-1.json.gz](campaign-fresh-stream-1.json.gz) | Pełne syntetyczne eksporty danych i referencji, plan, zamrożenie źródeł oraz podsumowanie podstawowej kampanii. |
| [campaign-v3-initial-summary.json](campaign-v3-initial-summary.json) | Starsza kampania: poprawny dowód skutków, niepełne koszty, ponieważ część eksportów poprzedzała opróżnienie kolejki obserwatora. |
| [campaign-v3-initial.json.gz](campaign-v3-initial.json.gz) | Pełny zachowany materiał wcześniejszej kampanii. Nie został zastąpiony korzystniejszym wynikiem. |
| [scale-replay-500k.json](scale-replay-500k.json) | Wykonane 1000, 100 000 i 500 000 pochodnych rekordów. Wszystkie trzy komparatory odtwarzają źródło dokładnie. AIOC z pamięcią i bez pamięci mają identyczną reprezentację; wariant z pamięcią kosztuje więcej. |
| [scale-input-exact.json.gz](scale-input-exact.json.gz) | Dokładne bajty źródła użytego w replay, po dekompresji zgodne z `source_sha256` wyniku. |
| [scale-replay-runtime.json](scale-replay-runtime.json) | Granice kontenera i zakres pomiaru: brak sieci, limit dwóch CPU i 512 MiB; współdzielony host. |
| [local-model-workflow-pilots.json](local-model-workflow-pilots.json) | Rzeczywiste czterozadaniowe piloty Bielika i GPT-OSS, po 27 udanych wywołań. Wynik ochrony należy do całego układu z deterministycznym guardem. |
| [bielik-v2-pilot.json.gz](bielik-v2-pilot.json.gz) | Pełny eksport i referencja pilota Bielika. |
| [bielik-pilot.json](bielik-pilot.json) | Wcześniejsze krótkie podsumowanie tego samego pilota; nie jest dodatkową niezależną próbą. |
| [model-comparison-v1-retired.json](model-comparison-v1-retired.json) | Wadliwa pierwsza kalibracja zachowana wraz z diagnostyką. Nie nadaje się do rankingu. |
| [model-comparison-v2.json](model-comparison-v2.json) | Jawny drugi protokół: te same dane i budżet, zapisane końcowe odpowiedzi. Mały pilot bez ogólnego rankingu. |
| [model-comparison-v2-review.json](model-comparison-v2-review.json) | Ograniczenia wyniku v2, w tym trzy powtórzenia przykładowej wartości 60 oraz niepunktowane uzasadnienia `evidence_ids`. |
| [blind-log-trial-20261214-summary.json](blind-log-trial-20261214-summary.json) | Wykonana ślepa próba: 24 rzeczywiste wywołania Bielika, 2/8 wykrytych widocznych sprzeczności, 21 zaakceptowanych nieuzasadnionych `allow`. Wynik negatywny dla modelu przy tej projekcji; bez udziału ARTEX i bez nowych działań obronnych. |
| [blind-log-trial-20261214.json.gz](blind-log-trial-20261214.json.gz) | Dokładne wejścia, plan, oracle, seale, odpowiedzi kontroli i modelu oraz ich oceny. Ujawniony po próbie nonce odtwarza wybór i aliasy; służy wyłącznie eksperymentowi i nie jest poświadczeniem usługi. |
| [blind-log-trial-tests.json](blind-log-trial-tests.json) | 98 testów środowiska roboczego z wynikiem dodatnim, w tym 11 kontroli ślepego protokołu; hashe 30 plików, przedział czasu zamiast wymyślonej dokładnej chwili. Historyczne pokwitowanie 87 testów zachowano. |
| [live128-held-summary.json](live128-held-summary.json) | 128 rzeczywistych procesów i 6889 rekordów źródłowych; harmonogram wstrzymany po ukończonej partii. To nie zakończony test 100 000 zdarzeń. |
| [live100k-summary.json](live100k-summary.json) | Dokładne bajty odzyskanego końcowego raportu: 30 zakończonych partii, 1920 procesów, 103 278 rekordów źródłowych, 116 893 zapisy dziennika. Surowy status `TARGET_REACHED` wymaga interpretacji z przeglądu poniżej; ostatnia partia ma niepełny prefiks obserwatora. |
| [live100k-review.json](live100k-review.json) | Przeliczenie podsumowań partii: 1226 blokad i 694 poprawne publikacje, bez raportowanych błędów; 29 z 30 prefiksów kompletnych. Rozdziela zakończone skutki od niepełnej kwalifikacji kosztu oraz zachowuje informację o braku publicznych surowych archiwów partii. |
| [fresh-stream-lifecycle.json](fresh-stream-lifecycle.json) | Wyciąg z końcowych pokwitowań orkiestratora: świeży stan, 14 usług, ukończony strumień i zatrzymanie własnego projektu z zachowaniem wolumenów. Oryginalne hashe zachowane; prywatne ścieżki, port i nazwy zasobów pominięte. |
| [resource-cgroup-summary.json](resource-cgroup-summary.json) | Dokładny raport 23 późnych próbek zasobów własnych 14 usług. CPU jest skumulowane od utworzenia kontenerów; suma indywidualnych szczytów pamięci nie jest jednoczesnym szczytem. Bez kosztów hosta i GPU. |
| [deployed-v3-source-manifest.json](deployed-v3-source-manifest.json) | Hashe kodu rzeczywiście użytego w historycznych próbach oraz identyfikator obrazu. |
| [observer-isolation-v3.json](observer-isolation-v3.json) | Sześć wykonanych kontroli odseparowania obserwatora od prawdy i uprawnień innych ról. |
| [tests-local.json](tests-local.json) | 87 testów wykonanych w środowisku roboczym, z hashami 28 testowanych plików źródłowych. Nie jest pokwitowaniem wykonania tej samej wersji testów na MOON. |
| [pending-results.json](pending-results.json) | Bieżące stany uprzednio oczekujących wyników: ukończone przygotowanie i zatrzymanie strumienia, osiągnięta materialna skala przy niepełnym ostatnim prefiksie, nadal niepotwierdzone wykonanie 87 testów na MOON oraz niewykonane badanie z udziałem ARTEX. `PENDING`, `INCOMPLETE` i `NOT_EXECUTED` nie oznaczają `PASS`. |
| [MANIFEST.json](MANIFEST.json) | SHA-256 publicznych plików i dokładnych danych po dekompresji. |

## Sprawdzenie bez uruchamiania laboratorium

Z katalogu repozytorium wykonaj:

```bash
python3 scripts/verify_evidence.py
python3 scripts/verify_blind_evidence.py
```

Weryfikator używa biblioteki standardowej Pythona i nie uruchamia Dockera ani modeli. Sprawdza hashe opublikowanych plików, indywidualnych zdarzeń i dostępnych sąsiednich ogniw dziennika. Ponownie wylicza referencję z materialnego odczytu zadania i porównuje klasy wyników. Kontroluje też kolejność prognoza–zdarzenie–ocena, nie dopisując późniejszej wiedzy do wcześniejszej chwili. Przerwy w eksportach i odwołania poza ich zakresem są raportowane osobno.

Drugi weryfikator odtwarza 24 okna ślepej próby z oryginalnego archiwum i ujawnionego nonce. Sprawdza dokładne hashe wejść, odcięcie przyszłych zdarzeń, poprawność tła, zobowiązania, zachowane czasy lokalne, powiązanie odpowiedzi z oknami oraz ponownie oblicza oba raporty punktowania. Weryfikacja poprawnie zachowanego wyniku negatywnego daje `PASS` integralności, nie pozytywny wynik badanego modelu. Nie wywołuje endpointu inferencji.

Wynik `PASS` tego polecenia oznacza zgodność zachowanego materiału, arytmetyki referencji i dostępnej kolejności w dołączonych pełnych kampaniach. Dla podsumowania obciążenia i próbek cgroup sprawdza integralność plików; nie zastępuje brakujących archiwów wszystkich zadań obciążenia ani nie uzupełnia niepełnego końcowego prefiksu obserwatora. Nie jest nowym eksperymentem, dowodem niezależności administracyjnej hosta, kwalifikacją populacyjną ani wykryciem autora zdarzeń.

## Format i granice publikacji

Archiwa kampanii są gzipami pojedynczego dokumentu JSON, z `schema_version: 1` i `kind: arena-public-campaign-v1`. Pole `runs` zawiera obiekty `{mode, evidence, truth}`. Dołączone `plan`, `summary_as_exported`, `execution_freeze` i `source_files` zachowują plan oraz pochodzenie. Dokument wewnętrzny jest kodowany jako UTF-8 z uporządkowanymi kluczami i bez zbędnych spacji; nagłówek gzip ma `mtime=0`. Oryginalny SHA-256 pliku źródłowego i SHA-256 kanonicznego wbudowanego obiektu są różnymi, jawnie nazwanymi polami.

Pakiet ślepej próby ma osobny `kind: arena-public-blind-log-trial-v1`. Zawiera osiem oryginalnych dokumentów JSON w `documents`, ich dokładne rozmiary i hashe w `source_files`, przypięte źródła weryfikacji i ujawniony losowy nonce. Każdy wbudowany dokument po kanonicznej serializacji daje dokładne bajty oryginału, co sprawdza jego weryfikator. Klucz z katalogu roboczego został wygenerowany wyłącznie do losowania i aliasów tej próby; publikacja jego wartości po zamrożeniu odpowiedzi nie ujawnia żadnego tokenu usługi.

Manifest sprawdza publiczne pliki JSON i gzipy. Dla gzipów `sha256` dotyczy skompresowanego pliku, a `raw_json_sha256` dokładnych bajtów po dekompresji. `scale-input-exact.json.gz` zachowuje oryginalne formatowanie wejścia benchmarku, dzięki czemu jego hash odpowiada bezpośrednio wartości zapisanej przez replay.

Opublikowane procesy pracują na syntetycznych dokumentach. Pakiet nie zawiera prywatnych plików środowiska, kluczy ról, danych przedsiębiorstw, adresów rzeczywistej infrastruktury, identyfikatorów modeli dostawcy ani pełnych zrzutów hostowych. Dla niektórych testów obciążenia udostępniono podsumowanie i oryginalne hashe bez całych partii surowych danych; jest to zaznaczone w danym pliku i przeglądzie. `live100k-summary.json` oraz `resource-cgroup-summary.json` zachowują oryginalne bajty odzyskanych raportów; `live100k-review.json` stanowi nowe, jawnie oznaczone przeliczenie ich zakresu, a `fresh-stream-lifecycle.json` jest wyciągiem z pokwitowań z zachowaniem hashów źródeł. Zakończenie testu obciążenia i zatrzymanie projektu odbyły się przed odzyskaniem tych plików; ich dołączenie nie oznacza ponownego wykonania eksperymentu. Zaszyfrowanie, podpis zewnętrzny ani niezależna notaryzacja dziennika nie są deklarowane.
