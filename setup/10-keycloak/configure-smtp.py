#!/usr/bin/env python3
"""
Imposta (idempotente) la sezione Email del realm Keycloak (SMTP per reset password, verifica email, notifiche di Keycloak) dai
valori del cliente. Il realm-export non contiene piu' nessuna configurazione SMTP ne' password.

Uso:
  KC_URL=http://localhost:9445 REALM=pascale ADMIN_USER=<admin master> ADMIN_PASS=*** \\
  SMTP_HOST=smtp.cliente.example SMTP_USER=utente SMTP_PASSWORD=*** MAIL_FROM_ADDRESS=noreply@cliente.example \\
  python3 configure-smtp.py [--dry-run]

Variabili: SMTP_HOST e MAIL_FROM_ADDRESS (obbligatorie); SMTP_PORT (default 587 con starttls, 465 con ssl, 25 con none);
SMTP_SECURITY = starttls (default) | ssl | none; SMTP_USER e SMTP_PASSWORD (facoltative: senza utente l'autenticazione e' spenta);
MAIL_FROM_NAME (nome mostrato), MAIL_REPLY_TO (default = MAIL_FROM_ADDRESS); SMTP_FORCE=1 per riscrivere la password quando gli altri
valori non sono cambiati (Keycloak non permette di rileggerla: lo script la scrive insieme agli altri valori, o con SMTP_FORCE=1).
Richiede solo Python 3 (stdlib). La password non viene mai stampata.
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
HOST = need("SMTP_HOST")
FROM = need("MAIL_FROM_ADDRESS")
SECURITY = os.environ.get("SMTP_SECURITY", "") or "starttls"
if SECURITY not in ("starttls", "ssl", "none"):
    raise SystemExit("SMTP_SECURITY non valido: starttls | ssl | none")
PORT = os.environ.get("SMTP_PORT", "") or {"starttls": "587", "ssl": "465", "none": "25"}[SECURITY]
USER = os.environ.get("SMTP_USER", "")
PASSWORD = os.environ.get("SMTP_PASSWORD", "")
FROM_NAME = os.environ.get("MAIL_FROM_NAME", "")
REPLY_TO = os.environ.get("MAIL_REPLY_TO", "") or FROM
FORCE = os.environ.get("SMTP_FORCE", "") == "1"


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
        sys.exit("ERRORE %s %s -> %s %s" % (method, path, e.code, e.read().decode()[:200]))


def main():
    token = call("POST", "/realms/%s/protocol/openid-connect/token" % ADMIN_REALM, form={
        "client_id": "admin-cli", "grant_type": "password", "username": ADMIN_USER, "password": ADMIN_PASS})["access_token"]
    realm = call("GET", "/admin/realms/" + REALM, token)
    current = realm.get("smtpServer") or {}
    want = {
        "host": HOST, "port": PORT, "from": FROM, "fromDisplayName": FROM_NAME, "replyTo": REPLY_TO,
        "ssl": "true" if SECURITY == "ssl" else "false", "starttls": "true" if SECURITY == "starttls" else "false",
        "auth": "true" if USER else "false", "user": USER,
    }
    differs = sorted(k for k, v in want.items() if str(current.get(k, "")) != v)
    # Keycloak restituisce la password sempre mascherata (anche se vuota): non si puo' sapere se e' impostata. Si scrive quando si
    # scrive il resto (prima configurazione o altri valori cambiati) oppure con SMTP_FORCE=1 (cambio della sola password).
    password_needed = bool(USER and PASSWORD) and (FORCE or bool(differs))
    if not differs and not password_needed:
        print("= SMTP del realm %s gia' configurato (%s:%s, %s)" % (REALM, HOST, PORT, SECURITY))
        print("Fatto.")
        return
    shown = differs + (["password"] if password_needed else [])
    print("~ SMTP del realm %s: %s%s" % (REALM, ", ".join(shown), " (dry-run)" if DRY else ""))
    if DRY:
        print("Dry-run completato, nulla scritto.")
        return
    smtp = dict(current)
    smtp.update(want)
    if password_needed:
        smtp["password"] = PASSWORD
    realm["smtpServer"] = smtp
    call("PUT", "/admin/realms/" + REALM, token, body=realm)
    print("Fatto.")


if __name__ == "__main__":
    main()
