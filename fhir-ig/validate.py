#!/usr/bin/env python3
"""Valida gli esempi contro il profilo con $validate su un HAPI che ha gia' il profilo installato.
Gli esempi sono l'output esatto del backend (irccs-common, SaeAdverseEventExampleTest).

Uso: python3 validate.py http://localhost:8080/fhir      (token opzionale in FHIR_TOKEN)
"""
import copy, glob, json, os, sys, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
base = sys.argv[1].rstrip("/")


def errors(resource):
    headers = {"Content-Type": "application/fhir+json", "Cache-Control": "no-cache"}
    if os.environ.get("FHIR_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["FHIR_TOKEN"]
    url = f"{base}/{resource['resourceType']}/$validate"
    request = urllib.request.Request(url, data=json.dumps(resource).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request) as response:
            outcome = json.load(response)
    except urllib.error.HTTPError as e:
        outcome = json.load(e)
    return [f"{(i.get('location') or ['?'])[0]}: {i.get('diagnostics')}"
            for i in outcome.get("issue", []) if i.get("severity") in ("error", "fatal")]


# Limite noto di HAPI 8.0.0: con un binding obbligatorio segnala errore appena c'e' una seconda codifica, anche
# se la prima appartiene alla ValueSet (riprodotto su una Condition R4 senza alcun profilo). Per la specifica FHIR
# ne basta una. La codifica HL7 resta controllata dalla slice severity.coding:hl7 del profilo.
HAPI_SEVERITY_LIMIT = "None of the codings provided are in the value set 'AdverseEventSeverity'"


def without(key):
    def change(r):
        r.pop(key)
    return change


def only_hl7_severity(r):
    r["severity"]["coding"] = r["severity"]["coding"][:1]


def wrong_severity(r):
    r["severity"]["coding"][0]["code"] = "boh"


def unlikely(r):
    next(s for s in r["suspectEntity"] if "causality" in s)["causality"][0]["assessment"]["coding"][0]["code"] = "Unlikely"


failed = 0
examples = {os.path.basename(f): json.load(open(f, encoding="utf-8"))
            for f in sorted(glob.glob(os.path.join(HERE, "examples", "*.json")))}
for name, resource in examples.items():
    found = errors(resource)
    ignored = [line for line in found if HAPI_SEVERITY_LIMIT in line]
    found = [line for line in found if line not in ignored]
    failed += bool(found)
    print(("KO " if found else "ok ") + name + " valido" + (" (ignorato il limite noto di HAPI su severity)"
                                                             if ignored else ""))
    for line in found:
        print("     " + line)

full = examples["sae-adverseevent-completo.json"]
for label, change, expected in (("senza medico", without("contributor"), "contributor"),
                                ("senza studio", without("study"), "study"),
                                ("senza grado CTCAE", only_hl7_severity, "severity.coding:ctcae"),
                                ("farmaco improbabile", unlikely, "pascale-sae-causality"),
                                ("gravita' HL7 inesistente", wrong_severity, "boh")):
    resource = copy.deepcopy(full)
    change(resource)
    found = [line for line in errors(resource) if HAPI_SEVERITY_LIMIT not in line]
    ok = any(expected in line for line in found)
    failed += not ok
    print(("ok " if ok else "KO ") + label + " rifiutato")
    if not ok:
        for line in found:
            print("     " + line)

sys.exit(1 if failed else 0)
