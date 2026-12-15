# Lokalne dane operatora

Wyniki pomiarów, pokwitowania i archiwa odkładaj w `evidence/private/` poza kontrolą wersji. Plik `web/quality.json` zasila widok operatora wyłącznie w danej instalacji. [Instrukcja testów](../docs/QUALITY.md) opisuje sposób przygotowania danych.

Polecenie `python scripts/verify_evidence.py` kontroluje, czy katalog publiczny jest wolny od raportów, i sprawdza mechanizm oceny na wejściu wygenerowanym w pamięci. Do kontroli zachowanego archiwum z manifestem służy `python scripts/verify_evidence.py --directory evidence/private/ARCHIWUM`. Wskaż katalog zawierający manifest i należące do niego pliki.

Kryteria oceny wynikają z [protokołu](../docs/PROTOCOL.md). Zgodność archiwum, poprawność aplikacji, odpowiedzi modeli i koszt wykonania mają oddzielne kryteria.
