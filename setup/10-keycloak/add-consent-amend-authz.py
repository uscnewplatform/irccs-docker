#!/usr/bin/env python3
"""
Aggiunge a un Keycloak GIA' AVVIATO l'autorizzazione per le operazioni sui consensi introdotte con la
nota obbligatoria (PASTRL-760), instradate dal proxy su /Consent -> irccs-anagrafica-pazienti /fhir/Consent:

  POST /fhir/Consent/{id}/$amend       modifica / ritiro / riaccettazione con nota obbligatoria
  GET  /fhir/Consent/{id}/$provenance  chi, quando e perche' ha modificato o ritirato il consenso

Senza, solo gli admin ("Admin Resource" /fhir/*) possono usarle: gli altri profili ricevono 403 dalla policy
enforcer. Il realm-export di irccs-docker le contiene gia'; qui si allinea un realm in esecuzione.

Cosa fa, in modo idempotente (cio' che esiste gia' viene saltato, nulla viene cancellato):
  - aggiunge /fhir/Consent/{id}/$provenance agli uri di "Base Consent Resource"
    (lo scope GET e' gia' coperto da "Read Consent Permission", come per QuestionnaireResponse/{id}/$provenance)
  - crea la risorsa "Amend Consent Resource" (/fhir/Consent/{id}/$amend, scope POST)
  - crea la scope permission "Amend Consent Permission" con le stesse policy di "Update Consent Permission"
    (Admin Group Policy, Update Consent Policy, Admin Role Policy): chi puo' modificare un consenso puo' amendarlo.
Nessun nuovo ruolo: si usa il ruolo realm esistente consent:update.

Uso:
  KC_URL=https://host/backoffice REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** \
  python3 add-consent-amend-authz.py --dry-run     # solo elenco, non scrive
  python3 add-consent-amend-authz.py               # applica

Variabili: KC_URL (default http://localhost:9445), REALM (pascale), CLIENT_ID (irccs),
ADMIN_USER/ADMIN_PASS, ADMIN_REALM (master). Richiede solo Python 3 (stdlib).
Dopo l'esecuzione non serve altro: i profili con consent:update gia' passano; chi ha una sessione aperta
deve rifare il login per ricevere il token aggiornato.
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

BASE_RESOURCE = "Base Consent Resource"
PROVENANCE_URI = "/fhir/Consent/{id}/$provenance"
AMEND_RESOURCE = "Amend Consent Resource"
AMEND_URI = "/fhir/Consent/{id}/$amend"
AMEND_PERMISSION = "Amend Consent Permission"
AMEND_POLICIES = ["Admin Group Policy", "Update Consent Policy", "Admin Role Policy"]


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
    missing = [n for n in AMEND_POLICIES if n not in policies]
    if missing:
        sys.exit("policy mancanti nel realm (servono le risorse Consent di base): %s" % missing)

    # 1. $provenance tra gli uri della risorsa base (la lettura e' gia' coperta da Read Consent Permission)
    found = call("GET", "%s/resource?name=%s&exact=true" % (rs, q(BASE_RESOURCE)), tok)
    if not found:
        sys.exit("risorsa %s non trovata: il realm non ha le risorse Consent di base" % BASE_RESOURCE)
    current = call("GET", "%s/resource/%s" % (rs, found[0]["_id"]), tok)
    if PROVENANCE_URI in (current.get("uris") or []):
        print("= uri %s in %s" % (PROVENANCE_URI, BASE_RESOURCE))
    elif DRY:
        print("+ uri %s in %s (dry-run)" % (PROVENANCE_URI, BASE_RESOURCE))
    else:
        current["uris"] = list(current.get("uris") or []) + [PROVENANCE_URI]
        call("PUT", "%s/resource/%s" % (rs, found[0]["_id"]), tok, current)
        print("+ uri %s in %s" % (PROVENANCE_URI, BASE_RESOURCE))

    # 2. Risorsa $amend (scope POST)
    existing = call("GET", "%s/resource?name=%s&exact=true" % (rs, q(AMEND_RESOURCE)), tok)
    if existing:
        res = call("GET", "%s/resource/%s" % (rs, existing[0]["_id"]), tok)
        if AMEND_URI in (res.get("uris") or []):
            print("= risorsa %s" % AMEND_RESOURCE)
        elif DRY:
            print("~ risorsa %s: aggiungerebbe %s (dry-run)" % (AMEND_RESOURCE, AMEND_URI))
        else:
            res["uris"] = list(res.get("uris") or []) + [AMEND_URI]
            call("PUT", "%s/resource/%s" % (rs, existing[0]["_id"]), tok, res)
            print("~ risorsa %s: aggiunto %s" % (AMEND_RESOURCE, AMEND_URI))
    elif DRY:
        print("+ risorsa %s (dry-run)" % AMEND_RESOURCE)
    else:
        call("POST", rs + "/resource", tok, {
            "name": AMEND_RESOURCE, "displayName": AMEND_RESOURCE, "type": "Consent", "ownerManagedAccess": False,
            "uris": [AMEND_URI], "scopes": [{"name": "POST"}]})
        print("+ risorsa %s" % AMEND_RESOURCE)

    # 3. Scope permission con le policy di "Update Consent Permission"
    if AMEND_PERMISSION in policies:
        print("= permission %s" % AMEND_PERMISSION)
    elif DRY:
        print("+ permission %s (dry-run)" % AMEND_PERMISSION)
    else:
        call("POST", rs + "/permission/scope", tok, {
            "name": AMEND_PERMISSION, "logic": "POSITIVE", "decisionStrategy": "AFFIRMATIVE",
            "resources": [AMEND_RESOURCE], "scopes": ["POST"],
            "policies": [policies[n] for n in AMEND_POLICIES]})
        print("+ permission %s" % AMEND_PERMISSION)

    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
