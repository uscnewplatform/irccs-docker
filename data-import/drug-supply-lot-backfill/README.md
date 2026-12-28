# PASTRL-789: backfill identifier di lotto sulle spedizioni

Le SupplyDelivery di lotto spedite prima del registro lotti non hanno l'identifier
`http://irccs.pascale.it/fhir/drug-supply/lot/<studio>|<numero normalizzato>`: la *Ricerca lotto* non le trova.
Lo script lo aggiunge (solo l'identifier, niente extension `drug-supply-lot`: le giacenze non cambiano) quando
esiste esattamente un lotto del registro con stesso numero normalizzato, stesso farmaco e stessa scadenza.
Anche le annullate con merce rientrata ricevono il solo identifier (esito `aggiornata-annullata` nel CSV): il servizio le tiene ricercabili e un ritiro lotto deve trovarle; le giacenze non cambiano (`shippedByLot`/`everShipped` leggono solo l'extension). Spedizioni senza lotto o con più candidati non vengono toccate (solo riportate).

Ogni modifica è una transaction: PUT con `If-Match` + Provenance di migrazione (attività `lot-identifier-backfill`,
entity = la spedizione (senza versione, HAPI la toglie) e versione di partenza nel testo del reason, stessi `group_ids`). 412/409 = saltata e riportata. Idempotente.

**`--fhir-url` deve essere l'HAPI diretto** (es. `http://localhost:8080/fhir`), NON il gateway del microservizio:
`DrugSupplyEnforcer` toglie i lotti dai Bundle e rifiuta le scritture. Con `--apply` e nessun lotto trovato lo script si ferma.

    export FHIR_TOKEN=...        # solo da variabile d'ambiente
    python3 backfill-spedizioni-lotti.py --fhir-url https://host/fhir               # dry-run
    python3 backfill-spedizioni-lotti.py --fhir-url https://host/fhir --apply       # chiede conferma (--yes per saltarla)
    # opzioni: --study <id> per un solo studio, --report file.csv

Il report CSV (spedizione, studio, ordine, lotto, esito) non contiene nomi di persone. Prima in dry-run, verificare
l'host, poi `--apply`. Test: `python3 -I -m unittest discover -s . -p "test_backfill.py" -v`.

Note: per le spedizioni sistemate il nome del farmaco nella *Ricerca lotto* resta vuoto (`drugOfLot` legge l'extension
`drug-supply-lot`, che per scelta non viene aggiunta). Un errore su una spedizione (rete, 404/410 sulla SupplyRequest, timeout) dà esito `errore` e si continua;
il report è scritto studio per studio.

Righe vecchie: le SupplyRequest precedenti hanno solo `itemCodeableConcept` (coding `requestable-drug` + testo), senza
coding `drug-supply/medication`. Lo script risolve il farmaco dal testo come `DrugCatalog.find` (chiave = trim, spazi
ripetuti, minuscolo) confrontandolo con nome base e ingredienti delle Medication di catalogo dei lotti dello studio.
Il match resta valido solo con numero lotto, scadenza e farmaco uguali e candidato unico; nessuna corrispondenza =
`nessuno`, due farmaci con lo stesso nome = `ambiguo`. Limite: non si usa il nome con dosaggio/forma come alias; un
testo che lo contiene dà `nessuno` (mai un match sbagliato).
