# Richiesta farmaco: completamento PASTRL-790 — Piano di implementazione

> **Per gli agenti:** SUB-SKILL OBBLIGATORIA: superpowers:subagent-driven-development (consigliata) o superpowers:executing-plans, task per task. I passi usano le caselle (`- [ ]`).

**Obiettivo:** chiudere le richieste di PASTRL-790 ancora mancanti, compreso il commento del cliente del 22/12/2026, e gestire dosaggio, forma e contenuto della confezione dei farmaci.

**Architettura:** il servizio `irccs-microservice-studio-clinico` resta l'unico che scrive; la dashboard manda la bozza e legge le risorse FHIR. I dati nuovi stanno in campi R4 standard delle risorse contenute già esistenti. Nessun microservizio, endpoint o permesso Keycloak nuovo.

**Tecnologie:** Java 21, Quarkus, HAPI FHIR R4, JUnit; React 18, TypeScript, MUI, Vitest, jsPDF; Playwright.

**Specifica:** https://infocube.atlassian.net/browse/PASTRL-790 (descrizione e commento 90736) e mock https://claude.ai/artifact/2W1gi4b462HtX7G9zzw4Z3 (approvato il 22/12/2026).

## Percorsi

- `SC` = `irccs-microservice-studio-clinico/src/main/java/org/quarkus/service/drugsupply`
- `SCT` = `irccs-microservice-studio-clinico/src/test/java/org/quarkus/service/drugsupply`
- `DS` = `irccs-react-dashboard/src/fhir/service/DrugSupply`
- `UI` = `irccs-react-dashboard/src/pages/DrugSupply`

## Vincoli globali

- **Nessuna extension FHIR nuova.** Quelle esistenti restano.
- Commenti e log in italiano; nei log mai nomi, email o indirizzi.
- Nessun testo UI fisso: sempre `t()`, chiavi in `public/locales/it` e `en`.
- Le richieste già salvate si leggono come oggi: ogni campo nuovo può mancare.
- Il servizio ricontrolla tutto ciò che controlla la dashboard, con le stesse chiavi d'errore.
- Ruoli calcolati per studio: la stessa organizzazione può essere sponsor in uno e centro in un altro.
- Lavoro su `develop`; nessun commit, push o installazione senza OK dell'utente. I passi "Commit" preparano il messaggio e si fermano lì finché l'OK non c'è.
- Server e dashboard si rilasciano insieme (la bozza cambia forma).
- Test Java: `mvn clean test -Dtest=...` (mai incrementale). Test dashboard: `npx vitest run <file>`.

## Decisioni

| Tema | Decisione |
|---|---|
| Referente | È chi è collegato: Practitioner attivo con `identifier` = `sub` del token, del centro. Lo ricava il servizio; `center.requesterId` si ignora in creazione. Tra più Practitioner con lo stesso `sub` vale quello del centro attivo. In modifica resta quello della richiesta, anche se non più attivo. Telefono assente dal profilo: avviso, non blocco |
| Sperimentatore principale | Scelto tra le persone del centro; salvato in `Organization.contact` con purpose `principal-investigator` (già letto dalla dashboard). Precompilato dall'ultima richiesta per nome, solo se corrisponde a una sola persona |
| Titoli | `HumanName.prefix` del contatto salvato, insieme a `family` e `given` copiati dal Practitioner; `text` = prefix + nome (in R4 `text` non può contenere dati assenti dalle parti). Proposto da `Practitioner.name.prefix`, modificabile nella richiesta. Valori: `Dr.`, `Dr.ssa`, `Prof.`, `Prof.ssa`, `Sig.`, `Sig.ra`, vuoto. Il profilo non si modifica |
| Unità operativa | `Organization.name` della contenuta `farmacia` (oggi fisso "Farmacia") |
| Azienda ospedaliera | `Organization` contenuta `azienda`, `partOf` `#centro`; `farmacia.partOf` diventa `#azienda`. Il legame con `#centro` serve a tenerlo referenziato (dom-3): spiegarlo nella guida |
| Via e civico | `Address.line[0]` = via, `line[1]` = civico |
| Edificio e piano | `Location` contenute `edificio` (`physicalType` `bu`) e `piano` (`physicalType` `lvl`), CodeSystem `http://terminology.hl7.org/CodeSystem/location-physical-type`; `sede.partOf` → `#piano` → `#edificio`. Se manca il piano, `sede.partOf` → `#edificio` |
| Indirizzo completo | `Address.text` contiene solo via, civico, CAP, città, provincia. La stringa con UO, azienda, edificio e piano si compone in lettura (dashboard, PDF, email, storia) |
| Obbligatori indirizzo | UO, azienda, via, civico, CAP, città, provincia. Facoltativi: edificio, piano |
| Orari | `Location.hoursOfOperation`: una voce per fascia, stessi giorni, massimo 2 fasce. `Location.description` resta, composto dal servizio |
| Prima richiesta | Per centro **e** farmaco nello studio. Le richieste annullate o rifiutate non contano. Solo aiuto alla compilazione: il servizio chiede i due numeri sempre |
| Dosaggio, forma, confezione: catalogo | `Medication.ingredient[0].strength` e `Medication.form` (già usati) e `Medication.amount` (Ratio: 28 compresse / 1 confezione). Ogni combinazione è una `Medication` a sé, con i propri lotti |
| Obbligo nel catalogo | Nel dialogo Farmaci, per i farmaci "Da richiedere". Quelli già a catalogo e incompleti restano richiedibili, con avviso non bloccante al coordinatore |
| Farmaco già in uso | Un dato mancante si può completare; uno presente non si cambia né si toglie |
| Dosaggio, forma, confezione: richiesta | Copiati dal catalogo in `SupplyRequest.parameter`: `strength` e `dose-form` (`valueCodeableConcept`), `package-content` (`valueQuantity`). Fotografia del momento: il catalogo può cambiare, la richiesta no |
| Consegna confermata | `Task.restriction.period.end`; la data chiesta dal centro non si tocca. Giorno lavorativo, da oggi in poi, anche sotto i 5 giorni. Se diversa dalla richiesta serve il motivo, salvato nella nota. Campo assente = nessun controllo e nessuna `restriction`. In "Modifica richiesta": da confermare → la data chiesta è in sola lettura; già confermata → si cambia solo quella confermata |
| Blocco documento | Resta per lo stesso farmaco (già fatto) |
| Lotti | Il centro non vede più lotti e scadenze disponibili: scheda tolta e risposta del servizio senza lotti. Ricerca lotto, tracciamento e dettaglio delle proprie forniture restano |
| Avviso "Scadenza" ai centri | Il coordinatore scrive il testo (precompilato); il servizio aggiunge per ogni destinatario i soli lotti **spediti al suo centro** in scadenza, senza giacenze. Vale per l'invio manuale e per quello automatico. Chi gestisce il farmaco continua a ricevere l'elenco completo |

## Punti critici da provare

1. Utente con permesso ma senza Practitioner nel centro (es. superadmin): messaggio chiaro, non un errore generico → Task 1 e 5.
2. Richiesta vecchia aperta in modifica: "Via Roma 1" senza civico, orari a testo libero → campi mancanti da completare, nessun dato inventato → Task 2, 3 e 5.
3. "Ripeti richiesta": giacenza e pazienti vecchi non si copiano → Task 4.
4. Conferma, annullo e riapertura: la consegna confermata vecchia sparisce → Task 6.
5. Fascia oraria al contrario (13:00-10:00) o fasce sovrapposte: rifiutata → Task 2 e 3.
6. Farmaco vecchio senza dosaggio, forma o contenuto: si richiede ancora, voci mostrate con "—", nessun totale calcolato → Task 3C e 5.
7. Due confezioni dello stesso farmaco (28 e 56): distinte nella scelta, nella terapia, nei lotti e nel report → Task 3B, 3C e 7.

---

### Task 1: Servizio — persone, titoli e referente dal profilo

**File:** Modifica `SC/DrugSupplyPayloads.java`, `SC/DrugSupplyOrders.java`, `SC/DrugSupplyOrderPlan.java`, `SC/DrugSupplyOrderEdit.java`; Test `SCT/DrugSupplyOrdersTest.java`, `SCT/DrugSupplyOrderPlanTest.java`, `SCT/DrugSupplyOrderEditTest.java`, `SCT/DrugSupplyNotifierTest.java`.

**Produce:**
- `Center(String requesterId, String studyNurseId, String principalInvestigatorId, String requesterTitle, String studyNurseTitle, String principalInvestigatorTitle)`; restano i costruttori corti.
- `Pharmacy` con in coda `String directorTitle, String receiverTitle`.
- `Person(String id, String name, String phone, String title, String family, List<String> given)`; resta il costruttore a 3 campi.
- `newRequest(...)` prende `Person principalInvestigator` in coda; resta la firma attuale come overload.
- `DrugSupplyOrderPlan.TITLES: Set<String>`.
- `GET requesters`: le persone tornano con `name.prefix`; quella collegata ha anche `identifier` = `sub`, le altre nessun identifier.

- [ ] Test, falliscono: `createUsaIlPractitionerCollegato` (body con `requesterId` di un altro: salvato quello del token); `createSenzaPractitionerDelCentro` → 422 `drugSupply.requester.noProfile`; `titoloSalvatoInPrefix` (`prefix[0]` = `Dr.ssa`, `family` = `Prova`, `given[0]` = `Carla`, `text` = `Dr.ssa Carla Prova`); `titoloNonAmmesso` → 422 `drugSupply.field.title`; `sperimentatoreObbligatorio` → 422 `drugSupply.field.principalInvestigator`; `editMantieneIlReferente` anche disattivato; `duePractitionerStessoSub` (vale quello del centro attivo); `validateDraftSenzaRequesterId` non dà errore; `requestersNonEspongeIdentifierAltrui`.
- [ ] `mvn clean test -Dtest='DrugSupply*Test'` → falliscono i nuovi.
- [ ] Implementa. Ricerca come `TokenResource.findPractitionerId` (`identifier=<sub>`, `active=true`), poi stesso controllo di centro di `person(...)`. `DrugSupplyOrderPlan.validateDraft` non controlla più `requesterId`. Aggiungi sperimentatore e titoli a `DrugSupplyOrderEdit.fields`.
- [ ] Stesso comando → tutti verdi.
- [ ] Commit: `feat(PASTRL-790): referente dal profilo, sperimentatore e titoli nella richiesta farmaco`

### Task 2: Servizio — indirizzo e orari strutturati

**File:** Modifica `SC/DrugSupplyPayloads.java`, `SC/DrugSupplyOrderPlan.java`, `SC/DrugSupplyOrderEdit.java`, `SC/DrugSupplyRules.java` (`checkSnapshot`); Test `SCT/DrugSupplyOrderPlanTest.java`, `SCT/DrugSupplyOrderEditTest.java`, `SCT/DrugSupplyRulesTest.java`, `SCT/DrugSupplyOrdersTest.java` e `SCT/DrugSupplyNotifierTest.java` (bozze di prova coi campi nuovi).

**Consuma:** `Pharmacy` del Task 1. **Produce:**
- `Pharmacy` con in coda `String unit, String hospital, String houseNumber, String building, String floor, List<String> receivingDays, List<TimeSlot> receivingSlots`; `receivingHours` del corpo ignorato.
- `TimeSlot(String from, String to)`, formato `HH:mm`. Giorni: codici R4 `mon`…`sun`.
- `DrugSupplyOrderPlan.addressText(Pharmacy)` (completo, per storia ed email), `postalText(Pharmacy)` (per `Address.text`), `hoursText(Pharmacy)`.
- Chiavi `drugSupply.field.stock` e `drugSupply.field.patients` al posto di `drugSupply.field.quantities` per giacenza e pazienti mancanti o negativi; `quantities` resta per le confezioni.

- [ ] Test, falliscono:

```java
assertEquals("SC Farmacia, Ospedale di prova, Via di Prova 11, Edificio B, piano -1, 80147 Napoli (NA)", addressText(p));
assertEquals("Via di Prova 11, 80147 Napoli (NA)", postalText(p));
assertEquals("Lun, Mar, Ven 10:00-13:00 e 14:30-16:00", hoursText(p));
```

  e `sedeSenzaExtensionNuove` (contenute, `partOf`, `physicalType`, `line`, `hoursOfOperation` come da Decisioni); `soloEdificio`; `soloPiano` (`piano` senza `partOf`); `senzaEdificioEPiano` (nessuna `Location` in più); `fasciaAlContrario`, `fasceSovrapposte`, `treFasce`, `nessunGiorno` → 422 `drugSupply.field.receivingHours`; campi obbligatori vuoti → 422 `drugSupply.field.pharmacyUnit|pharmacyHospital|pharmacyHouseNumber|pharmacyProvince`; `giacenzaMancante` e `pazientiMancanti` con la propria chiave; `editRichiestaVecchia` (la storia mostra `-` → valore nuovo).
- [ ] `mvn clean test -Dtest='DrugSupply*Test'` → falliscono i nuovi.
- [ ] Implementa. Orari in `hoursOfOperation.openingTime/closingTime` come `HH:mm:ss`.
- [ ] Stesso comando → verdi. Poi valida una `SupplyRequest` creata su HAPI locale con `$validate`: nessun errore nuovo rispetto a una richiesta di oggi.
- [ ] Commit: `feat(PASTRL-790): indirizzo di consegna e orari di ricezione strutturati`

### Task 3: Dashboard — modello e lettura

**File:** Modifica `DS/drugSupplyModel.ts`, `DS/drugSupplyFhirApi.ts`; Test `DS/drugSupplyModel.test.ts`, `DS/drugSupplyFhirApi.test.ts`.

**Produce:**
- `PharmacyInfo` + `unit, hospital, houseNumber, building, floor, receivingDays: string[], receivingSlots: {from: string; to: string}[], directorTitle, receiverTitle` (tutti facoltativi).
- `CenterInfo` + `principalInvestigatorId, principalInvestigatorTitle, requesterTitle, studyNurseTitle` (facoltativi).
- `Requester` + `title?: string; me?: boolean`.
- `formatAddress(p, t)`, `formatHours(p, t)` (parole tradotte: giorni, "e", edificio, piano; senza giorni strutturati torna `receivingHours`), `withTitle(name, title?)`, `TITLES`.
- `withRequester` non azzera più lo sperimentatore (adeguare il test esistente); `validateDraft` non controlla più `requesterId`.
- `DrugOrderDraft.lines[].stockAtCenter|patientsOnTreatment: number | null`.

- [ ] Test, falliscono: stesse due stringhe del Task 2; richiesta vecchia → `Via Roma 1, 80131 Napoli (NA)` e orari originali; `withTitle("Carla Prova", "Dr.ssa")` = `Dr.ssa Carla Prova`; `validateDraft` con `stockAtCenter: null` contiene `drugSupply.field.stock`, con `patientsOnTreatment: null` contiene `drugSupply.field.patients`, con `0` nessuna delle due; stesse chiavi del servizio per indirizzo e fasce.
- [ ] `npx vitest run src/fhir/service/DrugSupply` → falliscono i nuovi.
- [ ] Implementa; stesso comando → verdi. `tsc` resta rotto in `DrugOrderForm` fino al Task 5: i Task 3-5 si pubblicano insieme.
- [ ] Commit: `feat(PASTRL-790): modello dashboard per indirizzo, orari, titoli e stato del centro`

### Task 3B: Servizio — dosaggio, forma e contenuto della confezione

**File:** Modifica in `SC`: `DrugCatalog.java`, `DrugSupplyEnforcer.java`, `DrugSupplyLots.java` (`newLot`), `DrugSupplyOrderPlan.java` (`newRequest`), `DrugSupplyOrders.java` (`edit`), `DrugSupplyOrderEdit.java`, `DrugSupplyRules.java`, `DrugSupplyReadiness.java`, `DrugSupplyManagement.java` (`shipped`, `LotHit`, `ReportRow`, prontezza); Test in `SCT`: `DrugCatalogTest`, `DrugSupplyEnforcerTest`, `DrugSupplyLotsTest`, `DrugSupplyOrderPlanTest`, `DrugSupplyOrdersTest`, `DrugSupplyOrderEditTest`, `DrugSupplyReadinessTest`, `DrugSupplyManagementTest`.

**Produce:**
- `DrugCatalog.packageOf(Medication): String` → `28 compresse`, null se manca. Il contenuto si aggiunge in `compose`, quindi anche al nome del lotto. Il nome senza contenuto resta tra gli `aliases`.
- `DrugCatalog.Drug` con in coda `String strength, CodeableConcept form, Quantity packageContent`; resta il costruttore a 4 campi.
- `DrugSupplyRules.PARAM_STRENGTH = "strength"`, `PARAM_FORM = "dose-form"`, `PARAM_PACKAGE = "package-content"`.
- `LotHit` con in coda `String drugId`; `ReportRow` con in coda `String drugName` (nome base), `String strength`, `String packageContent`.
- `Check.INCOMPLETE_DRUG("incomplete-drug", false, "Medication.amount", "Farmaci richiedibili senza dosaggio, forma o contenuto della confezione")`; `Facts` con in coda `int incompleteDrugs`, resta il costruttore a 5 campi.

- [ ] Test, falliscono:

```java
assertEquals("Metformina 850 mg · compressa · 28 compresse", displayName(m28));
assertEquals("Metformina 850 mg · compressa", displayName(senzaContenuto));
assertTrue(sameProduct(senzaContenuto, m28));   // completare: ammesso
assertFalse(sameProduct(m28, m56));             // cambiare: no
assertFalse(sameProduct(m28, senzaContenuto));  // togliere: no
```

  Inoltre:
  - `sameProduct`: stessi casi per dosaggio e forma; confronto ingrediente per ingrediente, falso se ne cambia il numero;
  - riga vecchia col testo senza contenuto ritrovata con `find`, `null` se le confezioni sono due;
  - il lotto nuovo copia `amount`; la richiesta ha i tre parametri, e nessuno di quelli assenti nel catalogo;
  - `edit` dopo che il catalogo è stato completato: le righe mantenute conservano `item` e parametri, la storia mostra solo ciò che è cambiato, senza modifiche scatta ancora `noChanges`;
  - `INCOMPLETE_DRUG` non chiude lo studio e il centro non lo vede;
  - ricerca lotto e report: lotto vecchio e lotto nuovo dello stesso farmaco hanno lo stesso nome (dal catalogo per id, altrimenti dal lotto); lotti dell'azienda farmaceutica da 28 e da 56 hanno nomi diversi.
- [ ] `mvn clean test -Dtest='DrugCatalogTest,DrugSupply*Test'` → falliscono i nuovi.
- [ ] Implementa. `sameProduct(a, b)` diventa orientato: `a` salvato, `b` in arrivo. La rinomina resta vietata; il messaggio 409 cita anche il contenuto. In `DrugSupplyOrderEdit.fields` la chiave di riga è l'id del farmaco, non il testo.
- [ ] Stesso comando → verdi; `$validate` su `Medication` e `SupplyRequest` nuove.
- [ ] Commit: `feat(PASTRL-790): dosaggio, forma e confezione nel servizio`

### Task 3C: Dashboard — catalogo, terapia e lettura dei farmaci

**File:** Modifica `DS/drugCatalog.ts`, `DS/drugSupplyFhirApi.ts` (`requestableDrugsOf`, `drugOf`), `DS/drugSupplyModel.ts` (`RequestableDrug`), `DS/drugSupplyManage.ts` (`lotOfLine`), `DS/drugSupplyReadiness.ts`, `UI/ReadinessPanel.tsx`, `src/pages/MedicationAdmin/{medicationForm.ts,MedicationAdmin.tsx}`, `src/fhir/service/Medication/MedicationClient.ts` (`medicationLabel`), traduzioni; Test `DS/drugCatalog.test.ts`, `DS/drugSupplyFhirApi.test.ts`, `DS/drugSupplyManage.test.ts`, `src/pages/MedicationAdmin/medicationForm.test.ts`, `src/pages/MedicationAdmin/MedicationAdmin.test.tsx` (nuovo).

**Consuma:** codici dei parametri e nome composto del Task 3B. **Produce:**
- `packageOf(m)`; contenuto aggiunto in `composeName`.
- `RequestableDrug` + `name?, strength?, form?: string; packageContent?: { value: number; unit: string }`.
- `MedicationRow` + `packageContent?: string`; `MedicationDraft` + `packageValue, packageUnit, packageUnitText: string`.
- Unità del contenuto: `compresse`, `capsule`, `flaconcini`, `fiale`, `siringhe`, `bustine`, `cerotti`, `mL`, `g`, `Altro` (testo libero); UCUM solo per `mL` e `g`. `PER_UNITS` + `goccia`, `bustina`, `fiala`, `siringa`, `cerotto`. `DOSE_FORMS` + `Gocce orali`, `Granulato in bustina`, solo testo.

- [ ] Test, falliscono:
  - stessi nomi del Task 3B in TypeScript;
  - `validateMedicationDraft` con "Da richiedere" segnala `strength`, `form`, `package` se vuoti, senza no; contenuto `0`, negativo o testo → `package`; unità fuori elenco riletta come `Altro` senza perderla;
  - farmaco in uso: `toMedication` completa i dati mancanti e lascia identici gli altri;
  - casella "Da richiedere" attivata dall'elenco su un farmaco incompleto: apre il dialogo con i campi segnalati, senza salvare;
  - ricerca e colonna "Confezione" nella pagina Farmaci; nella terapia 28 e 56 hanno etichette diverse;
  - `drugOf` su richiesta salvata: `name` = `item.text` senza il suffisso composto dai tre parametri; se non coincide, testo intero e nessun dato separato;
  - `lotOfLine`: riga con id → solo lotti di quell'id; confronto per nome solo per righe senza coding `MEDICATION_SYSTEM`.
- [ ] `npx vitest run src/pages/MedicationAdmin src/fhir/service` → falliscono i nuovi.
- [ ] Implementa. Nel dialogo il blocco vale per singolo campo: aperto se vuoto nella `Medication` letta.
- [ ] Stesso comando → verdi.
- [ ] Commit: `feat(PASTRL-790): dosaggio, forma e confezione nel catalogo farmaci`

### Task 4: Dashboard — prima richiesta per centro e farmaco

**File:** Modifica `DS/DrugSupplyClient.ts` (`NewOrderDefaults`), `DS/drugSupplyFhirApi.ts` (`getDefaults`), `DS/drugSupplyModel.ts` (`draftFromOrder`), `UI/DrugSupplyNewPage.tsx`; Test `DS/drugSupplyFhirApi.test.ts`, `DS/drugSupplyModel.test.ts`.

**Produce:** `NewOrderDefaults.requestedDrugs: Pick<RequestableDrug, "id" | "text">[]`; `isFirstRequest(drug, requested, drugs): boolean` in `drugSupplyModel.ts` (usa `matchDrug`; il confronto si fa in `DrugSupplyNewPage`, che ha l'elenco farmaci); `draftFromOrder(order, today?, opts?: { keepStatus?: boolean })`.

- [ ] Test, falliscono: farmaco A consegnato e B solo annullato → prima richiesta solo per B; richiesta di un altro centro o studio non conta; riga vecchia col solo testo riconosciuta con `matchDrug`; `draftFromOrder(o)` ha giacenza e pazienti `null`, con `keepStatus: true` li tiene (modifica del coordinatore), ma restano `null` se nella richiesta salvata il parametro manca (`hasParam`), mai uno `0` inventato.
- [ ] Esegui, poi implementa: `getDefaults` legge tutte le richieste del centro con `loadAll(mine, false)`. Le confezioni suggerite seguono la stessa regola per farmaco.
- [ ] `npx vitest run src/fhir/service/DrugSupply` → verdi.
- [ ] Commit: `feat(PASTRL-790): prima richiesta riconosciuta per centro e farmaco`

### Task 5: Dashboard — modulo come da mock

**File:** Modifica `DS/DrugSupplyClient.ts` (`ERROR_KEYS`: tutte le chiavi nuove dei Task 1, 2 e 6), `UI/DrugOrderForm.tsx`, `UI/DrugSupplyEditPage.tsx`, `UI/DrugSupplyDetailPage.tsx`, traduzioni; Crea `UI/PharmacyFields.tsx` (indirizzo e orari), `UI/PersonField.tsx` (titolo + persona), `UI/CenterStatusFields.tsx`; Test `UI/DrugOrderForm.test.tsx`.

**Consuma:** Task 3, 3C e 4.

- [ ] Test, falliscono: ordine delle sezioni 1 Centro, 2 Farmaci, 3 Farmacia, 4 Stato; referente non modificabile e uguale alla persona con `me`; richiesta nuova e "Ripeti richiesta": all'apertura `withRequester(center, personaConMe)`, quindi richiesta precedente di "Dr. Rossi" e utente collegato senza titolo → parte `requesterTitle: ""` (in modifica non si chiama); senza `me` avviso `drugSupply.requester.noProfile` e invio disabilitato; farmaco già richiesto → giacenza vuota e invio bloccato, farmaco nuovo → `0`; cambio farmaco ricalcola i due valori se non toccati; scelto il farmaco, "Dosaggio, forma e confezione" elenca solo le sue versioni dello studio e, se è una, è già scelta; 20 confezioni da 28 → `Pari a 560 compresse`, senza contenuto nessun totale; versione già usata in un'altra riga non selezionabile; indirizzo completo aggiornato mentre si scrive; edificio e piano chiedono solo il valore (`B`, `-1`) perché il testo aggiunge "Edificio" e "piano"; seconda fascia si aggiunge e si toglie; precompilazione dello sperimentatore e confronto per nome fatti senza titolo, sul nome composto da `given` + `family` (o testo senza titolo sui dati vecchi); in modifica il titolo salvato del referente torna nella bozza; titolo vuoto scelto dall'utente mandato come `""` (null = tieni quello salvato, solo per il referente); in modifica la bozza rimanda sempre i titoli delle altre persone, ricavati dal testo sulle richieste vecchie; modifica con referente disattivato: nome mostrato e salvataggio possibile; sperimentatore non perso cambiando altri campi; 422 `drugSupply.requester.noProfile` mostra il suo testo, non quello generico; richiesta vecchia in modifica: civico vuoto segnalato, orario vecchio mostrato come promemoria.
- [ ] `npx vitest run src/pages/DrugSupply` → falliscono i nuovi.
- [ ] Implementa con lo stile attuale (`Section`, `navyFocus`, `DateInput`). Testo sotto Consegna: «Considerare almeno 5 giorni lavorativi dalla data della richiesta» più la prima data utile. I nomi letti dal modello sono senza titolo: in dettaglio e modulo si mostrano con `withTitle`. Etichetta nuova `drugSupply.field.deliveryAddress` = "Indirizzo di consegna" per l'indirizzo completo in dettaglio e PDF. `drugSupply.field.pharmacyAddress` diventa "Via" / "Street".
- [ ] Stesso comando → verdi; `npx tsc --noEmit`: nessun errore nuovo.
- [ ] Commit: `feat(PASTRL-790): modulo richiesta farmaco in quattro blocchi`

### Task 6: Consegna confermata dal coordinatore

**File:** Modifica `SC/DrugSupplyPayloads.java`, `SC/DrugSupplyOrderPlan.java` (ORDER, REOPEN), `SC/DrugSupplyOrders.java` (`edit`), `SC/DrugSupplyOrderEdit.java`, `SC/DrugSupplyNotifier.java`, `SC/DrugSupplyMailTemplates.java` (etichette IT, EN, FR, DE), `UI/DrugOrderActionDialog.tsx`, `UI/DrugOrderForm.tsx`, `UI/DrugSupplyDetailPage.tsx`, `DS/drugSupplyModel.ts`, `DS/drugSupplyFhirApi.ts`; Test `SCT/DrugSupplyOrderPlanTest.java`, `SCT/DrugSupplyOrdersTest.java`, `SCT/DrugSupplyNotifierTest.java`, `UI/DrugOrderActionDialog.test.tsx`.

**Produce:** `Action.confirmedDeliveryDate` e `EditOrder.confirmedDeliveryDate` (String, in coda; `Action.withDistributor` lo conserva); `DrugSupplyOrderPlan.validateCoordinatorDelivery(String date, Date now): String`; `DrugOrder.confirmedDeliveryDate?: string`.

- [ ] Test, falliscono: domani lavorativo accettato; ieri, sabato e 25/12 → 422 `drugSupply.field.confirmedDelivery`; data diversa senza motivo → 422 `drugSupply.field.approvalReason`; campo assente con data chiesta già passata → confermata senza errore e senza `restriction`; cambio della sola data → nota `Consegna: 30/12/2026 -> 28/12/2026. Motivo: …`; distributore scelto dall'elenco: la data resta; riapertura toglie `restriction`; `edit` su richiesta confermata cambia solo `restriction.period.end`; `edit` su richiesta da confermare con data diversa → 422 `drugSupply.field.desiredDelivery`; `edit` che aumenta le confezioni dopo la data confermata, senza cambiarla → accettata (la data si controlla solo se diversa da quella salvata); `create` sotto i 5 giorni ancora rifiutata; il dialogo propone la prima data valida se quella chiesta è passata; l'email al centro riporta la data confermata; il dialogo mostra l'avviso sotto i 5 giorni ma lascia confermare.
- [ ] Esegui, implementa (`period.end` con precisione al giorno, `new DateTimeType("2026-12-28")`, mai da `Date`), riesegui: `mvn clean test -Dtest='DrugSupply*Test'` e `npx vitest run src/pages/DrugSupply src/fhir/service/DrugSupply` → verdi.
- [ ] Commit: `feat(PASTRL-790): il coordinatore conferma la consegna anche sotto i 5 giorni`

### Task 7: PDF, report e testi

**File:** Modifica `DS/drugSupplyPdf.ts`, `DS/drugSupplyReport.ts`, `UI/manage/ReportTab.tsx`, traduzioni; Test `DS/drugSupplyPdf.test.ts`, `DS/drugSupplyReport.test.ts`.

**Consuma:** `ReportRow` e `LotHit.drugId` del Task 3B, `RequestableDrug` del Task 3C. **Produce:** `reportCells(r, studyTitle, stateLabel)`, `reportCsv(rows, studyTitle, header, stateLabel)`.

- [ ] Test, falliscono: sezioni PDF 1-5 come da mock, con titoli (`withTitle`), indirizzo completo, consegna chiesta e confermata; lotto e scadenza nel blocco 2, vuoti se spedisce l'azienda farmaceutica; blocco 5 con "Nome di chi riceve" subito prima di "Firma", una sola volta; richiesta consegnata con i dati di ricezione compilati; dosaggio / forma e contenuto della confezione su righe proprie, mai doppi (le richieste vecchie con `packageDescription` si leggono come oggi); colonne "Studio", "Dosaggio" e "Confezione" in tabella, CSV e PDF, colonna Farmaco col solo nome base e filtro per `drugId`, con gruppi (Richiesta 4, Farmaco 4, Fornitura 4) e stili per indice riallineati; nessun testo `drugSupply` contiene "casa farmaceutica"; `drugSupply.field.notes` = `Altro da segnalare`.
- [ ] Esegui, implementa, riesegui `npx vitest run src/fhir/service/DrugSupply` → verdi. Genera un PDF con 1 farmaco e uno con 3 farmaci e 2 lotti: nessuna sezione Ricezione spezzata tra due pagine.
- [ ] Commit: `feat(PASTRL-790): PDF, tracciamento e testi della richiesta farmaco`

### Task 8: Lotti riservati e avviso di scadenza

**File:** Modifica `SC/DrugSupplyManagement.java` (`lots`), `SC/DrugSupplyAlerts.java`, `SC/DrugSupplyPayloads.java` (`Notice`), il controller dell'invio avvisi, `UI/DrugSupplyListPage.tsx`, `UI/manage/NoticesTab.tsx`, `DS/drugSupplyManage.ts`, traduzioni; Test `SCT/DrugSupplyManagementTest.java`, `SCT/DrugSupplyAlertsTest.java`, `DS/drugSupplyNotices.test.ts`, `UI/manage/NoticesTab.test.tsx` (nuovo).

**Produce:**
- `Notice.advanceDays` (Integer in coda, 1-730, assente = 30). Risposta dell'invio: `sent` e `skipped` (destinatari senza lotti in scadenza).
- `DrugSupplyAlerts.expiringOfCenters(String studyId, Set<String> centerIds, LocalDate today, int advanceDays): List<ExpiringLot>` con `ExpiringLot(String drugName, String lotNumber, String expirationDate)`.
- `DrugSupplyAlerts.centerExpiryText(List<ExpiringLot> lots, LocalDate today): String`, senza confezioni.
- `DrugSupplyAlerts.DEFAULT_CENTER_EXPIRY_TEXT`, italiano e inglese.
- Gli id dei centri stanno in un record interno, non in `NoticeView`.

**Regola dei lotti del centro:** si parte dalle `SupplyDelivery` dei suoi ordini nello studio e si leggono i lotti contenuti, anche senza `EXT_LOT` (azienda farmaceutica). Scadenza da 30 giorni fa a `advanceDays`. Contano anche i lotti esauriti o ritirati in magazzino. Escluse le spedizioni annullate, salvo esito `at-center`. Stesso farmaco e lotto: una riga sola. Nome del farmaco dal catalogo, anche nel testo ai gestori: `Medication` lette per id in una sola ricerca col service account (l'automatico non ha un utente); se la lettura fallisce, nome del lotto e l'avviso parte comunque.

- [ ] Test, falliscono:
  - `lots()` da centro ha `lots` vuoto e `drugs` pieno, da sponsor e gestore nominato entrambi; `?tab=lots` da centro apre "Richieste";
  - lotto spedito al centro A e mai a B: A lo riceve, B no; stesso centro in due studi: solo i lotti dello studio dell'avviso;
  - lotto esaurito in magazzino ma spedito: il centro è avvisato anche se l'elenco del gestore è vuoto; si esce solo se sono vuoti entrambi;
  - lotto dell'azienda farmaceutica incluso; spedizione annullata esclusa, annullata `at-center` inclusa;
  - nessun testo ai centri contiene `conf./packs`; chi gestisce il farmaco riceve l'elenco completo, anche se è pure richiedente;
  - destinatario senza lotti: nessuna email, contato in `skipped`;
  - invio manuale = testo del coordinatore + lotti del destinatario; automatico senza testo salvato = testo predefinito;
  - in pagina: testo salvato ricaricato e non sovrascritto, precompilato solo se manca; giorni di preavviso sempre modificabili per Scadenza; "Invia ora" con testo vuoto bloccato, "Avanti" no (`validateNotice("expiry","",...)` resta `[]`).
- [ ] Esegui, implementa, riesegui: `mvn clean test -Dtest='DrugSupply*Test'` e `npx vitest run src/pages/DrugSupply src/fhir/service/DrugSupply` → verdi.
- [ ] Commit: `feat(PASTRL-790): lotti riservati al coordinatore e avviso di scadenza per centro`

### Task 9: Prove, documentazione e accensione su staging

**File:** Modifica `irccs-docker/docs/modules/ROOT/pages/richiesta-farmaco.adoc`, la stessa guida in `irccs-react-dashboard/docs`, `irccs-automation-test` (branch `feature/PASTRL-790-test-gestione-farmaco`: `tests/helpers/drugSupplyFlow.ts`, `drug-supply.spec.ts`, `drug-supply-readonly.spec.ts`, `drug-supply-flows.spec.ts`, `drug-supply-ui.spec.ts`), CHANGELOG.

- [ ] Suite complete: `mvn clean test` e `npx vitest run`; riporta i numeri e gli eventuali errori già noti.
- [ ] Prerequisito: l'utente di prova del centro ha un Practitioner attivo con `identifier` = `sub`. Prima di staging, contare gli utenti dei centri che non ce l'hanno: non potrebbero più richiedere.
- [ ] Playwright su pascale-local con **studio nuovo**: centro crea, coordinatore conferma sotto i 5 giorni e riduce, spedisce, centro riceve; poi seconda richiesta dello stesso farmaco. Ripeti con un secondo studio in cui il centro è sponsor. I dati di prova non si cancellano.
- [ ] Guida: modello FHIR, campi, regole, una riga vecchia col solo testo si collega al farmaco riconosciuto oggi nello studio, un nome corretto nel profilo non compare nella storia se la persona è la stessa, i due interruttori della modifica e `DRUG_SUPPLY_RECEIPT_REQUIRED_FROM`.
- [ ] Revisione finale di tutto il codice da un revisore separato; si chiudono anche i minori.
- [ ] Rispondi alle 5 domande di conformità: FHIR R4, visibilità per gruppi, standard del progetto, Quarkus, architettura.
- [ ] **Con OK dell'utente:** commit, push, versioni nuove, installazione su staging con `DRUG_SUPPLY_ORDER_EDIT_ENABLED=true` e `VITE_APP_DRUG_ORDER_EDIT_ENABLED=true` insieme; verifica in `config.js` e nel container; prova "Modifica richiesta" con aumento delle confezioni. Produzione: richiesta a parte.

## Copertura

| Richiesta | Task |
|---|---|
| Sperimentatore, referente dal profilo, titoli | 1, 3, 5 |
| Indirizzo, giorni e orari | 2, 3, 5 |
| Giacenza e pazienti, prima richiesta | 3, 4, 5 |
| Dosaggio, forma e contenuto della confezione | 3B, 3C, 5, 7 |
| Consegna sotto i 5 giorni | 6 |
| Nome e firma, "Altro da segnalare", "Azienda farmaceutica", colonna studio | 7 |
| Lotti nascosti al centro, Scadenza manuale | 8 |
| Modifica completa del farmacista | già scritta, accesa nel 9 |
| Ruoli che possono richiedere | configurazione dei gruppi: da fare con l'utente, fuori dal codice |
| Calendario uguale in tutta la piattaforma | da verificare a parte, fuori da questo piano |
