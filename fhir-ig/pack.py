#!/usr/bin/env python3
"""Dalle risorse compilate da SUSHI produce il bundle di installazione su HAPI e il pacchetto FHIR (.tgz)."""
import glob, io, json, os, tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data-import", "fhir-profiles")
config = {}
for line in open(os.path.join(HERE, "sushi-config.yaml"), encoding="utf-8"):
    key, sep, value = line.partition(":")
    if sep and not line.startswith(" "):
        config[key] = value.strip().strip('"')

files = sorted(glob.glob(os.path.join(HERE, "fsh-generated", "resources", "*.json")))
if not files:
    raise SystemExit("Nessuna risorsa compilata: eseguire prima SUSHI.")
resources = [json.load(open(f, encoding="utf-8")) for f in files]

# CodeSystem e ValueSet prima dei profili che le citano.
ORDER = {"CodeSystem": 0, "ValueSet": 1, "StructureDefinition": 2}
resources.sort(key=lambda r: (ORDER.get(r["resourceType"], 3), r["id"]))
bundle = {"resourceType": "Bundle", "type": "transaction", "entry": [
    {"resource": r, "request": {"method": "PUT", "url": f"{r['resourceType']}/{r['id']}"}} for r in resources]}
with open(os.path.join(OUT, "pascale-sae-bundle.json"), "w", encoding="utf-8") as out:
    json.dump(bundle, out, ensure_ascii=False, indent=1)
    out.write("\n")

manifest = {"name": config["id"], "version": config["version"], "canonical": config["canonical"],
            "title": config["title"], "description": config["description"], "author": "IRCCS Istituto Nazionale Tumori Fondazione G. Pascale",
            "fhirVersions": [config["fhirVersion"]], "type": "fhir.ig",
            "dependencies": {"hl7.fhir.r4.core": config["fhirVersion"]}}
with tarfile.open(os.path.join(OUT, config["id"] + ".tgz"), "w:gz") as tar:
    def add(name, content):
        data = json.dumps(content, ensure_ascii=False, indent=1).encode()
        info = tarfile.TarInfo("package/" + name)
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    add("package.json", manifest)
    for r in resources:
        add(f"{r['resourceType']}-{r['id']}.json", r)
print(f"{len(resources)} risorse in {os.path.normpath(OUT)}")
