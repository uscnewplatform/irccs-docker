#!/usr/bin/env bash
# Genera dai modelli (*.tmpl) i file di configurazione che contengono valori legati al cliente (domini, certificati, indirizzi,
# parametri del dashboard). NON esistono valori predefiniti del cliente: le variabili vengono dal .env (o dall'ambiente) e, se ne manca
# una necessaria, lo script si ferma con l'elenco di quelle mancanti. I file generati NON sono versionati (sono in .gitignore): vanno
# generati in ogni installazione, prima di `docker compose up` (lo fa setup/new-customer.sh).
#
# Uso (dalla radice di irccs-docker):
#   ./setup/render-config.sh              genera i file (sovrascrive i generati)
#   ./setup/render-config.sh --check      non scrive: esce con 1 se un file generato presente differisce dal modello renderizzato
#   ./setup/render-config.sh --list       elenca modelli, file di uscita, variabili obbligatorie e facoltative
#
# Modelli: ogni X.tmpl produce X. Sintassi: ${NOME} (obbligatoria) oppure ${NOME:-valore} (facoltativa: se manca vale `valore`, che qui
# e' sempre neutro, mai un valore di un cliente). Si sostituiscono SOLO le variabili dell'elenco VARS (le altre, come $remote_addr di nginx
# o ${...} di JavaScript, restano com'e').
# Quali modelli si generano:
#   - httpd-config/config-prod.js (config del dashboard): SEMPRE, serve al compose (bind mount): VITE_APP_ZAMMAD_HOST e' obbligatoria.
#   - host-maintenance/*.conf e nginx-config/*/default: solo se imposti la loro variabile "di attivazione" (PLATFORM_HOST, LAB_HOST,
#     EDGE_PLATFORM_HOST, EDGE_KEYCLOAK_HOST); se la imposti, le altre variabili del modello diventano obbligatorie.
# Il lettore del .env e' semplice (KEY=valore, commenti con #, virgolette facoltative): non espande ${...} come fa docker compose.
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &>/dev/null && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
MODE="write"
case "${1:-}" in --check) MODE="check" ;; --list) MODE="list" ;; "") ;; *) echo "Uso: $0 [--check|--list]" >&2; exit 2 ;; esac
export ROOT MODE

exec python3 -I - <<'PY'
import os, re, sys, glob

ROOT, MODE = os.environ["ROOT"], os.environ["MODE"]
VARS = ["VITE_APP_ZAMMAD_HOST", "VITE_APP_ZAMMAD_POLL_INTERVAL_SECONDS", "VITE_APP_ZAMMAD_TICKET_ANNUNCE_STATE_ID",
        "VITE_APP_ZAMMAD_FALLBACK_GROUP_ID", "VITE_SCAN_SESSION_SCANNER_USER_ID", "VITE_API_FARO_COLLECTOR_API", "VITE_API_FARO_API_KEY",
        "PLATFORM_HOST", "ZAMMAD_SERVER_NAME", "TLS_CERT_FULLCHAIN", "TLS_CERT_KEY", "LAB_HOST",
        "EDGE_PLATFORM_HOST", "EDGE_KEYCLOAK_HOST", "EDGE_UPSTREAM_IP"]
SHARED = {"ZAMMAD_SERVER_NAME", "EDGE_UPSTREAM_IP"}          # condivise con altri file: non attivano da sole un modello
ALWAYS = {"httpd-config/config-prod.js"}                      # sempre generati (bind mount del compose)

def load_env(path):
    out = {}
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out[k] = v
    return out

env = load_env(os.path.join(ROOT, ".env"))
env.update({k: v for k, v in os.environ.items() if k in VARS})   # l'ambiente prevale sul .env
pattern = re.compile(r"\$\{(" + "|".join(VARS) + r")(?::-([^}]*))?\}")

def analyse(text):
    required, optional = set(), set()
    for m in pattern.finditer(text):
        (optional if m.group(2) is not None else required).add(m.group(1))
    return required, optional

def value(name):
    v = env.get(name)
    return v if v not in (None, "") else None

templates = sorted(t for t in glob.glob(os.path.join(ROOT, "**", "*.tmpl"), recursive=True) if "/node_modules/" not in t and "/.git/" not in t)
rc, errors = 0, []
for t in templates:
    out, rel = t[:-5], os.path.relpath(t[:-5], ROOT)
    text = open(t, encoding="utf-8").read()
    required, optional = analyse(text)
    if MODE == "list":
        print(f"{os.path.relpath(t, ROOT)} -> {rel}\n    obbligatorie: {', '.join(sorted(required)) or '-'}\n    facoltative : {', '.join(sorted(optional)) or '-'}")
        continue
    activators = required - SHARED
    if rel not in ALWAYS and not any(value(v) for v in activators):
        print(f"saltato : {rel} (nessuna di {', '.join(sorted(activators))} impostata: modello non usato)")
        continue
    missing = sorted(v for v in required if value(v) is None)
    if missing:
        errors.append(f"{rel}: mancano {', '.join(missing)}")
        continue
    result = pattern.sub(lambda m: value(m.group(1)) if value(m.group(1)) is not None else (m.group(2) or ""), text)
    current = open(out, encoding="utf-8").read() if os.path.isfile(out) else None
    if MODE == "check":
        if current is None:
            print(f"assente : {rel}")
        elif current != result:
            print(f"DIVERSO : {rel}"); rc = 1
        else:
            print(f"ok      : {rel}")
    else:
        if current != result:
            open(out, "w", encoding="utf-8").write(result); print(f"scritto : {rel}")
        else:
            print(f"uguale  : {rel}")
if errors:
    print("ERRORE: variabili obbligatorie mancanti (impostale nel .env, vedi .env_example):", file=sys.stderr)
    for e in errors:
        print("  - " + e, file=sys.stderr)
    sys.exit(2)
sys.exit(rc)
PY
