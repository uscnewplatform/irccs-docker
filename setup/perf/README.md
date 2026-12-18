# Misure di prestazione dell'audit trail

`run_audit_baseline.sh <etichetta>` lancia `k6/audit-baseline.js` dentro un container `grafana/k6`
sulla rete Docker di pascale-local e salva il riepilogo in `results/` (non versionato).

Scenari: lettura sensibile, ricerca, update (audit sincrono + diff), creazione Consent (audit critico).
Credenziali solo come variabili d'ambiente, mai in file. `ACTIVE_GROUP` = id del gruppo di lavoro (serve per le creazioni):

```bash
read -rp 'Utente: ' K6_USER; read -rsp 'Password: ' K6_PASSWORD; echo; export K6_USER K6_PASSWORD
PATIENT_ID=... ACTIVE_GROUP=... ./setup/perf/run_audit_baseline.sh audit-direct
```

Prova breve: `PERF_DURATION=20s`. Le risorse di prova (`K6 Prova ...`) restano nel database.
Usato dal progetto "modulo audit separato" per confrontare: audit di oggi, audit via microservizio, audit assente.

Vincoli:
- solo pascale-local (lo script rifiuta altri indirizzi e reti; `PERF_ALLOW_REMOTE=1` per forzare su un ambiente di prova dedicato);
- `PERF_VUS` multiplo di 4 (stesso numero di utenti virtuali per ogni scenario);
- il paziente accumula ~1700 Consent per misura da 3 minuti: il numero di partenza viene stampato
  ("Consent del paziente ... prima della misura") e va riportato con i risultati.
