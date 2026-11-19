#!/usr/bin/env bash
# Controlli (sola lettura) sull'integrazione Zammad dopo l'installazione: raggiungibilità e token, attributi,
# ricerca a condizioni dei ticket (serve al blocco "Conferma CRF"), stati, configurazione del microservizio.
#
# Uso:   ZAMMAD_TOKEN=<token> ./setup/40-zammad/verify_zammad.sh <ZAMMAD_URL>
# Variabile facoltativa: ZAMMAD_MS_CONTAINER (default: primo container che contiene "microservice-zammad" o "irccs-zammad").
set -euo pipefail

[ $# -ge 1 ] && [ -n "${ZAMMAD_TOKEN:-}" ] || { echo "Uso: ZAMMAD_TOKEN=<token> $0 <ZAMMAD_URL>"; exit 1; }
URL="${1%/}"
OK=0; WARN=0
ok()   { printf '  \033[32mOK\033[0m   %s\n' "$*"; OK=$((OK+1)); }
warn() { printf '  \033[33mATT\033[0m  %s\n' "$*"; WARN=$((WARN+1)); }
api()  { curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $ZAMMAD_TOKEN" "$@"; }

code="$(api "$URL/api/v1/users/me" || true)"
[ "$code" = "200" ] && ok "Zammad raggiungibile e token valido" || { warn "GET /users/me ha risposto $code (URL o token errati?)"; exit 1; }

attrs="$(curl -sf -H "Authorization: Bearer $ZAMMAD_TOKEN" "$URL/api/v1/object_manager_attributes" | python3 -I -c 'import sys,json;print(" ".join(a["name"] for a in json.load(sys.stdin) if a.get("object")=="Ticket"))' || true)"
for a in crf crfscope studyid targetgroups; do
  case " $attrs " in *" $a "*) ok "attributo Ticket.$a presente" ;; *) warn "attributo Ticket.$a mancante (lancia 40-zammad/install_zammad_attributes.sh)" ;; esac
done

code="$(api -X POST -H 'Content-Type: application/json' "$URL/api/v1/tickets/search?per_page=1" -d '{"condition":{"ticket.patient":{"operator":"is","value":"0"}}}' || true)"
[ "$code" = "200" ] && ok "ricerca ticket a condizioni: 200" || warn "ricerca a condizioni: $code (il blocco non potrà leggere i ticket)"

states="$(curl -sf -H "Authorization: Bearer $ZAMMAD_TOKEN" "$URL/api/v1/ticket_states" | python3 -I -c 'import sys,json;print(" ".join("%s=%s" % (s["id"], s["name"]) for s in json.load(sys.stdin)))' || true)"
[ -n "$states" ] && echo "  stati: $states  (uno stato personalizzato con tipo non riconosciuto BLOCCA la conferma)" || warn "elenco stati non leggibile"

hooks="$(curl -sf -H "Authorization: Bearer $ZAMMAD_TOKEN" "$URL/api/v1/webhooks" | python3 -I -c 'import sys,json;print(sum(1 for w in json.load(sys.stdin) if w.get("name","").startswith("IRCCS")))' || echo 0)"
[ "${hooks:-0}" -ge 1 ] && ok "webhook IRCCS presente (email)" || warn "webhook IRCCS assente (lancia 40-zammad/install_zammad_email_webhook.sh)"

# posta in uscita (solo lettura): canale delle notifiche, canale email del mittente, indirizzo sui gruppi
mail="$(curl -sf -H "Authorization: Bearer $ZAMMAD_TOKEN" "$URL/api/v1/channels_email" | python3 -I -c '
import sys, json
d = json.load(sys.stdin).get("assets", {})
ch = d.get("Channel", {}).values()
notif = [c for c in ch if c.get("area") == "Email::Notification" and c.get("active")]
acct = [c for c in ch if c.get("area") == "Email::Account" and c.get("active")]
addr = d.get("EmailAddress", {}).values()
linked = [a for a in addr if a.get("active") and a.get("channel_id")]
print(len(notif), sum(1 for c in notif if c.get("status_out") == "ok"), len(acct), sum(1 for c in acct if c.get("status_out") == "ok"), len(linked))' || true)"
set -- $mail
if [ $# -eq 5 ]; then
  [ "$1" -ge 1 ] && [ "$2" -ge 1 ] && ok "canale delle notifiche attivo e senza errori" || warn "canale delle notifiche assente o in errore (configure_zammad_mail.sh)"
  [ "$3" -ge 1 ] && [ "$4" -ge 1 ] && ok "canale email del mittente attivo e senza errori" || warn "canale email del mittente assente o in errore: gli articoli email non partono (configure_zammad_mail.sh)"
  [ "$5" -ge 1 ] && ok "indirizzo mittente collegato a un canale" || warn "nessun indirizzo mittente collegato a un canale"
else
  warn "stato della posta in uscita non leggibile"
fi
nogroup="$(curl -sf -H "Authorization: Bearer $ZAMMAD_TOKEN" "$URL/api/v1/groups" | python3 -I -c '
import sys, json
print(sum(1 for g in json.load(sys.stdin) if g.get("active") and not g.get("email_address_id")))' || echo "?")"
[ "$nogroup" = "0" ] && ok "tutti i gruppi attivi hanno l'indirizzo mittente" || warn "gruppi attivi senza indirizzo mittente: $nogroup (rilancia configure_zammad_mail.sh dopo il sync dei gruppi)"
sender="$(curl -sf -H "Authorization: Bearer $ZAMMAD_TOKEN" "$URL/api/v1/settings" | python3 -I -c '
import sys, json
print(next((1 for s in json.load(sys.stdin) if s.get("name") == "notification_sender" and (s.get("state_current") or {}).get("value")), 0))' || echo 0)"
[ "$sender" = "1" ] && ok "notification_sender impostato" || warn "notification_sender vuoto"

if command -v docker >/dev/null 2>&1; then
  C="${ZAMMAD_MS_CONTAINER:-$(docker ps --format '{{.Names}}' | grep -i 'microservice-zammad\|irccs-zammad' | head -1 || true)}"
  if [ -n "$C" ]; then
    echo "  container: $C   immagine: $(docker inspect -f '{{.Config.Image}}' "$C")"
    envof() { docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$C" | sed -n "s/^$1=//p" | head -1; }
    [ -n "$(envof ZAMMAD_BASE_URL)" ] && ok "ZAMMAD_BASE_URL impostato" || warn "ZAMMAD_BASE_URL non impostato"
    if [ -n "$(envof ZAMMAD_TOKEN_SERVICE)" ] || [ -n "$(envof ZAMMAD_TOKEN)" ]; then ok "token del servizio impostato"; else warn "token del servizio mancante (ZAMMAD_TOKEN_SERVICE)"; fi
    [ "$(envof ZAMMAD_NOTIFICATIONS_ENABLED)" = "true" ] && ok "email del microservizio abilitate" || warn "email del microservizio spente (ZAMMAD_NOTIFICATIONS_ENABLED)"
  else
    warn "container del microservizio non trovato (ZAMMAD_MS_CONTAINER)"
  fi
fi
printf '\nRiepilogo: %s controlli OK, %s avvisi.\n' "$OK" "$WARN"
