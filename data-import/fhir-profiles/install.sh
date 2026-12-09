#!/usr/bin/env bash
# Installa su HAPI il profilo dell'AdverseEvent da SAE (idempotente).
# Uso: ./install.sh http://localhost:8080/fhir      (token opzionale in FHIR_TOKEN)
set -euo pipefail
FHIR_URL="${1:?Uso: $0 <URL base FHIR>}"
DIR="$(cd "$(dirname "$0")" && pwd)"
AUTH=()
[ -n "${FHIR_TOKEN:-}" ] && AUTH=(-H "Authorization: Bearer ${FHIR_TOKEN}")
curl -fsS "${AUTH[@]}" -H 'Content-Type: application/fhir+json' --data-binary "@${DIR}/pascale-sae-bundle.json" \
  -o /dev/null "${FHIR_URL}"
echo "Profilo SAE installato su ${FHIR_URL}"
