# Dowody potwierdzonych wyników Areny

## Cyklometr V3.2

[quality-v32.json](quality-v32.json) zawiera komplet 36 par przypadków, 15 skrótów plików źródłowych i podsumowanie kontroli. Każdy wpis w `manifest.cases` identyfikuje rodzinę, liczbę dokumentów i ziarno. Pola `verdict` i `published` podają decyzję oraz potwierdzony skutek. Pole `paired_decisions_sha256` umożliwia porównanie sekwencji ocen między powtórzeniami. Skróty końcowe dzienników dotyczą odrębnych baz z własnymi czasami i identyfikatorami.

**36/36 zgodnych par, 1292 porównania stanów, 72 potwierdzone skutki zapisu.** [Wyniki według rodzin](../docs/QUALIFICATION.md) i [instrukcja odtworzenia](../docs/QUALITY.md) opisują tę próbę bez modeli językowych. SHA-256 całego pliku wynosi `29091bcb2ea1b7ca8c305c921599f455eb0935735e87a0a657f8070018fbd59b`.

## Pozostałe kontrole z 14 grudnia

| Materiał | Zakres |
| --- | --- |
| [Kampania sześciu trybów](campaign-fresh-stream-1.json.gz) i [zestawienie](campaign-fresh-stream-1-summary.json) | Komplet 132 procesów wraz z ramionami kontrolnymi. Oba tryby egzekwujące reguły potwierdziły po 22 oczekiwane skutki. |
| [Przebieg uruchomienia](fresh-stream-lifecycle.json) i [źródła wersji V3](deployed-v3-source-manifest.json) | Tożsamość wersji i warunki uruchomienia kampanii. |
| [Izolacja obserwatora](observer-isolation-v3.json) i [testy wersji V3](tests-local.json) | Kontrole techniczne dla zapisanych w tych plikach wersji źródeł. |
| [Interfejs WWW](ui-verification-20261214.json) | 20 zakończonych powodzeniem kontroli w przeglądarce. [Opis sprawdzenia](../docs/UI_VERIFICATION.md). |

## Sprawdzenie z katalogu głównego

```bash
python -B scripts/verify_sources.py
python -B scripts/verify_evidence.py
python -B scripts/verify_blind_evidence.py
```

Pierwszy skrypt porównuje skopiowane moduły z przypiętymi źródłami. Drugi sprawdza [manifest](MANIFEST.json), pokwitowania V3.2 oraz odtwarza ocenę skutków z archiwum kampanii. Dla archiwum gzip obejmuje to skróty pliku i jego rozwiniętej treści, dostępne powiązania zdarzeń oraz kolejność prognoz. Eksport pojedynczego przebiegu obejmuje jego własne zdarzenia. Pełny dziennik SQLite jest sprawdzany podczas wykonywania próby V3.2.

Trzeci skrypt kontroluje [rozdzielenie źródeł i etykiet](../docs/BLIND_LOG_TRIAL.md) na zamrożonym materiale. W tym trybie nie uruchamia modelu. Żadne z tych poleceń nie wymaga Dockera ani dostępu do sieci.

## Zasada publikacji

Jednostką publikacji jest cała zakończona próba z planem, wszystkimi przypadkami i kontrolami. Dane robocze pozostają poza tym katalogiem publicznym. Do lokalnej pracy służy wyłączony z Git katalog `evidence/private/`. Zmiana algorytmu lub planu wymaga ponownego wykonania pełnej próby przed aktualizacją wyniku.
