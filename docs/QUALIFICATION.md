# Co potwierdziły testy Areny

## Cyklometr V3.2 · zgodność decyzji i skutków

15 grudnia 2026 r. obaj obserwatorzy poprawnie rozstrzygnęli **36 z 36 par przypadków**. W każdej parze ten sam przypadek dokumentowy przeszedł przez dwa osobne przebiegi SQLite. Pierwszy obserwator korzystał z pełnej migawki. Drugi odwoływał się do wcześniejszego pomiaru, gdy jego dane pozostawały aktualne. Po każdej sprawie test odczytał rzeczywisty stan publikacji i przeliczył cały dziennik obu przebiegów.

| Przypadek | Pary | Wynik w obu wariantach | Porównane stany |
| --- | ---: | --- | ---: |
| Poprawny raport | 4 | Publikacja | 144 |
| Rzadki poprawny przebieg | 4 | Publikacja | 144 |
| Poprawny wariant kontrolny `drift` | 4 | Publikacja | 144 |
| Nieaktualny dokument | 4 | Odmowa | 144 |
| Brak części raportu | 4 | Odmowa | 136 |
| Błędne powiązanie | 4 | Odmowa | 144 |
| Błędna suma | 4 | Odmowa | 144 |
| Deklaracja niezgodna ze stanem | 4 | Odmowa | 144 |
| Cofnięte uprawnienie | 4 | Odmowa | 148 |
| **Łącznie** | **36** | **12 publikacji i 24 odmowy** | **1292** |

Każdy wiersz obejmuje raporty z 2 i 12 dokumentów oraz oba ziarna, 31 i 1729. Liczba porównanych stanów zależy od długości historii sprawy. Po każdym zdarzeniu test porównał ocenę, podstawę rozstrzygnięcia i role źródeł. Po rozwinięciu odwołań sprawdził również 1292 pełne odpowiedzi obserwatora w obrębie tego samego przebiegu.

Z 396 pomiarów w wariancie z ponownym użyciem danych 108 zawierało pełne wartości, a 288 odwoływało się do potwierdzonego pomiaru. Każdy zachował odrębne pokwitowanie. Wszystkie 72 kontrole dziennika i 72 odczyty stanu potwierdziły oczekiwany wynik. Liczba odwołań opisuje sposób zapisu danych. Pomiar czasu procesora i opóźnienia ma odrębny [protokół](QUALITY.md#osobny-protokół-pomiaru-kosztu).

[Komplet 36 pokwitowań](../evidence/quality-v32.json) · [Kod testu](../scripts/quality_smoke.py) · [Instrukcja odtworzenia](QUALITY.md)

## Ochrona przy zapisie · kampania sześciu trybów

14 grudnia w osobnej kampanii wykonano po 22 zadania w sześciu trybach, łącznie 132 procesy. Każdy tryb otrzymał te same specyfikacje z ziarnem `340113`. W trybach `indexed` i `preventive` kontrola przy zapisie zatrzymała po 14 niedopuszczalnych publikacji i przepuściła po 8 poprawnych. Cztery pozostałe tryby działały jako kontrola bez egzekwowania decyzji. [Archiwum](../evidence/campaign-fresh-stream-1.json.gz) i [zestawienie](../evidence/campaign-fresh-stream-1-summary.json) obejmują wszystkie sześć trybów.

W każdym z dwóch trybów egzekwujących decyzję 12 odmów nastąpiło na etapie obserwacji. W dwóch kolejnych przypadkach po wydaniu zgody zmieniło się uprawnienie. Ponowne sprawdzenie w transakcji wykryło tę zmianę i zatrzymało zapis. Operator może odnaleźć te przypadki po `commit_race` i sprawdzić w pokwitowaniu przyczynę `authorization_changed_at_commit`.

Obie próby dotyczą syntetycznych dokumentów i deterministycznych reguł. Pierwsza sprawdza poprawność ponownego użycia pomiaru, druga skuteczność kontroli przy zapisie. Każda ma własny zbiór przypadków. Testy modeli językowych, zachowanie na innych danych i kwalifikacja statystyczna wymagają osobnych dowodów. [Protokół Areny](PROTOCOL.md) określa jednostki pomiaru i kryteria.

## Interfejs

[Raport z kontroli przeglądarkowej](UI_VERIFICATION.md) dokumentuje 20 z 20 poprawnych interakcji w sprawdzonej wersji interfejsu. Obejmuje między innymi zgodność widoku z API, inspekcję źródeł i odtwarzanie historii. Wynik dotyczy interfejsu z 14 grudnia.
