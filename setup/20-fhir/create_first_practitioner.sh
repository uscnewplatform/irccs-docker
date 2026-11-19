#!/usr/bin/env bash
# Crea (idempotente) il Practitioner del primo amministratore su HAPI FHIR: lo stesso indirizzo email dell'utente Keycloak creato da
# setup/10-keycloak/create-first-admin.py, cosi' il primo accesso trova anche la sua scheda medico.
#
# Uso:   ADMIN_EMAIL=admin@cliente.example ADMIN_FIRSTNAME=Mario ADMIN_LASTNAME=Rossi ./create_first_practitioner.sh hostname:port
#        es. localhost:8080
# Variabili obbligatorie (da ambiente): ADMIN_EMAIL, ADMIN_FIRSTNAME, ADMIN_LASTNAME.
# Non ricrea il Practitioner se ne esiste gia' uno con la stessa email; si ferma al primo errore HTTP.
set -euo pipefail

if [ -z "${1:-}" ]; then
  echo "Usage: $0 hostname:port"
  exit 1
fi
for v in ADMIN_EMAIL ADMIN_FIRSTNAME ADMIN_LASTNAME; do
  [ -n "${!v:-}" ] || { echo "ERRORE: variabile $v non impostata (da ambiente)" >&2; exit 1; }
done
FHIR="http://$1/fhir"

ENC_EMAIL="$(python3 -I -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1].strip().lower(), safe=""))' "$ADMIN_EMAIL")"
FOUND="$(curl -sS --fail "$FHIR/Practitioner?email=$ENC_EMAIL&_summary=count" | python3 -I -c 'import sys,json;print(json.load(sys.stdin).get("total",0))')" \
  || { echo "ERRORE: HAPI non raggiungibile su $FHIR" >&2; exit 1; }
if [ "$FOUND" != "0" ]; then
  echo "Practitioner con questa email gia' presente: non ricreato"
  exit 0
fi

BODY="$(python3 -I -c '
import json, os
e, f, l = os.environ["ADMIN_EMAIL"].strip().lower(), os.environ["ADMIN_FIRSTNAME"], os.environ["ADMIN_LASTNAME"]
print(json.dumps({"resourceType": "Practitioner", "extension": [], "active": True,
  "name": [{"text": f + " " + l, "family": l, "given": [f]}],
  "telecom": [{"system": "phone", "value": ""}, {"system": "email", "value": e}]}))')"
OUT="$(mktemp)"
CODE="$(curl -sS -o "$OUT" -w '%{http_code}' -X POST "$FHIR/Practitioner" -H "Content-Type: application/fhir+json" -d "$BODY")" \
  || { rm -f "$OUT"; echo "ERRORE: invio non riuscito" >&2; exit 1; }
case "$CODE" in
  200|201) echo "Practitioner del primo amministratore creato (HTTP $CODE)" ;;
  *) echo "ERRORE: POST Practitioner -> HTTP $CODE" >&2; head -c 400 "$OUT" >&2; echo >&2; rm -f "$OUT"; exit 1 ;;
esac
rm -f "$OUT"
