# SAE → AdverseEvent: preparazione dei questionari

Installare anche il profilo dell'AdverseEvent: `../fhir-profiles/install.sh <URL>`.

Ordine obbligatorio, sempre prima in dry-run:

1. `python3 ../sae-physician-field/convert-sae-physician-field.py --fhir-url <URL>` (medico = selettore)
2. `python3 link-sae-adverse-event.py --fhir-url <URL>` (collega le domande ai campi AdverseEvent)
3. Ripetere entrambi con `--apply`.
4. La creazione dell'AdverseEvent è attiva di default: i passi 1-3 vanno eseguiti PRIMA di installare la nuova
   versione di studio-clinico e anagrafica-pazienti. Le SAE su questionari saltati dal passo 2 non sono salvabili
   finché non vengono collegati dal designer; in alternativa `SAE_ADVERSE_EVENT_ENABLED=false` nel `.env`.

Dopo l'installazione, `studio-clinico` controlla ogni notte che le SAE abbiano l'AdverseEvent allineato
(`SAE_ADVERSE_EVENT_RECONCILE=report`, solo log con marker `SAE-ADVERSE-EVENT-DIVERGENCE`). Letto il rapporto,
`apply` crea gli eventi delle SAE compilate in precedenza senza toccare le compilazioni (le firme restano valide).

Cancellare dal server il Practitioner che ha registrato un AdverseEvent (come il paziente o lo studio citati) viene
ora rifiutato con 409 dall'integrita' referenziale.

I testi delle domande riconosciuti sono quelli dei questionari SAE J-LI. Gli altri studi si collegano dal designer.
