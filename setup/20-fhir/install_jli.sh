#!/usr/bin/env bash
# DEMO / OPZIONALE: carica il Patient Journey J-LI (studi, gruppi, questionari, percorsi) con una transaction su HAPI FHIR.
# Non fa parte dell'installazione standard di un cliente nuovo: contiene contenuto reale di uno studio. Si lancia solo se serve
# (setup/install.sh --with-demo-jli).
#
# Uso:   ./install_jli.sh <url-fhir> [--force]       es. http://localhost:8080/fhir
# ORDINE: va lanciato PRIMA di install_searchparameters.sh (install.sh lo fa gia' cosi'): i Group del bundle hanno un 'assigner' senza
# tipo di risorsa e HAPI lo rifiuta quando i SearchParameter di tipo reference sono attivi.
# Idempotente a livello dello studio: se su HAPI c'e' gia' un ResearchStudy "J-LI" non fa nulla (la transaction contiene solo
# POST e duplicherebbe tutto). Con --force la rilancia comunque.
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Uso: $0 <url-fhir> [--force]"
  exit 1
fi
API_URL="${1%/}"
FORCE="no"
[ "${2:-}" = "--force" ] && FORCE="yes"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JSON_FILE="$SCRIPT_DIR/J-LI_Batch.json"
[ -f "$JSON_FILE" ] || { echo "File JSON non trovato: $JSON_FILE" >&2; exit 1; }

FOUND="$(curl -sS --fail "$API_URL/ResearchStudy?title=J-LI&_summary=count" | python3 -I -c 'import sys,json;print(json.load(sys.stdin).get("total",0))')" \
  || { echo "ERRORE: HAPI non raggiungibile su $API_URL" >&2; exit 1; }
if [ "$FOUND" != "0" ] && [ "$FORCE" != "yes" ]; then
  echo "Patient Journey J-LI gia' presente su $API_URL ($FOUND ResearchStudy 'J-LI'): non rilancio (usa --force per forzare)"
  exit 0
fi

echo "Invio la transaction J-LI a $API_URL ($JSON_FILE)..."
OUT="$(mktemp)"
CODE="$(curl -sS -o "$OUT" -w '%{http_code}' -X POST "$API_URL" -H "Content-Type: application/fhir+json" -d @"$JSON_FILE")" \
  || { rm -f "$OUT"; echo "ERRORE: invio non riuscito" >&2; exit 1; }
if [ "$CODE" != "200" ] && [ "$CODE" != "201" ]; then
  echo "ERRORE: transaction J-LI -> HTTP $CODE" >&2; head -c 600 "$OUT" >&2; echo >&2
  grep -q "HAPI-0505" "$OUT" && echo "Suggerimento: il demo J-LI va caricato PRIMA di install_searchparameters.sh (i suoi 'assigner' non sono riferimenti validi per i SearchParameter di tipo reference)." >&2
  rm -f "$OUT"; exit 1
fi
rm -f "$OUT"
echo "Patient Journey J-LI installato (HTTP $CODE)"
