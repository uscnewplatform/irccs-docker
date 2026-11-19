#!/usr/bin/env python3
"""
Aggiunge a un Keycloak GIA' AVVIATO l'autorizzazione per gli endpoint DICOM del microservizio TAC
(upload/download dei file TAC allegati alle CRF), che senza risorsa cadono su "Admin Resource" /fhir/*
(solo admin):

  POST /fhir/dicom/upload/chunk        caricamento a blocchi   -> stessa regola di imagingstudy:create
  GET  /fhir/dicom/{taskId}/download   scaricamento            -> stessa regola di imagingstudy:read

Come per /fhir/token/generate non si introducono ruoli nuovi: si riusa il ruolo di ImagingStudy gia'
presente nei profili. Il realm-export di irccs-docker le contiene gia'; qui si allinea un realm in esecuzione.
Idempotente (cio' che esiste gia' viene saltato, nulla viene cancellato), con --dry-run.

Uso:
  KC_URL=https://host/backoffice REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** \
  python3 add-dicom-authz.py --dry-run     # solo elenco, non scrive
  python3 add-dicom-authz.py               # applica

Variabili: KC_URL (default http://localhost:9445), REALM (pascale), CLIENT_ID (irccs),
ADMIN_USER/ADMIN_PASS, ADMIN_REALM (master). Richiede solo Python 3 (stdlib).
Chi ha una sessione aperta deve rifare il login per ricevere il token aggiornato.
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

# (risorsa, uri, scope, permission, policy del ruolo)
ITEMS = [
    ("Dicom Upload Resource", "/fhir/dicom/upload/chunk", "POST", "Dicom Upload Permission", "Create ImagingStudy Policy"),
    ("Dicom Download Resource", "/fhir/dicom/{taskId}/download", "GET", "Dicom Download Permission", "Read ImagingStudy Policy"),
]
COMMON_POLICIES = ["Admin Group Policy", "Admin Role Policy"]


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
    q = urllib.parse.quote

    print("Keycloak %s | realm %s | client %s%s" % (KC_URL, REALM, CLIENT_ID, " | DRY-RUN" if DRY else ""))

    policies = {p["name"]: p["id"] for p in call("GET", rs + "/policy?max=2000", tok)}
    needed = COMMON_POLICIES + [it[4] for it in ITEMS]
    missing = [n for n in needed if n not in policies]
    if missing:
        sys.exit("policy mancanti nel realm (servono le risorse ImagingStudy di base): %s" % missing)

    for res_name, uri, scope, perm_name, role_policy in ITEMS:
        if call("GET", "%s/resource?name=%s&exact=true" % (rs, q(res_name)), tok):
            print("= risorsa %s" % res_name)
        elif DRY:
            print("+ risorsa %s (dry-run)" % res_name)
        else:
            call("POST", rs + "/resource", tok, {
                "name": res_name, "displayName": res_name, "type": "ImagingStudy", "ownerManagedAccess": False,
                "uris": [uri], "scopes": [{"name": scope}]})
            print("+ risorsa %s" % res_name)
        if perm_name in policies:
            print("= permission %s" % perm_name)
        elif DRY:
            print("+ permission %s (dry-run)" % perm_name)
        else:
            call("POST", rs + "/permission/scope", tok, {
                "name": perm_name, "logic": "POSITIVE", "decisionStrategy": "AFFIRMATIVE",
                "resources": [res_name], "scopes": [scope],
                "policies": [policies[n] for n in [role_policy] + COMMON_POLICIES]})
            print("+ permission %s" % perm_name)

    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
