Alias: $grade = http://irccs.pascale.napoli.it/fhir/CodeSystem/ctcae-grade
Alias: $severity = http://terminology.hl7.org/CodeSystem/adverse-event-severity
Alias: $seriousness = http://terminology.hl7.org/CodeSystem/adverse-event-seriousness

Profile: PascaleSaeAdverseEvent
Parent: AdverseEvent
Id: pascale-sae-adverseevent
Title: "AdverseEvent da SAE (IRCCS Pascale)"
Description: "Evento avverso serio registrato dalla compilazione di una SAE in uno studio clinico."
* extension contains
    SaeDescription named description 0..1 MS and
    SaeOutcomeDate named outcomeDate 0..1 MS and
    SaeCarePlan named carePlan 1..1 MS and
    SaeSourceResponse named sourceResponse 1..1 MS
* actuality = #actual
* category 0..1 MS
* category ^short = "SOC (System Organ Class) dell'evento, come testo"
* event 1..1 MS
* event.coding 1..*
* event from PascaleSaeEventCtcae (preferred)
* subject only Reference(Patient)
* subject MS
* date 1..1 MS
* date ^short = "Data di insorgenza"
* recordedDate 1..1 MS
* recordedDate ^short = "Prima registrazione della SAE"
* seriousness 1..1 MS
* seriousness.coding ^slicing.discriminator.type = #pattern
* seriousness.coding ^slicing.discriminator.path = "$this"
* seriousness.coding ^slicing.rules = #open
* seriousness.coding contains serious 1..1
* seriousness.coding[serious] = $seriousness#Serious
* seriousness.text ^short = "Motivo di serieta' specificato a testo libero"
* severity 1..1 MS
* severity.coding ^slicing.discriminator.type = #value
* severity.coding ^slicing.discriminator.path = "system"
* severity.coding ^slicing.rules = #open
* severity.coding contains hl7 1..1 and ctcae 1..1
* severity.coding[hl7].system 1..1
* severity.coding[hl7].system = $severity
* severity.coding[hl7].code 1..1
* severity.coding[hl7] from http://hl7.org/fhir/ValueSet/adverse-event-severity (required)
* severity.coding[ctcae].system 1..1
* severity.coding[ctcae].system = $grade
* severity.coding[ctcae].code 1..1
* severity.coding[ctcae] from PascaleCtcaeGrade (required)
* severity.text ^short = "Descrizione CTCAE del grado per l'evento"
* outcome MS
* recorder only Reference(Practitioner)
* recorder MS
* contributor 1..1 MS
* contributor only Reference(Practitioner)
* contributor ^short = "Medico che riporta l'evento"
* study 1..1 MS
* suspectEntity MS
* suspectEntity ^short = "Un elemento per farmaco sospetto (nesso non 'improbabile' ne' 'non correlato')"
* suspectEntity.instance only Reference(PascaleSaeDrug)
* suspectEntity.causality 0..1
* suspectEntity.causality.assessment from PascaleSaeCausality (required)
* suspectEntity.extension contains SaeDrugAction named drugAction 0..1 MS

Profile: PascaleSaeDrug
Parent: MedicationStatement
Id: pascale-sae-drug
Title: "Farmaco sospetto di una SAE (IRCCS Pascale)"
Description: "Farmaco in studio sospettato per l'evento, contenuto nell'AdverseEvent. I codici AIFA AIC e ATC possono essere aggiunti accanto al codice locale dello studio."
* status = #unknown
* medication[x] only CodeableConcept
* medicationCodeableConcept.coding 1..*
* subject only Reference(Patient)
* effective[x] only Period
* effectivePeriod MS
* effectivePeriod ^short = "Inizio trattamento e ultimo trattamento"

ValueSet: PascaleSaeEventCtcae
Id: pascale-sae-event-ctcae
Title: "Eventi CTCAE"
Description: "Termini CTCAE, versioni 4, 5 e 6."
* include codes from system https://ncicb.nci.nih.gov/xml/owl/EVS/ctcae-v4
* include codes from system https://ncicb.nci.nih.gov/xml/owl/EVS/ctcae-v5
* include codes from system https://ncicb.nci.nih.gov/xml/owl/EVS/ctcae-v6

ValueSet: PascaleSaeCausality
Id: pascale-sae-causality
Title: "Nesso di causalita' di un farmaco sospetto"
Description: "Valutazioni HL7 con cui un farmaco resta sospetto: esclusa 'Unlikely'."
* http://terminology.hl7.org/CodeSystem/adverse-event-causality-assess#Certain
* http://terminology.hl7.org/CodeSystem/adverse-event-causality-assess#Probably-Likely
* http://terminology.hl7.org/CodeSystem/adverse-event-causality-assess#Possible
* http://terminology.hl7.org/CodeSystem/adverse-event-causality-assess#Conditional-Classified
* http://terminology.hl7.org/CodeSystem/adverse-event-causality-assess#Unassessable-Unclassifiable

CodeSystem: CtcaeGrade
Id: ctcae-grade
Title: "Grado CTCAE"
Description: "Grado di tossicita' CTCAE (1-5), comune a tutte le versioni."
* ^caseSensitive = true
* #1 "Grado 1"
* #2 "Grado 2"
* #3 "Grado 3"
* #4 "Grado 4"
* #5 "Grado 5"

CodeSystem: SaeAnswer
Id: sae-answer
Title: "Risposte SAE senza valutazione"
Description: "Dichiara sul questionario che una risposta sul nesso (es. 'N/A') non registra alcuna valutazione."
* ^caseSensitive = true
* #no-assessment "Nessuna valutazione del nesso"

ValueSet: PascaleCtcaeGrade
Id: pascale-ctcae-grade
Title: "Gradi CTCAE"
Description: "Tutti i gradi CTCAE."
* include codes from system CtcaeGrade
