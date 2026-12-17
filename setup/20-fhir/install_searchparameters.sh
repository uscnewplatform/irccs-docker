#!/bin/bash

if [ -z "$1" ]; then
  echo "Usage: $0 hostname:port"
  exit 1
fi

HOSTNAME_PORT=$1
ITEMS=(
    "Account"
    "ActivityDefinition"
    "ActorDefinition"
    "AdministrableProductDefinition"
    "AdverseEvent"
    "AllergyIntolerance"
    "Appointment"
    "AppointmentResponse"
    "ArtifactAssessment"
    "AuditEvent"
    "Basic"
    "Binary"
    "BiologicallyDerivedProduct"
    "BiologicallyDerivedProductDispense"
    "BodyStructure"
    "Bundle"
    "CapabilityStatement"
    "CarePlan"
    "CareTeam"
    "ChargeItem"
    "ChargeItemDefinition"
    "Citation"
    "Claim"
    "ClaimResponse"
    "ClinicalImpression"
    "ClinicalUseDefinition"
    "CodeSystem"
    "Communication"
    "CommunicationRequest"
    "CompartmentDefinition"
    "Composition"
    "ConceptMap"
    "Condition"
    "ConditionDefinition"
    "Consent"
    "Contract"
    "Coverage"
    "CoverageEligibilityRequest"
    "CoverageEligibilityResponse"
    "DetectedIssue"
    "Device"
    "DeviceAssociation"
    "DeviceDefinition"
    "DeviceDispense"
    "DeviceMetric"
    "DeviceRequest"
    "DeviceUsage"
    "DiagnosticReport"
    "DocumentReference"
    "Encounter"
    "EncounterHistory"
    "Endpoint"
    "EnrollmentRequest"
    "EnrollmentResponse"
    "EpisodeOfCare"
    "EventDefinition"
    "Evidence"
    "EvidenceReport"
    "EvidenceVariable"
    "ExampleScenario"
    "ExplanationOfBenefit"
    "FamilyMemberHistory"
    "Flag"
    "FormularyItem"
    "GenomicStudy"
    "Goal"
    "GraphDefinition"
    "Group"
    "GuidanceResponse"
    "HealthcareService"
    "ImagingSelection"
    "ImagingStudy"
    "Immunization"
    "ImmunizationEvaluation"
    "ImmunizationRecommendation"
    "ImplementationGuide"
    "Ingredient"
    "InsurancePlan"
    "InventoryItem"
    "InventoryReport"
    "Invoice"
    "Library"
    "Linkage"
    "List"
    "Location"
    "ManufacturedItemDefinition"
    "Measure"
    "MeasureReport"
    "Medication"
    "MedicationAdministration"
    "MedicationDispense"
    "MedicationKnowledge"
    "MedicationRequest"
    "MedicationStatement"
    "MedicinalProductDefinition"
    "MessageDefinition"
    "MessageHeader"
    "MolecularSequence"
    "NamingSystem"
    "NutritionIntake"
    "NutritionOrder"
    "NutritionProduct"
    "Observation"
    "ObservationDefinition"
    "OperationDefinition"
    "OperationOutcome"
    "Organization"
    "OrganizationAffiliation"
    "PackagedProductDefinition"
    "Parameters"
    "Patient"
    "PaymentNotice"
    "PaymentReconciliation"
    "Permission"
    "Person"
    "PlanDefinition"
    "Practitioner"
    "PractitionerRole"
    "Procedure"
    "Provenance"
    "Questionnaire"
    "QuestionnaireResponse"
    "RegulatedAuthorization"
    "RelatedPerson"
    "RequestOrchestration"
    "Requirements"
    "ResearchStudy"
    "ResearchSubject"
    "RiskAssessment"
    "Schedule"
    "SearchParameter"
    "ServiceRequest"
    "Slot"
    "Specimen"
    "SpecimenDefinition"
    "StructureDefinition"
    "StructureMap"
    "Subscription"
    "SubscriptionStatus"
    "SubscriptionTopic"
    "Substance"
    "SubstanceDefinition"
    "SubstanceNucleicAcid"
    "SubstancePolymer"
    "SubstanceProtein"
    "SubstanceReferenceInformation"
    "SubstanceSourceMaterial"
    "SupplyDelivery"
    "SupplyRequest"
    "Task"
    "TerminologyCapabilities"
    "TestPlan"
    "TestReport"
    "TestScript"
    "Transport"
    "ValueSet"
    "VerificationResult"
    "VisionPrescription"
)

for item in "${ITEMS[@]}"; do
  JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "name": "group-id",
  "title": "group-id",
  "status": "active",
  "experimental": true,
  "publisher": "Infocube",
  "description": "Search by extension value",
  "code": "group-id",
  "base": ["$item"],
  "type": "string",
  "expression": "$item.identifier.value | $item.extension.where(url = 'group_ids').value",
  "processingMode": "normal",
  "modifier": ["exact"]
}
EOF
  )

  curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
        -H "Content-Type: application/json" \
        -d "$JSON_BODY"
done

# Enrollment SearchParameter (string — ricerca per ID stringa)
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "name": "enrollment",
  "title": "enrollment",
  "status": "active",
  "experimental": true,
  "publisher": "Infocube",
  "description": "Search by enrollment reference",
  "code": "enrollment",
  "base": ["ResearchStudy"],
  "type": "string",
  "expression": "ResearchStudy.enrollment.reference",
  "processingMode": "normal",
  "modifier": ["exact"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Enrollment-group SearchParameter (reference type — per _revinclude:iterate)
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "name": "enrollment-group",
  "title": "enrollment-group",
  "status": "active",
  "publisher": "Infocube",
  "description": "Reference search on ResearchStudy.enrollment for _revinclude",
  "code": "enrollment-group",
  "base": ["ResearchStudy"],
  "type": "reference",
  "expression": "ResearchStudy.enrollment",
  "target": ["Group"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# CarePlan.activity.outcomeReference SearchParameter
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://your.fhir.server/SearchParameter/CarePlan-activity-outcomeReference",
  "name": "activity-outcomeReference",
  "status": "active",
  "description": "References used in CarePlan.activity.outcomeReference",
  "code": "activity-outcomeReference",
  "base": ["CarePlan"],
  "type": "reference",
  "expression": "CarePlan.activity.outcomeReference",
  "target": ["Questionnaire"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# ActivityDefinition.documentation SearchParameter
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://your.fhir.server/SearchParameter/ActivityDefinition-documentation",
  "name": "documentation",
  "status": "active",
  "description": "Include CarePlan referenced as documentation in ActivityDefinition.relatedArtifact",
  "code": "documentation",
  "base": ["ActivityDefinition"],
  "type": "reference",
  "expression": "ActivityDefinition.relatedArtifact.where(type='documentation').resource",
  "xpathUsage": "normal",
  "target": ["CarePlan"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# PlanDefinition.documentation SearchParameter
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://your.fhir.server/SearchParameter/PlanDefinition-documentation",
  "name": "documentation",
  "status": "active",
  "description": "Include CarePlan referenced as documentation in PlanDefinition.relatedArtifact",
  "code": "documentation",
  "base": ["PlanDefinition"],
  "type": "reference",
  "expression": "PlanDefinition.relatedArtifact.where(type='documentation').resource",
  "xpathUsage": "normal",
  "target": ["CarePlan"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# PlanDefinition.action.definitionCanonical SearchParameter (per _revinclude da ActivityDefinition)
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://your.fhir.server/SearchParameter/PlanDefinition-action-definition",
  "name": "action-definition",
  "status": "active",
  "description": "ActivityDefinition or PlanDefinition referenced in PlanDefinition.action.definitionCanonical or action.definition",
  "code": "action-definition",
  "base": ["PlanDefinition"],
  "type": "reference",
  "expression": "PlanDefinition.action.definitionCanonical | PlanDefinition.action.definition",
  "target": ["ActivityDefinition", "PlanDefinition"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Group name SearchParameter
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "id": "group-name",
  "url": "http://hl7.org/fhir/SearchParameter/Group-name",
  "name": "name",
  "status": "active",
  "description": "Search by group name",
  "code": "name",
  "base": [
    "Group"
  ],
  "type": "string",
  "expression": "Group.name"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Group identifier-assigner SearchParameter
JSON_BODY=$(cat <<EOF
{
    "resourceType": "SearchParameter",
    "status": "active",
    "code": "identifier-assigner",
    "base": [
        "Group"
    ],
    "type": "reference",
    "expression": "Group.identifier.assigner"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Group assigner SearchParameter
JSON_BODY=$(cat <<EOF
{
    "resourceType": "SearchParameter",
    "status": "active",
    "code": "assigner",
    "base": [
        "Group"
    ],
    "type": "reference",
    "expression": "Group.identifier.assigner"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"


# Group questionnaire SearchParameter
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://yourserver/SearchParameter/group-questionnaire",
  "name": "group-questionnaire",
  "status": "active",
  "code": "questionnaire",
  "base": ["Group"],
  "type": "reference",
  "expression": "Group.characteristic.where(code.coding.code='questionnaire').value.ofType(Reference)",
  "target": ["Questionnaire"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Create ADMIN first User inHAPI FHIR
JSON_BODY=$(cat <<EOF
{
      "resourceType": "Practitioner",
      "extension": [ ],
      "active": true,
      "name": [ {
        "text": " Gennaro Aurilia",
        "family": "Aurilia",
        "given": [ "Gennaro" ]
      } ],
      "telecom": [ {
        "system": "phone",
        "value": ""
      }, {
        "system": "email",
        "value": "gennaro.aurilia@gmail.com"
      } ]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/Practitioner" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# ── Consent ─────────────────────────────────────────────────────────────────
# La dashboard cerca i consensi con `Consent?patient=<id>&status=active`
# (vedi ConsentClient.fetchActiveConsents). Su alcuni HAPI questi param non sono
# attivi di default → la ricerca torna vuota anche se la risorsa esiste.
# Una volta installati, ogni salvataggio successivo viene indicizzato in automatico;
# per i consensi gia esistenti serve un $reindex una-tantum.

# Consent.patient (reference)
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://irccs.pascale.it/SearchParameter/Consent-patient",
  "name": "patient",
  "status": "active",
  "description": "Search Consent by patient reference",
  "code": "patient",
  "base": ["Consent"],
  "type": "reference",
  "expression": "Consent.patient",
  "target": ["Patient"]
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Consent.status (token)
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://irccs.pascale.it/SearchParameter/Consent-status",
  "name": "status",
  "status": "active",
  "description": "Search Consent by status",
  "code": "status",
  "base": ["Consent"],
  "type": "token",
  "expression": "Consent.status"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# ── AuditEvent ──────────────────────────────────────────────────────────────
# La dashboard (useAuditTrail.ts) cerca gli AuditEvent di una risorsa con
# `AuditEvent?entity-identifier=urn:internal|{resourceType}/{id}`. entity.what e' un
# Identifier logico (non una Reference vera - vedi FhirClient.createAuditEvent), e HAPI
# v8.0.0 NON auto-indicizza il .identifier dei search param di tipo reference: il
# modificatore standard `entity:identifier=` torna sempre 0. Serve questo SearchParameter
# token esplicito. Per gli AuditEvent già esistenti serve un reindex una-tantum di HAPI.
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://irccs.pascale.it/SearchParameter/AuditEvent-entity-identifier",
  "name": "entity-identifier",
  "status": "active",
  "description": "Search AuditEvent by the logical identifier of entity.what",
  "code": "entity-identifier",
  "base": ["AuditEvent"],
  "type": "token",
  "expression": "AuditEvent.entity.what.identifier"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# ── Practitioner ────────────────────────────────────────────────────────────
# Stato del medico per il filtro della lista Practitioners (dashboard): active | pending |
# deactivated. "deactivated" = active=false + extension deactivatedAt (scritta dal cestino
# della lista, che disattiva invece di cancellare); "pending" = registrato, mai attivato.
# Un solo token cosi' il filtro multi-selezione e' un OR nativo (practitioner-status=a,b).
# Per i Practitioner gia' esistenti: reindex una-tantum.
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://irccs.pascale.it/SearchParameter/Practitioner-status",
  "name": "practitioner-status",
  "status": "active",
  "description": "Stato del medico: active | pending | deactivated",
  "code": "practitioner-status",
  "base": ["Practitioner"],
  "type": "token",
  "expression": "Practitioner.where(active = true).select('active') | Practitioner.where(active = false and extension('deactivatedAt').empty()).select('pending') | Practitioner.where(active = false and extension('deactivatedAt').exists()).select('deactivated')"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# ── Stratification (minimizzazione) ─────────────────────────────────────────
# Usati da POST Library/{id}/$stratification (microservizio clinical-reasoning), che conta
# senza scaricare risorse: Task?randomized-group=..., Observation?strat-answer:exact=...
# Per i dati gia' esistenti: reindex una-tantum di Task e Observation
#   POST /fhir/$reindex  {url: "Task?"}, {url: "Observation?"}

# Gruppo in cui un paziente e' stato RANDOMIZZATO: solo i Task il cui input e' "random"
# (un Task "choice" verso lo stesso Group non conta). Una sola condizione sullo stesso Task,
# cosi' _has:Task:patient:randomized-group=Group/x non mescola Task diversi.
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://irccs.pascale.it/SearchParameter/Task-randomized-group",
  "name": "randomized-group",
  "status": "active",
  "description": "Group in cui il paziente e' stato randomizzato (Task con input random)",
  "code": "randomized-group",
  "base": ["Task"],
  "type": "reference",
  "target": ["Group"],
  "expression": "Task.where(input.where(value.ofType(string) = 'random').exists()).output.value.ofType(Reference)"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# Risposta di stratificazione: PRIMO coding di code + PRIMO coding di value, come
# <system>|<code>|<system>|<code> (system vuoto se assente). Ricerca sempre con :exact.
# Il display non conta: una rietichettatura non cambia i conteggi.
JSON_BODY=$(cat <<EOF
{
  "resourceType": "SearchParameter",
  "url": "http://irccs.pascale.it/SearchParameter/Observation-strat-answer",
  "name": "strat-answer",
  "status": "active",
  "description": "Risposta di stratificazione: primo coding di code e di value",
  "code": "strat-answer",
  "base": ["Observation"],
  "type": "string",
  "expression": "Observation.code.coding.first().system & '|' & Observation.code.coding.first().code & '|' & Observation.value.ofType(CodeableConcept).coding.first().system & '|' & Observation.value.ofType(CodeableConcept).coding.first().code"
}
EOF
)
curl -s -X POST "http://$HOSTNAME_PORT/fhir/SearchParameter" \
      -H "Content-Type: application/json" \
      -d "$JSON_BODY"

# ── Richiesta farmaco: farmaco "in uso" (studio-clinico DrugSupplyEnforcer.inUse) ───────
# Lettura di Medication/{id}: il servizio controlla se il farmaco del catalogo e' gia' usato da lotti
# (extension drug-supply-product) o da righe di richiesta (SupplyRequest.item). Con questi due indici sono
# due ricerche da una voce; senza, il servizio scorre tutti i lotti e le righe di tutti gli studi.
# PUT con id: rilanciare lo script non crea doppioni.
# Per i lotti e le righe gia' esistenti: reindex una-tantum
#   POST /fhir/$reindex  {url: "Medication?"}, {url: "SupplyRequest?"}
curl -s -X PUT "http://$HOSTNAME_PORT/fhir/SearchParameter/drug-supply-product" \
      -H "Content-Type: application/json" \
      -d '{
  "resourceType": "SearchParameter",
  "id": "drug-supply-product",
  "url": "http://irccs.pascale.it/SearchParameter/Medication-drug-supply-product",
  "name": "drug-supply-product",
  "status": "active",
  "description": "Lotto della richiesta farmaco: farmaco del catalogo a cui si riferisce",
  "code": "drug-supply-product",
  "base": ["Medication"],
  "type": "reference",
  "target": ["Medication"],
  "expression": "Medication.extension.where(url = '"'"'http://irccs.pascale.it/fhir/StructureDefinition/drug-supply-product'"'"').value"
}'

curl -s -X PUT "http://$HOSTNAME_PORT/fhir/SearchParameter/drug-supply-item" \
      -H "Content-Type: application/json" \
      -d '{
  "resourceType": "SearchParameter",
  "id": "drug-supply-item",
  "url": "http://irccs.pascale.it/SearchParameter/SupplyRequest-drug-supply-item",
  "name": "drug-supply-item",
  "status": "active",
  "description": "Riga della richiesta farmaco: farmaco richiesto (SupplyRequest.item come CodeableConcept)",
  "code": "drug-supply-item",
  "base": ["SupplyRequest"],
  "type": "token",
  "expression": "SupplyRequest.item.ofType(CodeableConcept)"
}'
