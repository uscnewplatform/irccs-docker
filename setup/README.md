# setup/ — installare e gestire un ambiente

Gli script sono raggruppati per **quando servono**, non per tipo di file.

```
setup/
  new-customer.sh     ← PROCEDURA GUIDATA per un cliente nuovo (chiede i dati, scrive il .env, avvia, installa, verifica)
  install.sh          ← le fasi automatiche 10..60 in ordine (le lancia il wizard; si puo' usare anche da solo)
  render-config.sh    ← genera i file di configurazione dai modelli *.tmpl con i valori del .env
  10-keycloak/        ruoli e autorizzazioni che il realm-export non contiene
  20-fhir/            SearchParameter e tipi di consenso (Patient Journey J-LI di esempio: opzionale, --with-demo-jli)
  30-terminologie/    librerie CRF e farmaci AIFA (i dati stanno in ../data-import/)
  40-zammad/          attributi, canale email, webhook/trigger delle email, spegnimento email native, configurazione salvata (config/), verifica
  50-audit/           audit trail: partizione, SearchParameter, immodificabilità, pgaudit   (opzionale)
  60-monitoraggio/    cron di archiviazione Loki                                            (opzionale)
  ops/                esercizio quotidiano: controllo integrità audit, snapshot Loki, validazioni
  dev/                solo sviluppo e CI: prove E2E dei ticket, controlli sul compose CI
```

Fuori da `setup/`: `backup/` (sistema di backup e restore, ha il suo `scripts/install.sh`), `host-maintenance/`
(modalità manutenzione), `data-import/` (dati e import delle terminologie), `keycloak-config/` (realm-export e provider).

## Cliente nuovo, da zero

Guida completa: `docs/modules/ROOT/pages/guida-nuovo-cliente.adoc` (checklist dei dati, procedura guidata e manuale, notifiche, passi manuali,
risoluzione dei problemi). In breve:

```bash
cd irccs-docker
./setup/new-customer.sh --dry-run        # prova: mostra cosa farebbe
./setup/new-customer.sh                  # interattivo (oppure --from-file customer.env per l'uso non interattivo)
./setup/new-customer.sh --resume         # riparte dalla prima fase non completata
```

Le 8 fasi: prerequisiti, raccolta dati, scrittura del `.env` (permessi 600, segreti generati), file di configurazione dai modelli, avvio dello
stack, attesa dei servizi (e token di Zammad: passo manuale), `install.sh`, verifica con riepilogo. Nel repo **non ci sono valori di nessun
cliente**: le variabili del `.env` sezione CLIENTE sono obbligatorie e il compose si ferma con un errore chiaro se ne manca una.
Primo accesso: l'utente indicato come primo amministratore, con la password *temporanea* mostrata una sola volta (cambio obbligatorio).

Tutti gli script sono **idempotenti**: si possono rilanciare. I segreti si leggono dal `.env` o dall'ambiente, mai da argomento.

## Cosa c'è in ogni cartella

| Cartella | Script | Quando si usa |
|---|---|---|
| `10-keycloak/` | `add-audit-trail-role.py`, `add-documentreference-authz.py`, `add-farmacovigilanza-role.sh`, `add-ticket-gate-roles.py`, `add-zammad-authz.py`, `sync-fhir-authz.py` (+ `SYNC-FHIR-AUTHZ.md`) | Installazione; `sync-fhir-authz.py` anche quando si aggiunge un tipo FHIR e le rotte danno 403 ai non-admin |
| `20-fhir/` | `install_searchparameters.sh`, `install_consent_types.sh`, `install_jli.sh` (demo, opzionale: va caricato prima dei SearchParameter, lo fa l'installer) | Installazione |
| `30-terminologie/` | `install_terminologie.sh [crf\|aifa\|tutto]` | Installazione; per aggiornare solo i farmaci o solo le librerie |
| `40-zammad/` | `install_zammad_attributes.sh`, `install_zammad_email_webhook.sh`, `disable_zammad_native_emails.sh`, `apply_zammad_config.sh` (+ `config/`, vedi il suo README), `verify_zammad.sh` | Installazione Zammad; `verify_zammad.sh` dopo ogni deploy |
| `50-audit/` | `setup_audit_partition.sh`, `install_audit_searchparameter.sh`, `install_audit_db_protection.sh`, `install_audit_pgaudit.sh` | Installazione con audit acceso; da rieseguire se si ricrea il volume dello store audit |
| `60-monitoraggio/` | `install_loki_archive_cron.sh` | Installazione (insieme al backup di `backup/scripts/install.sh`) |
| `ops/` | `audit_integrity_loop.sh`, `run_audit_integrity_cron.sh`, `verify_audit_*.py`, `validate_*.sh`, `archive_loki_snapshot.sh` | Esercizio: girano da container o da cron, non vanno lanciati a mano per installare |
| `dev/` | `e2e_ticket_*.py`, `check_ci_compose.sh`, `restore_db_test.sh` | Sviluppo e CI, mai su un cliente |

## Dati del cliente (niente valori cablati)

I valori legati a un'installazione stanno nel `.env`, sezione **CLIENTE** (vedi `.env_example`):

| Cosa | Variabile | Letta da |
|---|---|---|
| Registry delle immagini | `IMAGE_REGISTRY` | `docker-compose*.yaml` |
| Nome del vhost principale | `IRCCS_SERVER_NAME` | `httpd-config/irccs.conf` (via compose) |
| Host di Zammad | `ZAMMAD_SERVER_NAME`, `ZAMMAD_FQDN` | httpd e `zammad-ticketing/` |
| Dashboard (host Zammad, id stato annuncio, gruppo di ripiego, scan, Faro) | `VITE_APP_ZAMMAD_*`, `VITE_SCAN_*`, `VITE_API_FARO_*` | `httpd-config/config-prod.js` (generato) |
| Host pubblico, certificati TLS, nginx di bordo | `PLATFORM_HOST`, `TLS_CERT_*`, `EDGE_*`, `LAB_HOST` | modelli `*.tmpl` (host-maintenance, nginx-config) |
| Nome istituto, tagline e logo delle email | `ZAMMAD_NOTIFICATIONS_BRAND_NAME`, `..._BRAND_TAGLINE`, `..._BRAND_LOGO_ALT`, `..._LOGO_PATH` | microservizio Zammad |
| Primo amministratore | `ADMIN_EMAIL`, `ADMIN_FIRSTNAME`, `ADMIN_LASTNAME` (+ password temporanea generata) | `10-keycloak/create-first-admin.py`, `20-fhir/create_first_practitioner.sh` |
| Mittente, SMTP e casella IMAP | `MAIL_FROM_*`, `SMTP_*`, `IMAP_*`, `ZAMMAD_TIMEZONE` | `10-keycloak/configure-smtp.py`, `40-zammad/configure_zammad_mail.sh` |

I file che non leggono variabili si generano dai modelli `*.tmpl` con `./setup/render-config.sh` (`--list` mostra modelli e variabili,
`--check` verifica che i file generati presenti coincidano con il modello). I file generati NON sono versionati (sono in `.gitignore`). Le variabili obbligatorie mancanti fermano lo script con l'elenco; nessun valore predefinito e'
di un cliente. Cosa **non** e' parametrizzato: gli identificatori FHIR `irccs.pascale.it` (URL di SearchParameter e
estensioni) e il nome del realm `pascale`, che stanno nel codice dei microservizi e nei dati esistenti.

## Script rimossi

Le migrazioni una-tantum già eseguite su tutti gli ambienti (allineamento ticket CRF, upgrade dell'audit trail, migrazione degli
AuditEvent verso lo store dedicato, backfill farmacovigilanza, scambio EORTC/PROCTC, reindex) non sono più nel repository: si
recuperano dalla storia git, nei commit precedenti al riordino di `setup/`. Un cliente nuovo non ne ha bisogno.
