#!/usr/bin/env python3
"""Collega le domande delle Questionnaire SAE J-LI ai campi dell'AdverseEvent (item.definition, corrispondenza
delle risposte, farmaco in studio), cosi' il backend puo' creare l'AdverseEvent di ogni SAE.

Eseguire PRIMA sae-physician-field/convert-sae-physician-field.py: il medico deve essere un selettore.
Idempotente. Una Questionnaire a cui manca un campo obbligatorio (date, event, contributor) o una
corrispondenza di risposta NON viene modificata e fa uscire con codice 1.

Uso (dry-run di default):
    python3 link-sae-adverse-event.py --fhir-url http://localhost:8080/fhir
    python3 link-sae-adverse-event.py --fhir-url http://localhost:8080/fhir --apply
    python3 link-sae-adverse-event.py --from-dir cartella-con-json   # solo analisi, non scrive
Token opzionale nella variabile d'ambiente FHIR_TOKEN. Controllare SEMPRE l'URL: con --apply lo script
modifica le Questionnaire (nuova versione FHIR, lo storico resta).
"""
import argparse, glob, json, os, re, sys, urllib.request

EXT = "http://irccs.pascale.napoli.it/fhir/StructureDefinition/"
# Collegamenti scritti prima: puntavano alla risorsa base, con chiavi che non esistevano come elementi.
OLD_DEF = "http://hl7.org/fhir/StructureDefinition/AdverseEvent#AdverseEvent."
RENAMED = {"suspectEntity.extension:start": "MedicationStatement.effective[x].start",
           "suspectEntity.extension:end": "MedicationStatement.effective[x].end",
           "suspectEntity.extension:action": "suspectEntity.extension:drugAction"}
NO_ASSESSMENT = {"system": "http://irccs.pascale.napoli.it/fhir/CodeSystem/sae-answer", "code": "no-assessment"}
# Url usati prima del profilo: le Questionnaire gia' collegate vengono riscritte.
OLD_EXT = "http://irccs.pascale.it/fhir/StructureDefinition/"
ANSWER_CODE = EXT + "adverse-event-answer-code"
SUSPECT_DRUG = EXT + "adverse-event-suspect-drug"
OUTCOME = "http://terminology.hl7.org/CodeSystem/adverse-event-outcome"
CAUSALITY = "http://terminology.hl7.org/CodeSystem/adverse-event-causality-assess"
OPTION_SYSTEM = "https://irccs-pascale.it/fhir/CodeSystem/ecrf-option"
MANDATORY = ("date", "event", "contributor")

OUTCOME_ANSWERS = {"risolto": {"system": OUTCOME, "code": "resolved"},
                   "risolto con conseguenze": {"system": OUTCOME, "code": "resolvedWithSequelae"},
                   "persistente": {"system": OUTCOME, "code": "ongoing"},
                   "fatale": {"system": OUTCOME, "code": "fatal"},
                   "sconosciuto": {"system": OUTCOME, "code": "unknown"}}
CAUSALITY_ANSWERS = {"certo": {"system": CAUSALITY, "code": "Certain"},
                     "probabile": {"system": CAUSALITY, "code": "Probably-Likely"},
                     "possibile": {"system": CAUSALITY, "code": "Possible"},
                     "improbabile": {"system": CAUSALITY, "code": "Unlikely"},
                     "no": {"system": CAUSALITY, "display": "non correlato"},
                     "non valutabile": {"system": CAUSALITY, "code": "Unassessable-Unclassifiable"},
                     "n/a": NO_ASSESSMENT}


def norm(text):
    return re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip().lower()


def walk(items, parents=()):
    for item in items or []:
        yield item, parents
        yield from walk(item.get("item"), parents + (item,))


def option_label(option):
    coding = option.get("valueCoding") or {}
    return coding.get("display") or coding.get("code") or option.get("valueString")


def set_extension(element, url, value_key=None, value=None):
    kept = [e for e in element.get("extension", []) if e["url"] != url]
    if value_key:
        kept.append({"url": url, value_key: value})
    if kept:
        element["extension"] = kept
    else:
        element.pop("extension", None)


def definition(field):
    """item.definition: l'elemento del profilo (evento o farmaco) alimentato dalla risposta."""
    if field.startswith("MedicationStatement."):
        return EXT + "pascale-sae-drug#" + field
    return EXT + "pascale-sae-adverseevent#AdverseEvent." + field


def link(item, field, drug=None):
    item["definition"] = definition(field)
    if drug:
        set_extension(item, SUSPECT_DRUG, "valueCoding", drug)


def map_answers(item, table, problems):
    for option in item.get("answerOption", []):
        label = norm(option_label(option))
        if label not in table:
            problems.append(f"risposta senza corrispondenza '{option_label(option)}' in '{item.get('text')}'")
        else:
            set_extension(option, ANSWER_CODE, "valueCoding", table[label])


def migrate_urls(q):
    """Porta i collegamenti gia' fatti sugli url del profilo e dichiara le risposte "N/A" del nesso.
    Ritorna quante modifiche ha fatto."""
    count = 0
    for item, _ in walk(q.get("item")):
        old = item.get("definition", "")
        if old.startswith(OLD_DEF):
            field = old[len(OLD_DEF):]
            item["definition"] = definition(RENAMED.get(field, field))
            count += 1
        if item.get("definition") == definition("suspectEntity.causality.assessment"):
            for option in item.get("answerOption", []):
                declared = any(e["url"].endswith("adverse-event-answer-code") for e in option.get("extension", []))
                if not declared and norm(option_label(option)) == "n/a":
                    set_extension(option, ANSWER_CODE, "valueCoding", NO_ASSESSMENT)
                    count += 1
        for element in [item] + item.get("answerOption", []):
            for extension in element.get("extension", []):
                for name in ("adverse-event-answer-code", "adverse-event-suspect-drug"):
                    if extension["url"] == OLD_EXT + name:
                        extension["url"] = EXT + name
                        count += 1
    return count


def link_questionnaire(q):
    """Modifica q in place. Ritorna (campi collegati, problemi)."""
    linked, problems = [], []
    nodes = list(walk(q.get("item")))
    drugs = {}
    for item, _ in nodes:
        if item.get("type") != "group" and norm(item.get("text")).startswith("trattamento in corso quando"):
            link(item, "suspectEntity.instance")
            linked.append("suspectEntity.instance")
            for option in item.get("answerOption", []):
                if option.get("valueCoding"):
                    drugs[norm(option_label(option))] = {k: v for k, v in option["valueCoding"].items()
                                                         if k in ("system", "code", "display")}

    def drug_for(name):
        known = drugs.get(norm(name))
        if known:
            return known
        return {"system": OPTION_SYSTEM, "code": re.sub(r"[^a-z0-9]+", "-", norm(name)).strip("-"), "display": name}

    for item, parents in nodes:
        text, kind = norm(item.get("text")), item.get("type")
        parent = norm(parents[-1].get("text")) if parents else ""
        grand = norm(parents[-2].get("text")) if len(parents) > 1 else ""
        field, drug, table = None, None, None
        if kind == "date" and text.startswith("data di insorgenza"):
            field = "date"
        elif kind != "group" and text.startswith("evento (e grado)"):
            field = "event"
        elif kind in ("text", "string") and text == "descrizione" and parent.startswith("evento avverso serio"):
            field = "extension:description"
        elif kind == "reference" and text.startswith("nome del medico che riporta"):
            field = "contributor"
        elif kind != "group" and text.startswith("motivo per cui l'evento"):
            field = "seriousness"
        elif kind != "group" and text == "specificare" and (
                parent.startswith("motivo per cui") or grand.startswith("motivo per cui")):
            field = "seriousness"
        elif kind != "group" and text == "esito" and parent.startswith("esito dell'evento"):
            field, table = "outcome", OUTCOME_ANSWERS
        elif kind == "date" and text == "data" and parent.startswith("esito dell'evento"):
            field = "extension:outcomeDate"
        elif kind == "date" and grand.startswith("trattamento in corso") and text.startswith("data inizio"):
            field, drug = "MedicationStatement.effective[x].start", drug_for(parents[-1].get("text"))
        elif kind == "date" and grand.startswith("trattamento in corso") and text.startswith("data ultimo"):
            field, drug = "MedicationStatement.effective[x].end", drug_for(parents[-1].get("text"))
        elif kind != "group" and parent.startswith("nesso tra insorgenza"):
            field, drug, table = "suspectEntity.causality.assessment", drug_for(item.get("text")), CAUSALITY_ANSWERS
        elif kind != "group" and parent.startswith("provvedimenti presi"):
            field, drug = "suspectEntity.extension:drugAction", drug_for(item.get("text"))
        if field:
            link(item, field, drug)
            linked.append(field)
            if table:
                map_answers(item, table, problems)
    for field in MANDATORY:
        count = linked.count(field)
        if count != 1:
            problems.append(f"campo obbligatorio '{field}' collegato a {count} domande (deve essere 1)")
    return linked, problems


def is_sae(q):
    return any((i.get("system") or "").lower() == "sae" for i in q.get("identifier", []))


def fetch(url, data=None, method=None):
    headers = {"Content-Type": "application/fhir+json", "Cache-Control": "no-cache"}
    if os.environ.get("FHIR_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["FHIR_TOKEN"]
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 method=method, headers=headers)
    with urllib.request.urlopen(req) as res:
        return json.load(res)


def server_questionnaires(base):
    offset = 0
    while True:
        entries = fetch(f"{base}/Questionnaire?_sort=_id&_count=200&_offset={offset}").get("entry", [])
        for entry in entries:
            yield entry["resource"]
        if not entries:
            return
        offset += len(entries)


def main():
    ap = argparse.ArgumentParser()
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--fhir-url")
    source.add_argument("--from-dir")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.fhir_url:
        questionnaires = list(server_questionnaires(args.fhir_url))
    else:
        questionnaires = [json.load(open(f, encoding="utf-8")) for f in glob.glob(os.path.join(args.from_dir, "*.json"))]
    changed = skipped = 0
    for q in filter(is_sae, questionnaires):
        before = json.dumps(q, sort_keys=True)
        migrated = migrate_urls(q)
        original = json.loads(json.dumps(q))
        linked, problems = link_questionnaire(q)
        name = f"Questionnaire/{q.get('id')} '{q.get('title')}'"
        if problems:
            skipped += 1
            print(f"SALTATA {name}: " + "; ".join(problems))
            if migrated:
                # collegata a mano dal designer: si aggiornano solo gli url
                q = original
        if migrated and problems or not problems and json.dumps(q, sort_keys=True) != before:
            changed += 1
            print(f"{name}: {len(linked)} domande collegate")
            if args.apply and args.fhir_url:
                fetch(f"{args.fhir_url}/Questionnaire/{q['id']}", q, "PUT")
    print(("Applicato" if args.apply and args.fhir_url else "Dry-run") + f": {changed} da collegare, {skipped} saltate.")
    sys.exit(1 if skipped else 0)


if __name__ == "__main__":
    main()
