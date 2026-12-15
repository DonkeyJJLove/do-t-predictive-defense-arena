# Cyklometr V3.2 w lokalnej Arenie

## Sprawdzony przebieg z 15 grudnia 2026 r.

W [raporcie V3.2](../evidence/quality-v32.json) każda z 36 par zawiera pokwitowanie decyzji, skutek publikacji i skróty końcowe dwóch dzienników. [Zestawienie wyników](QUALIFICATION.md) objaśnia grupy przypadków. Do odczytu gotowego raportu wystarczy skopiować go do `web/quality.json` przed zbudowaniem obrazu, zgodnie z [instrukcją uruchomienia](../README.md#uruchomienie). Własne raporty zapisuj pod inną nazwą.

## Odczyt raportu operatora

Po uruchomieniu Areny otwórz [Raport jakości](http://127.0.0.1:18990/#quality) z górnej belki lub inspektora. Możesz zmienić język między polskim i angielskim. Na telefonie skróty prowadzą do sterowania, sceny, historii i inspektora. Zamknięcie raportu przywraca poprzedni widok.

Raport opisuje ukończoną próbę. Jego otwarcie nie uruchamia agentów ani nowego pomiaru. Jeśli brakuje pliku, ekran pozostaje bez liczb. Przeglądarka przelicza SHA-256 manifestu i kontroluje zgodność liczników. W raporcie poprawności sprawdza również kompletność kombinacji i decyzje z pokwitowań. Zmiana licznika lub manifestu powoduje odrzucenie danych. Skrót pozwala porównać kopie. Sam w sobie nie poświadcza tożsamości producenta.

W sekcji **Sprawdź dowód dla wybranego przypadku** wybierz rodzinę, liczbę dokumentów i ziarno. Dostaniesz skutek zapisu, liczbę porównanych stanów, skrót sekwencji ocen i końcowe skróty obu dzienników. Dwa poprawnie działające warianty mogą mieć różne skróty dziennika, bo tworzą własne identyfikatory i czasy. JSON do pobrania zawiera cały zestaw pokwitowań. Czasów nie wyprowadza się z liczby odwołań.

## Niezależne odtworzenie całej próby

Wymagany jest Python od 3.11 w środowisku Linux lub WSL. Moduł porównawczy korzysta z biblioteki standardowej, w tym z unixowego modułu `resource`. Umieść katalogi repozytoriów obok siebie. Wersję [AI Observability Cyclometer](https://github.com/DonkeyJJLove/ai-observability-cyclometer/tree/3e21bdcdbb9c58daccd636b3f7d1b37d6b40dfeb) wyznacza zestaw skrótów [sources.json](../scripts/quality/sources.json). Wykonaj z katalogu głównego Areny.

```bash
mkdir -p evidence/private
python -B scripts/quality_smoke.py --aioc ../ai-observability-cyclometer --report evidence/private/quality-local.json
```

[Krótka próba](../scripts/quality_smoke.py) wykonuje 36 par na tymczasowych bazach SQLite. Obejmuje dwie wielkości raportu, dziewięć rodzin i dwa ziarna. Porównuje kolejne decyzje i role źródeł. Dodatkowo odtwarza pełne odpowiedzi z identycznymi identyfikatorami w ramach jednego przebiegu. Odczytuje stan po publikacji, porównuje wynik z wymaganiami i po każdej sprawie weryfikuje pełną historię. Rodzina `drift` jest tu oznaczeniem poprawnego przypadku kontrolnego. Trwałość przy rzeczywistym dryfie wymaga osobnego badania.

Plik powstaje wyłącznie po zaliczeniu kontroli. Opcja `--report` wymaga nowej ścieżki, aby zachować wcześniejsze pomiary. Gateway udostępnia tylko plik o nazwie `web/quality.json`. Aby wyświetlić własną próbę, umieść kopię wybranego raportu pod tą nazwą przed budową obrazu. Aby zaktualizować wyłącznie standardowy gateway w uruchomionym środowisku Compose po zakończeniu bieżących zadań, wykonaj poniższe polecenia. W instalacjach z oddzielnym obrazem bramki zachowaj ich własną konfigurację.

```bash
docker compose build gateway
docker compose up -d --no-deps gateway
```

## Co się dzieje przy pomiarze

Dla każdej części sprawdzane są dokument i jego wersja, odczyt, wynik, deklaracja oraz zależności sumy. Wariant kompaktowy może odwołać się do pełnego pomiaru przy niezmienionych danych. W transakcji sprawdza m.in. tożsamość bazy, wersję, zakres zapytania, propozycję, pokwitowanie źródłowe i czas. Nowe pokwitowanie ma własny numer. Zmiana danych unieważnia możliwość użycia poprzednich wartości. Obserwator wskazuje dowody. Proces zatwierdzający samodzielnie sprawdza warunki zapisu.

Eksport grupuje pokwitowania według przebiegu i zwraca ich odrębne kopie. Walidator dziennika ponownie odczytuje wszystkie wiersze z jednej migawki SQLite. Dla wcześniej sprawdzonego początku porównuje wszystkie kolumny. Dla nowych wierszy oblicza skróty i sprawdza połączenia. Pamięć porównawcza obejmuje do 16 384 wierszy z limitem szacowanego rozmiaru 32 MiB. Pozostałe wiersze są ponownie haszowane. Polecenie `validate_chain(full=True)` wymusza ponowne przeliczenie całego dziennika. Stan porównawczy żyje w obiekcie `Store`. Po restarcie nie zastępuje niezależnego punktu odniesienia.

## Osobny protokół pomiaru kosztu

Użyj nowego katalogu poza repozytorium. Skrypt zwraca niezerowy kod również po ukończonym pomiarze, który nie osiągnął progu kosztowego. Zachowaj wszystkie wyniki i sprawdź każdy katalog. Weryfikuj dopiero po zakończeniu pomiarów, aby weryfikator nie rywalizował z nimi o procesor.

```bash
AIOC=../ai-observability-cyclometer
OUT=$(mktemp -d)
for series in first repeat; do
  for block in trial confirm; do
    python -B scripts/quality/replay.py --aioc "$AIOC" --block "$block" --output "$OUT/$series-$block" ||
      printf 'Sprawdź wynik %s-%s\n' "$series" "$block"
  done
done
for series in first repeat; do
  for block in trial confirm; do
    python -B scripts/quality/verify.py "$OUT/$series-$block" --aioc "$AIOC" --output "$OUT/$series-$block.verified.json"
  done
done
```

Pierwszy wariant korzysta ze zwykłego silnika i indeksu całej migawki. Drugi stosuje nowy rdzeń z wymuszonym pełnym odczytem. Trzeci dopuszcza ponowne użycie pomiaru. Każdy pracuje z identycznym walidatorem dziennika. W każdym bloku jest 66 przypadków po trzy powtórzenia. Kolejność wariantów zmienia się cyklicznie. Blok potwierdzający korzysta z innych ziaren i pozostałych kombinacji wielkości oraz rodzin błędów.

Weryfikator czyta zamknięte bazy i odtwarza kwoty z ziaren. Sprawdza decyzje po każdym zdarzeniu, świadków, źródła, skutki i kompletność. `verified` oznacza spójność dowodów. `quality_gate` wymaga braku błędnych rozstrzygnięć, błędnych skutków i spraw końcowo nierozstrzygniętych. `block_meets_both_conditions` uwzględnia też oba pomiary kosztu. Wynik należy oceniać dla każdego z czterech bloków i względem obu kontroli.

| Zakres | Metryka | Warunek |
|---|---|---|
| Od oczekującej propozycji po zwolnienie stanu | Mediana sum czasu CPU po trzech powtórzeniach | Co najwyżej 80% kontroli |
| Od pokwitowania propozycji do skutku | Mediana p95 czasu rzeczywistego | Co najwyżej 105% kontroli |
| Cykl z przygotowaniem, eksportem, kompresją, odczytem dowodu i audytem | Średni czas CPU | Mniejszy od każdej kontroli |
| Ten sam cykl z doliczeniem udziału startu i zamknięcia | p95, pozycja 189 z 198 | Co najwyżej 105% kontroli |

Koszt otwarcia oraz pełnej końcowej kontroli i zamknięcia bazy przypisuje się po 1/66 do każdej sprawy z danej grupy, zarówno dla CPU, jak i czasu rzeczywistego. Poza zegarem pozostają porównanie między wariantami, zapis zbiorczego podsumowania i osobna kontrola zamkniętych baz. Próba nie mierzy ruchu HTTP, kolejek usług ani pracy modeli. Skrypt [report.py](../scripts/quality/report.py) może wygenerować kartę czasów dla jednej zaliczonej pary bloków. Karta pojedynczej pary nie potwierdza powtarzalności całego badania.

## Łączna kontrola powtórzeń

```bash
python -B scripts/quality/check_series.py "$OUT" --aioc "$AIOC"
```

Skrypt ponownie weryfikuje cztery katalogi, odrzuca zduplikowane podsumowania i wymaga tych samych źródeł oraz zgodnych planów obu powtórzeń. Pole `quality` dotyczy poprawności. Pole `all_thresholds_met` wymaga spełnienia wszystkich warunków w każdym bloku. Kod wyjścia 1 przy kompletnym raporcie oznacza, że co najmniej jeden warunek nie został spełniony.
