# R21-D2 — adaptacyjne pozyskiwanie dowodu (test mechanizmu)

**Status:** wynik syntetyczny, rozwojowy. Nie jest próbą walidacyjną R21, badaniem na logach bezpieczeństwa ani dowodem przewagi nad OpenTelemetry.

## Pytanie

Czy planowanie całej krótkiej sekwencji obserwacji może znaleźć użyteczny pomiar, którego nie wybierze strategia zachłanna patrząca wyłącznie na oczekiwaną zmianę decyzji po jednym następnym pomiarze?

## Model i wynik

Model ma cztery równoprawdopodobne stany ukryte: A0, A1, B0, B1. Decyzja końcowa rozróżnia rodzinę A/B. Każdy z trzech dostępnych odczytów sam nie dostarcza informacji o rodzinie: „scout” ujawnia wyłącznie podtyp, a dwa czujniki mają prawdopodobieństwo wyniku zbilansowane między podtypami. Po odczycie scouta rozkład prawdopodobieństwa czujnika zależy od ujawnionego podtypu, a odczyt czujnika obniża oczekiwany błąd klasyfikacji.

Przy wspólnym limicie dwóch odczytów i dwóch jednostek CPU jednoruchowa zachłanna polityka wybiera zatrzymanie: każda pojedyncza obserwacja ma oczekiwaną stratę klasyfikacyjną 0,5, a ponadto koszt 0,01 jednostki. Dokładne planowanie Bellmana wybiera scout, a następnie czujnik po aktualizacji rozkładu. Oczekiwana końcowa strata klasyfikacyjna wynosi 0,20; z doliczonym kosztem dwóch odczytów całkowity cel wynosi 0,22. Różnica względem zatrzymania w tym zadanym modelu wynosi 0,28 jednostki celu.

To jest dowód mechanizmu dla jawnego, skończonego modelu. Nie mówi, że rzeczywiste czujniki w logach mają podane prawdopodobieństwa ani że zależności pozostaną stabilne. W szczególności nie dowodzi przewagi nad silną polityką grupowaną, która może planować kilka kroków naprzód; obecny komparator to polityka jednoruchowa.

## Algorytm

`arena/sequential.py` rozwiązuje skończony problem Bellmana po rozkładzie a posteriori, pozostałym wektorze budżetu i zbiorze już wykorzystanych odczytów. W każdym stanie rozważa zatrzymanie i wszystkie dopuszczalne odczyty, rozgałęzia dalszy plan po możliwych wynikach, dolicza jawny koszt zasobów do oczekiwanej straty i odrzuca każdy ruch przekraczający choć jeden limit. Memoizacja scala identyczne stany. Wynik jest optymalny wyłącznie względem przekazanych priorów, macierzy strat, wiarygodności i cen zasobów. Błędne rozkłady oraz naruszenia budżetu kończą się błędem lub zatrzymaniem.

Maszynowy wynik przebiegu jest zapisany w [`reports/r21-d2-results.json`](../reports/r21-d2-results.json).

## Odtworzenie

W katalogu R21 uruchom:

```bash
python -m unittest discover -s tests -v
python scripts/r21_d2_sequential.py
```

Testy sprawdzają wynik planowania, limity każdej osi osobno i odrzucanie niepoprawnej tabeli prawdopodobieństw. Skrypt wypisuje wynik wraz ze skrótem SHA-256 implementacji. Nie korzysta z zewnętrznych danych ani z MOON.

## Znaczenie badawcze i kolejny próg

R21-D2 uzasadnia przeniesienie porównania z pojedynczego rankingu wartości informacji na kosztowo ograniczone, adaptacyjne drzewo obserwacji. Nie stanowi przełomu cyberbezpieczeństwa. Następny test musi użyć zamrożonych danych rozwojowych z udokumentowanymi etykietami oraz porównać co najmniej: mocną politykę grupowaną planującą wiele kroków, wariant bez warunkowego reinwestowania oraz plan adaptacyjny. Model prawdopodobieństw należy kalibrować poza walidacją i próbą końcową. Dopiero potem można otworzyć niezależny holdout wymagany protokołem R21 v0.2.
