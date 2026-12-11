#!/usr/bin/env python3
"""
Aggiunge a un Keycloak GIA' AVVIATO l'autorizzazione per

  POST /fhir/Library/{id}/$stratification     punteggio di minimizzazione (clinical-reasoning)

Senza questa rotta tra gli URI di una risorsa, cade su "Admin Resource" /fhir/* (solo admin) e gli
utenti non superadmin ricevono 403. L'endpoint si autorizza come $evaluate sulla Library, quindi
si aggiunge l'URI alla risorsa esistente "Evaluate Library": la sua permission
("Evaluate Library Permission": Create/Update Library Policy + admin) resta quella di prima, nessun
ruolo nuovo. Il realm-export di irccs-docker lo contiene gia'; qui si allinea un realm in esecuzione.

Idempotente (se l'URI c'e' gia' non fa nulla, nulla viene cancellato), con --dry-run.

Uso:
  KC_URL=https://host/backoffice REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** \
  python3 add-stratification-authz.py --dry-run     # solo elenco, non scrive
  python3 add-stratification-authz.py               # applica

Variabili: KC_URL (default http://localhost:9445), REALM (pascale), CLIENT_ID (irccs),
ADMIN_USER/ADMIN_PASS, ADMIN_REALM (master). Richiede solo Python 3 (stdlib).
Chi ha una sessione aperta deve rifare il login per ricevere il token aggiornato.

Serve anche, una tantum per HAPI: install_searchparameters.sh (SearchParameter randomized-group e
strat-answer) + $reindex di Task e Observation: vedi setup/20-fhir.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

KC_URL = os.environ.get("KC_URL", "http://localhost:9445").rstrip("/")
REALM = os.environ.get("REALM", "pascale")
CLIENT_ID = os.environ.get("CLIENT_ID", "irccs")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "")
if not ADMIN_PASS:
    raise SystemExit("ADMIN_PASS non impostata: la password dell'amministratore Keycloak va passata dall'ambiente (nessun default)")
ADMIN_REALM = os.environ.get("ADMIN_REALM", "master")
DRY = "--dry-run" in sys.argv

RESOURCE = "Evaluate Library"
NEW_URI = "/fhir/Library/{id}/$stratification"


def call(method, path, token=None, body=None, form=None):
    data, headers = None, {}
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(KC_URL + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        sys.exit("ERRORE %s %s -> %s %s" % (method, path, e.code, e.read().decode()[:300]))


def main():
    tok = call("POST", "/realms/%s/protocol/openid-connect/token" % ADMIN_REALM, form={
        "client_id": "admin-cli", "grant_type": "password",
        "username": ADMIN_USER, "password": ADMIN_PASS})["access_token"]
    base = "/admin/realms/" + REALM
    client = call("GET", "%s/clients?clientId=%s" % (base, urllib.parse.quote(CLIENT_ID)), tok)
    if not client:
        sys.exit("client %s non trovato nel realm %s" % (CLIENT_ID, REALM))
    rs = "%s/clients/%s/authz/resource-server" % (base, client[0]["id"])

    print("Keycloak %s | realm %s | client %s%s" % (KC_URL, REALM, CLIENT_ID, " | DRY-RUN" if DRY else ""))

    found = call("GET", "%s/resource?name=%s&exact=true" % (rs, urllib.parse.quote(RESOURCE)), tok)
    if not found:
        sys.exit("risorsa '%s' non trovata nel realm: manca la base Library (realm-export di irccs-docker)" % RESOURCE)
    resource = call("GET", "%s/resource/%s" % (rs, found[0]["_id"]), tok)

    uris = [u.strip() for u in resource.get("uris", [])]
    if NEW_URI in uris:
        print("= %s gia' in '%s'" % (NEW_URI, RESOURCE))
    elif DRY:
        print("+ %s in '%s' (dry-run)" % (NEW_URI, RESOURCE))
    else:
        resource["uris"] = resource.get("uris", []) + [NEW_URI]
        call("PUT", "%s/resource/%s" % (rs, resource["_id"]), tok, resource)
        print("+ %s in '%s'" % (NEW_URI, RESOURCE))

    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
