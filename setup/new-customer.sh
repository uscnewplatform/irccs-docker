#!/usr/bin/env bash
# Procedura guidata per installare la piattaforma da zero per un NUOVO CLIENTE. Chiede i dati del cliente, scrive il .env (permessi 600,
# segreti generati), genera i file di configurazione, avvia lo stack, aspetta che i servizi rispondano, lancia setup/install.sh e verifica.
# Vedi la guida: docs/modules/ROOT/pages/guida-nuovo-cliente.adoc
#
# Uso (dalla radice di irccs-docker):
#   ./setup/new-customer.sh                         interattivo
#   ./setup/new-customer.sh --from-file customer.env    non interattivo (valori dal file; i mancanti obbligatori fermano la procedura)
#   ./setup/new-customer.sh --dry-run               mostra cosa farebbe, senza scrivere ne' avviare nulla
#   ./setup/new-customer.sh --resume                riparte dalla prima fase non completata (stato in .setup-state, non versionato)
#   ./setup/new-customer.sh --from N | --only N     sceglie le fasi (1..8)
#   --yes                                           non chiede conferma prima di avviare Docker e lo script di installazione
#
# Fasi: 1 prerequisiti, 2 raccolta dati, 3 scrittura del .env, 4 generazione dei file di configurazione, 5 avvio dello stack Docker,
#       6 attesa dei servizi (e token di Zammad), 7 installazione (setup/install.sh), 8 verifica e riepilogo.
# Nessun segreto viene stampato (salvo la password TEMPORANEA del primo amministratore, mostrata una volta alla fine) ne' scritto nel repo.
exec python3 -I "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &>/dev/null && pwd)/new_customer.py" "$@"
