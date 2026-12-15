# Zakres danych i rola adaptera ARTEX

Potwierdzone wyniki dotyczą scenariuszy dokumentowych Areny. ARTEX pozostaje poza zakresem tych pomiarów.

Arena przyjmuje wyłącznie zamknięty katalog syntetycznych zakłóceń opisany w `arena/experiment.py`. Harmonogram i seed istnieją w osobnym wolumenie `truth-data`; obrońca nie ma do nich poświadczeń ani połączenia z interfejsem operatorskim. Dostęp do endpointu prawdy jest możliwy dopiero po zakończeniu biegu.

Przyszły adapter do zarejestrowanych scenariuszy musi mapować jedynie identyfikator z katalogu `SCENARIOS`, liczbę syntetycznych dokumentów i ograniczony seed. Nie może przyjmować adresu celu, komendy, skryptu, kodu wykonywalnego ani swobodnego opisu ataku. Każde rozszerzenie katalogu wymaga nowej wersji protokołu, testów kontraktu, kontroli zaślepienia oraz niezależnej prawdy referencyjnej.
