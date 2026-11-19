#!/usr/bin/env python3
"""
Aggiunge a un Keycloak GIA' AVVIATO l'autorizzazione per due gruppi di endpoint che senza risorsa
cadono su "Admin Resource" /fhir/* (solo admin) o su una risorsa base che non ha lo scope POST:

  POST /totp/generate | /totp/verify | /totp/consume   OTP e firma SAE (notification)
       -> ruoli questionnaireresponse:create / questionnaireresponse:update
  POST /fhir/Bundle/$batch                             batch di sole ricerche (studio-clinico)
       -> basta uno tra i ruoli di ricerca dei tipi ammessi (ResearchSubject, Observation, Encounter,
          Consent, ActivityDefinition); ogni entry e' riautorizzata dal servizio con il token del chiamante

Non si introducono ruoli nuovi. Il realm-export di irccs-docker li contiene gia'; qui si allinea un realm in
esecuzione. Con questa configurazione le righe `enforcement-mode=DISABLED` per questi percorsi non servono.
Idempotente (cio' che esiste gia' viene saltato, nulla viene cancellato), con --dry-run.

Uso:
  KC_URL=https://host/backoffice REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** \
  python3 add-totp-batch-authz.py --dry-run     # solo elenco, non scrive
  python3 add-totp-batch-authz.py               # applica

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

# (risorsa, uris, tipo, permission, policy dei ruoli: basta una)
ITEMS = [
    ("Totp Resource", ["/totp/generate", "/totp/verify", "/totp/consume"], "QuestionnaireResponse", "Totp Permission",
     ["Create QuestionnaireResponse Policy", "Update QuestionnaireResponse Policy"]),
    ("Bundle Batch Resource", ["/fhir/Bundle/$batch"], "Bundle", "Bundle Batch Permission",
     ["Search ResearchSubject Policy", "Search Observation Policy", "Search Encounter Policy",
      "Search Consent Policy", "Search ActivityDefinition Policy"]),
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
    needed = COMMON_POLICIES + [p for it in ITEMS for p in it[4]]
    missing = [n for n in needed if n not in policies]
    if missing:
        sys.exit("policy mancanti nel realm (servono le risorse di base dei tipi coinvolti): %s" % missing)

    scope = "POST"
    for res_name, uris, res_type, perm_name, role_policies in ITEMS:
        if call("GET", "%s/resource?name=%s&exact=true" % (rs, q(res_name)), tok):
            print("= risorsa %s" % res_name)
        elif DRY:
            print("+ risorsa %s (dry-run)" % res_name)
        else:
            call("POST", rs + "/resource", tok, {
                "name": res_name, "displayName": res_name, "type": res_type, "ownerManagedAccess": False,
                "uris": uris, "scopes": [{"name": scope}]})
            print("+ risorsa %s" % res_name)
        if perm_name in policies:
            print("= permission %s" % perm_name)
        elif DRY:
            print("+ permission %s (dry-run)" % perm_name)
        else:
            call("POST", rs + "/permission/scope", tok, {
                "name": perm_name, "logic": "POSITIVE", "decisionStrategy": "AFFIRMATIVE",
                "resources": [res_name], "scopes": [scope],
                "policies": [policies[n] for n in role_policies + COMMON_POLICIES]})
            print("+ permission %s" % perm_name)

    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
