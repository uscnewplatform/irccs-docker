# Profili FHIR del Pascale

Sorgenti (FSH) del profilo `PascaleSaeAdverseEvent`, delle sue estensioni e del farmaco sospetto.

```bash
./build.sh   # richiede Node; la prima volta scarica le definizioni FHIR R4
```

Il risultato va committato in `../data-import/fhir-profiles/`: chi installa lo stack non ha bisogno di Node.
### Validazione
`examples/` contiene l'output esatto del backend (`SaeAdverseEventExampleTest` di irccs-common, che li rigenera con
`-Dsae.writeExamples=true` in `src/test/resources/fhir/`; copiarli qui). Con il profilo installato su un HAPI:

```bash
../data-import/fhir-profiles/install.sh http://localhost:8080/fhir
python3 validate.py http://localhost:8080/fhir
```

### Documentazione
`build.sh` genera anche `../data-import/fhir-profiles/profilo-sae-adverseevent.html` (`doc.py`): pagina da aprire nel
browser o stampare, per chi non legge FHIR. I testi si modificano in `doc.py`.

URL canonico: `http://irccs.pascale.napoli.it/fhir`. Dopo la versione `1.0.0` gli URL non cambiano piu'.
`group_ids` (visibilita' per centro) non fa parte del profilo: va rimossa prima di validare o esportare.
