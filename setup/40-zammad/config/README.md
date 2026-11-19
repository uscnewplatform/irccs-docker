# Configurazione Zammad salvata (modello generico)

Fotografia, ripulita, di ciò che in Zammad **non** è un valore di fabbrica e che un cliente nuovo deve ritrovarsi.
Esportata in sola lettura dall'istanza di produzione il 2026-11-12 (Zammad 7.2.2). Nei file non ci sono segreti
(`signature_token`, token, password, client secret), indirizzi email, host del cliente né id numerici specifici dell'istanza:
dove serve c'è un segnaposto `<...>` o un nome.

## Come si applica

```bash
# 1. stato «annuncio», trigger, impostazioni (senza --apply elenca soltanto)
ZAMMAD_TOKEN=<token admin> ZAMMAD_TIMEZONE=Europe/Rome ./setup/40-zammad/apply_zammad_config.sh https://<zammad> --apply \
  [--disable-low-priority] [--no-takeover-trigger] [--no-settings]
# 2. posta in uscita: mittente, canale SMTP, canale email con casella IMAP, assegnazione ai gruppi
ZAMMAD_TOKEN=<token admin> MAIL_FROM_ADDRESS=noreply@cliente.example MAIL_FROM_NAME="Nome cliente" \
  SMTP_HOST=smtp.cliente.example SMTP_PORT=587 SMTP_USER=... SMTP_PASSWORD=... SMTP_SECURITY=starttls \
  IMAP_HOST=imap.cliente.example IMAP_USER=... IMAP_PASSWORD=... \
  ./setup/40-zammad/configure_zammad_mail.sh https://<zammad> --apply [--skip-verify]
```

Sono la fase 40 di `setup/install.sh` (`--zammad-url`). Idempotenti. `configure_zammad_mail.sh` va **rilanciato** dopo che il microservizio Zammad
ha creato i gruppi dei centri nuovi: assegna l'indirizzo mittente ai gruppi che ne sono ancora privi. `apply_zammad_config.sh`, se ha
`MAIL_FROM_ADDRESS` nell'ambiente, lo chiama da solo (`EMAIL_FROM`/`EMAIL_FROM_NAME` valgono come nomi storici di `MAIL_FROM_*`).

## Cosa c'è, e da chi è coperto

| File | Contenuto | Applicato da |
|---|---|---|
| (attributi) | `Ticket.crf`, `crfscope`, `studyid`, `targetgroups`… `User/Organization/Group.keycloak_ref`, `Group.organization` | `install_zammad_attributes.sh` |
| (webhook, trigger, job) | webhook «IRCCS Query - email», trigger «IRCCS Query - email (priorità alta)» e «IRCCS News - email», job «IRCCS Query - sollecito (ogni ora)» | `install_zammad_email_webhook.sh` |
| (trigger nativi) | trigger e job nativi che mandavano email, sia i nomi di fabbrica di Zammad sia quelli rinominati in produzione | `disable_zammad_native_emails.sh` |
| `ticket-states.json` | stato **«annuncio»** (news di studio), tipo *pending action*, prossimo stato *closed* | `apply_zammad_config.sh` |
| `triggers.json` | trigger **«Ticket - presa in carico alla risposta»** (new / pending reminder → open alla prima risposta di chi non ha aperto); facoltativo (`--no-takeover-trigger`) | `apply_zammad_config.sh` |
| `settings.json` (`applica`) | `ticket_define_email_from=SystemAddressName`, `user_create_account=false`; il fuso orario solo con `ZAMMAD_TIMEZONE` (nessun valore predefinito); saltabili con `--no-settings` | `apply_zammad_config.sh` |
| `email.json` | struttura della posta in uscita: `notification_sender`, canale SMTP delle notifiche (`Email::Notification`), canale email del mittente con casella IMAP (`Email::Account`), indirizzo mittente su tutti i gruppi | `configure_zammad_mail.sh` |
| `ticket-priorities.json` | solo normale e alta; «1 low» da disattivare | `apply_zammad_config.sh --disable-low-priority` (facoltativa) |

## Cosa resta manuale

* **Posta in uscita**: ora la configura `configure_zammad_mail.sh` con i valori e le credenziali del cliente (solo da ambiente). Limiti di
  Zammad non aggirabili via API: la prova del relay SMTP e' reale (manda una email di prova a un indirizzo esterno) e il canale email del
  mittente richiede una **casella IMAP in ingresso** da cui rileggere l'email di verifica; senza `IMAP_HOST` o con `--skip-verify` il canale si
  crea da interfaccia (Admin -> Canali -> Email). Senza canale e senza indirizzo sui gruppi Zammad rifiuta/scarta l'invio e le email delle
  Query e delle news non partono.
* **Login SSO con Keycloak** (`settings.json` → `sso`): richiede client id e secret del client Keycloak dedicato.
* `fqdn`, `http_type`, `organization` (nome dell'organizzazione): specifici dell'installazione.
* Variabile della dashboard `VITE_APP_ZAMMAD_TICKET_ANNUNCE_STATE_ID`: deve coincidere con l'id dello stato «annuncio» creato (`apply_zammad_config.sh` lo stampa; negli ambienti storici era 7).

## Cosa NON c'è perché è di fabbrica o a runtime

Ruoli (Admin, Agent, Customer), panoramiche, macro «Close & Tag as Spam», modelli di testo, calendario, SLA (nessuna) sono quelli
predefiniti di Zammad, non personalizzati. I **gruppi** li crea il microservizio Zammad (sync da Keycloak, con `keycloak_ref` e
`organization`); gli **utenti** pure; i **tag** (`mail-apertura`, `news-mail-apertura`, `mail-ultimo-invio-…`) li scrive il microservizio sui ticket.

## Confronto produzione-script (2026-11-12)

* Webhook, trigger «priorità alta» e «News», job di sollecito: **identici** agli script (stesse condizioni e azioni).
* Trigger nativi e job nativi: disattivi come previsto. In produzione i trigger di fabbrica sono stati rinominati («Ticket - …»): `disable_zammad_native_emails.sh`
  ora spegne anche i nomi di fabbrica di un Zammad nuovo («auto reply (on new tickets)», «auto reply (on follow-up of tickets)», «customer notification (on owner change)»).
* Lo stato «annuncio» (in staging «annuncio studio») e il trigger «presa in carico alla risposta» erano fuori da ogni script: ora sono qui.
* «1 low» è **ancora attiva** in produzione (la piattaforma usa solo due priorità).
* Nota «creato da Claude 2026-10-27» sull'indirizzo mittente di produzione: non riportata.
