# PASTRL-798 "Da richiedere" con identifier — Piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** sostituire `Medication.ingredient.isActive` come segnale "farmaco da richiedere" con un `Medication.identifier` R4 `drug-supply/not-requestable|true`, senza rompere i dati esistenti.

**Architecture:** il servizio studio-clinico legge l'identifier (con ripiego transitorio su "almeno un `isActive=false`") e non lo copia nei lotti; la dashboard lo scrive/toglie con un normale PUT (HAPI sostituisce gli identifier, a differenza dei tag), quindi nessuna logica di scrittura nel servizio e nessuna modifica a irccs-common/HAPI. Uno script di migrazione sposta i dati esistenti.

**Tech Stack:** Java 21 / Quarkus 3.19 / HAPI FHIR R4 (studio-clinico), TypeScript/React/Vitest (dashboard), Python 3 stdlib + unittest (migrazione).

**Spec:** `irccs-docker/docs/superpowers/specs/2026-12-21-farmaco-richiedibile-tag-design.md`

## Global Constraints

- Segnale: `Medication.identifier` con `system = http://irccs.pascale.it/fhir/drug-supply/not-requestable` (`DrugSupplyRules.BASE + "drug-supply/not-requestable"`), `value = "true"`. Assenza = da richiedere.
- Nessuna extension nuova, nessun SearchParameter nuovo, nessuna modifica a irccs-common né a HAPI, niente `$meta-delete`.
- Non toccare `group_ids`, `X-Context-Token`, isolamento studi/centri.
- Ripiego di lettura: non richiedibile se **almeno un** ingrediente ha `isActive=false` (regola attuale, fissata da `DrugCatalogTest` e `medicationForm.test.ts`).
- Commenti e log in italiano; log senza token, nomi o email; nessuna stringa UI hardcoded (i18n it/en).
- Repo e branch: `irccs-microservice-studio-clinico`, `irccs-react-dashboard`, `irccs-docker`, ognuno su `feature/PASTRL-798-farmaco-richiedibile`. Nessun commit/push senza ok dell'utente. Nessuna traccia di Claude nei commit.
- Ordine: pascale-local, poi staging (VPN, `ssh pascale-staging`). Rilascio: servizio, poi dashboard, poi migrazione. Due revisioni (piano fatta, codice finale).

## Review Focus

- Identifier presente ma `isActive=true` o assente: non richiedibile (l'identifier vince).
- Farmaco senza identifier con almeno un ingrediente `isActive=false` (non migrato, anche misto): resta non richiedibile.
- Riattivare dalla dashboard un farmaco non migrato: `isActive=false` eliminato, identifier tolto, il farmaco torna richiedibile.
- Un lotto non porta né l'identifier né `isActive` del farmaco da cui nasce; i lotti già creati con `isActive=false` vengono puliti dalla migrazione.
- Migrazione: doppia esecuzione = 0 modifiche; 412 saltato e riportato; i farmaci già richiedibili e senza `isActive=false` non si toccano.
- Un utente senza ruolo `medication:*` non può cambiare il segnale (la rotta del catalogo è già protetta).
- Stesso farmaco usato da due studi (uno esistente, uno nuovo): stessa richiedibilità in entrambi, nessun intervento per il nuovo studio.
- Identifier duplicati o con valore diverso da `"true"` su un farmaco: dopo il salvataggio ne resta uno solo, gli altri identifier del farmaco non cambiano.

---

### Task 1: Servizio — lettura del segnale e lotti senza flag

**Files:**
- Modify: `irccs-microservice-studio-clinico/src/main/java/org/quarkus/service/drugsupply/DrugCatalog.java` (riga ~63, `of`; Javadoc riga ~42)
- Modify: `irccs-microservice-studio-clinico/src/main/java/org/quarkus/service/drugsupply/DrugSupplyLots.java` (`newLot`, riga ~162)
- Modify: `irccs-microservice-studio-clinico/src/main/java/org/quarkus/controller/MedicationController.java` (Javadoc riga ~26)
- Test: `.../src/test/java/org/quarkus/service/drugsupply/DrugCatalogTest.java`, `.../DrugSupplyLotsTest.java`

**Interfaces:**
- Produces: `public static final String NOT_REQUESTABLE_SYSTEM = DrugSupplyRules.BASE + "drug-supply/not-requestable";` e `public static boolean isRequestable(Medication m)` in `DrugCatalog` (false se ha l'identifier con quel sistema, oppure se almeno un ingrediente ha `isActive=false`); `DrugCatalog.of` usa `isRequestable`.

- [ ] **Step 1: Test falliti** in `DrugCatalogTest`: `nonRichiedibileConIdentifier`, `identifierVinceSuIsActiveTrue`, `ripiegoAlmenoUnIsActiveFalse` (anche misto), `senzaNullaRichiedibile`. In `DrugSupplyLotsTest`: `newLotNonCopiaIsActiveNeIdentifier` (farmaco con identifier e `isActive=false` → l'ingrediente del lotto non ha `isActive` e il lotto non ha l'identifier). I test esistenti `DrugCatalogTest:55-60` restano veri.
- [ ] **Step 2: Eseguire** `mvn -q test -Dtest=DrugCatalogTest,DrugSupplyLotsTest` in `irccs-microservice-studio-clinico`; atteso FAIL.
- [ ] **Step 3: Implementare** `isRequestable` e usarlo in `of`; in `newLot` azzerare `isActive` sull'ingrediente copiato (`setIsActiveElement(null)`); aggiornare i Javadoc citati.
- [ ] **Step 4: Eseguire** `mvn -q test -Dtest='DrugSupply*Test,DrugCatalogTest'` poi `mvn -q test`; atteso PASS.

### Task 2: Servizio — normalizzazione del segnale nella rotta del catalogo

**Files:**
- Create: `irccs-microservice-studio-clinico/src/main/java/org/quarkus/service/drugsupply/RequestableIdentifier.java`
- Modify: `irccs-microservice-studio-clinico/src/main/java/org/quarkus/controller/MedicationController.java` (`create`, `update`: accanto a `withoutInUseTag`)
- Test: `.../src/test/java/org/quarkus/service/drugsupply/RequestableIdentifierTest.java`, `.../DrugCatalogTest.java` (caso due studi)

**Interfaces:**
- Consumes: `DrugCatalog.NOT_REQUESTABLE_SYSTEM`.
- Produces: `public static Medication RequestableIdentifier.normalize(Medication m)`: al più un identifier con `system == NOT_REQUESTABLE_SYSTEM` e `value == "true"`; se ce n'è almeno uno con quel sistema ne resta uno con valore `"true"`; non tocca gli altri identifier; non aggiunge nulla se non c'era.

- [ ] **Step 1: Test falliti** `RequestableIdentifierTest`: `duplicatiRidottiAUno`, `valoreDiversoNormalizzatoATrue`, `altriIdentifierInvariati`, `senzaSegnaleNonAggiungeNulla`. In `DrugCatalogTest`: `stessoFarmacoStessaRichiedibilitaInDueStudi` (la stessa `Medication` letta da due elenchi di studio dà lo stesso `Drug.requestable`).
- [ ] **Step 2: Eseguire** `mvn -q test -Dtest=RequestableIdentifierTest,DrugCatalogTest`; atteso FAIL.
- [ ] **Step 3: Implementare** `normalize` e chiamarlo in `create`/`update` dopo il parse del payload e prima di `checkMedicationWrite`/`super.*` (ri-serializzare il payload come fa `withoutInUseTag`). Verificare che `DrugSupplyEnforcer.checkMedicationWrite`, `SyncAuthFlow` e `GenericController` non tolgano né rifiutino l'identifier.
- [ ] **Step 4: Eseguire** `mvn -q test`; atteso PASS.

### Task 3: Dashboard — scrittura e lettura del segnale

**Files:**
- Modify: `irccs-react-dashboard/src/pages/MedicationAdmin/medicationForm.ts` (`withRequestable`, `toMedication`: righe ~29, 121, 137)
- Modify: `irccs-react-dashboard/src/fhir/service/Medication/MedicationClient.ts` (`isMedicationRequestable`, riga ~15 e commento riga ~14)
- Modify: `irccs-react-dashboard/src/fhir/service/DrugSupply/drugCatalog.ts` (`isMedicationRequestable`, riga ~59 e commento riga ~58)
- Test: `.../MedicationAdmin/medicationForm.test.ts`, `.../DrugSupply/drugCatalog.test.ts`, `.../DrugSupply/drugSupplyFhirApi.test.ts`

**Interfaces:**
- Produces: costante `NOT_REQUESTABLE_SYSTEM = "http://irccs.pascale.it/fhir/drug-supply/not-requestable"`; **un'unica** `isMedicationRequestable(m)` (le due copie attuali importano da un solo file): false se ha l'identifier o se almeno un ingrediente ha `isActive===false`; `withRequestable(m, requestable)`: false → aggiunge l'identifier (`value "true"`) se manca; true → toglie l'identifier ed elimina `isActive===false` dagli ingredienti; non scrive mai `isActive=true/false`.

- [ ] **Step 1: Test falliti** (Vitest): `requestable false aggiunge l'identifier e non scrive isActive`, `requestable true toglie l'identifier ed elimina isActive false` (anche su dato non migrato), `isMedicationRequestable legge identifier e ripiego (anche misto)`, `toMedication con keepProduct usa l'identifier`, e in `drugSupplyFhirApi.test.ts` `requestableDrugsOf` con identifier; aggiornare le attese esistenti su `ingredient[].isActive` (`medicationForm.test.ts:40,81`).
- [ ] **Step 2: Eseguire** `npx vitest run src/pages/MedicationAdmin src/fhir/service/DrugSupply`; atteso FAIL.
- [ ] **Step 3: Implementare** nei 3 file come da Interfaces.
- [ ] **Step 4: Eseguire** gli stessi test, `npx tsc --noEmit` e `npm test -- --run`; atteso PASS (gli errori tsc pre-esistenti noti non aumentano).

### Task 4: Script di migrazione

**Files:**
- Create: `irccs-docker/data-import/requestable-identifier-migration/migra-richiedibile-identifier.py`, `test_migra.py`, `README.md`

**Interfaces:**
- Produces: CLI `--fhir-url` (obbligatorio, HAPI diretto), `--apply`, `--yes`, `--report`; token solo da `FHIR_TOKEN`. Esiti CSV: `da-aggiornare`, `aggiornata`, `gia-migrata`, `lotto-pulito`, `conflitto-412`, `errore`.

- [ ] **Step 1: Test falliti** (`python3 -I -m unittest discover -s . -p test_migra.py`): selezione catalogo (almeno un `isActive=false`, anche misto), lotti (solo pulizia di `isActive`, senza identifier), trasformazione (identifier aggiunto, `isActive=false` rimossi, resto invariato), idempotenza, Provenance (`activity=requestable-identifier-migration`, versione di partenza nel `reason`; i farmaci di catalogo non hanno `group_ids`: copiarli solo se presenti), 412 saltato, paginazione senza seguire altri host, nessun token nei log.
- [ ] **Step 2: Eseguire** i test; atteso FAIL.
- [ ] **Step 3: Implementare** sul modello di `irccs-docker/data-import/drug-supply-lot-backfill/backfill-spedizioni-lotti.py` (transaction con PUT `If-Match` + Provenance, dry-run di default, conferma host).
- [ ] **Step 4: Eseguire** i test; atteso PASS.

### Task 5: Documentazione

**Files:**
- Modify: `irccs-docker/docs/modules/ROOT/pages/richiesta-farmaco.adoc`

- [ ] **Step 1:** sostituire il testo su `ingredient.isActive` con l'identifier `not-requestable`, la lettura con ripiego, la migrazione e l'ordine di rilascio (servizio, dashboard, migrazione); aggiungere il limite "flag globale sul catalogo" e il TTL di 30 s della cache di prontezza; togliere la voce "da richiedere usa `ingredient.isActive`" dai Limiti noti.
- [ ] **Step 2:** `grep -n "isActive" richiesta-farmaco.adoc` non deve lasciare riferimenti obsoleti.

### Task 6: Prove — pascale-local poi staging (nessun codice)

- [ ] **Step 1 (locale):** ricostruire e riavviare solo studio-clinico e dashboard di pascale-local (niente `mvn install` durante l'avvio); dry-run migrazione, `--apply`, seconda esecuzione 0 modifiche.
- [ ] **Step 2 (locale, API):** disattivare un farmaco di prova (identifier aggiunto), riattivarlo (identifier tolto, nessun `isActive=false`), nuovo lotto senza flag, `GET ResearchStudy/{id}/drug-supply/drugs` coerente, `Medication?identifier=<sistema>|true` lo trova. Attendere 30 s (cache) o usare `fresh`.
- [ ] **Step 3 (staging):** dopo ok dell'utente e nell'ordine servizio, dashboard, migrazione; atteso 1 farmaco non richiedibile (`bevacizumab`); stesse prove API; riportare l'esito in PASTRL-798.

## Auto-revisione

Copertura spec: lettura+ripiego+lotti (T1), passaggio dal controller (T2), dashboard (T3), migrazione (T4), doc (T5), rilascio e prove (T6). Il ripiego su `isActive` si toglie in un rilascio successivo (fuori da questo piano, come da spec).
