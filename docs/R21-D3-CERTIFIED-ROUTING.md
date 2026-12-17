# R21-D3 — certyfikowane pomijanie odczytów

**Status: dowód matematyczny dla jawnego modelu syntetycznego i jego rozwojowa reprodukcja. Nie jest kwalifikacją R21, badaniem na MOON ani benchmarkiem OpenTelemetry.**

## Hipoteza i warunki

Metasygnał kontekstu może pozwolić pominąć obserwację, jeżeli decyzja pełnego klasyfikatora jest jednakowa dla wszystkich możliwych uzupełnień nieodczytanych wartości. D3 dowodzi tej własności dla określonego modelu rozdzielnych dróg obserwacji i klasyfikatora z abstencją. W odróżnieniu od D2, komparatorem jest pełny, optymalny dla tego modelu dekoder Bayesowski, a nie zachłanna polityka jednego ruchu. Nie jest to dowód przewagi nad inną polityką stosującą ten sam certyfikat.

Niech `Y` będzie etykietą binarną z priorem 1/2, `C` jedną z K wzajemnie wykluczających się dróg, a `S` odczytanym metasygnałem kontekstu. `S` jest niezależny od Y przed obserwacją czujników. Wagi `w_i = P(C=i | S)` są nieujemne i sumują się do 1. Warunkowo względem Y i C, wszystkie bity są niezależne; tylko bit i=C ma trafność q > 1/2, a pozostałe są uczciwymi bitami losowymi. Model jest symetryczny dla dwóch klas. W implementacji wagi, q i próg są reprezentowane liczbami całkowitymi / wymiernymi.

## Dowód

Dla kompletnego wektora bitów b, jego wiarygodność przy ustalonych Y i C=i jest równa `2^(-(K-1))` razy q lub (1-q), zależnie od zgodności b_i z Y. Po zsumowaniu po C i dzięki symetrii dwóch klas pełny posterior ma dokładną postać:

`P(Y=1 | S,b) = (1-q) + (2q-1) * sum_i(w_i b_i)`.

Po odczytaniu podzbioru A znana dodatnia masa wag to `a = sum_(i in A)(w_i b_i)`, a masa nieodczytana `r = sum_(i not in A) w_i`. Dla każdego możliwego uzupełnienia brakujących bitów zachodzi:

`(1-q) + (2q-1)*a <= P(Y=1 | S,b) <= (1-q) + (2q-1)*(a+r)`.

Reguła decyzji z progiem t>1/2 jest monotoniczna: negatywna dla posteriora <=1-t, abstencja wewnątrz przedziału, pozytywna dla posteriora >=t. Jeżeli oba końce przedziału dają tę samą decyzję, każda kompletacja wektora daje tę samą decyzję. Stąd certyfikat pominięcia wynika algebraicznie; nie jest estymacją z odsetka zgodnych przebiegów. Jeżeli końce się różnią, czytamy kolejny czujnik lub zwracamy nierozstrzygnięcie budżetowe. Brak danych nie jest negatywnym bitem. Odczyt wszystkich dostępnych bitów zawęża przedział do punktu. Kolejność malejących wag jest wybraną heurystyką przy równych kosztach, bez twierdzenia o optymalności liczby odczytów.

Przykład: q=0,99, t=0,90 i waga wskazanej drogi 0,98. Po odczycie wskazanego czujnika z wynikiem 1 dolna granica posteriora wynosi 0,9704, a przy wyniku 0 górna granica wynosi 0,0296. W obydwu przypadkach decyzja jest ustalona niezależnie od pozostałych K−1 bitów. Pełny dekoder pobiera metasygnał i K bitów, a certyfikowany dekoder metasygnał i jeden bit. Stosunek liczby pozyskanych odczytów wynosi (K+1)/2. To twierdzenie dotyczy decyzji, nie identyczności wartości posteriora i nie ma zastosowania do dowolnej architektury czujników.

## Wynik rozwojowy

Zastosowano dokładną enumerację 17 920 konfiguracji modelu i pełnego wektora bitowego, każdą z trzema limitami odczytów. W 25 088 przypadkach uzyskano certyfikat, w 28 672 brak rozstrzygnięcia z powodu limitu; żadna wydana decyzja nie różniła się od pełnej. Osobno wykonano 100 000 syntetycznych sesji w czterech scenariuszach, po 25 000 na scenariusz. Wszystkie decyzje certyfikowane bez ciasnego limitu były identyczne z pełnym dekoderem. Poniżej podano odczyty łącznie z metasygnałem.

| K | Kalibracja / rzeczywista trafność S | Pełne odczyty | Certyfikowane | Redukcja | Różnice decyzji | FPR / FNR* | Abstencja |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 | 98% / 98% | 225 000 | 50 000 | 77,78% | 0 | 1,88% / 2,01% | 0% |
| 64 | 98% / 98% | 1 625 000 | 50 000 | 96,92% | 0 | 2,01% / 2,13% | 0% |
| 64 | 60% / 60% | 1 625 000 | 799 660 | 50,79% | 0 | 0% / 0% | 100% |
| 64 | 98% / 60% (dryf) | 1 625 000 | 50 000 | 96,92% | 0 | 20,84% / 21,00% | 0% |

*FPR i FNR liczą wyłącznie wydane błędne decyzje względem wszystkich przypadków danej klasy. Abstencje są osobno; przy 100% abstencji udział nierozstrzygniętych przypadków pozytywnych wynosi 100%, a nie 0%. W niekorzystnym, poprawnie skalibrowanym scenariuszu żadna z 25 000 sesji nie uzyskała certyfikatu przy ciasnym limicie dwóch odczytów łącznie z metasygnałem. Wariant z dryfem pokazuje, że certyfikat równoważności decyzji nie certyfikuje prawdziwości modelu. Jest to konieczny warunek konstrukcyjny do nadzorowania w R21.*

## Odtworzenie

```bash
python -m unittest discover -s tests -p 'test_certified_routing.py' -v
python scripts/r21_d3_routing.py
```

[Wyniki maszynowe wraz ze skrótami źródeł](../reports/r21-d3-results.json). Wynik enumeracji i losowych prób jest lokalnie odtwarzalny; ziarna są zapisane. Nie ma oddzielnej prerejestracji D3 i nie są to jednostki finalnego holdoutu. W symulacji evaluator generuje cały wektor, a polityka korzysta wyłącznie z interfejsu odczytu. Liczba wywołań odczytu mierzy logiczne pozyskanie obserwacji, nie fizyczne oszczędności CPU, pamięci, I/O ani opóźnienie całego stosu. Nie uruchomiono Collectora i nie użyto logów bezpieczeństwa.

## Następny warunek

Znaleźć na zamrożonym zbiorze rozwojowym cechę obserwowalną przed długim odczytem, której wiarygodność pozwala zawężać zakres decyzji bez podglądania etykiety, oraz niezależnie zmierzyć kalibrację i obszar stosowalności certyfikatu przy dryfie. Trzeba wykazać zależności danych i koszt uzyskania metasygnału, porównać silnego planistę z taką samą informacją i zbadać rzeczywisty koszt. D3 nie zmienia protokołu, progów ani stanu finalnego holdoutu R21.
