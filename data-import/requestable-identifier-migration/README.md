# PASTRL-798: migrazione "farmaco non richiedibile" all'identifier

Sposta il flag da `Medication.ingredient.isActive=false` all'identifier
`http://irccs.pascale.it/fhir/drug-supply/not-requestable|true`.

- Catalogo (senza tag `drug-supply|drug-supply-lot`): con almeno un ingrediente `isActive=false` (anche misto) aggiunge
  l'identifier se manca e toglie i valori `isActive=false`; gli ingredienti `isActive=true` restano.
- Lotti: se hanno `isActive=false` copiato, toglie solo `isActive` (nessun identifier), esito `lotto-pulito`.
- Ogni modifica e' una transaction PUT `If-Match` + Provenance `requestable-identifier-migration` (versione di partenza nel `reason`).
- Idempotente: la seconda esecuzione non modifica nulla. Esiti CSV: `da-aggiornare`, `aggiornata`, `gia-migrata`, `lotto-pulito`, `conflitto-412`, `errore`.

Uso (dry-run di default; il token solo da variabile d'ambiente):

    export FHIR_TOKEN=...
    python3 migra-richiedibile-identifier.py --fhir-url http://localhost:8080/fhir            # dry-run
    python3 migra-richiedibile-identifier.py --fhir-url http://localhost:8080/fhir --apply    # chiede conferma (--yes la salta)

Eseguire dal server che ospita l'HAPI oppure tramite tunnel SSH (`ssh -L 8080:localhost:8080 utente@server`): mai
inviare il token in chiaro su HTTP verso un host remoto.

Con `--apply`, prima di scrivere, lo script legge `/metadata` (deve essere HAPI, altrimenti exit 3) e conta i lotti
(0 lotti = exit 3, salvo `--senza-lotti`, normale in locale). Exit code 1 se ci sono esiti `conflitto-412` o `errore`.

Regole su identifier e lotti: il segnale conta solo con value esattamente `true`. Un farmaco con `isActive=false` riceve
l'identifier con value `true` (un identifier dello stesso system con altro value viene sostituito). Un farmaco SENZA
`isActive=false` non viene mai toccato, anche se ha un identifier con value diverso (regola piu' sicura: non diventa
non richiedibile). Dai lotti si toglie `isActive` qualunque valore, senza identifier.

**Avvertenza:** `--fhir-url` deve essere l'HAPI diretto, NON il servizio/gateway (che toglie i lotti dai Bundle e rifiuta le scritture).
Controllare l'host prima di `--apply`.

**Ordine di rilascio obbligatorio:** servizio, poi dashboard, poi migrazione.

Test (dalla radice del repo): `python3 -I -m unittest discover -s data-import/requestable-identifier-migration -p test_migra.py`
