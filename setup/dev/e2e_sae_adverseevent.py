"""
Prova end-to-end SAE -> AdverseEvent in locale (pascale-local). Crea utente Keycloak, medico, questionario e SAE di
prova e li cancella alla fine. Richiede studio-clinico con SAE_ADVERSE_EVENT_ENABLED=true.

    E2E_HOME=<cartella con irccs-docker/.env> E2E_PATIENT=<id> E2E_CAREPLAN=<id ciclo> E2E_STUDY=<id studio atteso> \
    E2E_QUESTIONNAIRE=<id SAE J-LI da copiare> [E2E_KC_ADMIN_PASSWORD=...] python3 -I e2e_sae_adverseevent.py
"""
import json, os, sys, importlib.util
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
DOCKER = os.path.join(HERE, "..", "..")
real_home = os.environ["HOME"]
os.environ["HOME"] = os.environ.get("E2E_HOME", real_home)
def load(path, name):
    s = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
b = load(HERE + "/e2e_ticket_workflow.py", "b")
os.environ["HOME"] = real_home
conv = load(DOCKER + "/data-import/sae-physician-field/convert-sae-physician-field.py", "c")
link = load(DOCKER + "/data-import/sae-adverse-event/link-sae-adverse-event.py", "l")
b.USERS.pop("sper")
for name, var in (("KEYCLOAK_ADMIN", "E2E_KC_ADMIN"), ("KEYCLOAK_ADMIN_PASSWORD", "E2E_KC_ADMIN_PASSWORD")):
    if os.environ.get(var): b.ENV[name] = os.environ[var]
made = []
def find(q, field):
    return [i for i, _ in link.walk(q["item"]) if i.get("definition") == link.definition(field)]
def hapi_ok(method, path, body=None):
    c, r = b.hapi(method, path, body)
    if c not in (200, 201): raise SystemExit("HAPI %s %s -> %s %s" % (method, path, c, json.dumps(r)[:600]))
    return r
try:
    b.create_keycloak_users()
    session = b.user_session("admin")
    pract = hapi_ok("POST", "Practitioner", {"resourceType": "Practitioner", "name": [{"family": "ZZ-E2E-" + b.RUN, "given": ["Medico"]}],
                    "telecom": [{"system": "email", "value": "e2e.medico.%s@example.org" % b.RUN}]}); made.append("Practitioner/" + pract["id"])
    q = hapi_ok("GET", "Questionnaire/" + os.environ["E2E_QUESTIONNAIRE"])
    for k in ("id", "meta", "url"): q.pop(k, None)
    q["title"] = "ZZ-E2E SAE AdverseEvent " + b.RUN
    q["identifier"] = [{"system": "SAE", "value": "zz-e2e-" + b.RUN}]
    conv.convert(q["item"]); linked, problems = link.link_questionnaire(q)
    b.check("questionario di prova collegato senza problemi", not problems, problems)
    q = hapi_ok("POST", "Questionnaire", q); made.append("Questionnaire/" + q["id"])
    lid = lambda f: find(q, f)[0]["linkId"]
    def opt(item, label):
        return next(o["valueCoding"] for o in item["answerOption"] if link.norm(link.option_label(o)) == label)
    drug_opt = opt(find(q, "suspectEntity.instance")[0], "durvalumab")
    causality = next(i for i in find(q, "suspectEntity.causality.assessment")
                     if any(e["url"] == link.SUSPECT_DRUG and e["valueCoding"]["display"] == "Durvalumab" for e in i["extension"]))
    CT = "https://ncicb.nci.nih.gov/xml/owl/EVS/ctcae-v6"
    def answers(grade):
        ev = {"valueCoding": {"system": CT, "code": "10002272", "display": "Anemia"}}
        if grade:
            ev["item"] = [{"linkId": lid("event") + "-grade", "answer": [{"valueCoding": {"system": CT, "code": grade, "display": "Grade " + grade}}]}]
        want = {lid("date"): {"valueDate": "2026-12-01"}, lid("event"): ev,
                lid("contributor"): {"valueReference": {"reference": "Practitioner/" + pract["id"]}},
                lid("suspectEntity.instance"): {"valueCoding": drug_opt},
                causality["linkId"]: {"valueCoding": opt(causality, "probabile")},
                lid("outcome"): {"valueCoding": opt(find(q, "outcome")[0], "persistente")},
                lid("extension:description"): {"valueString": "prova e2e"}}
        def build(items):
            out = []
            for i in items:
                n = {"linkId": i["linkId"]}
                if i["linkId"] in want: n["answer"] = [want[i["linkId"]]]
                elif i.get("item"):
                    kids = build(i["item"])
                    if not kids: continue
                    n["item"] = kids
                else: continue
                out.append(n)
            return out
        return build(q["item"])
    def qr_body(grade, qr_id=None):
        body = {"resourceType": "QuestionnaireResponse", "status": "in-progress", "questionnaire": "Questionnaire/" + q["id"],
                "subject": {"reference": "Patient/" + b.PATIENT}, "basedOn": [{"reference": "CarePlan/" + b.CAREPLAN}], "item": answers(grade)}
        if qr_id: body["id"] = qr_id
        return body
    count = lambda: len(b.hapi("GET", "QuestionnaireResponse?questionnaire=Questionnaire/%s&_total=accurate" % q["id"])[1].get("entry", []))
    c, t = b.api(session, "POST", "/QuestionnaireResponse", qr_body(None), fhir=True)
    b.check("SAE senza grado rifiutata 422", c == 422, "%s %s" % (c, t[:400]))
    b.check("SAE rifiutata: nessuna compilazione scritta", count() == 0, count())
    c, t = b.api(session, "POST", "/QuestionnaireResponse", qr_body("3"), fhir=True)
    b.check("SAE completa salvata", c in (200, 201), "%s %s" % (c, t[:600]))
    qr = (b.js(t) or {}).get("id")
    if not qr: raise SystemExit("niente id")
    made.append("QuestionnaireResponse/" + qr)
    c, ae = b.hapi("GET", "AdverseEvent/sae-" + qr)
    b.check("AdverseEvent sae-%s creato" % qr, c == 200, "%s" % c)
    print(json.dumps({k: v for k, v in ae.items() if k != "meta"}, indent=1)[:3500])
    b.check("studio risolto", ae["study"][0]["reference"] == "ResearchStudy/" + os.environ["E2E_STUDY"], ae.get("study"))
    b.check("severity severe + grado", [x["code"] for x in ae["severity"]["coding"]] == ["severe", "3"])
    b.check("contributor", ae["contributor"][0]["reference"] == "Practitioner/" + pract["id"])
    b.check("farmaco sospetto con nesso", len(ae.get("suspectEntity", [])) == 1 and ae["suspectEntity"][0]["causality"][0]["assessment"]["coding"][0]["code"] == "Probably-Likely")
    b.check("group_ids sull'AdverseEvent", any(e["url"] == "group_ids" for e in ae.get("extension", [])))
    c, t = b.api(session, "GET", "/AdverseEvent/sae-" + qr, fhir=True)
    b.check("AdverseEvent leggibile via gateway dall'utente del centro", c == 200, "%s %s" % (c, t[:200]))
    c, t = b.api(session, "PUT", "/QuestionnaireResponse/" + qr, qr_body("1", qr), fhir=True)
    b.check("modifica SAE salvata", c == 200, "%s %s" % (c, t[:600]))
    c, ae2 = b.hapi("GET", "AdverseEvent/sae-" + qr)
    b.check("stesso AdverseEvent, nuova versione", ae2["meta"]["versionId"] == "2", ae2["meta"]["versionId"])
    b.check("severity aggiornata a mild", ae2["severity"]["coding"][0]["code"] == "mild")
    b.check("recordedDate invariata", ae2["recordedDate"] == ae["recordedDate"], (ae["recordedDate"], ae2["recordedDate"]))
    before = b.hapi("GET", "QuestionnaireResponse/" + qr)[1]["meta"]["versionId"]
    c, t = b.api(session, "PUT", "/QuestionnaireResponse/" + qr, qr_body(None, qr), fhir=True)
    after = b.hapi("GET", "QuestionnaireResponse/" + qr)[1]["meta"]["versionId"]
    b.check("modifica senza grado rifiutata 422, SAE invariata", c == 422 and before == after, (c, before, after))
    def with_drug(nesso, extra):
        body = qr_body("1", qr)
        def walk_items(items):
            for i in items:
                yield i
                yield from walk_items(i.get("item", []))
        values = {causality["linkId"]: {"valueCoding": opt(causality, nesso)}}
        values.update(extra)
        def build(items):
            present = {i["linkId"] for i in walk_items(body["item"])}
            for linkid, value in values.items():
                hit = next((i for i in walk_items(items) if i["linkId"] == linkid), None)
                if hit: hit["answer"] = [value]
                elif linkid not in present: items.append({"linkId": linkid, "answer": [value]})
        build(body["item"])
        return body
    def drug_question(field):
        return next(i["linkId"] for i in find(q, field)
                    if any(e["url"] == link.SUSPECT_DRUG and e["valueCoding"]["display"] == "Durvalumab" for e in i["extension"]))
    dates = {drug_question("MedicationStatement.effective[x].start"): {"valueDate": "2026-11-20"},
             drug_question("MedicationStatement.effective[x].end"): {"valueDate": "2026-11-01"}}
    before = b.hapi("GET", "QuestionnaireResponse/" + qr)[1]["meta"]["versionId"]
    c, t = b.api(session, "PUT", "/QuestionnaireResponse/" + qr, with_drug("probabile", dates), fhir=True)
    after = b.hapi("GET", "QuestionnaireResponse/" + qr)[1]["meta"]["versionId"]
    b.check("date farmaco invertite rifiutate 422, SAE invariata", c == 422 and "drugDates" in t and before == after,
            (c, before, after, t[:200]))
    c, t = b.api(session, "PUT", "/QuestionnaireResponse/" + qr, with_drug("improbabile", {}), fhir=True)
    _, ae3 = b.hapi("GET", "AdverseEvent/sae-" + qr)
    b.check("farmaco con nesso improbabile non sospetto", c == 200 and not ae3.get("suspectEntity"),
            (c, ae3.get("suspectEntity")))
    b.check("AdverseEvent con profilo", ae3["meta"].get("profile", [""])[0].endswith("pascale-sae-adverseevent"))
    c, t = b.api(session, "DELETE", "/QuestionnaireResponse/" + qr, fhir=True)
    if c in (200, 204):
        c2, _ = b.hapi("GET", "AdverseEvent/sae-" + qr)
        b.check("cancellazione SAE cancella l'AdverseEvent", c2 == 410, c2)
    else:
        print("cancellazione via utente non consentita (%s): %s" % (c, t[:300]))
finally:
    for ref in [r for r in made if r.startswith("QuestionnaireResponse/")]:
        qid = ref.split("/")[1]
        _, tasks = b.hapi("GET", "Task?focus=" + ref)
        for e in (tasks or {}).get("entry", []):
            b.hapi("DELETE", "Task/" + e["resource"]["id"])
        b.hapi("DELETE", "AdverseEvent/sae-" + qid)
    for ref in reversed(made):
        c, _ = b.hapi("DELETE", ref); print("pulizia", ref, c)
    for uid in b.CREATED["kc_users"]:
        print("pulizia utente", b.kc_admin("DELETE", "/users/" + uid)[0])
    print("controlli falliti: %d su %d" % (b.RESULTS.count(False), len(b.RESULTS)))
