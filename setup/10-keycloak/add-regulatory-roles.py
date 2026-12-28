#!/usr/bin/env python3
"""
Crea (idempotente) i ruoli realm del flusso regolatorio (PASTRL-783):

  - internal:regulatory:read       consultare percorsi, documenti e registro
  - internal:regulatory:upload     caricare documenti, date evento, persone
  - internal:regulatory:verify     accettare o rifiutare documenti (mai i propri)
  - internal:regulatory:manage     avviare percorsi, aggiungere centri, non applicabile/ripristino
  - internal:regulatory:templates  gestire i modelli regolatori
  - internal:ui:regolatorio        voce di menu Regolatorio
  - internal:ui:modelliregolatori  voce di menu Back Office > Modelli regolatori

Sono gli stessi ruoli del realm-export (che vale solo per i realm nuovi). Valgono nel contesto del gruppo attivo:
vanno assegnati ai GRUPPI (ufficio regolatorio: tutti; referente di centro: read + upload + internal:ui:regolatorio).
Non assegna nulla. Dopo l'assegnazione far rifare il login agli utenti.

Uso:
  KC_URL=http://localhost:9445 REALM=pascale ADMIN_USER=admin ADMIN_PASS=*** python3 add-regulatory-roles.py [--dry-run]

Variabili: KC_URL (default http://localhost:9445), REALM (pascale), ADMIN_USER/ADMIN_PASS, ADMIN_REALM (master).
Richiede solo Python 3 (stdlib).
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
DRY = "--dry-run" in sys.argv

ROLES = [
    ("internal:regulatory:read",
     "Flusso regolatorio: consultare percorsi, documenti e registro (il referente di centro vede solo il proprio centro)"),
    ("internal:regulatory:upload", "Flusso regolatorio: caricare documenti, indicare date evento e persone"),
    ("internal:regulatory:verify", "Flusso regolatorio: accettare o rifiutare i documenti (mai i propri)"),
    ("internal:regulatory:manage",
     "Flusso regolatorio: avviare percorsi di studio, aggiungere centri, non applicabile e ripristino"),
    ("internal:regulatory:templates", "Flusso regolatorio: creare, pubblicare e versionare i modelli regolatori"),
    ("internal:ui:regolatorio", "Voce di menu Regolatorio"),
    ("internal:ui:modelliregolatori", "Voce di menu Back Office > Modelli regolatori"),
]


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


def main():
    tok = call("POST", "/realms/%s/protocol/openid-connect/token" % ADMIN_REALM, form={
        "client_id": "admin-cli", "grant_type": "password",
        "username": ADMIN_USER, "password": ADMIN_PASS})["access_token"]
    base = "/admin/realms/" + REALM
    for name, description in ROLES:
        path = "%s/roles/%s" % (base, urllib.parse.quote(name, safe=""))
        # il form dei gruppi della dashboard riconosce un ruolo dalla categoria: senza, la casella appare spenta anche
        # se il gruppo ha il ruolo
        category = "menu" if name.startswith("internal:ui:") else "visibility"
        role = call("GET", path, tok, allow_404=True)
        if role:
            if (role.get("attributes") or {}).get("category") == [category]:
                print("= ruolo %s gia' presente, salto" % name)
                continue
            if not DRY:
                role["attributes"] = {**(role.get("attributes") or {}), "category": [category]}
                call("PUT", path, tok, body=role)
            print("~ ruolo %s: categoria %s%s" % (name, category, " (dry-run)" if DRY else ""))
            continue
        if not DRY:
            call("POST", base + "/roles", tok, body={"name": name, "description": description,
                                                     "attributes": {"category": [category]}})
        print("+ ruolo %s%s" % (name, " (dry-run)" if DRY else ""))
    print("Fatto." if not DRY else "Dry-run completato, nulla scritto.")


if __name__ == "__main__":
    main()
