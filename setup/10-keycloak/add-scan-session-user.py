#!/usr/bin/env python3
"""
Prepara (idempotente) l'utente di servizio del QR dell'app pazienti (scan-session):

  - ruolo client irccs "scanner": solo i permessi FHIR che servono alla PWA
  - utente scanner-svc@pascale.invalid, senza password, SOLO con quel ruolo (toglie ruoli predefiniti e altri gruppi: la
    sessione finisce in mano al paziente, che non deve poter gestire l'account)
  - gruppo tecnico /scanner-qr con la sola capacita' internal:confirm:crf: il backend la legge dai gruppi e la chiede per
    l'invio definitivo del diario. Non associare mai questo gruppo a studi, pazienti o centri
  - permesso "Patient Interview": /api/patient-interview/v1/* per il ruolo scanner. Senza, quelle rotte ricadono su
    Admin Resource (solo superadmin) e la PWA perde diario e nuovi cicli

Da eseguire PRIMA di installare la nuova keycloak-scan-spi, che apre le sessioni solo con questo utente e rifiuta quelli con
ruoli di amministrazione. Equivale al realm-export, che vale solo per i realm nuovi.

Uso:
  KC_URL=http://localhost:9445 REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** python3 add-scan-session-user.py [--dry-run]

Variabili: KC_URL (default http://localhost:9445; in produzione aggiungere /backoffice), REALM (pascale),
ADMIN_USER/ADMIN_PASS, ADMIN_REALM (master), SCAN_SESSION_SCANNER_USERNAME. Richiede solo Python 3 (stdlib).
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

KC_URL = os.environ.get("KC_URL", "http://localhost:9445").rstrip("/")
REALM = os.environ.get("REALM", "pascale")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "")
if not ADMIN_PASS:
    raise SystemExit("ADMIN_PASS non impostata: la password dell'amministratore Keycloak va passata dall'ambiente (nessun default)")
ADMIN_REALM = os.environ.get("ADMIN_REALM", "master")
USERNAME = os.environ.get("SCAN_SESSION_SCANNER_USERNAME", "scanner-svc@pascale.invalid")
DRY = "--dry-run" in sys.argv

CLIENT = "irccs"
ROLE = "scanner"
PERMISSIONS = ["questionnaire:read", "questionnaire:search", "plandefinition:read", "researchstudy:read",
               "researchstudy:search", "careplan:read", "careplan:search", "questionnaireresponse:read",
               "questionnaireresponse:search", "questionnaireresponse:create", "questionnaireresponse:update"]

GROUP, CONFIRM = "scanner-qr", "internal:confirm:crf"
POLICY, RESOURCE, PERMISSION = "Scanner Role Policy", "Patient Interview Resource", "Patient Interview Permission"
SCOPES = ["GET", "POST"]
ADMIN_POLICIES = ["Admin Group Policy", "Admin Role Policy"]


def call(method, path, token=None, body=None, form=None, allow_404=False):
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
        if allow_404 and e.code == 404:
            return None
        sys.exit("ERRORE %s %s -> %s %s" % (method, path, e.code, e.read().decode()[:300]))


def add_interview_permission(call, tok, client_path, role_path, note):
    rs = client_path + "/authz/resource-server"
    policies = {p["name"]: p["id"] for p in call("GET", rs + "/policy?max=2000", tok)}
    missing = [n for n in ADMIN_POLICIES if n not in policies]
    if missing:
        sys.exit("ERRORE policy mancanti nel realm: %s" % missing)

    if POLICY in policies:
        print("= policy %s" % POLICY)
    else:
        if not DRY:
            role = call("GET", role_path, tok)
            policies[POLICY] = call("POST", rs + "/policy/role", tok, {
                "name": POLICY, "logic": "POSITIVE", "decisionStrategy": "UNANIMOUS", "fetchRoles": True,
                "roles": [{"id": role["id"], "required": False}]})["id"]
        print("+ policy %s%s" % (POLICY, note))

    if call("GET", "%s/resource?name=%s&exact=true" % (rs, urllib.parse.quote(RESOURCE)), tok):
        print("= risorsa %s" % RESOURCE)
    else:
        if not DRY:
            call("POST", rs + "/resource", tok, {
                "name": RESOURCE, "displayName": RESOURCE, "type": "PatientInterview", "ownerManagedAccess": False,
                "uris": ["/api/patient-interview/v1/*"], "scopes": [{"name": s} for s in SCOPES]})
        print("+ risorsa %s%s" % (RESOURCE, note))

    if PERMISSION in policies:
        print("= permission %s" % PERMISSION)
    else:
        if not DRY:
            call("POST", rs + "/permission/scope", tok, {
                "name": PERMISSION, "logic": "POSITIVE", "decisionStrategy": "AFFIRMATIVE",
                "resources": [RESOURCE], "scopes": SCOPES,
                "policies": [policies[n] for n in [POLICY] + ADMIN_POLICIES]})
        print("+ permission %s%s" % (PERMISSION, note))


def main():
    tok = call("POST", "/realms/%s/protocol/openid-connect/token" % ADMIN_REALM, form={
        "client_id": "admin-cli", "grant_type": "password",
        "username": ADMIN_USER, "password": ADMIN_PASS})["access_token"]
    base = "/admin/realms/" + REALM
    note = " (dry-run)" if DRY else ""

    def write(method, path, body, message):
        if not DRY:
            call(method, base + path, tok, body=body)
        print(message + note)

    clients = call("GET", base + "/clients?clientId=" + CLIENT, tok)
    if not clients:
        sys.exit("ERRORE client %s non trovato nel realm %s" % (CLIENT, REALM))
    client = clients[0]["id"]
    role_path = "/clients/%s/roles/%s" % (client, ROLE)

    # Ruolo scanner: i permessi mancanti si aggiungono, quelli in piu' si segnalano soltanto
    if not call("GET", base + role_path, tok, allow_404=True):
        write("POST", "/clients/%s/roles" % client,
              {"name": ROLE, "description": "Utente di servizio del QR dell'app pazienti: nessun potere di amministrazione"},
              "+ ruolo client %s" % ROLE)
        have = set()
    else:
        have = {r["name"] for r in call("GET", base + role_path + "/composites", tok)}
    missing = [p for p in PERMISSIONS if p not in have]
    if missing:
        reps = []
        for name in missing:
            r = call("GET", base + "/roles/" + urllib.parse.quote(name, safe=""), tok, allow_404=True)
            if not r:
                sys.exit("ERRORE ruolo realm %s non trovato" % name)
            reps.append(r)
        write("POST", role_path + "/composites", reps, "+ permessi del ruolo scanner: " + ", ".join(missing))
    extra = sorted(have - set(PERMISSIONS))
    if extra:
        print("! ATTENZIONE, il ruolo scanner ha permessi in piu' (non tolti): " + ", ".join(extra))

    query = "/users?exact=true&username=" + urllib.parse.quote(USERNAME)
    users = call("GET", base + query, tok)
    if not users:
        write("POST", "/users", {"username": USERNAME, "email": USERNAME, "firstName": "Scanner", "lastName": "Service",
                                 "enabled": True, "emailVerified": True}, "+ utente %s" % USERNAME)
        users = call("GET", base + query, tok)
        if DRY and not users:
            print("Dry-run completato, nulla scritto.")
            return
    user = users[0]
    path = "/users/" + user["id"]
    if not user.get("enabled"):
        sys.exit("ERRORE l'utente %s e' disabilitato: abilitarlo prima di continuare" % USERNAME)

    # Azioni predefinite del realm (es. configurare l'OTP): questo utente non fa mai un accesso interattivo
    if user.get("requiredActions"):
        write("PUT", path, {**user, "requiredActions": []}, "- azioni richieste tolte: " + ", ".join(user["requiredActions"]))

    maps = call("GET", base + path + "/role-mappings", tok)
    if maps.get("realmMappings"):
        write("DELETE", path + "/role-mappings/realm", maps["realmMappings"],
              "- ruoli realm tolti: " + ", ".join(r["name"] for r in maps["realmMappings"]))
    has_role = False
    for name, m in (maps.get("clientMappings") or {}).items():
        drop = [r for r in m["mappings"] if not (name == CLIENT and r["name"] == ROLE)]
        has_role = has_role or len(drop) < len(m["mappings"])
        if drop:
            write("DELETE", "%s/role-mappings/clients/%s" % (path, m["id"]), drop,
                  "- ruoli %s tolti: %s" % (name, ", ".join(r["name"] for r in drop)))
    if has_role:
        print("= ruolo %s gia' assegnato" % ROLE)
    else:
        role = call("GET", base + role_path, tok, allow_404=DRY)
        write("POST", "%s/role-mappings/clients/%s" % (path, client), [role], "+ ruolo %s assegnato" % ROLE)

    # Gruppo tecnico: solo la capacita' di confermare (invio definitivo del diario del paziente)
    confirm_path = "/roles/" + urllib.parse.quote(CONFIRM, safe="")
    if not call("GET", base + confirm_path, tok, allow_404=True):
        write("POST", "/roles", {"name": CONFIRM, "description": "Puo' confermare una CRF"}, "+ ruolo realm %s" % CONFIRM)
    find = "/groups?exact=true&search=" + GROUP
    found = [g for g in call("GET", base + find, tok) if g["path"] == "/" + GROUP]
    if not found:
        write("POST", "/groups", {"name": GROUP}, "+ gruppo /%s" % GROUP)
        found = [g for g in call("GET", base + find, tok) if g["path"] == "/" + GROUP]
    group = found[0]["id"] if found else None
    granted = call("GET", "%s/groups/%s/role-mappings/realm" % (base, group), tok) if group else []
    if CONFIRM not in {r["name"] for r in granted}:
        role = call("GET", base + confirm_path, tok, allow_404=DRY)
        write("POST", "/groups/%s/role-mappings/realm" % group, [role], "+ %s sul gruppo /%s" % (CONFIRM, GROUP))
    others = sorted(r["name"] for r in granted if r["name"] != CONFIRM)
    if others:
        print("! ATTENZIONE, il gruppo /%s ha ruoli in piu' (non tolti): %s" % (GROUP, ", ".join(others)))

    member = False
    for g in call("GET", base + path + "/groups", tok):
        if g["id"] == group:
            member = True
        else:
            write("DELETE", "%s/groups/%s" % (path, g["id"]), None, "- tolto dal gruppo %s" % g["path"])
    if member:
        print("= gia' nel gruppo /%s" % GROUP)
    else:
        write("PUT", "%s/groups/%s" % (path, group), None, "+ aggiunto al gruppo /%s" % GROUP)

    add_interview_permission(call, tok, base + "/clients/%s" % client, base + role_path, note)

    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
