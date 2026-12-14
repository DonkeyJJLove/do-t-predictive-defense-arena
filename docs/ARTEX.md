# Integracja eksperymentów

**Status eksperymentu z ARTEX: `NOT_EXECUTED`.** W opublikowanym etapie ARTEX nie otrzymał zadania badawczego. Nie istnieje w tym pakiecie sparowany przebieg działań ARTEX i ich wykrywania przez obrońcę. Wszystkie wyniki kontrolowanych zakłóceń odnoszą się do osobnego emulatora Areny.

Arena przyjmuje wyłącznie zamknięty katalog syntetycznych zakłóceń opisany w `arena/experiment.py`. Harmonogram i seed istnieją w osobnym wolumenie `truth-data`; obrońca nie ma do nich poświadczeń ani połączenia z interfejsem operatorskim. Dostęp do endpointu prawdy jest możliwy dopiero po zakończeniu biegu.

ARTEX na hoście został sprawdzony przez publiczne healthchecki i dokumentację bieżącej wersji. Nie potwierdzono izolowanego interfejsu do samych scenariuszy w formie wymaganej przez Arenę. Dlatego wykonawca używa przewidzianego w zadaniu odrębnego emulatora. Istniejące zadania ARTEX nie są zmieniane ani uruchamiane.

Przyszły adapter do zarejestrowanych scenariuszy musi mapować jedynie identyfikator z katalogu `SCENARIOS`, liczbę syntetycznych dokumentów i ograniczony seed. Nie może przyjmować adresu celu, komendy, skryptu, kodu wykonywalnego ani swobodnego opisu ataku. Każde rozszerzenie katalogu wymaga nowej wersji protokołu, testów kontraktu, kontroli zaślepienia oraz niezależnej prawdy referencyjnej.

Scenariusz naruszenia kontraktu nie dowodzi udziału zewnętrznego AI. Hipoteza autorstwa pozostaje nierozstrzygnięta, jeśli obserwowane dane nie pozwalają jej rozstrzygnąć.
