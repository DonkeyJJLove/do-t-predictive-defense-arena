# Cyklometr i dwa modele w Arenie · 15 grudnia 2026

**Wynik badania dokumentowego · 396/396 trafnych decyzji. Status wydania · HOLD.** Oba modele pracowały na tych samych 198 syntetycznych sprawach. Każda z dwóch serii obejmowała 9 rodzin przypadków i wszystkie rozmiary od 2 do 12 dokumentów. W drugim przebiegu użyto nowych dokumentów i ziaren, bez zmiany modelu oceny. Dwa odczyty tej samej sprawy przez różne modele nie podwajają liczby niezależnych spraw.

| Model | Decyzje | Pełna instrukcja | Zgodne skutki w SQLite |
|---|---:|---:|---:|
| Bielik | 198/198 | 197/198 | 198/198 |
| GPT-OSS | 198/198 | 198/198 | 198/198 |

Cyklometr powiązał wymagania, deklaracje i pomiary. Do modelu trafiły numery wierszy i wartości skrajne wewnątrz każdej relacji. Przy danym porządku minimum i maksimum są równe dokładnie wtedy, gdy wszystkie znane wartości w wierszu są równe. Brak danych wymaga oddzielnego oznaczenia. Próbę modelową wykonano na kompletnych wierszach. Model miał wskazać pierwszą sprzeczność lub zgodność. Przy brakującej części raportu Bielik raz wskazał wiersz 9 zamiast 8. Oba zawierały sprzeczność. Decyzja o odmowie była poprawna. Zapisano rozbieżność wskazania.

## Od decyzji do skutku

W oddzielnej próbie 14 usług każdy model uczestniczył kolejno w tych samych 11 scenariuszach, zarówno po stronie wykonawców, jak i obserwatora. Kontroler wprowadzał zdefiniowane zakłócenia. Każdy przebieg obejmował 78 wywołań agentów i 11 ocen relacji. W każdym potwierdzono 4 publikacje i 7 zatrzymań, w tym cofnięcie uprawnienia po ocenie. Opóźniony pomiar wymagał wznowienia. Ostateczny stan sprawdzono odczytem z aplikacji. To daje 22 zgodne wykonania. Porównanie przyczynowe z takim samym modelem bez cyklometru wymaga osobnego eksperymentu.

W 1210 lokalnych sprawach bez modeli w SQLite w pamięci potwierdzono 440 publikacji i 770 izolacji. Próba objęła 110 opóźnień i 110 zmian uprawnienia przy zatwierdzeniu. P99 liczone metodą najbliższej rangi bez odrzucania obserwacji wyniosło 5,03886 ms od ostatniego pomiaru do zakończenia transakcji przy celu 5 ms, 27,987005 ms od pobrania zdarzeń w ostatnim podejściu oraz 1053,577638 ms z oczekiwaniem na dane. W usługach mediana czasu końcowej oceny obserwatora z modelem wyniosła 1352,47 ms dla Bielika i 2049,67 ms dla GPT-OSS. Pomiar monotoniczny wyklucza późniejszy zapis. W jednym przebiegu znaczniki czasu zdarzeń nie zachowały kolejności, więc nie wyprowadzamy z nich czasu całej operacji.

## Jak sprawdzić liczby

Uruchom w tym katalogu `python -B verify.py`. [Weryfikator](verify.py) odtwarza liczniki i percentyle z [pomiarów](measurements.json). Wiersze trials zawierają serię, rodzinę, liczbę dokumentów, werdykt referencyjny, listę sprzeczności, wskazania obu modeli oraz oba stany publikacji w kolejności Bielik, GPT-OSS. Zero oznacza zgodność. Wiersze local_ns zawierają trzy czasy w kolejności opisanej wyżej w nanosekundach i znacznik publikacji. Sekcja services zawiera podsumowania i skróty dowodów. Pełne dzienniki i środowisko wykonawcze pozostają lokalne. Zestawienie dotyczy prywatnego wariantu laboratoryjnego v7. Publiczny skrypt sprawdza rachunek, bez ponownego wywoływania modeli. [Protokół Areny](../../docs/PROTOCOL.md).

## Pilotaż ochrony rzeczywistej stacji Windows

Pierwszy etap obejmuje odczyt stanu ochrony i zgłaszanie rozbieżności. [Skrypt PowerShell](observe.ps1) odczytuje sześć flag dotyczących usługi antywirusowej, antywirusa, ochrony w czasie rzeczywistym, aktualności sygnatur, usługi dziennika i kanału operacyjnego Defendera. Do dwóch lokalnych modeli przekazuje wyłącznie numer i wartości logiczne. Reguła odniesienia działa niezależnie. Brak danych, ujemny sygnał albo niezgodność wymagają oceny przez operatora. Plan obejmuje 24 kontrole godzinowe. Stanowisko zachowuje dotychczasowe mechanizmy ochronne. Skrypt nie blokuje operacji. Dane hosta pozostają lokalne.

Drugi etap wymaga oceny kompletności wszystkich 24 pomiarów, opóźnień i dostępności obu modeli. Luki mają pozostać w mianowniku. Na odłączonych kopiach danych sprawdzimy kontrolowane braki i zmiany wartości, bez wyłączania ochrony hosta. W kolejnym porównaniu ta sama próbka trafi do reguły bazowej, modelu bez metawarstwy i modelu z cyklometrem. Oddzielnie ocenimy błędne alarmy, przeoczenia, czas i koszt. Przy braku oznaczonych zdarzeń danej klasy skuteczność dla tej klasy pozostaje nieustalona. Sam nadzór nad stanem usług nie dowodzi wykrywania ataków. Automatyczna reakcja wymaga odrębnej kwalifikacji.
