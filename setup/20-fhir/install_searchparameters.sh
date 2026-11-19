#!/bin/bash
# Installa su HAPI FHIR i SearchParameter custom richiesti dai microservizi. Il Practitioner del primo amministratore NON si crea
# piu' qui: vedi create_first_practitioner.sh.
# Uso: ./install_searchparameters.sh hostname:port        es. localhost:8080
#
# Idempotente: ogni SearchParameter si scrive con un conditional update (PUT ?url=... oppure ?code=...&base=...), quindi
# rilanciare lo script aggiorna senza duplicare. Si ferma al primo errore HTTP (HAPI non raggiungibile, 4xx, 5xx).
set -euo pipefail

if [ -z "${1:-}" ]; then
  echo "Usage: $0 hostname:port"
  exit 1
fi

HOSTNAME_PORT=$1
FHIR="http://$HOSTNAME_PORT/fhir"
COUNT=0

# Scrive un SearchParameter con conditional update. La chiave e' l'url, se c'e', altrimenti code+base.
put_sp() {
  local body="$1" query code out
  query="$(printf '%s' "$body" | python3 -I -c '
import sys, json, urllib.parse
d = json.load(sys.stdin)
if d.get("url"):
    print("url=" + urllib.parse.quote(d["url"], safe=""))
else:
    print("code=" + urllib.parse.quote(d["code"], safe="") + "&base=" + urllib.parse.quote(d["base"][0], safe=""))')"
  out="$(mktemp)"
  code="$(curl -sS -o "$out" -w '%{http_code}' -X PUT "$FHIR/SearchParameter?$query" -H "Content-Type: application/fhir+json" -d "$body")" || { rm -f "$out"; echo "ERRORE: HAPI non raggiungibile su $FHIR" >&2; exit 1; }
  case "$code" in
    200|201) COUNT=$((COUNT + 1)) ;;
    412) echo "ATTENZIONE: piu' SearchParameter corrispondono a '$query' (duplicati di una vecchia installazione): non aggiornato" >&2 ;;
    *) echo "ERRORE: PUT SearchParameter?$query -> HTTP $code" >&2; head -c 400 "$out" >&2; echo >&2; rm -f "$out"; exit 1 ;;
  esac
  rm -f "$out"
}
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

# Tipi di risorsa che questo HAPI conosce (CapabilityStatement): l'elenco contiene anche nomi di altre versioni FHIR (es. R5) che
# un server R4 rifiuta; si saltano con un avviso invece di far fallire l'installazione.
KNOWN_TYPES="$(curl -sS --fail "$FHIR/metadata?_elements=rest" | python3 -I -c '
import sys, json
print(" ".join(r["type"] for rest in json.load(sys.stdin).get("rest", []) for r in rest.get("resource", [])))')"
SKIPPED=""

for item in "${ITEMS[@]}"; do
  case " $KNOWN_TYPES " in *" $item "*) ;; *) SKIPPED="$SKIPPED $item"; continue ;; esac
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

  put_sp "$JSON_BODY"
done

[ -z "$SKIPPED" ] || echo "Tipi non noti a questo server, saltati:$SKIPPED"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"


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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"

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
put_sp "$JSON_BODY"
echo "SearchParameter installati o aggiornati: $COUNT"
