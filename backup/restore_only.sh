#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# restore_only.sh — SOLO restore su TARGET di dump GIA' copiati sul TARGET
# (es. sync_env.sh interrotto dopo lo STEP 3 "trasferimento"). Non tocca
# SOURCE e non fa dump: lavora esclusivamente su TARGET via SSH.
#
# Riproduce gli step di sync_env.sh da 4 in poi:
#   4   verifica integrita' dump (pg_restore -l) PRIMA di toccare i DB
#   5   conferma esplicita 'RESTORE'
#   5.5 salvataggio secret/redirect URI client Keycloak di TARGET
#   6   wipe schema public + restore hapi / keycloak / (hapi-audit)
#   6.5 ripristino secret/redirect URI client Keycloak
#   6.7 $reindex HAPI
#   7/7.5 conteggi TARGET + smoke test REST (con riconciliazione partition_id)
#
# USO INTERATTIVO:
#   ./restore_only.sh
#
# USO NON INTERATTIVO:
#   ./restore_only.sh --dst-host staging.example.it --dst-port 22 \
#     --dst-user infocube --dst-dir /home/infocube/irccs-docker \
#     [--backup-dir /home/infocube/irccs-docker/backup_20261116_101500] \
#     [--kc-admin admin_prod] [--kc-admin-password '...'] \
#     [--yes]
#
#   --backup-dir      dir sul TARGET con i dump. Default: la piu' recente
#                     backup_* dentro --dst-dir che contiene hapi_*.dump e
#                     keycloak_*.dump.
#   --kc-admin(-password)  credenziali admin Keycloak di SOURCE (valide nel DB
#                     dopo il restore). Se omesse: chieste a prompt, oppure
#                     env RESTORE_KC_ADMIN / RESTORE_KC_ADMIN_PASSWORD, oppure
#                     (invio a vuoto) provo quelle del .env di TARGET.
#
# Password SSH: env SYNC_DST_SSH_PASS (+ sshpass) come in sync_env.sh,
# altrimenti chiave SSH / prompt manuale.
# ============================================================================

DST_HOST="" ; DST_PORT="" ; DST_USER="" ; DST_DIR=""
BACKUP_DIR=""
KC_ADMIN="${RESTORE_KC_ADMIN:-}" ; KC_ADMIN_PASSWORD="${RESTORE_KC_ADMIN_PASSWORD:-}"
AUTO_YES=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dst-host) DST_HOST="$2"; shift 2 ;;
    --dst-port) DST_PORT="$2"; shift 2 ;;
    --dst-user) DST_USER="$2"; shift 2 ;;
    --dst-dir)  DST_DIR="$2"; shift 2 ;;
    --backup-dir) BACKUP_DIR="$2"; shift 2 ;;
    --kc-admin) KC_ADMIN="$2"; shift 2 ;;
    --kc-admin-password) KC_ADMIN_PASSWORD="$2"; shift 2 ;;
    --yes) AUTO_YES=true; shift ;;
    *) echo "Argomento sconosciuto: $1"; exit 1 ;;
  esac
done

log() { echo "==> $*"; }
warn() { echo "!!! $*" >&2; }

ask() {
  local __var="$1" __prompt="$2" __default="$3" __input
  if [[ -n "${!__var}" ]]; then return; fi
  if [[ -n "$__default" ]]; then
    read -r -p "${__prompt} [${__default}]: " __input
    printf -v "$__var" '%s' "${__input:-$__default}"
  else
    while [[ -z "${!__var:-}" ]]; do
      read -r -p "${__prompt}: " __input
      [[ -z "$__input" ]] && echo "  campo obbligatorio, riprova." || printf -v "$__var" '%s' "$__input"
    done
  fi
}

echo "==================== CONFIGURAZIONE TARGET (ambiente su cui ripristinare) ===================="
ask DST_HOST "IP o hostname TARGET" ""
ask DST_PORT "Porta SSH TARGET" "22"
ask DST_USER "Utente SSH TARGET" ""
ask DST_DIR  "Path irccs-docker su TARGET" "/home/${DST_USER}/irccs-docker"

if ! command -v jq >/dev/null 2>&1; then
  warn "jq non trovato in locale: salvataggio/ripristino automatico secret Keycloak e smoke test saranno saltati."
fi

# Password SSH (stessa logica di sync_env.sh, solo lato TARGET)
SSHPASS_DST=()
if [[ -z "${SYNC_DST_SSH_PASS:-}" && "$AUTO_YES" == false && -t 0 ]]; then
  read -r -s -p "Password SSH TARGET (invio a vuoto = chiave SSH / prompt manuale): " SYNC_DST_SSH_PASS; echo ""
  export SYNC_DST_SSH_PASS
fi
if [[ -n "${SYNC_DST_SSH_PASS:-}" ]] && ! command -v sshpass >/dev/null 2>&1; then
  warn "'sshpass' non installato: tento l'installazione..."
  if command -v apt-get >/dev/null 2>&1; then sudo apt-get install -y sshpass || true
  elif command -v brew >/dev/null 2>&1; then brew install hudochenkov/sshpass/sshpass || true
  elif command -v dnf >/dev/null 2>&1; then sudo dnf install -y sshpass || true
  fi
fi
if command -v sshpass >/dev/null 2>&1 && [[ -n "${SYNC_DST_SSH_PASS:-}" ]]; then
  SSHPASS_DST=(env "SSHPASS=$SYNC_DST_SSH_PASS" sshpass -e)
fi
SSH_DST=("${SSHPASS_DST[@]}" ssh -o ConnectTimeout=8 -p "$DST_PORT" "${DST_USER}@${DST_HOST}")

# ----------------------------------------------------------------------------
# STEP 0 — connettivita' + container TARGET
# ----------------------------------------------------------------------------
log "Check SSH + docker su TARGET..."
"${SSH_DST[@]}" "docker ps --format '{{.Names}}' | grep -qE '^postgres-hapi-fhir$' && docker ps --format '{{.Names}}' | grep -qE '^postgres-keycloak$'" \
  || { warn "TARGET: container postgres-hapi-fhir / postgres-keycloak non trovati o non attivi (i DB devono essere UP per il restore)."; exit 1; }

DST_HAS_AUDIT=false
"${SSH_DST[@]}" "docker ps --format '{{.Names}}' | grep -qE '^postgres-hapi-audit$'" && DST_HAS_AUDIT=true

# ----------------------------------------------------------------------------
# Individuo la dir dei dump sul TARGET
# ----------------------------------------------------------------------------
if [[ -z "$BACKUP_DIR" ]]; then
  BACKUP_DIR=$("${SSH_DST[@]}" "cd '${DST_DIR}' && for d in \$(ls -1dt backup_* 2>/dev/null); do ls \$d/hapi_*.dump \$d/keycloak_*.dump >/dev/null 2>&1 && { echo '${DST_DIR}'/\$d; break; }; done")
fi
[[ -n "$BACKUP_DIR" ]] || { warn "Nessuna dir backup_* con hapi_*.dump + keycloak_*.dump in ${DST_DIR}. Passa --backup-dir."; exit 1; }

R_HAPI=$("${SSH_DST[@]}" "ls -1 '${BACKUP_DIR}'/hapi_*.dump 2>/dev/null | head -1")
R_KC=$("${SSH_DST[@]}" "ls -1 '${BACKUP_DIR}'/keycloak_*.dump 2>/dev/null | head -1")
R_AUDIT=$("${SSH_DST[@]}" "ls -1 '${BACKUP_DIR}'/hapi-audit_*.dump 2>/dev/null | head -1" || true)
[[ -n "$R_HAPI" && -n "$R_KC" ]] || { warn "Mancano hapi_*.dump o keycloak_*.dump in ${BACKUP_DIR}."; exit 1; }

WITH_AUDIT=false
if [[ -n "$R_AUDIT" && "$DST_HAS_AUDIT" == true ]]; then
  WITH_AUDIT=true
elif [[ -n "$R_AUDIT" || "$DST_HAS_AUDIT" == true ]]; then
  warn "Audit: dump presente=$([[ -n "$R_AUDIT" ]] && echo si || echo no), container TARGET=${DST_HAS_AUDIT} -> DB audit ESCLUSO dal restore."
fi

log "Dump che verranno ripristinati su TARGET (${DST_HOST}):"
"${SSH_DST[@]}" "ls -lh '${R_HAPI}' '${R_KC}' ${R_AUDIT:+'$R_AUDIT'}"

# ----------------------------------------------------------------------------
# STEP 4 — verifica integrita' dump prima di toccare i DB
# ----------------------------------------------------------------------------
log "Verifico integrita' dump (nessuna modifica DB ancora)..."
"${SSH_DST[@]}" bash -s <<REMOTE_VERIFY
set -euo pipefail
verify_dump() {
  local file="\$1" container="\$2"
  local tmp_name="/tmp/verify_\$(basename "\$file")"
  docker cp "\$file" "\${container}:\${tmp_name}" > /dev/null
  if ! docker exec "\$container" pg_restore -l "\$tmp_name" > /dev/null 2>&1; then
    docker exec "\$container" rm -f "\$tmp_name"
    echo "DUMP_CORROTTO: \$file"
    exit 1
  fi
  docker exec "\$container" rm -f "\$tmp_name"
}
verify_dump "${R_HAPI}" postgres-hapi-fhir
verify_dump "${R_KC}" postgres-keycloak
if [[ "${WITH_AUDIT}" == true ]]; then
  verify_dump "${R_AUDIT}" postgres-hapi-audit
fi
echo "OK dump validi su TARGET."
REMOTE_VERIFY

# ----------------------------------------------------------------------------
# STEP 5 — conferma
# ----------------------------------------------------------------------------
if [[ "$AUTO_YES" == false ]]; then
  echo ""
  warn "STAI PER SOVRASCRIVERE i DB hapi + keycloak$([[ "$WITH_AUDIT" == true ]] && echo " + hapi-audit") su TARGET: ${DST_HOST}"
  warn "Dump: ${BACKUP_DIR}"
  read -r -p "Scrivi 'RESTORE' per confermare: " CONFIRM
  if [[ "$CONFIRM" != "RESTORE" ]]; then
    echo "Annullato. Nessuna modifica fatta su TARGET."
    exit 1
  fi
fi

# ----------------------------------------------------------------------------
# STEP 5.5 — salvo secret/redirect URI client Keycloak di TARGET
# ----------------------------------------------------------------------------
DATE=$(date +%Y%m%d_%H%M%S)
DST_REALM=$("${SSH_DST[@]}" "cd '${DST_DIR}' && source .env 2>/dev/null; echo \${KEYCLOAK_REALM:-pascale}")
DST_KC_ADMIN=$("${SSH_DST[@]}" "cd '${DST_DIR}' && source .env 2>/dev/null; echo \$KEYCLOAK_ADMIN")
DST_KC_ADMIN_PASSWORD=$("${SSH_DST[@]}" "cd '${DST_DIR}' && source .env 2>/dev/null; echo \$KEYCLOAK_ADMIN_PASSWORD")
# Copia persistente (NON cancellata a fine run): serve se il ripristino secret fallisce.
TARGET_KC_BACKUP="$(pwd)/target_kc_clients_${DST_HOST}_${DATE}.json"

if ! "${SSH_DST[@]}" "docker ps --format '{{.Names}}' | grep -qE '^irccs-keycloak$'" 2>/dev/null; then
  warn "irccs-keycloak non attivo su TARGET: provo a riavviarlo per esportare i secret..."
  "${SSH_DST[@]}" "cd '${DST_DIR}' && (docker compose up -d irccs-keycloak 2>/dev/null || docker-compose up -d irccs-keycloak)" || true
  for i in $(seq 1 15); do
    "${SSH_DST[@]}" "docker exec irccs-keycloak curl -sf http://localhost:8080/health/ready" >/dev/null 2>&1 && break
    sleep 4
  done
fi

KC_SAVED=false
if command -v jq >/dev/null 2>&1; then
  if "${SSH_DST[@]}" "docker exec irccs-keycloak /opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080 --realm master --user '${DST_KC_ADMIN}' --password '${DST_KC_ADMIN_PASSWORD}' >/dev/null && docker exec irccs-keycloak /opt/keycloak/bin/kcadm.sh get clients -r '${DST_REALM}'" > "$TARGET_KC_BACKUP" \
     && [[ -s "$TARGET_KC_BACKUP" ]] && jq -e 'length > 0' "$TARGET_KC_BACKUP" >/dev/null 2>&1; then
    KC_SAVED=true
    log "  salvati $(jq 'length' "$TARGET_KC_BACKUP") client (realm ${DST_REALM}) in ${TARGET_KC_BACKUP}"
  else
    warn "Export client Keycloak TARGET fallito (Keycloak gia' restorato/rotto? credenziali?)."
    if [[ "$AUTO_YES" == false ]]; then
      read -r -p "Procedo comunque SENZA salvare i secret (dovrai reimpostarli a mano)? [s/N]: " GO
      [[ "$GO" =~ ^[sSyY]$ ]] || { echo "Annullato. Nessuna modifica fatta su TARGET."; exit 1; }
    else
      warn "--yes: abort per sicurezza, nessuna modifica fatta."; exit 1
    fi
  fi
else
  warn "jq non trovato in locale: SALTO salvataggio/ripristino secret Keycloak."
fi

# Credenziali admin Keycloak valide DOPO il restore (= quelle di SOURCE)
if [[ "$KC_SAVED" == true ]]; then
  if [[ -z "$KC_ADMIN" && "$AUTO_YES" == false && -t 0 ]]; then
    echo "Credenziali admin Keycloak di SOURCE (valide nel DB dopo il restore; invio a vuoto = provo quelle di TARGET):"
    read -r -p "  utente admin: " KC_ADMIN
    [[ -n "$KC_ADMIN" ]] && { read -r -s -p "  password admin: " KC_ADMIN_PASSWORD; echo ""; }
  fi
  KC_ADMIN="${KC_ADMIN:-$DST_KC_ADMIN}"
  KC_ADMIN_PASSWORD="${KC_ADMIN_PASSWORD:-$DST_KC_ADMIN_PASSWORD}"
fi

# ----------------------------------------------------------------------------
# STEP 6 — restore
# ----------------------------------------------------------------------------
log "Fermo app (solo su TARGET, DB restano su) e lancio restore..."
"${SSH_DST[@]}" bash -s <<REMOTE_RESTORE
set -euo pipefail
cd "${DST_DIR}"
source .env 2>/dev/null || true
HAPI_DB_NAME="\${HAPI_DB_NAME:-hapi}"
HAPI_DB_USER="\${HAPI_DB_USER:-admin}"
KC_DB_NAME="\${POSTGRES_KEYCLOAK_DB:-keycloak}"
KC_DB_USER="\${POSTGRES_KEYCLOAK_USER:-keycloak_owner}"
AUDIT_DB_NAME="\${HAPI_AUDIT_DB_NAME:-hapiaudit}"
AUDIT_DB_USER="\${HAPI_AUDIT_DB_USER:-}"

if docker compose version >/dev/null 2>&1; then
  COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE="docker-compose"
else
  echo "!!! Ne' 'docker compose' ne' 'docker-compose' disponibili su TARGET." >&2
  exit 1
fi
echo "  uso: \$COMPOSE"

\$COMPOSE stop irccs-hapi-fhir irccs-keycloak
if [[ "${WITH_AUDIT}" == true ]]; then
  \$COMPOSE stop irccs-hapi-audit irccs-audit-integrity
fi

echo "  wipe schema public su HAPI (TARGET) prima del restore..."
docker exec postgres-hapi-fhir psql -U "\$HAPI_DB_USER" -d "\$HAPI_DB_NAME" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public AUTHORIZATION \"\$HAPI_DB_USER\";"
echo "  unlink large object residui su HAPI (TARGET)..."
docker exec postgres-hapi-fhir psql -U "\$HAPI_DB_USER" -d "\$HAPI_DB_NAME" -c "SELECT lo_unlink(oid) FROM pg_largeobject_metadata;" >/dev/null

echo "  restore HAPI FHIR..."
docker cp "${R_HAPI}" postgres-hapi-fhir:/tmp/restore_hapi.dump
docker exec postgres-hapi-fhir pg_restore -U "\$HAPI_DB_USER" -d "\$HAPI_DB_NAME" --exit-on-error -v /tmp/restore_hapi.dump
docker exec postgres-hapi-fhir rm -f /tmp/restore_hapi.dump

echo "  wipe schema public su Keycloak (TARGET) prima del restore..."
docker exec postgres-keycloak psql -U "\$KC_DB_USER" -d "\$KC_DB_NAME" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public AUTHORIZATION \"\$KC_DB_USER\";"

echo "  restore Keycloak..."
docker cp "${R_KC}" postgres-keycloak:/tmp/restore_keycloak.dump
docker exec postgres-keycloak pg_restore -U "\$KC_DB_USER" -d "\$KC_DB_NAME" --exit-on-error -v /tmp/restore_keycloak.dump
docker exec postgres-keycloak rm -f /tmp/restore_keycloak.dump

if [[ "${WITH_AUDIT}" == true ]]; then
  echo "  wipe schema public su HAPI audit (TARGET) prima del restore..."
  docker exec postgres-hapi-audit psql -U "\$AUDIT_DB_USER" -d "\$AUDIT_DB_NAME" -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public AUTHORIZATION \"\$AUDIT_DB_USER\";"
  docker exec postgres-hapi-audit psql -U "\$AUDIT_DB_USER" -d "\$AUDIT_DB_NAME" -c "SELECT lo_unlink(oid) FROM pg_largeobject_metadata;" >/dev/null

  echo "  restore HAPI audit..."
  docker cp "${R_AUDIT}" postgres-hapi-audit:/tmp/restore_hapi_audit.dump
  docker exec postgres-hapi-audit pg_restore -U "\$AUDIT_DB_USER" -d "\$AUDIT_DB_NAME" --exit-on-error -v /tmp/restore_hapi_audit.dump
  docker exec postgres-hapi-audit rm -f /tmp/restore_hapi_audit.dump
fi

\$COMPOSE start irccs-hapi-fhir irccs-keycloak
if [[ "${WITH_AUDIT}" == true ]]; then
  \$COMPOSE start irccs-hapi-audit irccs-audit-integrity
fi
echo "  app riavviate su TARGET."
REMOTE_RESTORE

# ----------------------------------------------------------------------------
# STEP 6.5 — ripristino secret/redirect URI dei client di TARGET
# ----------------------------------------------------------------------------
if [[ "$KC_SAVED" == true ]]; then
  log "Attendo avvio Keycloak su TARGET prima di ripristinare i secret..."
  for i in $(seq 1 30); do
    "${SSH_DST[@]}" "docker exec irccs-keycloak curl -sf http://localhost:8080/health/ready" >/dev/null 2>&1 && break
    sleep 4
  done

  log "Ripristino secret/redirect URI dei client (valori originali di TARGET)..."
  "${SSH_DST[@]}" "docker exec irccs-keycloak /opt/keycloak/bin/kcadm.sh config credentials --server http://localhost:8080 --realm master --user '${KC_ADMIN}' --password '${KC_ADMIN_PASSWORD}'" >/dev/null \
    || warn "Login kcadm.sh post-restore fallito (credenziali admin SOURCE?). Ripristina i secret manualmente da ${TARGET_KC_BACKUP}."

  FAILED_CLIENTS=""
  while IFS= read -r client; do
    CID=$(echo "$client" | jq -r '.id')
    CLIENT_ID=$(echo "$client" | jq -r '.clientId')
    SECRET=$(echo "$client" | jq -r '.secret // empty')
    REDIRECTS=$(echo "$client" | jq -c '.redirectUris // []')
    ORIGINS=$(echo "$client" | jq -c '.webOrigins // []')
    [[ -z "$SECRET" || "$SECRET" == "null" ]] && continue
    if ! "${SSH_DST[@]}" "docker exec irccs-keycloak /opt/keycloak/bin/kcadm.sh update clients/${CID} -r '${DST_REALM}' -s 'secret=${SECRET}' -s 'redirectUris=${REDIRECTS}' -s 'webOrigins=${ORIGINS}'" >/dev/null 2>&1; then
      FAILED_CLIENTS="${FAILED_CLIENTS} ${CLIENT_ID}"
    fi
  done < <(jq -c '.[]' "$TARGET_KC_BACKUP")

  if [[ -n "$FAILED_CLIENTS" ]]; then
    warn "Ripristino secret fallito per:${FAILED_CLIENTS} — sistemali a mano (backup in ${TARGET_KC_BACKUP})."
  else
    log "  secret/redirect URI ripristinati su tutti i client di TARGET."
  fi
fi

# ----------------------------------------------------------------------------
# STEP 6.7 — reindex HAPI
# ----------------------------------------------------------------------------
RUN_REINDEX=true
if [[ "$AUTO_YES" == false ]]; then
  read -r -p "Lancio \$reindex su TARGET ora? Consigliato, puo' richiedere minuti [S/n]: " REINDEX_GO
  [[ "$REINDEX_GO" =~ ^[nN]$ ]] && RUN_REINDEX=false
fi

if [[ "$RUN_REINDEX" == false ]]; then
  warn "Reindex saltato. Lancialo a mano su TARGET:"
  warn "  curl -X POST \"http://localhost:8080/fhir/\\\$reindex\" -H \"Content-Type: application/fhir+json\" -d '{\"resourceType\":\"Parameters\",\"parameter\":[]}'"
else
  log "Attendo HAPI su TARGET..."
  for i in $(seq 1 45); do
    "${SSH_DST[@]}" "curl -sf http://localhost:8080/fhir/metadata >/dev/null" 2>/dev/null && break
    sleep 4
  done
  log "Lancio \$reindex su TARGET..."
  REINDEX_RESPONSE=$("${SSH_DST[@]}" 'curl -s -X POST "http://localhost:8080/fhir/\$reindex" -H "Content-Type: application/fhir+json" -d "{\"resourceType\":\"Parameters\",\"parameter\":[]}"')
  REINDEX_JOB_ID=$(echo "$REINDEX_RESPONSE" | jq -r '.parameter[]? | select(.name=="jobId") | .valueString' 2>/dev/null || true)

  if [[ -z "$REINDEX_JOB_ID" || "$REINDEX_JOB_ID" == "null" ]]; then
    warn "Reindex non avviato correttamente. Risposta HAPI:"
    echo "$REINDEX_RESPONSE" >&2
  else
    log "  reindex job: ${REINDEX_JOB_ID}"
    REINDEX_TIMEOUT_S=1800
    REINDEX_ELAPSED=0
    REINDEX_STAT="UNKNOWN"
    while (( REINDEX_ELAPSED < REINDEX_TIMEOUT_S )); do
      REINDEX_STAT=$("${SSH_DST[@]}" "docker exec postgres-hapi-fhir psql -U admin -d hapi -tAc \"SELECT stat FROM bt2_job_instance WHERE id='${REINDEX_JOB_ID}';\"" | tr -d '[:space:]')
      case "$REINDEX_STAT" in
        COMPLETED) log "  reindex COMPLETED."; break ;;
        ERRORED|FAILED|CANCELLED)
          ERR_MSG=$("${SSH_DST[@]}" "docker exec postgres-hapi-fhir psql -U admin -d hapi -tAc \"SELECT coalesce(error_msg,'') FROM bt2_job_instance WHERE id='${REINDEX_JOB_ID}';\"")
          warn "Reindex terminato con stato ${REINDEX_STAT}: ${ERR_MSG}"
          break
          ;;
        *) sleep 10; REINDEX_ELAPSED=$((REINDEX_ELAPSED + 10)) ;;
      esac
    done
    if [[ "$REINDEX_STAT" != "COMPLETED" && "$REINDEX_STAT" != "ERRORED" && "$REINDEX_STAT" != "FAILED" && "$REINDEX_STAT" != "CANCELLED" ]]; then
      warn "Reindex non completato entro ${REINDEX_TIMEOUT_S}s (stato: ${REINDEX_STAT}); continua in background su TARGET:"
      warn "  docker exec postgres-hapi-fhir psql -U admin -d hapi -c \"SELECT stat, progress_pct FROM bt2_job_instance WHERE id='${REINDEX_JOB_ID}';\""
    fi
  fi
fi

# ----------------------------------------------------------------------------
# STEP 7 — conteggi TARGET (nessun SOURCE da confrontare: solo informativi)
# ----------------------------------------------------------------------------
DST_HAPI_COUNT=$("${SSH_DST[@]}" "docker exec postgres-hapi-fhir psql -U admin -d hapi -tAc 'SELECT count(*) FROM hfj_resource;'" | tr -d '[:space:]')
DST_KC_COUNT=$("${SSH_DST[@]}" "docker exec postgres-keycloak psql -U keycloak_owner -d keycloak -tAc 'SELECT count(*) FROM user_entity;'" | tr -d '[:space:]')
DST_AUDIT_COUNT="n/a"
if [[ "$WITH_AUDIT" == true ]]; then
  DST_AUDIT_COUNT=$("${SSH_DST[@]}" "cd '${DST_DIR}' && source .env 2>/dev/null; docker exec postgres-hapi-audit psql -U \"\${HAPI_AUDIT_DB_USER}\" -d \"\${HAPI_AUDIT_DB_NAME:-hapiaudit}\" -tAc \"SELECT count(*) FROM hfj_resource WHERE res_type='AuditEvent';\"" | tr -d '[:space:]')
fi

# ----------------------------------------------------------------------------
# STEP 7.5 — smoke test REST con riconciliazione partition_id reattiva
# ----------------------------------------------------------------------------
smoke_test_patient() {
  local res_id="$1" response
  response=$("${SSH_DST[@]}" "curl -s http://localhost:8080/fhir/Patient/${res_id}")
  echo "$response" | jq -r '.resourceType // empty' 2>/dev/null || true
}

SMOKE_OK="saltato"
if command -v jq >/dev/null 2>&1; then
  log "Smoke test: lettura REST diretta di un Patient reale su TARGET..."
  SMOKE_RES_ID=$("${SSH_DST[@]}" "docker exec postgres-hapi-fhir psql -U admin -d hapi -tAc \"SELECT res_id FROM hfj_resource WHERE res_type='Patient' AND res_deleted_at IS NULL LIMIT 1;\"" | tr -d '[:space:]')
  if [[ -n "$SMOKE_RES_ID" ]]; then
    SMOKE_TYPE=$(smoke_test_patient "$SMOKE_RES_ID")
    if [[ "$SMOKE_TYPE" == "Patient" ]]; then
      log "  OK: Patient/${SMOKE_RES_ID} raggiungibile via REST."
      SMOKE_OK="OK"
    else
      warn "Smoke test fallito (Patient/${SMOKE_RES_ID} nel DB ma non raggiungibile via REST)."
      warn "  Firma nota: partition_id NULL non risolto dalla partizione di default."
      log "  Applico riconciliazione partition_id NULL -> 0 e ritento..."
      "${SSH_DST[@]}" bash -s <<'REMOTE_PARTITION_FIX'
set -euo pipefail
TABLES=$(docker exec postgres-hapi-fhir psql -U admin -d hapi -tAc "SELECT table_name FROM information_schema.columns WHERE column_name='partition_id' AND table_schema='public';")
for t in $TABLES; do
  echo "  UPDATE $t..."
  docker exec postgres-hapi-fhir psql -U admin -d hapi -c "UPDATE $t SET partition_id = 0 WHERE partition_id IS NULL;"
done
REMOTE_PARTITION_FIX
      "${SSH_DST[@]}" 'curl -s -X POST "http://localhost:8080/fhir/\$reindex" -H "Content-Type: application/fhir+json" -d "{\"resourceType\":\"Parameters\",\"parameter\":[]}"' >/dev/null
      sleep 15
      SMOKE_TYPE=$(smoke_test_patient "$SMOKE_RES_ID")
      if [[ "$SMOKE_TYPE" == "Patient" ]]; then
        log "  OK dopo riconciliazione."
        SMOKE_OK="OK (dopo fix partition)"
      else
        warn "SMOKE TEST ANCORA FALLITO dopo riconciliazione partition_id. Serve indagine manuale su TARGET."
        SMOKE_OK="FALLITO"
      fi
    fi
  else
    warn "Nessun Patient su TARGET: smoke test saltato."
  fi
fi

echo ""
echo "==================== RIEPILOGO RESTORE ===================="
echo "TARGET:        ${DST_HOST}"
echo "Dump:          ${BACKUP_DIR}"
echo "hfj_resource:  ${DST_HAPI_COUNT}"
echo "user_entity:   ${DST_KC_COUNT}"
echo "AuditEvent:    ${DST_AUDIT_COUNT}"
echo "Smoke test:    ${SMOKE_OK}"
[[ "$KC_SAVED" == true ]] && echo "Backup client KC TARGET: ${TARGET_KC_BACKUP}"
echo "==========================================================="
echo "Confronta i conteggi con SOURCE a mano (questo script non lo legge)."

[[ "$SMOKE_OK" == "FALLITO" ]] && exit 1
exit 0
