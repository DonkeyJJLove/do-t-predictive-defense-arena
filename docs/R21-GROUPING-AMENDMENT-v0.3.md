# R21 v0.3 — zamrożenie budowy sekwencji

**Status:** zmiana protokołu przed próbą walidacyjną i otwarciem holdoutu. To dokument projektowy i aktualizacja walidatora struktury, nie wynik eksperymentu ani ukończona prerejestracja. R21 v0.2 oraz wszystkie wcześniejsze wyniki pozostają niezmienione.

## Powód zmiany

Przegląd LSPR25 i towarzyszącego mu badania międzyrocznego ujawnił istotny czynnik zakłócający: wybór sposobu grupowania przepływów w sekwencje może sam silnie zmieniać jakość modelu. Jeżeli wariant R21 i jego komparator otrzymają inaczej zbudowane sekwencje, obserwowana różnica nie pozwoli odróżnić wkładu algorytmu od wkładu reprezentacji wejścia.

Dlatego w głównym porównaniu R21 należy zamrozić jeden identyczny strumień jednostek wejściowych dla wszystkich czterech ramion. Dotyczy to schematu zdarzeń, granic sesji, reguły kolejności zdarzeń, reguły zależności/klastrowania oraz transformacji przepływów w sekwencje. Każde ramię może inaczej wybierać lub analizować obserwacje dopiero po otrzymaniu tego samego wejścia. Jeżeli samo grupowanie ma być badanym czynnikiem, wymaga osobnego, skrzyżowanego eksperymentu i nie może być mieszane z podstawowym kontrastem R21.

## Nowe pola manifestu

Manifest wersji 0.3 wymaga `dataset.grouping` z następującymi wartościami:

- `unit_definition`: operacyjna definicja niezależnej sesji/scenariusza.
- `event_schema_sha256`: hash schematu i normalizacji surowych zdarzeń.
- `sequence_construction_sha256`: hash kompletnej, deterministycznej specyfikacji parsowania, grupowania i budowy sekwencji.
- `boundary_rule_sha256`: hash reguł początku i końca jednostki.
- `temporal_order_rule_sha256`: hash reguł czasu zdarzenia, czasu dostępności i kolejności; reguła ma wykluczać lookahead.
- `dependence_cluster_rule_sha256`: hash reguł łączenia powiązanych hostów, kampanii, scenariuszy i wspólnych źródeł błędu.
- `split_exclusivity_evidence_sha256`: hash audytu wykazującego, że klastry zależności nie przeciekają między development, validation i final.

Każde z czterech ramion zawiera `input_grouping_sha256`, które musi być równe `dataset.grouping.sequence_construction_sha256`. Niezgodność blokuje manifest. Hash wiąże artefakt z konfiguracją; sam nie poświadcza poprawności, kompletności ani naukowej niezależności danych.

Wersja 0.3 zachowuje progi, cztery ramiona, jednostkę wnioskowania, minimalną liczebność, budżety, komparator i metody statystyczne wersji 0.2. Dodaje kontrolę reprezentacji wejściowej, nie obniża żadnej bramki i nie nadaje istniejącym próbom nowego statusu.

## Zasada porównania

Wyniki główne liczy się na sparowanych jednostkach z tym samym skrótem wejściowej konstrukcji sekwencji. Zamrożony pipeline zapisuje dla każdej jednostki identyfikator, hash źródła, hash sekwencji, granice czasowe, klaster zależności i split. Losowanie kolejności ramion odbywa się po zamrożeniu tych danych. Obserwacje z tego samego przebiegu lub klastra nie zwiększają liczby niezależnych jednostek.

Jeśli badanie obejmie różne strategie grupowania, każda strategia musi zostać zastosowana do wszystkich porównywanych polityk na tych samych jednostkach. Efekt grupowania i efekt polityki raportuje się osobno wraz z interakcją. Nie wolno wybrać strategii po otwarciu finalnych etykiet ani przypisać całego zysku R21.

## Zastosowanie do LSPR23–25

LSPR23→LSPR24 może służyć wyłącznie do developmentu adaptera i reguł grupowania. W przeglądzie z 17 grudnia 2026 pliki LSPR25 były ograniczone; nie zostały pobrane ani przetworzone. Trzy roczne edycje nie stanowią same w sobie 400 niezależnych sesji, a zbiór przepływów nie dowodzi wieloźródłowej obserwowalności hostów i procesów. LSPR25 nie zostaje więc finalnym holdoutem R21.

Źródła i ograniczenia LSPR25: [notatka badawcza](https://github.com/DonkeyJJLove/writeups/blob/master/badania/predictive-observability/r21/lspr25-cross-year-test-2026-12-17.md). Przed jakimkolwiek testem finałowym trzeba pozyskać legalny dostęp do danych, odtworzyć granice i klastry z plików źródłowych, rozstrzygnąć różnice definicji częstości klasy pozytywnej oraz wykazać wymaganą liczebność niezależnych jednostek.

## Status kwalifikacji

Wersja 0.3 jest gotowa do włączenia do przyszłego zamrożenia protokołu, ale dopóki jej dokument, kod, dane, walidacja i manifest nie zostaną przypięte skrótami i niezależnie sprawdzone, nie wolno nazywać R21 prerejestrowanym w wersji 0.3 ani otwierać holdoutu. `STRUCTURALLY_READY` z walidatora oznacza wyłącznie zgodność kształtu JSON i pinów.

Wynik LSPR25 nie potwierdza przewagi Łosia. Jego praktyczna wartość dla R21 polega na wskazaniu mierzalnego confoundera, który trzeba kontrolować, zanim wynik porównania będzie interpretowalny.

## Źródła

- Dijk et al., [LSPR25, Zenodo](https://zenodo.org/records/17093949).
- Dijk et al., [Sequence Construction as a Primary Design Factor in Flow-Based Intrusion Detection](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6597680).
- Dijk et al., [LSPR24, Zenodo](https://zenodo.org/records/14900873).
