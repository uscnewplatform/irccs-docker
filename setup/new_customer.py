#!/usr/bin/env python3
"""Procedura guidata per installare la piattaforma da zero per un nuovo cliente (vedi setup/new-customer.sh e la guida
docs/modules/ROOT/pages/guida-nuovo-cliente.adoc). Solo libreria standard di Python 3 + docker, curl non necessari: le chiamate HTTP
sono fatte con urllib.

Principi: nessun valore di un cliente nel repo; i segreti stanno solo nel .env locale (permessi 600) e non vengono mai stampati
(unica eccezione: la password TEMPORANEA del primo amministratore, mostrata una volta alla fine); lo stato della procedura
(.setup-state, non versionato) contiene solo flag e valori non segreti."""
import argparse
import json
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from getpass import getpass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ENV_EXAMPLE = os.path.join(ROOT, ".env_example")
ENV_FILE = os.path.join(ROOT, ".env")
STATE_FILE = os.path.join(ROOT, ".setup-state")

PHASES = {1: "prerequisiti", 2: "raccolta dati", 3: "scrittura del .env", 4: "generazione dei file di configurazione",
          5: "avvio dello stack Docker", 6: "attesa dei servizi e token di Zammad", 7: "installazione (setup/install.sh)",
          8: "verifica e riepilogo"}

HOST_RE = re.compile(r"^(?=.{1,253}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)*[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(:\d{1,5})?$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_host(v):
    return bool(HOST_RE.match(v)) and "CHANGE_ME" not in v


def is_email(v):
    return bool(EMAIL_RE.match(v))


def nonempty(v):
    return bool(v.strip())


# ---------------------------------------------------------------------------------------------------------------------------
# Domande: (chiave, testo, default (valore o funzione dei valori gia' raccolti), segreto, validatore, facoltativa)
# ---------------------------------------------------------------------------------------------------------------------------
def q(key, text, default=None, secret=False, check=nonempty, optional=False, section=""):
    return {"key": key, "text": text, "default": default, "secret": secret, "check": check, "optional": optional, "section": section}


QUESTIONS = [
    q("IRCCS_SERVER_NAME", "Host pubblico della piattaforma (es. piattaforma.example.org)", check=is_host, section="CLIENTE"),
    q("ZAMMAD_SERVER_NAME", "Host pubblico di Zammad, i ticket (es. ticket.example.org)", check=is_host),
    q("IMAGE_REGISTRY", "Registry delle immagini Docker (es. registry.example.org)", check=is_host),
    q("KEYCLOAK_PUBLIC_URL", "URL pubblico di Keycloak (es. https://piattaforma.example.org/backoffice; per prove locali http://localhost:9445)",
      default="http://localhost:9445"),
    q("APP_HELP_DESK_EMAIL", "Email dell'help desk mostrata nelle email di sistema", check=is_email),
    q("ZAMMAD_NOTIFICATIONS_BRAND_NAME", "Nome dell'istituto/cliente (piede delle email e nome del mittente)"),
    q("ADMIN_EMAIL", "Primo amministratore: email (sara' il login)", check=is_email, section="PRIMO AMMINISTRATORE"),
    q("ADMIN_FIRSTNAME", "Primo amministratore: nome"),
    q("ADMIN_LASTNAME", "Primo amministratore: cognome"),
    q("MAIL_FROM_ADDRESS", "Mittente delle email: indirizzo (es. noreply@example.org)", check=is_email, section="EMAIL (mittente e SMTP)"),
    q("MAIL_FROM_NAME", "Mittente delle email: nome visualizzato", default=lambda v: v.get("ZAMMAD_NOTIFICATIONS_BRAND_NAME", "") or None),
    q("SMTP_HOST", "Relay SMTP: host (es. smtp.example.org)", check=is_host),
    q("SMTP_PORT", "Relay SMTP: porta", default="587", check=lambda x: x.isdigit()),
    q("SMTP_SECURITY", "Relay SMTP: sicurezza (starttls | ssl | none)", default="starttls", check=lambda x: x in ("starttls", "ssl", "none")),
    q("SMTP_USER", "Relay SMTP: utente (vuoto = nessuna autenticazione)", optional=True),
    q("SMTP_PASSWORD", "Relay SMTP: password", secret=True, optional=True),
    q("IMAP_HOST", "Casella IMAP del mittente (serve a Zammad per creare il canale email; vuoto = passo manuale)", optional=True,
      check=lambda x: x == "" or is_host(x)),
    q("IMAP_PORT", "Casella IMAP: porta", default="993", check=lambda x: x.isdigit(), optional=True),
    q("IMAP_SECURITY", "Casella IMAP: sicurezza (ssl | starttls | none)", default="ssl", check=lambda x: x in ("ssl", "starttls", "none"), optional=True),
    q("IMAP_USER", "Casella IMAP: utente (vuoto = come SMTP_USER)", optional=True),
    q("IMAP_PASSWORD", "Casella IMAP: password (vuoto = come SMTP_PASSWORD)", secret=True, optional=True),
    q("ZAMMAD_NOTIFICATIONS_BRAND_TAGLINE", "Branding delle email: tagline (riga del copyright, vuoto = valore neutro)", optional=True, section="NOTIFICHE E-MAIL"),
    q("ZAMMAD_NOTIFICATIONS_BRAND_LOGO_ALT", "Branding delle email: testo alternativo del logo (vuoto = valore neutro)", optional=True),
    q("ZAMMAD_NOTIFICATIONS_LOGO_PATH", "Branding delle email: percorso del logo PNG nel container (vuoto = logo incorporato; vedi la guida)", optional=True),
    q("ZAMMAD_NOTIFICATIONS_ENABLED", "Attivare le email delle Query e delle news? (true | false)", default="true", check=lambda x: x in ("true", "false")),
    q("ZAMMAD_NOTIFICATIONS_REMINDER_INTERVAL", "Sollecito delle Query ad alta priorita': dopo quanto tempo di fermo (es. 3d)", default="3d"),
    q("ZAMMAD_NOTIFICATIONS_REPORT_CRON", "Report settimanale: cron Quarkus (default lunedi' 08:00)", default="0 0 8 ? * MON"),
    q("ZAMMAD_NOTIFICATIONS_EXCLUDE_EMAILS", "Indirizzi che non devono mai ricevere email (separati da virgola)", optional=True),
    q("ZAMMAD_TIMEZONE", "Fuso orario di Zammad (es. Europe/Rome; vuoto = non si imposta). Il report parte oggi sempre nel fuso Europe/Rome", optional=True),
    q("RELEASE_VERSION", "Versione (tag) dei microservizi da installare (la stessa per tutti; si puo' correggere nel .env)", section="VERSIONI"),
    q("ZAMMAD_URL", "URL di Zammad raggiungibile da questa macchina per la configurazione (es. http://localhost:8080 o https://ticket.example.org)",
      default=lambda v: f"https://{v['ZAMMAD_SERVER_NAME']}" if v.get("ZAMMAD_SERVER_NAME") else None, section="INSTALLAZIONE"),
    q("START_ZAMMAD_STACK", "Avviare anche lo stack Zammad (zammad-ticketing/)? (si | no)", default="si", check=lambda x: x in ("si", "no")),
    q("WITH_AUDIT", "Attivare le fasi dell'audit trail (store audit dedicato)? (si | no)", default="no", check=lambda x: x in ("si", "no")),
    q("WITH_OPS", "Installare cron Loki e sistema di backup (richiede sudo)? (si | no)", default="no", check=lambda x: x in ("si", "no")),
    q("WITH_DEMO_JLI", "Caricare il Patient Journey J-LI di esempio (contenuto reale di uno studio, solo demo)? (si | no)", default="no",
      check=lambda x: x in ("si", "no")),
]
QUESTION_KEYS = [x["key"] for x in QUESTIONS]
# Valori che NON vanno nel .env (servono solo alla procedura): vanno nello stato (non segreti)
STATE_ONLY = {"KEYCLOAK_PUBLIC_URL", "RELEASE_VERSION", "ZAMMAD_URL", "START_ZAMMAD_STACK", "WITH_AUDIT", "WITH_OPS", "WITH_DEMO_JLI"}

GENERATED_SECRETS = {  # chiave -> numero di byte esadecimali
    "KEYCLOAK_ADMIN_PASSWORD": 18, "KEYCLOAK_CLIENT_SECRET": 24, "POSTGRES_KEYCLOAK_PASSWORD": 18, "HAPI_DB_PASSWORD": 18,
    "HAPI_AUDIT_DB_PASSWORD": 18, "REDIS_PASSWORD": 18, "JWT_SECRET": 32, "ZAMMAD_CLOSURE_HMAC_SECRET": 32, "PWA_SECRET_KEY": 32,
    "GF_SECURITY_ADMIN_PASSWORD": 18, "ZAMMAD_NOTIFICATIONS_WEBHOOK_SECRET": 24,
}
FIXED = {  # valori neutri non legati a un cliente (nomi tecnici di database, realm e client del prodotto)
    "POSTGRES_KEYCLOAK_DB": "keycloak", "POSTGRES_KEYCLOAK_USER": "keycloak", "HAPI_DB_NAME": "hapi", "HAPI_DB_USER": "hapi",
    "HAPI_AUDIT_DB_NAME": "hapiaudit", "HAPI_AUDIT_DB_USER": "hapiaudit", "KEYCLOAK_CLIENT_ID": "irccs", "KEYCLOAK_REALM": "pascale",
    "ZAMMAD_BASE_URL": "http://irccs-zammad-nginx:8080/api/v1/", "ZAMMAD_INTERVAL_POLLING": "10m",
}
SECRET_KEYS_FOR_DISPLAY = set(GENERATED_SECRETS) | {"SMTP_PASSWORD", "IMAP_PASSWORD", "ZAMMAD_TOKEN_SERVICE", "ADMIN_TEMP_PASSWORD"}


def log(msg=""):
    print(msg, flush=True)


def step(n, title):
    log(f"\n\033[1m== Fase {n}/8: {title}\033[0m")


def die(msg, code=1):
    log(f"\033[31mERRORE:\033[0m {msg}")
    sys.exit(code)


# ---------------------------------------------------------------------------------------------------------------------------
def parse_env_file(path):
    out = {}
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8"):
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[k.strip()] = v
    return out


def load_state():
    if os.path.isfile(STATE_FILE):
        try:
            return json.load(open(STATE_FILE, encoding="utf-8"))
        except ValueError:
            return {}
    return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)
    os.chmod(STATE_FILE, stat.S_IRUSR | stat.S_IWUSR)


def http_code(url, timeout=5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def http_json(url, data=None, headers=None, method=None, timeout=15):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def wait_for(label, url, accepted=(200,), minutes=10):
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        if http_code(url) in accepted:
            log(f"   {label}: pronto")
            return True
        time.sleep(5)
    log(f"   {label}: non risponde dopo {minutes} minuti ({url})")
    return False


def run(cmd, env=None, dry=False, check=True):
    printable = " ".join(cmd)
    log(f"   \033[36m$\033[0m {printable}")
    if dry:
        return 0
    r = subprocess.run(cmd, cwd=ROOT, env=env)
    if check and r.returncode != 0:
        die(f"comando fallito (exit {r.returncode}): {printable}")
    return r.returncode


def confirm(text, assume_yes, dry):
    if assume_yes or dry:
        return True
    return input(f"   {text} [s/N] ").strip().lower() in ("s", "si", "y", "yes")


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 1: prerequisiti
# ---------------------------------------------------------------------------------------------------------------------------
def phase1(ctx):
    step(1, PHASES[1])
    ok = True
    for tool in ("docker", "python3"):
        found = shutil.which(tool)
        log(f"   {'ok ' if found else 'MANCA'} {tool}")
        ok = ok and bool(found)
    r = subprocess.run(["docker", "compose", "version"], capture_output=True) if shutil.which("docker") else None
    compose_ok = bool(r and r.returncode == 0)
    log(f"   {'ok ' if compose_ok else 'MANCA'} docker compose (plugin v2)")
    ok = ok and compose_ok
    if shutil.which("docker"):
        daemon = subprocess.run(["docker", "info"], capture_output=True).returncode == 0
        log(f"   {'ok ' if daemon else 'MANCA'} demone Docker raggiungibile (utente nel gruppo docker?)")
        ok = ok and daemon
    free_gb = shutil.disk_usage(ROOT).free / 1e9
    log(f"   {'ok ' if free_gb >= 20 else 'ATTENZIONE'} spazio libero {free_gb:.0f} GB (consigliati almeno 20 GB)")
    for port in (80, 443, 9445, 8080):
        with socket.socket() as s:
            s.settimeout(0.3)
            busy = s.connect_ex(("127.0.0.1", port)) == 0
        if busy:
            log(f"   ATTENZIONE porta {port} gia' in uso su questa macchina (conflitto con lo stack?)")
    if not os.path.isfile(ENV_EXAMPLE):
        die(".env_example non trovato: lancia lo script dalla radice di irccs-docker")
    if not ok:
        die("prerequisiti mancanti")


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 2: raccolta dati
# ---------------------------------------------------------------------------------------------------------------------------
def ask(question, values, interactive):
    key = question["key"]
    default = question["default"](values) if callable(question["default"]) else question["default"]
    while True:
        if question["secret"]:
            raw = getpass(f"   {question['text']}: ")
        else:
            suffix = f" [{default}]" if default else (" (facoltativo)" if question["optional"] else "")
            raw = input(f"   {question['text']}{suffix}: ")
        value = raw.strip() or (default or "")
        if not value and question["optional"]:
            return ""
        if value and question["check"](value):
            return value
        if not value and not question["optional"]:
            log("      valore obbligatorio")
        else:
            log("      valore non valido")


def fill_defaults(values):
    """Applica i valori predefiniti (neutri, mai di un cliente) alle domande non risposte; restituisce le obbligatorie ancora mancanti."""
    missing = []
    for qu in QUESTIONS:
        key = qu["key"]
        if key not in values or values[key] == "":
            default = qu["default"](values) if callable(qu["default"]) else qu["default"]
            if default:
                values[key] = default
            elif not qu["optional"]:
                missing.append(key)
    return missing


def phase2(ctx):
    step(2, PHASES[2])
    values = dict(ctx["existing_env"])          # in ripresa si riparte dai valori gia' scritti
    values.update(ctx["state"].get("values", {}))
    if ctx["from_file"]:
        file_values = parse_env_file(ctx["from_file"])
        unknown = sorted(k for k in file_values if k not in QUESTION_KEYS and k not in ctx["env_example_keys"])
        if unknown:
            log(f"   ATTENZIONE: chiavi del file non riconosciute (ignorate): {', '.join(unknown)}")
        values.update({k: v for k, v in file_values.items() if v != ""})
        missing = fill_defaults(values)
        if missing:
            die("mancano valori obbligatori nel file cliente: " + ", ".join(missing))
        for qu in QUESTIONS:
            v = values.get(qu["key"], "")
            if v and not qu["check"](v):
                die(f"valore non valido per {qu['key']}")
        log(f"   {len(QUESTIONS)} dati letti da {ctx['from_file']} (nessun segreto mostrato)")
    else:
        log("   Rispondi alle domande: INVIO accetta il valore tra parentesi quadre; i segreti non si vedono mentre li scrivi.")
        section = ""
        for qu in QUESTIONS:
            if qu["section"] and qu["section"] != section:
                section = qu["section"]
                log(f"\n   --- {section}")
            if qu["key"] in values and values[qu["key"]] != "" and ctx["resume"]:
                continue
            values[qu["key"]] = ask(qu, values, True)
        log("\n   Lingue delle email: oggi sono sempre italiano + inglese insieme (il multilingua per persona non e' ancora disponibile).")
    ctx["values"] = values
    ctx["state"]["values"] = {k: v for k, v in values.items() if k in STATE_ONLY}
    # password temporanea del primo amministratore: generata ora, non salvata su disco
    if not ctx["state"].get("first_admin_created"):
        ctx["admin_temp_password"] = secrets.token_urlsafe(14)


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 3: scrittura del .env
# ---------------------------------------------------------------------------------------------------------------------------
def build_env(ctx):
    v = ctx["values"]
    host, zhost = v["IRCCS_SERVER_NAME"], v["ZAMMAD_SERVER_NAME"]
    kc = v.get("KEYCLOAK_PUBLIC_URL") or ctx["state"].get("values", {}).get("KEYCLOAK_PUBLIC_URL", "http://localhost:9445")
    version = v.get("RELEASE_VERSION") or ctx["state"].get("values", {}).get("RELEASE_VERSION", "")
    derived = {
        "ZAMMAD_FQDN": zhost, "VITE_APP_ZAMMAD_HOST": f"https://{zhost}", "APP_PUBLIC_BASE_URL": f"https://{host}",
        "IRCCS_API_BASE_URL": f"https://{host}", "IRCCS_ACTION_TOKEN_HOSTS": host, "KC_HOSTNAME": kc, "KC_HOSTNAME_URL": kc,
        "IRCCS_TOKEN_ISSUER": f"{kc}/realms/pascale", "OIDC_TOKEN_ISSUER": f"{kc}/realms/pascale", "PWA_CORS_ORIGINS": f"https://{host}",
        "ZAMMAD_ADMIN_EMAIL": v["ADMIN_EMAIL"], "GRAFANA_DOMAIN": host, "GRAFANA_ROOT_URL": f"https://{host}/grafana/",
        "GF_SMTP_HOST": f"{v['SMTP_HOST']}:{v.get('SMTP_PORT') or '587'}", "GF_SMTP_FROM": v["MAIL_FROM_ADDRESS"], "ALERT_EMAIL_TO": v["ADMIN_EMAIL"],
        "ZAMMAD_NOTIFICATIONS_START_FROM": ctx["state"].setdefault("start_from", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
    }
    versions = {k: version for k in ("IRCCS_CLINICAL_REASONING_VERSION", "IRCCS_AUTH_VERSION", "IRCCS_NOTIFICATION_VERSION",
                                     "IRCCS_PRACTITIONER_VERSION", "IRCCS_CENTRO_RICERCA_VERSION", "IRCCS_STUDIO_CLINICO_VERSION",
                                     "IRCCS_ANAGRAFICA_VERSION", "IRCCS_TAC_VERSION", "IRCCS_ZAMMAD_VERSION", "IRCCS_WEBPUSH_VERSION",
                                     "IRCCS_PATIENT_INTERVIEW_VERSION", "IRCCS_HTTPD_VERSION", "IRCCS_ANTORA_DOCS_VERSION", "IRCCS_PWA_VERSION")}
    existing = ctx["existing_env"]
    result_lines, generated, unresolved, emitted = [], [], [], set()
    for raw in ctx["env_example_raw"]:
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", raw)
        if not m:
            result_lines.append(raw)
            continue
        key, example_value = m.group(1), m.group(2)
        emitted.add(key)
        # priorita': valore gia' presente nel .env (ripresa) > risposta > derivato > segreto generato > fisso > esempio
        if ctx["resume"] and key in existing and existing[key] != "" and "CHANGE_ME" not in existing[key]:
            val = existing[key]
        elif key in v and v[key] != "" and key not in STATE_ONLY:
            val = v[key]
        elif key in derived:
            val = derived[key]
        elif key in versions and versions[key]:
            val = versions[key]
        elif key in GENERATED_SECRETS:
            val = secrets.token_hex(GENERATED_SECRETS[key])
            generated.append(key)
        elif key in FIXED:
            val = FIXED[key]
        else:
            val = example_value
        if "CHANGE_ME" in val:
            unresolved.append(key)
        result_lines.append(f"{key}={val}")
    # risposte che nell'esempio sono solo commentate (es. IMAP_USER): si aggiungono in coda
    extra = [(k, v[k]) for k in QUESTION_KEYS if k in v and v[k] != "" and k not in STATE_ONLY and k not in emitted]
    if extra:
        result_lines.append("")
        result_lines.append("# Valori aggiunti dalla procedura guidata")
        result_lines.extend(f"{k}={val}" for k, val in extra)
    ctx["generated"], ctx["unresolved"] = generated, unresolved
    return "\n".join(result_lines) + "\n"


def phase3(ctx):
    step(3, PHASES[3])
    text = build_env(ctx)
    keys = [ln.split("=", 1)[0] for ln in text.splitlines() if re.match(r"^[A-Z][A-Z0-9_]*=", ln)]
    log(f"   .env: {len(keys)} variabili; segreti generati: {len(ctx['generated'])} (non mostrati)")
    if ctx["unresolved"]:
        log("   Variabili rimaste a segnaposto CHANGE_ME_* (moduli opzionali: PWA, monitoraggio Grafana, VAPID...). Se usi quei moduli compilale a mano:")
        log("      " + ", ".join(ctx["unresolved"]))
    if ctx["dry"]:
        log("   [dry-run] .env non scritto")
        return
    if os.path.isfile(ENV_FILE):
        if not ctx["resume"] and not confirm("Esiste gia' un .env: lo sostituisco (copia di sicurezza in .env.bak-<data>)?", ctx["yes"], ctx["dry"]):
            die("interrotto: .env esistente non sostituito (usa --resume per riprendere un'installazione iniziata)")
        backup = f"{ENV_FILE}.bak-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        shutil.copy2(ENV_FILE, backup)
        os.chmod(backup, stat.S_IRUSR | stat.S_IWUSR)
        log(f"   .env esistente salvato come {os.path.basename(backup)} (permessi 600)")
    fd = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(ENV_FILE, stat.S_IRUSR | stat.S_IWUSR)
    ctx["existing_env"] = parse_env_file(ENV_FILE)
    log("   .env scritto (chmod 600, ignorato da git)")


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 4: file di configurazione generati
# ---------------------------------------------------------------------------------------------------------------------------
def phase4(ctx):
    step(4, PHASES[4])
    run(["bash", "setup/render-config.sh"], dry=ctx["dry"])


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 5: avvio dello stack
# ---------------------------------------------------------------------------------------------------------------------------
def phase5(ctx):
    step(5, PHASES[5])
    reg = ctx["existing_env"].get("IMAGE_REGISTRY") or ctx["values"].get("IMAGE_REGISTRY", "<registry>")
    log(f"   Se il registry richiede credenziali, fai prima il login: docker login {reg}")
    if not confirm("Scarico le immagini e avvio lo stack (docker compose up -d)?", ctx["yes"], ctx["dry"]):
        die("interrotto dall'utente")
    run(["docker", "compose", "pull"], dry=ctx["dry"])
    run(["docker", "compose", "up", "-d"], dry=ctx["dry"])
    if ctx["state"].get("values", {}).get("START_ZAMMAD_STACK", "si") == "si":
        run(["docker", "compose", "-f", "zammad-ticketing/docker-compose.yaml", "up", "-d"], dry=ctx["dry"])
    else:
        log("   Stack Zammad non avviato su tua scelta (la fase 40 verra' saltata se non indichi un Zammad).")


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 6: attesa servizi + token Zammad
# ---------------------------------------------------------------------------------------------------------------------------
def kc_local_url(ctx):
    return ctx["state"].get("values", {}).get("KEYCLOAK_PUBLIC_URL", "http://localhost:9445")


def phase6(ctx):
    step(6, PHASES[6])
    if ctx["dry"]:
        log("   [dry-run] attesa di Keycloak (http://localhost:9445), HAPI (http://localhost:8080/fhir) e Zammad")
        return
    ok = wait_for("Keycloak", "http://localhost:9445/realms/pascale/.well-known/openid-configuration", minutes=10)
    ok = wait_for("HAPI FHIR", "http://localhost:8080/fhir/metadata", minutes=10) and ok
    if not ok:
        die("alcuni servizi non rispondono: controlla `docker compose ps` e `docker compose logs <servizio>`")
    zurl = ctx["state"].get("values", {}).get("ZAMMAD_URL", "")
    if not zurl:
        return
    log(f"   Zammad: {zurl}")
    if not wait_for("Zammad", zurl.rstrip("/") + "/api/v1/getting_started", accepted=(200,), minutes=10):
        log("   Zammad non raggiungibile: la fase 40 verra' saltata. Verifica ZAMMAD_URL/DNS e rilancia con --from 6 quando risponde.")
        ctx["state"]["skip_zammad"] = True
        return
    if ctx["existing_env"].get("ZAMMAD_TOKEN_SERVICE"):
        log("   token di servizio di Zammad gia' presente nel .env")
        return
    log("""
   Passo MANUALE su Zammad (non automatizzabile): apri l'indirizzo sopra, completa la procedura iniziale (utente amministratore,
   nome dell'organizzazione) e crea un token API: Profilo -> Token di accesso -> Nuovo token, con i permessi admin.* e ticket.agent.
   Incolla qui il token (non si vede mentre scrivi).""")
    if ctx["from_file"] and ctx["values"].get("ZAMMAD_TOKEN_SERVICE"):
        token = ctx["values"]["ZAMMAD_TOKEN_SERVICE"]
    else:
        token = getpass("   Token API di Zammad (INVIO per saltare la configurazione di Zammad): ").strip()
    if not token:
        ctx["state"]["skip_zammad"] = True
        log("   Nessun token: la fase 40 (Zammad) verra' saltata; rilancia con --from 6 dopo averlo creato.")
        return
    set_env_value("ZAMMAD_TOKEN_SERVICE", token)
    ctx["existing_env"] = parse_env_file(ENV_FILE)
    run(["docker", "compose", "up", "-d", "--no-deps", "--force-recreate", "irccs-microservice-zammad"])


def set_env_value(key, value):
    lines = open(ENV_FILE, encoding="utf-8").read().splitlines()
    found = False
    for i, line in enumerate(lines):
        if re.match(rf"^{re.escape(key)}\s*=", line):
            lines[i] = f"{key}={value}"
            found = True
    if not found:
        lines.append(f"{key}={value}")
    fd = os.open(ENV_FILE, os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(ENV_FILE, stat.S_IRUSR | stat.S_IWUSR)


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 7: installazione
# ---------------------------------------------------------------------------------------------------------------------------
def phase7(ctx):
    step(7, PHASES[7])
    sv = ctx["state"].get("values", {})
    cmd = ["bash", "setup/install.sh", "--hapi-url", "http://localhost:8080/fhir", "--kc-url", "http://localhost:9445", "--yes"]
    if sv.get("ZAMMAD_URL") and not ctx["state"].get("skip_zammad"):
        cmd += ["--zammad-url", sv["ZAMMAD_URL"]]
    if sv.get("WITH_AUDIT") == "si":
        cmd.append("--with-audit")
    if sv.get("WITH_OPS") == "si":
        cmd.append("--with-ops")
    if sv.get("WITH_DEMO_JLI") == "si":
        cmd.append("--with-demo-jli")
    env = dict(os.environ)
    if ctx.get("admin_temp_password"):
        env["ADMIN_TEMP_PASSWORD"] = ctx["admin_temp_password"]       # solo ambiente del processo figlio, mai su disco
    if not confirm("Lancio setup/install.sh con queste opzioni?", ctx["yes"], ctx["dry"]):
        die("interrotto dall'utente")
    run(cmd, env=env, dry=ctx["dry"])
    if not ctx["dry"] and ctx.get("admin_temp_password"):
        ctx["state"]["first_admin_created"] = True


# ---------------------------------------------------------------------------------------------------------------------------
# Fase 8: verifica e riepilogo
# ---------------------------------------------------------------------------------------------------------------------------
def count(url):
    try:
        return http_json(url).get("total", 0)
    except Exception:
        return -1


def keycloak_admin_has_user(email, env):
    try:
        body = ("grant_type=password&client_id=admin-cli&username=" + urllib.request.quote(env["KEYCLOAK_ADMIN"], safe="") +
                "&password=" + urllib.request.quote(env["KEYCLOAK_ADMIN_PASSWORD"], safe="")).encode()
        tok = http_json("http://localhost:9445/realms/master/protocol/openid-connect/token", data=body,
                        headers={"Content-Type": "application/x-www-form-urlencoded"})["access_token"]
        users = http_json("http://localhost:9445/admin/realms/pascale/users?exact=true&email=" + urllib.request.quote(email, safe=""),
                          headers={"Authorization": "Bearer " + tok})
        return len(users) > 0
    except Exception:
        return None


def phase8(ctx):
    step(8, PHASES[8])
    if ctx["dry"]:
        log("   [dry-run] verifiche: SearchParameter su HAPI, tipi di consenso, primo amministratore in Keycloak, Zammad (verify_zammad.sh)")
    else:
        env = ctx["existing_env"]
        checks = [("SearchParameter su HAPI (>= 100)", count("http://localhost:8080/fhir/SearchParameter?_summary=count") >= 100),
                  ("tipi di consenso (CodeSystem urn:irccs:consent-type)",
                   count("http://localhost:8080/fhir/CodeSystem?url=urn:irccs:consent-type&_summary=count") >= 1)]
        has_admin = keycloak_admin_has_user(ctx["values"].get("ADMIN_EMAIL", env.get("ADMIN_EMAIL", "")), env)
        checks.append(("primo amministratore presente in Keycloak", has_admin if has_admin is not None else False))
        failed = 0
        for label, good in checks:
            log(f"   {'ok ' if good else 'KO '} {label}")
            failed += 0 if good else 1
        token = env.get("ZAMMAD_TOKEN_SERVICE")
        zurl = ctx["state"].get("values", {}).get("ZAMMAD_URL")
        if token and zurl and not ctx["state"].get("skip_zammad"):
            e = dict(os.environ)
            e["ZAMMAD_TOKEN"] = token
            subprocess.run(["bash", "setup/40-zammad/verify_zammad.sh", zurl], cwd=ROOT, env=e)
        if failed:
            log("\n   Alcune verifiche sono fallite: rileggi l'output della fase 7 e rilancia con --from 7.")
    log("""
   ===== Riepilogo =====""")
    if ctx.get("admin_temp_password") and not ctx["dry"]:
        log(f"   Primo accesso: utente {ctx['values'].get('ADMIN_EMAIL')}")
        log(f"   Password TEMPORANEA (mostrata UNA sola volta, il cambio e' obbligatorio al primo accesso): {ctx['admin_temp_password']}")
    log("""   Passi manuali rimasti (dettagli in docs/modules/ROOT/pages/guida-nuovo-cliente.adoc):
     - copiare KEYCLOAK_CLIENT_SECRET del .env nel client 'irccs' di Keycloak (Clients -> irccs -> Credentials)
     - certificati TLS e DNS dei domini del cliente; lingua/tema di Keycloak
     - assegnare ai gruppi i ruoli (internal:confirm:crf, internal:close:ticket, ...) e creare organizzazioni e centri
     - dopo il primo sync dei gruppi: ./setup/install.sh --only 40 --zammad-url <URL> per assegnare il mittente ai gruppi nuovi
     - se non hai una casella IMAP per il mittente: creare il canale email dall'interfaccia di Zammad (Admin -> Canali -> Email)
     - eventuale logo personalizzato delle email e variabili CHANGE_ME_* dei moduli opzionali""")


PHASE_FUNCS = {1: phase1, 2: phase2, 3: phase3, 4: phase4, 5: phase5, 6: phase6, 7: phase7, 8: phase8}


def main():
    ap = argparse.ArgumentParser(description="Procedura guidata per un nuovo cliente")
    ap.add_argument("--from-file", dest="from_file")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--from", dest="from_phase", type=int)
    ap.add_argument("--only", type=int)
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()

    os.chdir(ROOT)
    raw = open(ENV_EXAMPLE, encoding="utf-8").read().splitlines()
    state = load_state()
    ctx = {"dry": args.dry_run, "yes": args.yes, "resume": args.resume, "from_file": args.from_file, "state": state,
           "existing_env": {},
           "env_example_raw": raw, "env_example_lines": [], "values": {},
           "env_example_keys": {m.group(1) for ln in raw for m in [re.match(r"^#?\s*([A-Z][A-Z0-9_]*)=", ln)] if m}}
    if args.from_file and not os.path.isfile(args.from_file):
        die(f"file cliente non trovato: {args.from_file}")
    done = set(state.get("done", []))
    # il .env esistente si usa SOLO per riprendere (--resume) o per le fasi successive alla 2: una nuova installazione non eredita valori vecchi
    first = args.only or args.from_phase or 1
    if args.resume or first > 2:
        ctx["existing_env"] = parse_env_file(ENV_FILE)
    if args.only:
        phases = [args.only]
    else:
        start = args.from_phase or 1
        phases = [p for p in range(start, 9) if not (args.resume and p in done)]
    if args.dry_run:
        log("\033[33mDRY-RUN: nessun file scritto, nessun container avviato.\033[0m")
    # le fasi 3+ hanno bisogno dei valori raccolti: in ripresa si ricostruiscono da .env e stato
    if phases and min(phases) > 2:
        ctx["values"] = dict(ctx["existing_env"])
        ctx["values"].update(state.get("values", {}))
        if args.from_file:
            ctx["values"].update({k: v for k, v in parse_env_file(args.from_file).items() if v != ""})
            fill_defaults(ctx["values"])
            ctx["state"]["values"] = {k: v for k, v in ctx["values"].items() if k in STATE_ONLY}
    for p in phases:
        PHASE_FUNCS[p](ctx)
        if not args.dry_run:
            state.setdefault("done", [])
            if p not in state["done"]:
                state["done"].append(p)
            save_state(state)
    log("\nFatto." if not args.dry_run else "\nDry-run completato.")


if __name__ == "__main__":
    main()
