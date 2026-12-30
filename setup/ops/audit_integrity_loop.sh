#!/bin/sh
# ==============================================================================
# Loop di verifica continua dell'integrità dell'audit trail (hash-chain).
# Pensato come entrypoint del container `irccs-audit-integrity` (python:3-alpine,
# nessuna dipendenza: verify_audit_hash_chain.py usa solo la stdlib).
#
# - verifica INCREMENTALE ogni AUDIT_INTEGRITY_INTERVAL secondi (default 900):
#   controlla solo gli AuditEvent nuovi dall'ultimo checkpoint;
# - verifica FULL ogni AUDIT_INTEGRITY_FULL_EVERY cicli (default 96 = ~24h con
#   intervallo 900s): ri-verifica l'intero storico, così una manomissione di un
#   evento già "checkpointato" viene comunque rilevata entro 24h. Se la full non
#   viene eseguita (codice diverso da 0 e 1: store irraggiungibile, errore) si
#   ritenta al ciclo successivo; 1 = anomalie trovate, è un esito valido.
# - all'avvio attende che lo store di audit risponda, al massimo
#   AUDIT_INTEGRITY_STARTUP_WAIT secondi (default 600), poi procede comunque.
#
# L'output (AUDIT-INTEGRITY-OK / -FORK / -VIOLATION / -ERROR) va su stdout/stderr
# del container -> Alloy -> Loki -> regole Grafana `irccs-audit-integrity-*`.
#
# Ogni ciclo esegue ANCHE verify_audit_coverage.py: riconciliazione tra store
# clinico e store audit per i tipi di risorsa critici (Consent/ResearchSubject/
# CarePlan), a caccia di risorse cliniche create senza il loro AuditEvent per
# un crash del processo tra i due write (gap non coperto dall'hash-chain, che
# verifica solo gli AuditEvent gia' scritti - vedi verify_audit_coverage.py).
# Stesso container/stessa schedulazione per riusare lo stato/lo scraping Loki
# gia' esistenti invece di aprire un secondo servizio.
# ==============================================================================
set -u

SCRIPT="${AUDIT_INTEGRITY_SCRIPT:-/setup/ops/verify_audit_hash_chain.py}"
COVERAGE_SCRIPT="${AUDIT_COVERAGE_SCRIPT:-/setup/ops/verify_audit_coverage.py}"
AUDIT_FHIR="${IRCCS_AUDIT_FHIR_URL:-http://irccs-hapi-audit:8080/fhir}"
CLINICAL_FHIR="${IRCCS_CLINICAL_FHIR_URL:-http://irccs-hapi-fhir:8080/fhir}"
STATE_DIR="${AUDIT_INTEGRITY_STATE_DIR:-/state}"
INTERVAL="${AUDIT_INTEGRITY_INTERVAL:-900}"
FULL_EVERY="${AUDIT_INTEGRITY_FULL_EVERY:-96}"
EXTRA_ARGS="${AUDIT_INTEGRITY_EXTRA_ARGS:-}"
COVERAGE_GRACE_SECONDS="${AUDIT_COVERAGE_GRACE_SECONDS:-300}"
COVERAGE_EXTRA_ARGS="${AUDIT_COVERAGE_EXTRA_ARGS:-}"
STARTUP_WAIT="${AUDIT_INTEGRITY_STARTUP_WAIT:-600}"

CHECKPOINT="${STATE_DIR}/audit_integrity_checkpoint.json"
REPORT="${STATE_DIR}/audit-integrity-last-report.json"
PROM="${STATE_DIR}/audit_integrity.prom"

COVERAGE_CHECKPOINT="${STATE_DIR}/audit_coverage_checkpoint.json"
COVERAGE_REPORT="${STATE_DIR}/audit-coverage-last-report.json"
COVERAGE_PROM="${STATE_DIR}/audit_coverage.prom"

mkdir -p "${STATE_DIR}"
cycle=0
full_due=0

echo "audit_integrity_loop: avvio (fhir=${AUDIT_FHIR} clinical=${CLINICAL_FHIR} interval=${INTERVAL}s full_every=${FULL_EVERY} coverage_grace=${COVERAGE_GRACE_SECONDS}s)"

store_ready() {
    python3 -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=10).read()' \
        "${AUDIT_FHIR}/metadata" >/dev/null 2>&1
}

deadline=$(($(date +%s) + STARTUP_WAIT))
while [ "${STARTUP_WAIT}" -gt 0 ] && ! store_ready; do
    if [ "$(date +%s)" -ge "${deadline}" ]; then
        echo "audit_integrity_loop: lo store di audit non risponde dopo ${STARTUP_WAIT}s, procedo comunque"
        break
    fi
    sleep 10
done

while true; do
    # incrementale: --strict, un fork nel delta di eventi nuovi = anomalia reale.
    # full (~ogni 24h): lenient, i fork storici ai riavvii dello stack sono attesi.
    if [ "$((cycle % FULL_EVERY))" -eq 0 ]; then
        full_due=1
    fi
    if [ "${full_due}" -eq 1 ]; then
        mode="--full"
    else
        mode="--incremental --strict"
    fi

    rc=0
    # shellcheck disable=SC2086
    python3 "${SCRIPT}" \
        --audit-fhir "${AUDIT_FHIR}" \
        ${mode} \
        --checkpoint-file "${CHECKPOINT}" \
        --report-file "${REPORT}" \
        --prometheus-textfile "${PROM}" \
        --quiet \
        ${EXTRA_ARGS} \
        || rc=$?
    if [ "${rc}" -ne 0 ]; then
        echo "audit_integrity_loop: verifica ${mode} uscita con codice ${rc} (dettaglio sopra)"
    fi
    if [ "${full_due}" -eq 1 ]; then
        if [ "${rc}" -le 1 ]; then
            full_due=0
        else
            echo "audit_integrity_loop: verifica --full non eseguita, ritento al prossimo ciclo"
        fi
    fi

    # shellcheck disable=SC2086
    python3 "${COVERAGE_SCRIPT}" \
        --clinical-fhir "${CLINICAL_FHIR}" \
        --audit-fhir "${AUDIT_FHIR}" \
        --grace-seconds "${COVERAGE_GRACE_SECONDS}" \
        --checkpoint-file "${COVERAGE_CHECKPOINT}" \
        --report-file "${COVERAGE_REPORT}" \
        --prometheus-textfile "${COVERAGE_PROM}" \
        --quiet \
        ${COVERAGE_EXTRA_ARGS} \
        || echo "audit_integrity_loop: riconciliazione copertura uscita con codice $? (dettaglio sopra)"

    cycle=$((cycle + 1))
    sleep "${INTERVAL}"
done
