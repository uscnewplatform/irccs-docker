#!/bin/bash
# Esegue la misura k6 dell'audit trail sulla rete Docker di pascale-local e salva il riepilogo.
# Uso: K6_USER=... K6_PASSWORD=... PATIENT_ID=... ./run_audit_baseline.sh <etichetta>
#   etichette usate nel progetto modulo audit: audit-direct (oggi), audit-service, audit-assente
# Opzionali: BASE_URL, ACTIVE_GROUP, PERF_DURATION (default 3m), PERF_VUS (default 20, multiplo di 4), K6_NETWORK.
# Solo pascale-local: crea dati veri che non vengono cancellati (PERF_ALLOW_REMOTE=1 per forzare).
set -euo pipefail

ETICHETTA="${1:-}"
if [ -z "$ETICHETTA" ]; then
    echo "Uso: $0 <etichetta>" >&2
    exit 1
fi
if [ -z "${K6_USER:-}" ] || [ -z "${K6_PASSWORD:-}" ] || [ -z "${PATIENT_ID:-}" ]; then
    echo "Servono le variabili K6_USER, K6_PASSWORD e PATIENT_ID" >&2
    exit 1
fi

# Lo script scrive dati veri (Consent attivi, Observation) e non li cancella: solo ambienti locali.
BASE="${BASE_URL:-http://pascale-local-httpd:80}"
RETE="${K6_NETWORK:-pascale-local_pascale}"
if [ "${PERF_ALLOW_REMOTE:-}" != "1" ]; then
    if ! [[ "$BASE" =~ ^https?://(pascale-local-[a-z0-9-]+|localhost|127\.0\.0\.1)(:[0-9]+)?(/|$) ]] || ! [[ "$RETE" == pascale-local* ]]; then
        echo "Rifiutato: BASE_URL='$BASE' / K6_NETWORK='$RETE' non sono di pascale-local." >&2
        echo "La misura crea Consent attivi e Observation che restano nel database." >&2
        echo "Per un ambiente di prova dedicato impostare PERF_ALLOW_REMOTE=1 consapevolmente." >&2
        exit 2
    fi
fi

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$DIR/results"
OUT="results/${ETICHETTA}-$(date +%F-%H%M).json"

echo "Misura k6 '$ETICHETTA' (durata ${PERF_DURATION:-3m}, ${PERF_VUS:-20} utenti virtuali) -> $OUT"
docker run --rm --user "$(id -u):$(id -g)" --network "$RETE" \
    -v "$DIR:/perf" \
    -e BASE_URL -e K6_USER -e K6_PASSWORD -e PATIENT_ID -e ACTIVE_GROUP -e PERF_DURATION -e PERF_VUS \
    grafana/k6 run --quiet --summary-export "/perf/$OUT" /perf/k6/audit-baseline.js
echo "Riepilogo salvato in $DIR/$OUT"
