#!/usr/bin/env bash
# Installazione di un cliente nuovo: lancia in ordine tutte le fasi automatizzabili DOPO che lo stack è avviato
# (docker compose up -d) e Keycloak/HAPI rispondono. Ogni fase vive in una cartella numerata di setup/ e ogni script
# è idempotente: si può rilanciare l'intero installer o ripartire da una fase (--from N).
#
#   10  Keycloak      ruoli e autorizzazioni mancanti dal realm-export (audit, DocumentReference, farmacovigilanza,
#                     blocco ticket CRF, Zammad, tipi FHIR instradati), SMTP del realm e primo amministratore
#   20  FHIR          SearchParameter custom, tipi di consenso, primo Practitioner (con --with-demo-jli anche il Patient Journey J-LI di esempio)
#   30  Terminologie  librerie CRF (CTCAE, EORTC, EuroQol, PRO-CTCAE, PROFFIT) e farmaci AIFA
#   40  Zammad        attributi, canale email e mittente, webhook e trigger delle email, spegnimento email native, stato "annuncio" e
#                     impostazioni (solo con --zammad-url)
#   50  Audit trail   partizione AUDIT, SearchParameter, trigger di immodificabilità, pgaudit          (solo con --with-audit)
#   60  Monitoraggio  cron di archiviazione Loki e sistema di backup DB (richiede sudo)                (solo con --with-ops)
#
# Uso:
#   ./setup/install.sh [opzioni]        i valori del cliente si leggono dal .env (vedi .env_example); la procedura guidata
#                                       ./setup/new-customer.sh li chiede, scrive il .env e lancia questo script
#
# Dal .env si leggono (se non sono gia' nell'ambiente): KEYCLOAK_ADMIN/KEYCLOAK_ADMIN_PASSWORD (come ADMIN_USER/ADMIN_PASS),
# ZAMMAD_TOKEN_SERVICE (come ZAMMAD_TOKEN), ZAMMAD_NOTIFICATIONS_WEBHOOK_SECRET (come WEBHOOK_SECRET), ADMIN_EMAIL, ADMIN_FIRSTNAME,
# ADMIN_LASTNAME, MAIL_FROM_ADDRESS, MAIL_FROM_NAME, SMTP_HOST, SMTP_PORT, SMTP_SECURITY, SMTP_USER, SMTP_PASSWORD, IMAP_HOST, IMAP_PORT,
# IMAP_SECURITY, IMAP_USER, IMAP_PASSWORD, IMAP_FOLDER (casella in ingresso del mittente di Zammad), ZAMMAD_TIMEZONE.
# ADMIN_TEMP_PASSWORD (password temporanea del primo amministratore) si passa SOLO dall'ambiente: non si salva su disco.
#
# Opzioni (tra parentesi il default):
#   --hapi-url URL        HAPI FHIR clinico (http://localhost:8080/fhir)
#   --audit-hapi-url URL  HAPI FHIR dell'audit, per la fase 50 (http://localhost:8081/fhir)
#   --kc-url URL          Keycloak (http://localhost:9445)         --realm NOME (pascale)       --admin-user NOME (admin)
#   --zammad-url URL      abilita la fase 40 (richiede ZAMMAD_TOKEN e WEBHOOK_SECRET nell'ambiente)
#   --with-audit          abilita la fase 50          --with-ops   abilita la fase 60
#   --skip-mail-verify    fase 40: salta le prove reali di relay SMTP e casella IMAP (passo da fare poi a mano dall'interfaccia di Zammad)
#   --with-demo-jli       nella fase 20 carica anche il Patient Journey J-LI (contenuto reale di uno studio: solo demo/prova)
#   --from N | --only N | --skip N[,N]   scelta delle fasi (10..60)
#   --yes                 non chiede conferma prima di ogni fase
#   --dry-run             stampa cosa lancerebbe, senza eseguire nulla
#
# Segreti SOLO da ambiente o .env, mai da argomento (finirebbero in history e ps).
# NON fa, resta manuale (vedi guida-nuovo-cliente): lingua/tema/client-secret in Keycloak, SSL, DNS, LOINC, ruoli ai gruppi, centri.
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &>/dev/null && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$ROOT"

# Lettura sicura del .env (nessun eval): solo variabili in lista bianca e solo se non gia' presenti nell'ambiente.
load_env_var() {
  local key="$1" line val
  [ -n "${!key:-}" ] && return 0
  [ -f "$ROOT/.env" ] || return 0
  line="$(grep -E "^[[:space:]]*${key}[[:space:]]*=" "$ROOT/.env" | tail -1 || true)"
  [ -n "$line" ] || return 0
  val="${line#*=}"; val="${val#"${val%%[![:space:]]*}"}"; val="${val%"${val##*[![:space:]]}"}"
  case "$val" in \"*\") val="${val#\"}"; val="${val%\"}" ;; \'*\') val="${val#\'}"; val="${val%\'}" ;; esac
  [ -n "$val" ] && export "$key=$val"
  return 0
}
for k in KEYCLOAK_ADMIN KEYCLOAK_ADMIN_PASSWORD ZAMMAD_TOKEN_SERVICE ZAMMAD_NOTIFICATIONS_WEBHOOK_SECRET ADMIN_EMAIL ADMIN_FIRSTNAME ADMIN_LASTNAME \
         MAIL_FROM_ADDRESS MAIL_FROM_NAME SMTP_HOST SMTP_PORT SMTP_SECURITY SMTP_USER SMTP_PASSWORD \
         IMAP_HOST IMAP_PORT IMAP_SECURITY IMAP_USER IMAP_PASSWORD IMAP_FOLDER ZAMMAD_TIMEZONE; do load_env_var "$k"; done
[ -n "${ADMIN_USER:-}" ] || { [ -n "${KEYCLOAK_ADMIN:-}" ] && ADMIN_USER="$KEYCLOAK_ADMIN" || true; }
[ -n "${ADMIN_PASS:-}" ] || { [ -n "${KEYCLOAK_ADMIN_PASSWORD:-}" ] && ADMIN_PASS="$KEYCLOAK_ADMIN_PASSWORD" || true; }
[ -n "${ZAMMAD_TOKEN:-}" ] || { [ -n "${ZAMMAD_TOKEN_SERVICE:-}" ] && ZAMMAD_TOKEN="$ZAMMAD_TOKEN_SERVICE" || true; }
[ -n "${WEBHOOK_SECRET:-}" ] || { [ -n "${ZAMMAD_NOTIFICATIONS_WEBHOOK_SECRET:-}" ] && WEBHOOK_SECRET="$ZAMMAD_NOTIFICATIONS_WEBHOOK_SECRET" || true; }
[ -z "${ADMIN_PASS:-}" ] || export ADMIN_PASS
[ -z "${ZAMMAD_TOKEN:-}" ] || export ZAMMAD_TOKEN
[ -z "${WEBHOOK_SECRET:-}" ] || export WEBHOOK_SECRET

HAPI_URL="http://localhost:8080/fhir"; AUDIT_HAPI_URL="http://localhost:8081/fhir"
KC_URL="${KC_URL:-http://localhost:9445}"; REALM="${REALM:-pascale}"; ADMIN_USER="${ADMIN_USER:-admin}"
ZAMMAD_URL=""; SKIP_MAIL_VERIFY=0; WITH_AUDIT=0; WITH_OPS=0; WITH_JLI=0; ASSUME_YES=0; DRY=0; FROM=10; ONLY=""; SKIP=","
while [ $# -gt 0 ]; do
  case "$1" in
    --hapi-url) HAPI_URL="${2:?manca il valore}"; shift ;;
    --audit-hapi-url) AUDIT_HAPI_URL="${2:?manca il valore}"; shift ;;
    --kc-url) KC_URL="${2:?manca il valore}"; shift ;;
    --realm) REALM="${2:?manca il valore}"; shift ;;
    --admin-user) ADMIN_USER="${2:?manca il valore}"; shift ;;
    --zammad-url) ZAMMAD_URL="${2:?manca il valore}"; shift ;;
    --with-audit) WITH_AUDIT=1 ;;
    --with-ops) WITH_OPS=1 ;;
    --with-demo-jli) WITH_JLI=1 ;;
    --skip-mail-verify) SKIP_MAIL_VERIFY=1 ;;
    --from) FROM="${2:?manca il valore}"; shift ;;
    --only) ONLY="${2:?manca il valore}"; shift ;;
    --skip) SKIP=",${2:?manca il valore},"; shift ;;
    --yes) ASSUME_YES=1 ;;
    --dry-run) DRY=1 ;;
    -h|--help) sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Opzione sconosciuta: $1 (usa --help)" >&2; exit 2 ;;
  esac
  shift
done
HAPI_URL="${HAPI_URL%/}"; AUDIT_HAPI_URL="${AUDIT_HAPI_URL%/}"; KC_URL="${KC_URL%/}"
hostport() { local h="${1#http://}"; h="${h#https://}"; echo "${h%/fhir}"; }   # gli script vecchi vogliono "host:porta"
export KC_URL REALM ADMIN_USER

say()  { printf '\n\033[1m== Fase %s: %s\033[0m\n' "$1" "$2"; }
note() { printf '   %s\n' "$*"; }
run()  { printf '   \033[36m$\033[0m %s\n' "$*"; [ "$DRY" -eq 1 ] || "$@"; }
confirm() {
  [ "$ASSUME_YES" -eq 1 ] || [ "$DRY" -eq 1 ] && return 0
  read -r -p "   Procedo? [s/N] " a; [ "$a" = "s" ] || [ "$a" = "S" ]
}
selected() {  # $1 = numero fase
  case "$SKIP" in *",$1,"*) return 1 ;; esac
  if [ -n "$ONLY" ]; then [ "$ONLY" = "$1" ]; else [ "$1" -ge "$FROM" ]; fi
}
need() {  # una o piu' variabili obbligatorie (da ambiente o .env); in dry-run non blocca
  local v missing=""
  for v in "$@"; do [ -n "${!v:-}" ] || missing="$missing $v"; done
  [ -z "$missing" ] && return 0
  [ "$DRY" -eq 1 ] && { note "ATTENZIONE (dry-run): mancano:$missing"; return 0; }
  echo "ERRORE: variabili mancanti (nel .env o nell'ambiente, mai da argomento):$missing" >&2; exit 1
}

# ---------------------------------------------------------------- controlli preliminari
for t in curl python3; do command -v "$t" >/dev/null || { echo "ERRORE: manca $t" >&2; exit 1; }; done
if [ "$DRY" -eq 0 ]; then
  code="$(curl -s -o /dev/null -w '%{http_code}' "$HAPI_URL/metadata" || true)"
  [ "$code" = "200" ] || { echo "ERRORE: HAPI non raggiungibile su $HAPI_URL (risposta $code): lo stack è avviato?" >&2; exit 1; }
  code=200
  if selected 10; then code="$(curl -s -o /dev/null -w '%{http_code}' "$KC_URL/realms/$REALM/.well-known/openid-configuration" || true)"; fi
  [ "$code" = "200" ] || { echo "ERRORE: realm $REALM non raggiungibile su $KC_URL (risposta $code): usa --kc-url/--realm" >&2; exit 1; }
fi
[ "$DRY" -eq 1 ] && note "DRY-RUN: nulla viene eseguito"

# ---------------------------------------------------------------- 10 Keycloak
if selected 10; then
  say 10 "Keycloak: ruoli e autorizzazioni mancanti dal realm-export"
  need ADMIN_PASS
  note "Gli script sono idempotenti: creano solo ciò che manca. Dopo l'installazione assegna i ruoli ai gruppi (UI) e rifai il login."
  if confirm; then
    for s in add-audit-trail-role.py add-documentreference-authz.py add-ticket-gate-roles.py add-zammad-authz.py; do run python3 "setup/10-keycloak/$s"; done
    run bash setup/10-keycloak/add-farmacovigilanza-role.sh
    run python3 setup/10-keycloak/sync-fhir-authz.py     # copre i tipi FHIR instradati dal proxy e ancora senza autorizzazione
    # SMTP del realm (email di Keycloak: reset password, verifica email) dal mittente e relay del cliente
    if [ -n "${SMTP_HOST:-}" ]; then
      need SMTP_PORT SMTP_USER SMTP_PASSWORD MAIL_FROM_ADDRESS
      run python3 setup/10-keycloak/configure-smtp.py
    else
      note "SMTP del realm non configurato (SMTP_HOST non impostato): le email di Keycloak non partiranno finche' non lo fai."
    fi
    # primo amministratore: utente nel gruppo /admin con password TEMPORANEA (cambio obbligatorio al primo accesso)
    if [ -n "${ADMIN_TEMP_PASSWORD:-}" ]; then
      need ADMIN_EMAIL ADMIN_FIRSTNAME ADMIN_LASTNAME
      run python3 setup/10-keycloak/create-first-admin.py
    else
      note "Primo amministratore non creato (ADMIN_TEMP_PASSWORD non impostata nell'ambiente): se e' una prima installazione usa ./setup/new-customer.sh."
    fi
  fi
fi

# ---------------------------------------------------------------- 20 FHIR
if selected 20; then
  say 20 "FHIR: SearchParameter e tipi di consenso"
  note "I SearchParameter sono il passo piu' importante: senza, alcune ricerche dei microservizi tornano vuote senza errori."
  if confirm; then
    # il demo J-LI va PRIMA dei SearchParameter: i suoi Group hanno un assigner senza tipo di risorsa e HAPI lo rifiuta quando i
    # SearchParameter di tipo reference sono attivi (i dati non vengono indicizzati dai SearchParameter: serve un reindex se si vuole)
    if [ "$WITH_JLI" -eq 1 ]; then run bash setup/20-fhir/install_jli.sh "$HAPI_URL"; fi
    run bash setup/20-fhir/install_searchparameters.sh "$(hostport "$HAPI_URL")"
    run bash setup/20-fhir/install_consent_types.sh "$(hostport "$HAPI_URL")"
    # Practitioner del primo amministratore (stessa email dell'utente Keycloak: serve a riconoscerlo nella piattaforma)
    if [ -n "${ADMIN_EMAIL:-}" ]; then run bash setup/20-fhir/create_first_practitioner.sh "$(hostport "$HAPI_URL")"; else note "Primo Practitioner non creato (ADMIN_EMAIL non impostata)."; fi
    [ "$WITH_JLI" -eq 1 ] || note "Patient Journey J-LI (demo) non installato: aggiungi --with-demo-jli se serve."
  fi
fi

# ---------------------------------------------------------------- 30 Terminologie
if selected 30; then
  say 30 "Terminologie: librerie CRF e farmaci AIFA"
  note "Bundle e CSV sono già nel repo (data-import/); le classi AIFA scaricano da aifa.gov.it solo se manca il CSV del mese."
  note "Ci vogliono alcuni minuti (159k concept di confezioni). Serve Python con 'requests' (PYTHON_BIN=.venv/bin/python)."
  if confirm; then run bash setup/30-terminologie/install_terminologie.sh "$HAPI_URL" tutto; fi
fi

# ---------------------------------------------------------------- 40 Zammad
if selected 40; then
  if [ -z "$ZAMMAD_URL" ]; then
    say 40 "Zammad: saltata (manca --zammad-url)"
  else
    say 40 "Zammad: attributi, webhook e trigger delle email, spegnimento email native"
    need ZAMMAD_TOKEN WEBHOOK_SECRET
    note "Prima crea l'attributo studyid e gli altri; Zammad può riavviare rails per qualche decina di secondi dopo la creazione."
    note "WEBHOOK_SECRET deve essere lo stesso di ZAMMAD_NOTIFICATIONS_WEBHOOK_SECRET del microservizio."
    note "Mittente e relay SMTP dal .env (MAIL_FROM_ADDRESS, MAIL_FROM_NAME, SMTP_*): canale di uscita e indirizzo sui gruppi."
    note "Dopo il primo sync dei gruppi (il microservizio li crea) rilancia: ./setup/install.sh --only 40 --zammad-url ... per assegnare l'indirizzo ai gruppi nuovi."
    [ -z "${MAIL_FROM_ADDRESS:-}" ] || export EMAIL_FROM="$MAIL_FROM_ADDRESS" EMAIL_FROM_NAME="${MAIL_FROM_NAME:-}"
    if confirm; then
      run bash setup/40-zammad/install_zammad_attributes.sh "$ZAMMAD_URL"
      # canale email di uscita (SMTP) e indirizzo mittente di Zammad: senza, Zammad rifiuta l'invio delle email (422)
      if [ -n "${SMTP_HOST:-}" ]; then
        need MAIL_FROM_ADDRESS SMTP_PORT SMTP_USER SMTP_PASSWORD
        MV=(); [ "$SKIP_MAIL_VERIFY" -eq 0 ] || MV=(--skip-verify)
        [ -n "${IMAP_HOST:-}" ] || note "IMAP_HOST non impostato: Zammad non crea il canale email del mittente via API senza una casella IMAP (lo script stampa il passo manuale)."
        run bash setup/40-zammad/configure_zammad_mail.sh "$ZAMMAD_URL" --apply ${MV[@]+"${MV[@]}"}
      else
        note "Canale email di Zammad non configurato (SMTP_HOST non impostato): le email delle Query non partiranno."
      fi
      run bash setup/40-zammad/install_zammad_email_webhook.sh "$ZAMMAD_URL" --apply
      run bash setup/40-zammad/disable_zammad_native_emails.sh "$ZAMMAD_URL" --apply
      # stato "annuncio", trigger di presa in carico, impostazioni; con EMAIL_FROM/EMAIL_FROM_NAME anche l'indirizzo mittente sui gruppi
      run bash setup/40-zammad/apply_zammad_config.sh "$ZAMMAD_URL" --apply
      run bash setup/40-zammad/verify_zammad.sh "$ZAMMAD_URL"
    fi
  fi
fi

# ---------------------------------------------------------------- 50 Audit
if selected 50; then
  if [ "$WITH_AUDIT" -eq 0 ]; then
    say 50 "Audit trail: saltata (aggiungi --with-audit se l'audit è acceso: vedi docs audit-trail.adoc)"
  else
    say 50 "Audit trail: partizione AUDIT, SearchParameter, trigger di immodificabilità, pgaudit"
    note "Richiede lo store audit dedicato avviato (postgres-hapi-audit con l'immagine di postgres-audit-image/)."
    if confirm; then
      run bash setup/50-audit/setup_audit_partition.sh "$(hostport "$HAPI_URL")"
      run bash setup/50-audit/install_audit_searchparameter.sh "$(hostport "$AUDIT_HAPI_URL")"
      run bash setup/50-audit/install_audit_db_protection.sh
      run bash setup/50-audit/install_audit_pgaudit.sh
    fi
  fi
fi

# ---------------------------------------------------------------- 60 Monitoraggio e backup
if selected 60; then
  if [ "$WITH_OPS" -eq 0 ]; then
    say 60 "Monitoraggio e backup: saltata (aggiungi --with-ops; richiede sudo sull'host)"
  else
    say 60 "Monitoraggio e backup: cron Loki e backup DB"
    note "Il backup installa unit systemd e cifratura (age): leggi docs backup.adoc prima di confermare."
    if confirm; then
      run bash setup/60-monitoraggio/install_loki_archive_cron.sh
      run sudo bash backup/scripts/install.sh
    fi
  fi
fi

cat <<'EOT'

════════════════════════════════════════════════════════════
  Fasi automatiche terminate. Restano da fare A MANO:
════════════════════════════════════════════════════════════
  - Primo accesso: utente ADMIN_EMAIL con la password TEMPORANEA mostrata dal wizard (cambio obbligatorio al primo accesso)
  - Keycloak (UI): lingua e tema, client-secret dell'applicazione, eventuale SSL
  - Assegnare ai gruppi i ruoli creati (Dashboard -> Gruppi utenti): internal:confirm:crf, internal:close:ticket, ...
  - Creare organizzazioni e centri; dopo il primo sync dei gruppi rilanciare la fase 40
  - Zammad: token di servizio nell'.env del microservizio (ZAMMAD_TOKEN_SERVICE) e riavvio
  - DNS e certificati TLS dei domini del cliente
  - LOINC (opzionale): richiede account loinc.org, vedi docs/modules/ROOT/pages/installazione.adoc
  Guida completa: docs/modules/ROOT/pages/guida-nuovo-cliente.adoc  -  indice degli script: setup/README.md
EOT
