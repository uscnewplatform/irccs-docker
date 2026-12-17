#!/usr/bin/env python3
"""
Aggiunge a un Keycloak GIA' AVVIATO l'autorizzazione degli endpoint della richiesta farmaco:

  GET  /fhir/ResearchStudy/{id}/drug-supply/drugs                   farmaci richiedibili dello studio
  POST /fhir/ResearchStudy/{id}/drug-supply/orders                  nuova richiesta
  POST /fhir/ResearchStudy/{id}/drug-supply/orders/{id}/{azione}    passaggi dell'ordine
  GET/POST /fhir/ResearchStudy/{id}/drug-supply/lots                 Gestione farmaco: lotti
  PUT/DELETE /fhir/ResearchStudy/{id}/drug-supply/lots/{id}          modifica, cancella lotto
  POST /fhir/ResearchStudy/{id}/drug-supply/lots/{id}/{azione}       ritiro, riattivazione lotto
  GET  /fhir/ResearchStudy/{id}/drug-supply/lot-search               ricerca lotto
  GET/PUT /fhir/ResearchStudy/{id}/drug-supply/settings              avvisi email, prima richiesta, distributori, gestori
  GET  /fhir/ResearchStudy/{id}/drug-supply/orders/{id}/notice        (coperto da orders/{id}/{id}) avvisi della richiesta
  GET  /fhir/ResearchStudy/drug-supply/managed-studies               studi di cui l'organizzazione e' gestore nominato
  GET  /fhir/ResearchStudy/{id}/drug-supply/orders[/{id}]             ordini (e dettaglio) letti dal servizio per un gestore nominato
  GET  /fhir/ResearchStudy/{id}/drug-supply/requesters                persone del centro selezionabili (referente, study nurse, avvisi)

Senza una risorsa che li copra cadono su "Admin Resource" /fhir/* (solo admin). Crea:
  - risorsa "Drug Supply Study Resource" (scope GET, POST, PUT, DELETE) con gli URI qui sotto (URIS);
  - permission "Drug Supply Study Permission": Read ResearchStudy Policy + admin;
  - ruolo realm internal:ui:gestionefarmaco (voce di menu Gestione Farmaco), da assegnare ai gruppi.
Chi vede lo studio supera Keycloak; ruolo sull'ordine e capability internal:manage:drug-supply li controlla il
servizio studio-clinico. Toglie anche l'URI .../drug-supply/drugs dalla "Base ResearchStudy Resource" se
presente (versione precedente). Il realm-export di irccs-docker lo contiene gia'; qui si allinea un realm in
esecuzione.

Idempotente (cio' che c'e' gia' resta), con --dry-run.

Uso:
  KC_URL=https://host/backoffice REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** \
  python3 add-drug-supply-authz.py --dry-run     # solo elenco, non scrive
  python3 add-drug-supply-authz.py               # applica

Variabili: KC_URL (default http://localhost:9445), REALM (pascale), CLIENT_ID (irccs),
ADMIN_USER/ADMIN_PASS, ADMIN_REALM (master). Richiede solo Python 3 (stdlib).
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

RESOURCE = "Drug Supply Study Resource"
PERMISSION = "Drug Supply Study Permission"
URIS = [
    "/fhir/ResearchStudy/{id}/drug-supply/drugs",
    "/fhir/ResearchStudy/{id}/drug-supply/orders",
    "/fhir/ResearchStudy/{id}/drug-supply/orders/{id}",
    "/fhir/ResearchStudy/{id}/drug-supply/orders/{id}/{id}",
    "/fhir/ResearchStudy/{id}/drug-supply/lots",
    "/fhir/ResearchStudy/{id}/drug-supply/lots/{id}",
    "/fhir/ResearchStudy/{id}/drug-supply/lots/{id}/{id}",
    "/fhir/ResearchStudy/{id}/drug-supply/lot-search",
    "/fhir/ResearchStudy/{id}/drug-supply/settings",
    "/fhir/ResearchStudy/drug-supply/managed-studies",
    "/fhir/ResearchStudy/{id}/drug-supply/requesters",
]
SCOPES = ["GET", "POST", "PUT", "DELETE"]
# voce di menu "Gestione Farmaco" (lista degli studi con la richiesta farmaco): ruolo realm da assegnare ai gruppi
MENU_ROLE = ("internal:ui:gestionefarmaco", "Voce di menu Gestione Farmaco (studi con la richiesta farmaco)")
POLICIES = ["Admin Group Policy", "Read ResearchStudy Policy", "Admin Role Policy"]
OLD_BASE = "Base ResearchStudy Resource"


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


def by_name(rs, kind, name, tok):
    found = call("GET", "%s/%s?name=%s&exact=true" % (rs, kind, urllib.parse.quote(name)), tok) or []
    return next((x for x in found if x.get("name") == name), None)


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

    for name in POLICIES:
        if not by_name(rs, "policy", name, tok):
            sys.exit("policy '%s' mancante nel realm: manca la base ResearchStudy (realm-export di irccs-docker)" % name)

    # 1) risorsa
    resource = by_name(rs, "resource", RESOURCE, tok)
    if resource:
        resource = call("GET", "%s/resource/%s" % (rs, resource["_id"]), tok)
        missing = [u for u in URIS if u not in resource.get("uris", [])]
        have = [s.get("name") for s in resource.get("scopes", [])]
        missing_scopes = [s for s in SCOPES if s not in have]
        if not missing and not missing_scopes:
            print("= risorsa '%s' gia' completa" % RESOURCE)
        elif DRY:
            print("+ URI %s, metodi %s in '%s' (dry-run)" % (missing, missing_scopes, RESOURCE))
        else:
            resource["uris"] = resource.get("uris", []) + missing
            resource["scopes"] = resource.get("scopes", []) + [{"name": s} for s in missing_scopes]
            call("PUT", "%s/resource/%s" % (rs, resource["_id"]), tok, resource)
            print("+ URI %s, metodi %s in '%s'" % (missing, missing_scopes, RESOURCE))
    elif DRY:
        print("+ risorsa '%s' (dry-run)" % RESOURCE)
    else:
        call("POST", "%s/resource" % rs, tok, {
            "name": RESOURCE, "displayName": RESOURCE, "type": "ResearchStudy", "ownerManagedAccess": False,
            "uris": URIS, "scopes": [{"name": s} for s in SCOPES]})
        print("+ risorsa '%s'" % RESOURCE)

    # 2) permission
    permission = by_name(rs, "policy", PERMISSION, tok)
    if permission:
        scopes = call("GET", "%s/policy/%s/scopes" % (rs, permission["id"]), tok) or []
        missing_scopes = [s for s in SCOPES if s not in [x.get("name") for x in scopes]]
        if not missing_scopes:
            print("= permission '%s' gia' completa" % PERMISSION)
        elif DRY:
            print("+ metodi %s in '%s' (dry-run)" % (missing_scopes, PERMISSION))
        else:
            full = call("GET", "%s/permission/scope/%s" % (rs, permission["id"]), tok)
            full["resources"] = [RESOURCE]
            full["scopes"] = SCOPES
            full["policies"] = POLICIES
            call("PUT", "%s/permission/scope/%s" % (rs, permission["id"]), tok, full)
            print("+ metodi %s in '%s'" % (missing_scopes, PERMISSION))
    elif DRY:
        print("+ permission '%s' (dry-run)" % PERMISSION)
    else:
        call("POST", "%s/permission/scope" % rs, tok, {
            "name": PERMISSION, "type": "scope", "logic": "POSITIVE", "decisionStrategy": "AFFIRMATIVE",
            "resources": [RESOURCE], "scopes": SCOPES, "policies": POLICIES})
        print("+ permission '%s'" % PERMISSION)

    # 3) URI della versione precedente sulla risorsa base dello studio
    old = by_name(rs, "resource", OLD_BASE, tok)
    if old:
        old = call("GET", "%s/resource/%s" % (rs, old["_id"]), tok)
        if URIS[0] in old.get("uris", []):
            if DRY:
                print("- %s da '%s' (dry-run)" % (URIS[0], OLD_BASE))
            else:
                old["uris"] = [u for u in old["uris"] if u != URIS[0]]
                call("PUT", "%s/resource/%s" % (rs, old["_id"]), tok, old)
                print("- %s da '%s'" % (URIS[0], OLD_BASE))

    # 4) ruolo della voce di menu Gestione Farmaco
    role_path = "%s/roles/%s" % (base, urllib.parse.quote(MENU_ROLE[0], safe=""))
    if call("GET", role_path, tok, allow_404=True):
        print("= ruolo %s gia' presente" % MENU_ROLE[0])
    elif DRY:
        print("+ ruolo %s (dry-run)" % MENU_ROLE[0])
    else:
        call("POST", "%s/roles" % base, tok, {"name": MENU_ROLE[0], "description": MENU_ROLE[1]})
        print("+ ruolo %s (da assegnare ai gruppi dal form Gruppi > Menu)" % MENU_ROLE[0])

    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
