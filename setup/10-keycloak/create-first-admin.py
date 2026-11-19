#!/usr/bin/env python3
"""
Crea (idempotente) il primo amministratore della piattaforma nel realm Keycloak, con password TEMPORANEA e cambio obbligatorio
al primo accesso (azione richiesta UPDATE_PASSWORD). Il realm-export non contiene piu' nessun utente umano: il primo accesso
nasce da qui.

Cosa fa: utente con username = email = ADMIN_EMAIL, nome e cognome, abilitato, email verificata; gruppo /admin; ruolo realm admin.
La password temporanea e l'azione UPDATE_PASSWORD si impostano SOLO quando l'utente viene creato (o con ADMIN_RESET_PASSWORD=1):
rilanciare lo script non azzera la password che l'amministratore ha scelto.

Uso:
  KC_URL=http://localhost:9445 REALM=pascale ADMIN_USER=<admin master> ADMIN_PASS=*** \\
  ADMIN_EMAIL=admin@cliente.example ADMIN_TEMP_PASSWORD=*** python3 create-first-admin.py [--dry-run]

Variabili: ADMIN_USER/ADMIN_PASS (admin del realm master, obbligatorie), ADMIN_EMAIL e ADMIN_TEMP_PASSWORD (obbligatorie, da ambiente),
ADMIN_FIRSTNAME (default "Super"), ADMIN_LASTNAME (default "Admin"), ADMIN_RESET_PASSWORD (1 = reimposta la password temporanea
anche se l'utente esiste), KC_URL (default http://localhost:9445), REALM (pascale), ADMIN_REALM (master).
Richiede solo Python 3 (stdlib). Le password non vengono mai stampate.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

KC_URL = os.environ.get("KC_URL", "http://localhost:9445").rstrip("/")
REALM = os.environ.get("REALM", "pascale")
ADMIN_REALM = os.environ.get("ADMIN_REALM", "master")
DRY = "--dry-run" in sys.argv


def need(name):
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit("%s non impostata: va passata dall'ambiente (nessun default)" % name)
    return value


ADMIN_USER = need("ADMIN_USER")
ADMIN_PASS = need("ADMIN_PASS")
EMAIL = need("ADMIN_EMAIL").strip().lower()
TEMP_PASSWORD = need("ADMIN_TEMP_PASSWORD")
FIRSTNAME = os.environ.get("ADMIN_FIRSTNAME", "") or "Super"
LASTNAME = os.environ.get("ADMIN_LASTNAME", "") or "Admin"
RESET = os.environ.get("ADMIN_RESET_PASSWORD", "") == "1"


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
        sys.exit("ERRORE %s %s -> %s %s" % (method, path, e.code, e.read().decode()[:200]))


def main():
    token = call("POST", "/realms/%s/protocol/openid-connect/token" % ADMIN_REALM, form={
        "client_id": "admin-cli", "grant_type": "password", "username": ADMIN_USER, "password": ADMIN_PASS})["access_token"]
    base = "/admin/realms/" + REALM
    found = call("GET", "%s/users?username=%s&exact=true" % (base, urllib.parse.quote(EMAIL, safe="")), token) or []
    created = not found
    if created:
        print("+ utente %s%s" % (EMAIL, " (dry-run)" if DRY else ""))
        if DRY:
            print("+ gruppo /admin e ruolo admin (dry-run)")
            print("Dry-run completato, nulla scritto.")
            return
        call("POST", base + "/users", token, body={
            "username": EMAIL, "email": EMAIL, "firstName": FIRSTNAME, "lastName": LASTNAME,
            "enabled": True, "emailVerified": True, "requiredActions": ["UPDATE_PASSWORD"]})
        found = call("GET", "%s/users?username=%s&exact=true" % (base, urllib.parse.quote(EMAIL, safe="")), token)
    user = found[0]
    uid = user["id"]
    if created or RESET:
        if not DRY:
            call("PUT", "%s/users/%s/reset-password" % (base, uid), token,
                 body={"type": "password", "value": TEMP_PASSWORD, "temporary": True})
        print("+ password temporanea (cambio obbligatorio al primo accesso)%s" % (" (dry-run)" if DRY else ""))
    else:
        updates = {}
        if user.get("firstName") != FIRSTNAME:
            updates["firstName"] = FIRSTNAME
        if user.get("lastName") != LASTNAME:
            updates["lastName"] = LASTNAME
        if not user.get("enabled"):
            updates["enabled"] = True
        if not user.get("emailVerified"):
            updates["emailVerified"] = True
        if updates:
            if not DRY:
                call("PUT", "%s/users/%s" % (base, uid), token, body=dict(user, **updates))
            print("~ utente %s aggiornato: %s%s" % (EMAIL, ", ".join(sorted(updates)), " (dry-run)" if DRY else ""))
        else:
            print("= utente %s gia' presente, password non toccata" % EMAIL)

    groups = call("GET", "%s/groups?search=admin&exact=true" % base, token) or []
    gid = next((g["id"] for g in groups if g.get("path") == "/admin"), None)
    if not gid:
        sys.exit("ERRORE: gruppo /admin non trovato nel realm %s (realm-export non importato?)" % REALM)
    mine = {g["path"] for g in (call("GET", "%s/users/%s/groups" % (base, uid), token) or [])}
    if "/admin" in mine:
        print("= gruppo /admin gia' assegnato")
    else:
        if not DRY:
            call("PUT", "%s/users/%s/groups/%s" % (base, uid, gid), token)
        print("+ gruppo /admin%s" % (" (dry-run)" if DRY else ""))

    role = call("GET", base + "/roles/admin", token, allow_404=True)
    if not role:
        sys.exit("ERRORE: ruolo realm 'admin' non trovato")
    have = {r["name"] for r in (call("GET", "%s/users/%s/role-mappings/realm" % (base, uid), token) or [])}
    if "admin" in have:
        print("= ruolo admin gia' assegnato")
    else:
        if not DRY:
            call("POST", "%s/users/%s/role-mappings/realm" % (base, uid), token, body=[role])
        print("+ ruolo admin%s" % (" (dry-run)" if DRY else ""))
    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
