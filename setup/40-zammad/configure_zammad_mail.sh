#!/usr/bin/env bash
# Configura in Zammad la POSTA IN USCITA delle notifiche e delle Query: indirizzo mittente, canale SMTP e assegnazione ai gruppi.
# Senza questi pezzi Zammad rifiuta/scarta le email che il microservizio Zammad crea come articoli di tipo email dei ticket
# (log: "No channel defined for email_address id ...").
#
# Uso:
#   ZAMMAD_TOKEN=<token admin> MAIL_FROM_ADDRESS=noreply@cliente.example MAIL_FROM_NAME="Nome cliente" \
#   SMTP_HOST=smtp.cliente.example SMTP_PORT=587 SMTP_USER=... SMTP_PASSWORD=... SMTP_SECURITY=starttls \
#   [IMAP_HOST=imap.cliente.example IMAP_PORT=993 IMAP_USER=... IMAP_PASSWORD=... IMAP_SECURITY=ssl IMAP_FOLDER=INBOX] \
#     ./setup/40-zammad/configure_zammad_mail.sh <ZAMMAD_URL> [--apply] [--skip-verify]
#
# Variabili (solo da ambiente, mai da argomento: finirebbero in history e ps):
#   ZAMMAD_TOKEN          token di un utente admin di Zammad
#   MAIL_FROM_ADDRESS     indirizzo mittente (obbligatorio)             MAIL_FROM_NAME   nome visualizzato (default "Ticket")
#   SMTP_HOST/PORT/USER/PASSWORD/SECURITY   relay SMTP (SECURITY = starttls | ssl | none; default starttls, porta 587; 465 -> ssl)
#   IMAP_*                casella in INGRESSO dell'indirizzo mittente (vedi sotto); IMAP_USER/IMAP_PASSWORD default = SMTP_*
#   (retrocompatibilita': EMAIL_FROM / EMAIL_FROM_NAME valgono come MAIL_FROM_ADDRESS / MAIL_FROM_NAME)
#
# Cosa fa, in ordine (ogni passo e' idempotente: cio' che e' gia' a posto si salta):
#   1. impostazione notification_sender (PUT settings/<id>)
#   2. canale delle notifiche di sistema (area Email::Notification): POST /api/v1/channels_email_notification
#   3. canale email del mittente (area Email::Account) e indirizzo mittente: POST /api/v1/channels_email_verify
#   4. assegna l'indirizzo mittente ai gruppi attivi che non ne hanno uno (PUT groups/<id>)
# Sorgente verificato: Zammad 7.2.2, app/controllers/channels_email_controller.rb e config/routes/channel_email.rb.
#
# LIMITI di Zammad (non aggirabili via API):
#   - Il passo 2 fa una prova REALE: si collega al relay SMTP e manda una email di prova a un indirizzo esterno
#     (verify-external-smtp-sending@discard.zammad.org). Il passo 3 manda un'email di prova e deve rileggerla dalla casella IMAP
#     entro ~45 secondi (EmailHelper::Verify): Zammad non crea un canale email senza casella in ingresso. Se il cliente non ha una
#     casella dedicata va creata una casella tecnica. Senza IMAP_HOST il passo 3 non e' possibile via API: si crea dall'interfaccia
#     (Admin -> Canali -> Email -> Nuovo account) e poi si rilancia questo script per l'assegnazione ai gruppi.
#   - Gli articoli email dei ticket partono dal canale dell'indirizzo mittente del gruppo (Email::Account), non da quello delle notifiche.
#
# Senza --apply elenca soltanto (le prove di connessione NON vengono eseguite). Con --skip-verify i passi 2 e 3, che richiedono un
# relay raggiungibile, si saltano con un avviso (da fare a mano da interfaccia). Nessuna password compare in output.
set -euo pipefail

if [ $# -lt 1 ] || [ -z "${ZAMMAD_TOKEN:-}" ]; then
  echo "Uso: ZAMMAD_TOKEN=<token> MAIL_FROM_ADDRESS=... SMTP_HOST=... $0 <ZAMMAD_URL> [--apply] [--skip-verify]" >&2
  exit 1
fi
API="${1%/}"; API="${API%/api/v1}/api/v1"; shift
APPLY=no; SKIP_VERIFY=no
for a in "$@"; do
  case "$a" in --apply) APPLY=yes ;; --skip-verify) SKIP_VERIFY=yes ;; *) echo "Opzione sconosciuta: $a" >&2; exit 2 ;; esac
done

MAIL_FROM_ADDRESS="${MAIL_FROM_ADDRESS:-${EMAIL_FROM:-}}"
MAIL_FROM_NAME="${MAIL_FROM_NAME:-${EMAIL_FROM_NAME:-Ticket}}"
if [ -z "$MAIL_FROM_ADDRESS" ]; then
  echo "ERRORE: manca MAIL_FROM_ADDRESS (indirizzo mittente delle email, es. noreply@cliente.example)" >&2
  exit 1
fi
export API APPLY SKIP_VERIFY ZAMMAD_TOKEN MAIL_FROM_ADDRESS MAIL_FROM_NAME
export SMTP_HOST="${SMTP_HOST:-}" SMTP_PORT="${SMTP_PORT:-}" SMTP_USER="${SMTP_USER:-}" SMTP_PASSWORD="${SMTP_PASSWORD:-}" SMTP_SECURITY="${SMTP_SECURITY:-}"
export IMAP_HOST="${IMAP_HOST:-}" IMAP_PORT="${IMAP_PORT:-}" IMAP_USER="${IMAP_USER:-}" IMAP_PASSWORD="${IMAP_PASSWORD:-}" IMAP_SECURITY="${IMAP_SECURITY:-}" IMAP_FOLDER="${IMAP_FOLDER:-}"

python3 -I - <<'PY'
import json, os, sys, urllib.request, urllib.error

E = os.environ
API, APPLY, SKIP = E["API"], E["APPLY"] == "yes", E["SKIP_VERIFY"] == "yes"
TOKEN, FROM, NAME = E["ZAMMAD_TOKEN"], E["MAIL_FROM_ADDRESS"].strip(), E["MAIL_FROM_NAME"].strip() or "Ticket"
SMTP_HOST = E["SMTP_HOST"].strip()

def call(method, path, body=None, timeout=120):
    req = urllib.request.Request(f"{API}/{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        # mai il corpo grezzo (potrebbe contenere dati di configurazione): solo il codice e, se c'e', il messaggio
        msg = ""
        try:
            d = json.loads(e.read() or b"{}")
            msg = str(d.get("error_human") or d.get("error") or "")[:200]
        except Exception:
            pass
        sys.exit(f"ERRORE: {method} {path} -> HTTP {e.code} {msg}".rstrip())
    except Exception as e:
        sys.exit(f"ERRORE: {method} {path} non riuscita ({type(e).__name__})")

def say(state, msg):
    print(f"{state:<13}: {msg}")

def smtp_options():
    port = (E["SMTP_PORT"] or "587").strip()
    sec = (E["SMTP_SECURITY"] or ("ssl" if port == "465" else "starttls")).lower()
    if sec not in ("starttls", "ssl", "none"):
        sys.exit("ERRORE: SMTP_SECURITY deve essere starttls, ssl o none")
    o = {"host": SMTP_HOST, "port": int(port)}
    if E["SMTP_USER"]:
        o["user"] = E["SMTP_USER"]
        o["password"] = E["SMTP_PASSWORD"]
    if sec == "ssl":
        o["ssl"] = True
    elif sec == "starttls":
        o["enable_starttls_auto"] = True
    else:
        o["enable_starttls_auto"] = False
    return o

def imap_options():
    sec = (E["IMAP_SECURITY"] or "ssl").lower()
    if sec not in ("starttls", "ssl", "none"):
        sys.exit("ERRORE: IMAP_SECURITY deve essere starttls, ssl o none")
    return {"host": E["IMAP_HOST"].strip(), "port": int((E["IMAP_PORT"] or "993").strip()),
            "user": E["IMAP_USER"] or E["SMTP_USER"], "password": E["IMAP_PASSWORD"] or E["SMTP_PASSWORD"],
            "ssl": {"ssl": "ssl", "starttls": "starttls", "none": "off"}[sec], "folder": E["IMAP_FOLDER"] or "INBOX",
            "keep_on_server": False}

def chan_outbound(ch):
    return ((ch.get("options") or {}).get("outbound") or {})

# ---- stato attuale (sola lettura)
info = call("GET", "channels_email")
assets = info.get("assets", {})
channels = {int(k): v for k, v in assets.get("Channel", {}).items()}
addresses = {int(k): v for k, v in assets.get("EmailAddress", {}).items()}
groups = call("GET", "groups")
settings = {s["name"]: s for s in call("GET", "settings")}

# ---- 1. notification_sender
sender = f'"{NAME}" <{FROM}>'
cur = settings.get("notification_sender")
if cur is None:
    say("non trovata", "impostazione notification_sender")
elif cur["state_current"].get("value") == sender:
    say("gia' a posto", "impostazione notification_sender")
elif APPLY:
    call("PUT", f"settings/{cur['id']}", {"state_current": {"value": sender}})
    say("fatto", "imposta notification_sender")
else:
    say("da fare", "imposta notification_sender")

# ---- 2. canale delle notifiche di sistema (Email::Notification, SMTP)
if not SMTP_HOST:
    say("saltato", "canale SMTP (SMTP_HOST non impostato)")
else:
    opts = smtp_options()
    def same_smtp(ch):
        o = chan_outbound(ch)
        oo = o.get("options") or {}
        return str(o.get("adapter", "")).lower() == "smtp" and str(oo.get("host", "")).lower() == SMTP_HOST.lower() \
            and str(oo.get("user", "")) == str(opts.get("user", ""))
    notif = [c for c in channels.values() if c.get("area") == "Email::Notification" and c.get("active") and same_smtp(c)]
    if notif:
        say("gia' a posto", f"canale delle notifiche SMTP verso {SMTP_HOST} (id {notif[0]['id']})")
    elif SKIP:
        say("SALTATO", "canale delle notifiche: --skip-verify. Da fare a mano: Admin -> Canali -> Email -> Notifiche")
    elif not APPLY:
        say("da fare", f"canale delle notifiche SMTP verso {SMTP_HOST} (prova reale del relay con --apply)")
    else:
        r = call("POST", "channels_email_notification", {"adapter": "smtp", "options": opts})
        if r.get("result") != "ok":
            sys.exit(f"ERRORE: il relay SMTP ha rifiutato la prova ({r.get('result')}: {str(r.get('message_human') or r.get('message') or '')[:200]}; campo {r.get('invalid_field')})")
        say("fatto", f"canale delle notifiche SMTP verso {SMTP_HOST}")

    # ---- 3. canale email dell'indirizzo mittente (Email::Account) e indirizzo
    addr = next((a for a in addresses.values() if str(a.get("email", "")).lower() == FROM.lower()), None)
    acct = next((c for c in channels.values() if c.get("area") == "Email::Account" and c.get("active") and same_smtp(c)), None)
    if addr and acct and addr.get("channel_id") == acct["id"] and addr.get("active"):
        say("gia' a posto", f"canale email e indirizzo mittente (canale {acct['id']}, indirizzo {addr['id']})")
    elif SKIP:
        say("SALTATO", "canale email del mittente: --skip-verify. Da fare a mano: Admin -> Canali -> Email -> Nuovo account")
    elif not E["IMAP_HOST"].strip():
        say("MANUALE", "canale email del mittente: manca IMAP_HOST. Zammad crea un canale email solo con una casella in ingresso "
                       "verificata: crealo da Admin -> Canali -> Email oppure imposta IMAP_HOST/IMAP_USER/IMAP_PASSWORD e rilancia")
    elif not APPLY:
        say("da fare", f"canale email del mittente {FROM} (SMTP {SMTP_HOST} + IMAP {E['IMAP_HOST']}; prova di invio e ricezione con --apply, fino a ~45 s)")
    else:
        first_group = next((g for g in groups if g.get("active")), None)
        if not first_group:
            sys.exit("ERRORE: nessun gruppo attivo: il canale email si crea collegato a un gruppo (rilancia dopo la sincronizzazione dei gruppi)")
        body = {"email": FROM, "meta": {"realname": NAME, "email": FROM}, "group_id": first_group["id"], "group_email_address": False,
                "inbound": {"adapter": "imap", "options": imap_options()}, "outbound": {"adapter": "smtp", "options": smtp_options()}}
        r = call("POST", "channels_email_verify", body, timeout=180)
        if r.get("result") != "ok":
            sys.exit(f"ERRORE: verifica del canale email fallita ({r.get('result')}, passo {r.get('source') or 'ricezione'}: {str(r.get('message_human') or r.get('message') or '')[:200]})")
        say("fatto", f"canale email e indirizzo mittente {FROM}")
        info = call("GET", "channels_email")
        addresses = {int(k): v for k, v in info.get("assets", {}).get("EmailAddress", {}).items()}
        addr = next((a for a in addresses.values() if str(a.get("email", "")).lower() == FROM.lower()), None)

# ---- 4. indirizzo mittente sui gruppi attivi che non ne hanno uno
addr = next((a for a in addresses.values() if str(a.get("email", "")).lower() == FROM.lower()), None)
if addr is None:
    say("saltato", "assegnazione ai gruppi: l'indirizzo mittente non esiste ancora in Zammad")
else:
    if not addr.get("channel_id"):
        say("ATTENZIONE", "l'indirizzo mittente non ha un canale: Zammad non spedira' gli articoli email (crea il canale, vedi sopra)")
    todo = [g for g in groups if g.get("active") and not g.get("email_address_id")]
    if APPLY:
        for g in todo:
            call("PUT", f"groups/{g['id']}", {"email_address_id": addr["id"]})
    say("assegnati" if APPLY else "da assegnare", f"{len(todo)} gruppi attivi senza indirizzo mittente")
if not APPLY:
    print("Nessuna modifica fatta: aggiungere --apply per applicare.")
PY
