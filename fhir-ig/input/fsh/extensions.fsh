Extension: SaeDescription
Id: sae-description
Title: "Descrizione dell'evento"
Description: "Descrizione libera dell'evento avverso serio."
Context: AdverseEvent
* value[x] only string

Extension: SaeOutcomeDate
Id: sae-outcome-date
Title: "Data dell'esito"
Description: "Data a cui si riferisce l'esito dell'evento."
Context: AdverseEvent
* value[x] only date

Extension: SaeCarePlan
Id: sae-careplan
Title: "Ciclo di cura"
Description: "CarePlan (ciclo) nel quale e' stata compilata la SAE."
Context: AdverseEvent
* value[x] only Reference(CarePlan)
* value[x] 1..1

Extension: SaeSourceResponse
Id: sae-source-response
Title: "Compilazione SAE di origine"
Description: "QuestionnaireResponse da cui e' stato generato l'evento."
Context: AdverseEvent
* value[x] only Reference(QuestionnaireResponse)
* value[x] 1..1

Extension: SaeDrugAction
Id: sae-drug-action
Title: "Provvedimento sul farmaco"
Description: "Provvedimento preso sul farmaco sospetto."
Context: AdverseEvent.suspectEntity
* value[x] only string or CodeableConcept

Extension: AdverseEventAnswerCode
Id: adverse-event-answer-code
Title: "Codice AdverseEvent di una risposta"
Description: "Su un'opzione di risposta di una CRF SAE: codice HL7 da registrare nell'AdverseEvent."
Context: Questionnaire.item.answerOption
* value[x] only Coding

Extension: AdverseEventSuspectDrug
Id: adverse-event-suspect-drug
Title: "Farmaco a cui si riferisce la domanda"
Description: "Su una domanda di una CRF SAE: farmaco in studio a cui si riferisce la risposta."
Context: Questionnaire.item
* value[x] only Coding
