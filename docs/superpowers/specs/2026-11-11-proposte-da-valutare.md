# Proposte da valutare — Query, email e sync utenti (2026-11-11)

Documento di lavoro per la riunione di domani: per ogni proposta c'è il problema, i fatti verificati, cosa si propone, cosa costa e cosa va deciso. Nessuna delle proposte di questo documento è ancora applicata, tranne dove scritto.

Contesto: la parola «ticket» nella piattaforma è ora «Query». Le email delle Query ad alta priorità e il report settimanale sono in produzione dal 2026-11-11 (microservizio Zammad `27.1.2`, dashboard `3.2.3`, Antora `2.0.2`).

---

## 1. Errore del sync utenti Keycloak → Zammad («Failed to update user … 422»)

### Il problema
Il job di sincronizzazione scrive nel log, a ogni giro, `Failed to update user: 4f814033-…` (422). Su staging ogni 5 minuti, in produzione a ogni sync (all'avvio e poi ogni `ZAMMAD_INTERVAL_POLLING`, oggi 6000 secondi ≈ 100 minuti). È sempre lo stesso utente.

### Cosa abbiamo verificato (staging e produzione, in sola lettura)
- L'utente è l'**utente 3 di Zammad, il proprietario del token di servizio** (il tuo account personale), con ruoli `Admin` e `Agent`.
- In entrambi gli ambienti è **l'unico amministratore attivo** di Zammad. Non ha organizzazioni secondarie e la sua email non è quella speciale del sync (`pascale_admin@yopmail.com`).
- Il sync rimanda a Zammad l'utente come tutti gli altri, impostandogli i ruoli `Agent` e `Customer` al posto di `Admin`. Zammad rifiuta con 422 («At least one user needs to have admin permissions»): non si toglie il ruolo all'ultimo amministratore.
- Indicazione dell'analisi (agente, sul sorgente di Zammad 7.2.2): `SyncScheduler.java` righe 243-252 (ruoli), 397-401 (`PUT /users/{id}` con l'intero record, campi nulli compresi), 406-407 (il `catch` scrive solo «Failed to update user», senza il corpo della risposta).

### Conseguenze oggi
- **Nessun danno:** Zammad annulla l'aggiornamento in blocco, l'utente 3 resta Admin e il giro continua con gli altri utenti. L'utente 3 ha `full` su tutti i gruppi grazie al passaggio dedicato `ensureServiceUserAccessToAllGroups` (a inizio e fine giro). È solo rumore nei log.
- **Rischio nascosto:** se in Zammad esistesse un secondo amministratore attivo, il sync **toglierebbe Admin al token di servizio**. Da lì in poi sync, ricerca utenti e blocco della conferma CRF andrebbero in errore (403/503). Lo stesso vale per qualunque utente Keycloak che in Zammad sia Admin: verrebbe declassato in silenzio.

### Proposta (3 modifiche nel microservizio)
1. **Non toccare l'utente del token nel sync.** I suoi permessi sui gruppi li gestisce già `ensureServiceUserAccessToAllGroups`; i ruoli non vanno mai modificati. In `performSync`, leggere `GET /users/me` e saltare l'utente con lo stesso id.
2. **Inviare solo i campi gestiti dal sync** (`group_ids`, `organization_id`, `roles`) con `updateUserFields`, invece del record intero. Così non si rimandano `organization_ids`, `preferences` e `role_ids` vecchi. Non sovrascrivere `roles` per un utente che ha già il ruolo Admin (oppure aggiungere `Agent` e `Customer` a quelli esistenti).
3. **Diagnostica:** nel ramo update loggare il corpo della risposta di Zammad (come già si fa nella create), senza dati personali.

### Costo e rischi
- Lavoro: poche ore con test (la logica è nel `SyncScheduler` e nel `ZammadSyncService`). Nuova versione del microservizio.
- Rischio: il sync tocca i permessi di tutti gli utenti; va provato bene su staging con più utenti (anche uno Admin di prova).

### Decisioni da prendere
- Applicare le 3 modifiche?
- Preferire l'opzione più robusta (modifica 2) o solo la 1?

---

## 2. Il proprietario del token riceve tutte le email di tutti i gruppi

### Il problema
Per far funzionare il token, il sync dà all'utente 3 il permesso `full` su **tutti** i gruppi attivi. I destinatari delle email sono gli utenti attivi con `full` sul gruppo: quindi l'utente 3 (il tuo indirizzo) riceve le mail di **ogni** gruppo. In produzione `ZAMMAD_NOTIFICATIONS_EXCLUDE_EMAILS` è vuoto. Si vede nei numeri: le due Query di prova hanno avuto 21 e 12 mail e tu eri in entrambe.

### Opzioni
- **A. Esclusione automatica:** il microservizio non manda email al proprietario del token (utente di `GET /users/me`), a meno che sia davvero membro del gruppo (da definire come distinguerlo, perché oggi il permesso è identico).
- **B. Variabile:** mettere l'indirizzo in `ZAMMAD_NOTIFICATIONS_EXCLUDE_EMAILS` (subito, senza codice, ma esclude anche le email dei gruppi di cui sei davvero membro).
- **C. Utente di servizio dedicato (soluzione a lungo termine):** creare in pj-tk un utente tecnico (per esempio «INSPIRE Ticket») con un proprio token. L'utente 3 smette di essere «tutto» e riceve solo le email dei suoi gruppi. Risolve anche il punto 1 in modo pulito e il nome del mittente. È un lavoro più grosso: creare utente e token, dargli permessi, sostituire il token nel `.env`, verificare sync, ricerca utenti e blocco CRF.

### Decisioni da prendere
- Subito la B come misura temporanea?
- Fare la C e poi non servono A e le modifiche 1-2 del punto 1?

---

## 3. Overlay di caricamento su tutta la pagina (già implementato, non committato)

### Richiesta
Durante apertura di una Query, commento, chiusura (e riapertura/convalida) la pagina deve mostrare un caricamento a tutto schermo, così nessuno clicca mentre la chiamata è in corso.

### Cosa è stato fatto (nel working tree di `irccs-react-dashboard`, non committato)
- Nuovi file in `src/components/BlockingOverlay/`: `blockingStore.ts` (contatore globale e `withBlockingOverlay`, spegne sempre nel `finally`), `useBlockingState.ts`, `BlockingOverlay.tsx` (MUI `Backdrop`, sopra a dialog, drawer e tooltip, `role="status"`, `aria-busy`), `BlockingOverlay.test.tsx` (6 test).
- Modificati: `src/index.tsx` (monta l'overlay), `useTicketThread.ts` (le 5 mutation: risposta, chiusura, convalida, modifica, riapertura), `CrfTherapyRenderer.tsx` e `PatientJourneyCrudFormNew.tsx` (creazione della Query), i 4 file `translation.json` (chiave `general.ticketWorking`).
- Le news di studio usano le stesse mutation e sono coperte senza modifiche.
- Comportamento: i click sono bloccati subito; lo spinner e il testo «Operazione in corso…» compaiono dopo 150 ms (niente lampeggio per le chiamate veloci); sparisce anche in caso di errore.
- Verifiche riferite dall'agente: 533 test passano, `tsc` senza errori. Da rieseguire prima del rilascio (non le ho rilanciate di persona).

### Stato di verifica (aggiornato la sera del 2026-11-11)
- Rilanciati da me: **533 test passati** e `tsc` senza errori.
- **Installato su staging** (dashboard costruita con le variabili di staging azzerate, delta sopra l'immagine ufficiale `3.2.3`; rollback `irccs-httpd-dashboard-prev:before-overlay`). Verificato che la home risponde, che il bundle non punta a produzione e che il testo «Operazione in corso…» c'è in italiano e tedesco.
- **Non provato nel browser** con un utente reale: serve un utente di staging per entrare nella dashboard.

### Limiti
- Il ricaricamento dei dati dopo la scrittura avviene fuori dall'overlay.
- Il blocco della tastiera vale solo mentre l'overlay è attivo, e blocca ogni tasto in quel momento (anche la digitazione).
- Chiamate esterne alla dashboard (link SSO a Zammad) non sono coperte.

### Come provarlo a mano
Con DevTools → Network → «Slow 3G» (o bloccando la richiesta a `zammad/tickets`): aprire una Query, rispondere, chiudere, riaprire, convalidare e usare le azioni sulle news; provare Tab/Invio durante l'attesa; forzare un errore (offline/500) e verificare che sparisca; cambiare lingua.

### Decisioni da prendere
- Va bene l'aspetto (spinner centrato su fondo scuro al 50%)?
- Committare e rilasciare con la prossima versione del dashboard (`3.2.4`)?

---

## 4. Altre cose aperte

| Tema | Stato | Proposta / decisione |
|---|---|---|
| Priorità «1 low» in pj-tk | Attiva in Zammad; la dashboard mostra già due priorità e il microservizio converte 1 in 2 | Script con dry-run che sposta i ticket da 1 a 2 e disattiva «1 low», oppure lasciare |
| Pallino «messaggi nuovi» | Potrebbe accendersi per le notifiche, anche se nascoste dalla conversazione | Verificare con una Query ad alta priorità vera; correggere se succede |
| Prova con una Query ad alta priorità vera in produzione | Non ancora fatta con webhook, trigger e job | Aprirne una e controllare i tempi (apertura, chiusura, riapertura, sollecito) |
| Token Zammad di staging incollato in chat | Da revocare | Revocarlo e crearne uno nuovo se serve |
| Email in più lingue (francese, tedesco), una lingua per persona | Rimandato; oggi italiano e inglese insieme | Task futuro già descritto (lingua salvata dalla dashboard nel profilo Zammad, ripiego italiano+inglese) |
| `ZAMMAD_INTERVAL_POLLING` | 6000 secondi (≈100 minuti): i nuovi utenti ricevono le email solo dopo il sync | Abbassare a 600 s (10 minuti) se si aggiungono utenti spesso |
| `ZAMMAD_NOTIFICATIONS_POLL_INTERVAL` | Impostato a `24h` in produzione; default nel codice 30 minuti | Va bene così: apertura e sollecito si recuperano dal job orario, il giro giornaliero serve per chiusure o riaperture perse |
| Report: ticket tecnico per gruppo | Funziona; un ticket chiuso per gruppo con un messaggio a destinatario a settimana | Alternative: un solo ticket tecnico globale (mittente da un gruppo solo), oppure SMTP del microservizio per il solo report |
| Colori e pulsante nelle email | Zammad toglie il blu dal pulsante e dai titoli; link nel colore standard | Accettato; nuovo formato solo se serve |
| Tag `mail-ultimo-invio-<data>` | Uno nuovo per minuto in Zammad (Admin → Tag), mai cancellato | Valutare un tag fisso più la data dalla storia, oppure pulizia periodica |
| Minor del review (M1-M9) | Differiti, elencati nel ledger | Rivedere se ne vale la pena: ordine di scrittura dei tag, eccezioni a runtime fuori dai cicli, stato «removed», tag con `T` maiuscola, periodo del report con cron diverso, riapertura senza chiusura mandata, script di spegnimento con esito 0 se non trova i nomi, ecc. |
| `.env` staging | Notifiche spente; immagini ufficiali di Zammad, dashboard, `studio-clinico` `27.1.1` e Antora `2.0.2` | Nulla |

---

## 5. Ordine consigliato per domani

1. **Provare in produzione** una Query ad alta priorità vera (tempi, collegamento alla piattaforma, conversazione senza email, pallino).
2. **Decidere il punto 2 (destinatari):** misura temporanea (B) oggi, utente di servizio dedicato (C) come obiettivo.
3. **Decidere il punto 1 (sync utenti):** applicare le 3 modifiche, o aspettare l'utente di servizio dedicato.
4. **Decidere il punto 3 (overlay):** commit e rilascio del dashboard `3.2.4` dopo una prova a mano.
5. **Pulizia:** revoca del token di staging, priorità «1 low», intervallo del sync utenti.
