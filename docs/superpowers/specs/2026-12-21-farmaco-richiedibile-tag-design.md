# PASTRL-798 — "Da richiedere" senza `Medication.ingredient.isActive` (design breve)

Data: 2026-12-21. Epica PASTRL-341. Origine: analisi conformità FHIR R4 di PASTRL-789. Design approvato dall'utente;
scelta del segnale rivista dopo la revisione del piano (vedi "Approcci").

## Perché
Il flag "farmaco da richiedere" è scritto in `Medication.ingredient.isActive`. In R4 quel campo indica principio attivo o
eccipiente: `false` dichiara che il farmaco è fatto di soli eccipienti, un dato clinico falso che il validatore non
segnala. Va tolto e sostituito con un costrutto R4 corretto, senza extension e senza rompere i dati esistenti.

## Obiettivi
- Segnale "non richiedibile" come `Medication.identifier` standard, ricercabile con `identifier=sistema|valore`.
- Servizio e dashboard leggono/scrivono solo il nuovo segnale; `isActive` non si tocca più.
- Migrazione dei dati esistenti ripetibile e tracciata.

## Non obiettivi / anti-obiettivi
- Nessun "richiedibile per studio" (`ActivityDefinition`/`List`): evoluzione futura, ticket a parte.
- Nessuna modifica a `group_ids`, `X-Context-Token`, isolamento studi/centri, e **nessuna modifica a irccs-common né a HAPI**.
- Nessuna extension nuova, nessun SearchParameter nuovo. Non si usa `$meta-delete` (negato da `RegulatoryTagInterceptor`).

## Approcci considerati
1. `meta.tag` `not-requestable`: semanticamente il più pulito, ma HAPI mantiene i tag a ogni PUT; per riattivare serve
   `$meta-delete`, negato a chi non è il chiamante regolatorio. Richiederebbe un'eccezione in irccs-common (scartato dall'utente).
2. `tag_storage_mode: INLINE`: cambio globale di HAPI, rischio su `meta.security` (scartato).
3. `Medication.status=inactive`: R4 lo esclude per l'appartenenza a un formulario (scartato).
4. **`Medication.identifier` (scelto, opzione "segnale che il PUT sostituisce"):** nessun cambio all'infrastruttura, si
   aggiorna con un normale PUT, si cerca nativamente. Precedente nel codice: gli identifier sono già marcatori
   ricercabili (`drug-supply/lot-of-study/<studio>`, `delivery-of-order/<studio>`).
5. Per studio (`ActivityDefinition`/`List`): risolve il limite multi-studio, ma è un artefatto nuovo (evoluzione).

## Design
- Segnale: `Medication.identifier` con `system = http://irccs.pascale.it/fhir/drug-supply/not-requestable` e `value = "true"`
  (`DrugSupplyRules.BASE + "drug-supply/not-requestable"`). Presente solo sui farmaci non richiedibili; **assenza = da richiedere**.
- **Servizio (studio-clinico):**
  - `DrugCatalog.of`: non richiedibile se ha l'identifier, oppure (ripiego transitorio, stessa regola di oggi) se **almeno
    un** ingrediente ha `isActive=false`.
  - `DrugSupplyLots.newLot`: il lotto non copia più `isActive` né l'identifier.
  - `MedicationController` (create/update): normalizza il segnale con una funzione pura `RequestableIdentifier.normalize`:
    al più **un** identifier con quel sistema e valore esatto `"true"`; duplicati e valori diversi vengono ripuliti. Il
    farmaco non perde altri identifier. Così il segnale resta univoco e leggibile anche se più client scrivono il farmaco.
- **Dashboard:** `withRequestable`/`toMedication` aggiungono o tolgono l'identifier e **eliminano `isActive===false`** (così
  riattivare un dato non migrato funziona); `isMedicationRequestable` (2 copie) condivide una sola implementazione, che legge
  identifier con ripiego "almeno un `isActive=false`". Nessuna stringa UI nuova.
- **Migrazione:** script in `irccs-docker/data-import/` (stile `drug-supply-lot-backfill`): dry-run di default, `--apply`
  con conferma host, `If-Match`, `Provenance` (`activity=requestable-identifier-migration`), token da env, CSV senza dati
  personali. Catalogo: ogni `Medication` con **almeno un** ingrediente `isActive=false` riceve l'identifier e perde i valori
  `isActive=false`. Lotti: tolto `isActive` copiato (esito `lotto-pulito`), senza identifier. Ripetibile con 0 modifiche.
- **Rilascio (ordine obbligatorio):** servizio, poi dashboard, poi migrazione. Il ripiego su `isActive` si toglie in un
  rilascio successivo. La cache di prontezza (TTL 30 s, per replica) si aggiorna da sola dopo la migrazione.
- **Dati noti:** staging 8 farmaci di catalogo (1 non richiedibile: `bevacizumab`), locale 4 (nessuno). Prod da verificare.

## Conformità
FHIR R4: identifier standard, nessuna extension. Scope/gruppi: invariati (il catalogo non ha `group_ids`). Quarkus: logica
nel servizio proprietario della rotta, nessun segreto, log in italiano senza dati personali.

## Studi presenti e futuri
I farmaci di uno studio derivano dalle terapie del suo disegno (`StudyDrugs`) e puntano alle `Medication` del catalogo,
che è condiviso. Il segnale sta sul farmaco del catalogo, quindi vale per **ogni studio che lo usa, presente o futuro**,
senza configurazione per studio e senza migrazione quando nasce un nuovo studio. Test dedicato: stesso farmaco in due
studi → stessa richiedibilità. Un comportamento diverso per studio è l'evoluzione con `ActivityDefinition` (ticket a parte).

## Limiti noti
Il flag resta globale sul catalogo condiviso (non per studio): evoluzione con `ActivityDefinition`. Un identifier come
flag è un marcatore, non un'identità del prodotto: documentarlo.

## Lasciato al builder
Nome della costante; verificare che `SyncAuthFlow`/`checkMedicationWrite`/`GenericController` non tolgano né rifiutino
l'identifier in ingresso; test unitari servizio e dashboard.
