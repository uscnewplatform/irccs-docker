# Profilo FHIR R4 dell'AdverseEvent da SAE (Pascale)

Stato: **approvata e realizzata** su pascale-local (profilo `0.1.0`, bozza FHIR).
Data: 2026-12-04. Branch di lavoro: `feature/PASTRL-774/saeToAdverseevent`.

## 1. Obiettivo
Descrivere l'AdverseEvent generato da ogni SAE con un profilo FHIR R4 del Pascale: documentato, validabile,
riutilizzabile ed esportabile come pacchetto. Ridurre le estensioni usando i campi standard dove esistono.

Fuori perimetro: altri profili, tracciati regolatori (E2B/EudraVigilance), R5.

## 2. Identità

| Elemento | Valore |
|---|---|
| Base canonica | `http://irccs.pascale.napoli.it/fhir` |
| Profilo | `.../StructureDefinition/pascale-sae-adverseevent` (nome `PascaleSaeAdverseEvent`) |
| Profilo del farmaco contenuto | `.../StructureDefinition/pascale-sae-drug` (su `MedicationStatement`) |
| Pacchetto | `it.napoli.pascale.fhir.sae`, versione `0.1.0`, `status: draft`, FHIR `4.0.1` |
| Nella risorsa | `meta.profile` = URL del profilo |

Passa a `1.0.0` / `active` solo dopo l'approvazione del Pascale. Dopo la pubblicazione gli URL non cambiano più.

## 3. Elementi del profilo

`MS` = must support.

| Elemento | Card. | Vincolo | Origine nella SAE |
|---|---|---|---|
| `id` | 1..1 | `sae-{id QuestionnaireResponse}` | sistema |
| `actuality` | 1..1 | fisso `actual` | sistema |
| `category` | 0..1 MS | solo `text`: nome della SOC (binding base `extensible`, nessun codice HL7 adatto) | sotto-risposta SOC dell'evento |
| `event` | 1..1 MS | `coding` 1..*; ValueSet CTCAE `preferred` | "Evento (e Grado)" |
| `subject` | 1..1 MS | `Reference(Patient)` | `QuestionnaireResponse.subject` |
| `date` | 1..1 MS | data di insorgenza | domanda collegata |
| `recordedDate` | 1..1 MS | primo salvataggio, invariata | sistema |
| `seriousness` | 1..1 MS | slice `serious` 1..1: `adverse-event-seriousness#Serious`; altri coding liberi (motivi); `text` = "Specificare" | domande collegate |
| `severity` | 1..1 MS | slice `hl7` 1..1: `adverse-event-severity` (`mild`, `moderate`, `severe`); slice `ctcae` 1..1: grado 1-5 dal CodeSystem `ctcae-grade`; `text` = descrizione CTCAE | grado dell'evento |
| `outcome` | 0..1 MS | `adverse-event-outcome` | domanda collegata + abbinamento risposte |
| `recorder` | 0..1 MS | `Reference(Practitioner)`, prima registrazione | utente che salva |
| `contributor` | 1..1 MS | `Reference(Practitioner)` | medico che riporta |
| `study` | 1..1 MS | `Reference(ResearchStudy)` | percorso di cura |
| `suspectEntity` | 0..* MS | un elemento per farmaco sospetto (vedi regola sotto) | domande per farmaco |
| `suspectEntity.instance` | 1..1 | `Reference(pascale-sae-drug)`, risorsa contenuta | |
| `suspectEntity.causality` | 0..1 | `assessment` da `adverse-event-causality-assess`, escluso `Unlikely` | domanda del nesso |
| `suspectEntity.extension[drugAction]` | 0..1 | estensione `sae-drug-action` | "Provvedimenti presi" |

Gravità: grado 1 → `mild`; 2 → `moderate`; 3, 4, 5 → `severe`.

Il grado ha un CodeSystem proprio (`.../CodeSystem/ctcae-grade`): finora era scritto con l'url del CodeSystem CTCAE,
che elenca i termini e non contiene i gradi, quindi la codifica risultava non valida.

Farmaco sospetto: un farmaco con nesso **"improbabile" o "non correlato" non entra** fra i `suspectEntity`, anche se
ha date di trattamento o è fra i trattamenti in corso. La valutazione resta nella SAE (QuestionnaireResponse).
Un farmaco senza nesso compilato entra se è fra i trattamenti in corso o ha date di trattamento.

Date del farmaco: "ultimo trattamento" precedente a "inizio" è un errore. Il salvataggio è rifiutato (422) con
l'indicazione del campo.

### Farmaco contenuto (`pascale-sae-drug`)

| Elemento | Card. | Valore |
|---|---|---|
| `status` | 1..1 | fisso `unknown` (la SAE non raccoglie lo stato della somministrazione) |
| `subject` | 1..1 | stesso paziente |
| `medicationCodeableConcept` | 1..1 | farmaco in studio |
| `effectivePeriod` | 0..1 MS | `start` = data inizio, `end` = data ultimo trattamento |

Sostituisce l'attuale `Medication` contenuto e le estensioni `sae-drug-start` / `sae-drug-end`.

## 4. Estensioni

Prefisso: `http://irccs.pascale.napoli.it/fhir/StructureDefinition/`

| Estensione | Contesto | Tipo | Card. | Perché non basta il campo standard |
|---|---|---|---|---|
| `sae-description` | AdverseEvent | `string` | 0..1 | R4 non ha un campo descrittivo |
| `sae-outcome-date` | AdverseEvent | `date` | 0..1 | R4 non ha la data dell'esito |
| `sae-careplan` | AdverseEvent | `Reference(CarePlan)` | 1..1 | nessun `basedOn` su AdverseEvent |
| `sae-source-response` | AdverseEvent | `Reference(QuestionnaireResponse)` | 1..1 | `referenceDocument` e `subjectMedicalHistory` non ammettono QuestionnaireResponse |
| `sae-drug-action` | AdverseEvent.suspectEntity | `string` o `CodeableConcept` | 0..1 | R4 non ha il provvedimento sul farmaco |

Verificato sulle definizioni R4 (HAPI 8.0.0): le estensioni HL7 `event-basedOn` (contesto solo `Condition`) e
`workflow-supportingInfo` (`DiagnosticReport`, `Observation`, `CommunicationRequest`) **non sono ammesse** su
AdverseEvent. Quindi `sae-careplan` resta nostra (la proposta precedente di usare `event-basedOn` è ritirata).

| Estensione attuale | Esito |
|---|---|
| `sae-soc` | eliminata → `category.text` |
| `sae-drug-start`, `sae-drug-end` | eliminate → `effectivePeriod` |
| `sae-activity` | eliminata: si ricava da `sae-careplan` → `CarePlan.basedOn` → ActivityDefinition |
| le altre cinque | restano, con definizione formale |

Sull'AdverseEvent: da 9 estensioni a 5.

### `group_ids`
È l'estensione tecnica della piattaforma per la visibilità per centro. Il suo URL è relativo (`group_ids`),
non conforme a FHIR, ed è usato da tutte le risorse: **non si cambia in questo lavoro**. Non fa parte del
profilo; i test di validazione e l'esportazione verso terzi la rimuovono. La sua sistemazione è un intervento
di piattaforma separato.

## 5. Collegamento nei questionari
Le due estensioni scritte sui Questionnaire passano allo stesso dominio, con definizione nel pacchetto:

| Estensione | Contesto | Tipo |
|---|---|---|
| `adverse-event-answer-code` | Questionnaire.item.answerOption | `Coding` |
| `adverse-event-suspect-drug` | Questionnaire.item | `Coding` |

`item.definition` resta `http://hl7.org/fhir/StructureDefinition/AdverseEvent#AdverseEvent.<campo>`:
i questionari già collegati non vanno rifatti per questo.

Cambia solo l'URL delle due estensioni: `link-sae-adverse-event.py` deve sostituire quelle vecchie
(`irccs.pascale.it`). In locale: 96 questionari. In staging e produzione nulla è ancora installato.

## 6. Dove sta il profilo
In `irccs-docker`, senza repository dedicato (decisione del 2026-12-04). La cartella è autosufficiente
(FSH + SUSHI) e si può spostare in un repository proprio con `git subtree split`.

```
irccs-docker/
  fhir-ig/
    sushi-config.yaml
    input/fsh/         profilo, farmaco, estensioni, esempi
    input/pagecontent/ documentazione
    package.json       versione di SUSHI bloccata
  data-import/fhir-profiles/
    pascale-sae-bundle.json          risultato compilato, versionato
    it.napoli.pascale.fhir.sae.tgz   pacchetto da consegnare
    install.sh                       installazione su HAPI con solo curl
```

Chi installa lo stack non ha bisogno di SUSHI. La copia di produzione di `irccs-docker` riceve solo
`data-import/fhir-profiles/`.

### Pubblicazione
| Livello | Dove | Quando |
|---|---|---|
| 1. Interno | `data-import/fhir-profiles/it.napoli.pascale.fhir.sae.tgz` in `irccs-docker` | da subito (`0.x`, bozza) |
| 2. Sito del Pascale | documentazione e pacchetto sotto `irccs.pascale.napoli.it/fhir`, così l'URL canonico si apre | all'approvazione (`1.0.0`) |
| 3. Registro pubblico FHIR | `packages.fhir.org` / `registry.fhir.org` (via Simplifier o feed del pacchetto registrato in `FHIR/ig-registry`) | solo se il Pascale vuole che terzi lo installino per nome |

La pubblicazione su un registro pubblico è di fatto irreversibile: richiede autorizzazione scritta del Pascale
e un pacchetto senza dati o riferimenti interni (`irccs-docker` non va reso pubblico). Requisiti da verificare su `registry.fhir.org/submit` al
momento della pubblicazione.

## 6bis. Profili italiani (HL7 Italia)
Analizzati i sorgenti pubblici `github.com/hl7-it` il 2026-12-04: `base` (0.1.1), `core` (0.2.0, bozza, aggiornato
2026-10), `terminology` (0.1.2), `dossier-pharma` (0.1.1), `lab-report` (0.2.0). Tutti FHIR 4.0.1.

- **Nessun profilo su AdverseEvent** in questi cinque; `dossier-pharma` cita la risorsa solo in una pagina
  descrittiva. Degli altri 20 repository dell'organizzazione ho letto solo i nomi, nessuno riferito a eventi
  avversi o farmacovigilanza.
- Non c'è quindi un profilo italiano da cui derivare: `PascaleSaeAdverseEvent` deriva dall'AdverseEvent R4 base.
- **Riferimenti**: restano generici (`Patient`, `Practitioner`, `ResearchStudy`). I profili `core` richiedono
  identificativi (es. codice fiscale sul paziente) che non sono garantiti sulle anagrafiche della piattaforma.
- **Farmaco**: `MedicationItCore` codifica con AIC, ATC e gruppo di equivalenza. I farmaci in studio della SAE
  oggi hanno un codice locale (`.../CodeSystem/ecrf-option`). Il profilo del farmaco lo ammette e lascia aperta
  l'aggiunta di una codifica AIC/ATC; nessuna dipendenza dal pacchetto `core`.
- **Dipendenze**: nessuna. `core` è in bozza, non risulta su `packages.fhir.org` e i suoi URL canonici possono
  ancora cambiare. Da rivalutare quando sarà pubblicato.

## 7. Modifiche alla piattaforma

| Repo | Modifica |
|---|---|
| irccs-docker (`fhir-ig/`) | FSH, esempi, build del pacchetto |
| irccs-common | mapper: `meta.profile`, `category`, `MedicationStatement` contenuto, nuovi URL, niente `sae-activity` e `sae-soc`; regola del farmaco sospetto; rifiuto delle date incoerenti; test che valida l'output contro il pacchetto |
| irccs-react-dashboard | nuovi URL delle due estensioni dei questionari |
| irccs-docker | script di collegamento con sostituzione dei vecchi URL, installazione del profilo su HAPI |

La validazione avviene su richiesta con `$validate` (`fhir-ig/validate.py`); i test del backend fissano gli
esempi validati. **Non** si attiva il blocco in scrittura su HAPI.

Limiti emersi in sviluppo:
- la libreria di validazione di HAPI non è compatibile con le `org.hl7.fhir.*` di irccs-common, quindi non si
  valida nei test Java;
- HAPI 8.0.0 segnala errore su `severity` (binding obbligatorio) per la sola presenza della seconda codifica;
  lo fa anche su una `Condition` R4 senza profilo. `validate.py` ignora solo quel messaggio. Da confermare con il
  validatore ufficiale HL7, non eseguito.

## 8. Dati esistenti
- Produzione e staging: nessun AdverseEvent, nessuna migrazione.
- Locale: 2 AdverseEvent, si rigenerano risalvando le SAE; 96 questionari da ricollegare con lo script.

## 9. Criteri di accettazione
- [ ] SUSHI compila senza errori; `package.tgz` installabile su un HAPI vuoto.
- [ ] Gli esempi prodotti dal backend (minimo, completo con farmaci) validano contro il profilo con `$validate`.
- [ ] Un AdverseEvent senza medico, studio o gravità risulta non valido.
- [ ] Nessun URL `irccs.pascale.it` nel codice SAE, nei questionari collegati e negli AdverseEvent prodotti.
- [ ] Modifica e cancellazione della SAE continuano a funzionare come oggi.
- [ ] Un farmaco con nesso "improbabile" o "non correlato" non compare fra i `suspectEntity`.
- [ ] Date del farmaco incoerenti: salvataggio rifiutato con messaggio comprensibile.

## 10. Decisioni (2026-12-04)
1. Profilo in `irccs-docker`, senza repository dedicato.
2. Farmaco con nesso "improbabile" o "non correlato": non è sospetto.
3. SAE incompleta non salvabile, nemmeno in bozza: confermato.
4. Date del farmaco incoerenti: bloccate al salvataggio.

## 11. Punti aperti
1. Livello di pubblicazione oltre il primo, e chi la autorizza per il Pascale.

## 12. Correzioni dopo la revisione architetturale (2026-12-07)

- Scritture dell'AdverseEvent intestate in audit all'utente (service account solo per link pubblico e job).
- AdverseEvent `sae-*` in sola lettura via API (403).
- Cancellare una CRF senza evento non legge il questionario; un questionario inesistente non blocca il salvataggio.
- Lock per compilazione, riallineamento dell'evento dopo un annullamento, copertura di link pubblico e
  cancellazione massiva, riconciliazione notturna (`report` di default) che recupera anche le SAE precedenti.
- Nesso: ogni risposta va abbinata; "N/A" e' dichiarata con `CodeSystem/sae-answer#no-assessment`.
- `item.definition` punta a elementi esistenti dei profili (evento e farmaco); sostituisce quanto detto al §5.
- Restano per l'export verso terzi: stato della SAE nell'evento, criteri di serieta' con codici HL7, identificativo
  univoco fra ambienti, MedDRA e AIC/ATC, procedura di export.
- Limite: il lock vale per singola istanza; fra repliche diverse resta la riconciliazione.
