#!/usr/bin/env python3
"""PASTRL-789: backfill dell'identifier di lotto sulle SupplyDelivery spedite prima del registro lotti.

Le spedizioni di lotto fatte PRIMA del registro lotti non hanno l'identifier
<BASE>drug-supply/lot/<studyId> | <lotKey(numero)>, quindi la "Ricerca lotto" non le trova. Lo script lo aggiunge
SOLO se il lotto del registro si individua senza dubbi (stesso numero normalizzato, stesso farmaco, stessa
scadenza, un solo candidato). NON aggiunge l'extension drug-supply-lot: le giacenze dei lotti non cambiano.

Righe vecchie (solo itemCodeableConcept requestable-drug/text, senza coding drug-supply/medication): il farmaco si
risolve dal testo come DrugCatalog.find, sui farmaci di catalogo dei lotti dello studio; 0 corrispondenze = nessuno,
piu' di una = ambiguo.

Per ogni spedizione modificata scrive, nella stessa transaction, una Provenance di migrazione. Scrittura con
If-Match sulla versione letta (412 = qualcuno l'ha modificata: salta e riporta). meta e group_ids non si toccano.

Uso (dry-run di default):
    FHIR_TOKEN=... python3 backfill-spedizioni-lotti.py --fhir-url https://host/fhir [--study ID]
    FHIR_TOKEN=... python3 backfill-spedizioni-lotti.py --fhir-url https://host/fhir --apply [--yes]
--fhir-url deve essere l'HAPI DIRETTO (es. http://localhost:8080/fhir), NON il gateway del microservizio:
DrugSupplyEnforcer toglie i lotti dai Bundle e rifiuta le scritture.
Il token si legge SOLO dalla variabile d'ambiente FHIR_TOKEN. Controllare SEMPRE l'host prima di --apply.
"""
import argparse, csv, datetime, json, os, re, sys, urllib.error, uuid, urllib.parse, urllib.request

BASE = "http://irccs.pascale.it/fhir/"
CODE_SYSTEM = BASE + "CodeSystem/drug-supply"
ACTION_SYSTEM = BASE + "CodeSystem/drug-supply-action"
TAG_CODE = "drug-supply-lot"
LOT_OF_STUDY_PREFIX = BASE + "drug-supply/lot-of-study/"
SHIPPED_LOT_PREFIX = BASE + "drug-supply/lot/"
DELIVERY_LINK_PREFIX = BASE + "drug-supply/delivery-of-order/"
MEDICATION_SYSTEM = BASE + "drug-supply/medication"
DRUG_SYSTEM = BASE + "CodeSystem/requestable-drug"
EXT_PREFIX = BASE + "StructureDefinition/drug-supply-"
EXT_LOT = EXT_PREFIX + "lot"
EXT_PRODUCT = EXT_PREFIX + "product"
EXT_CANCEL_OUTCOME = EXT_PREFIX + "cancel-outcome"
GROUP_IDS_URL = "group_ids"
MIGRATION_ACTION = "lot-identifier-backfill"
PAGE_SIZE = 100

# esiti del report
OK, GIA_OK, NESSUNO, AMBIGUO, OK_ANNULLATA, CONFLITTO, ERRORE = (
    "aggiornata", "gia-presente", "nessuno", "ambiguo", "aggiornata-annullata", "conflitto-412", "errore")


def lot_key(numero):
    """Replica di DrugSupplyLots.lotKey: trim, via ogni spazio, maiuscolo (Locale.ROOT)."""
    # Java: trim() toglie i char <= U+0020; \s (senza UNICODE_CHARACTER_CLASS) e' solo [ \t\n\x0B\f\r]
    if numero is None:
        return ""
    trimmed = numero.strip("".join(chr(c) for c in range(0x21)))
    return re.sub(r"[ \t\n\x0B\f\r]+", "", trimmed).upper()


def day(value):
    return value[:10] if value else None


def id_part(ref, tipo):
    """Id da un riferimento 'Tipo/id' (anche con base o _history); None se di altro tipo."""
    if not ref:
        return None
    m = re.search(r"(?:^|/)" + re.escape(tipo) + r"/([^/]+)", ref)
    return m.group(1) if m else None


def identifier_value(res, system):
    for i in res.get("identifier", []):
        if i.get("system") == system:
            return i.get("value")
    return None


def study_of_delivery(d):
    for i in d.get("identifier", []):
        s = i.get("system") or ""
        if s.startswith(DELIVERY_LINK_PREFIX):
            return s[len(DELIVERY_LINK_PREFIX):], i.get("value")
    return None, None


def contained_lot(d):
    for c in d.get("contained", []):
        if c.get("resourceType") == "Medication" and c.get("id") == "lotto":
            return c
    return None


def has_lot_link(d, study):
    return any(e.get("url") == EXT_LOT for e in d.get("extension", [])) or any(
        i.get("system") == SHIPPED_LOT_PREFIX + study for i in d.get("identifier", []))


def is_returned(d):
    if d.get("status") != "abandoned":
        return False
    return any(e.get("url") == EXT_CANCEL_OUTCOME and
               (e.get("valueCode") or e.get("valueString") or e.get("valueCoding", {}).get("code")) == "returned"
               for e in d.get("extension", []))


def drug_of_request(sr):
    for c in (sr or {}).get("itemCodeableConcept", {}).get("coding", []):
        if c.get("system") == MEDICATION_SYSTEM and c.get("code"):
            return c["code"]
    return None


def drug_key(text):
    """Replica di DrugSupplyRules.drugKey: trim, spazi ripetuti -> uno, minuscolo."""
    return re.sub(r"\s+", " ", text.strip()).lower()


def request_text(sr):
    """Testo del farmaco di una riga vecchia, come DrugCatalog.idOf: text, altrimenti code requestable-drug."""
    item = (sr or {}).get("itemCodeableConcept") or {}
    if item.get("text", "").strip():
        return item["text"]
    return next((c["code"] for c in item.get("coding", []) if c.get("system") == DRUG_SYSTEM and c.get("code", "").strip()), None)


def drug_aliases(m):
    """Chiavi con cui i dati vecchi indicano il farmaco di catalogo (come DrugCatalog.of, senza dosaggio e forma):
    nome base (code.text, altrimenti ingredienti uniti da ' + ') e testo di ciascun ingrediente."""
    texts = [i["itemCodeableConcept"]["text"] for i in m.get("ingredient", [])
             if i.get("itemCodeableConcept", {}).get("text", "").strip()]
    base = (m.get("code") or {}).get("text", "").strip() or " + ".join(re.sub(r"\s+", " ", t.strip()) for t in texts)
    return {drug_key(t) for t in ([base] if base else []) + texts}


def resolve_drug(sr, aliases_by_drug):
    """Farmaco della riga: coding drug-supply/medication, altrimenti (dati vecchi) il testo cercato tra i farmaci
    dei lotti dello studio. Ritorna (OK, id) | (NESSUNO, None) | (AMBIGUO, None)."""
    coded = drug_of_request(sr)
    if coded:
        return OK, coded
    text = request_text(sr)
    if not text:
        return NESSUNO, None
    found = [d for d, a in aliases_by_drug.items() if drug_key(text) in a]
    return (OK, found[0]) if len(found) == 1 else ((AMBIGUO if found else NESSUNO), None)


def drug_of_lot(m):
    for e in m.get("extension", []):
        if e.get("url") == EXT_PRODUCT:
            return id_part((e.get("valueReference") or {}).get("reference"), "Medication")
    return None


def match_lot(delivery, drug_id, lots):
    """Ritorna (esito, lotto): un solo lotto con stesso numero normalizzato, farmaco e scadenza, altrimenti esito."""
    cl = contained_lot(delivery)
    c = cl.get("batch", {}) if cl else {}
    key, scad = lot_key(c.get("lotNumber")), day(c.get("expirationDate"))
    if not key or not drug_id or not scad:
        return NESSUNO, None
    cand = [m for m in lots
            if lot_key(m.get("batch", {}).get("lotNumber")) == key and drug_of_lot(m) == drug_id
            and day(m.get("batch", {}).get("expirationDate")) == scad]
    if not cand:
        return NESSUNO, None
    return (AMBIGUO, None) if len(cand) > 1 else (OK, cand[0])


def build_transaction(delivery, study, number, now):
    """Bundle transaction: PUT della spedizione col solo identifier in piu' (If-Match) + POST della Provenance."""
    new = json.loads(json.dumps(delivery))
    new.setdefault("identifier", []).append({"system": SHIPPED_LOT_PREFIX + study, "value": number})
    vid = delivery["meta"]["versionId"]
    rid = delivery["id"]
    prov = {"resourceType": "Provenance",
            "target": [{"reference": "SupplyDelivery/" + rid}, {"reference": "ResearchStudy/" + study}],
            "recorded": now,
            "activity": {"coding": [{"system": ACTION_SYSTEM, "code": MIGRATION_ACTION, "display": MIGRATION_ACTION}]},
            "agent": [{"who": {"display": "Script di migrazione PASTRL-789"}}],
            "reason": [{"text": "Backfill dell'identifier di lotto sulle spedizioni precedenti al registro lotti "
                                "(versione di partenza %s)" % vid}],
            # HAPI toglie la versione dai riferimenti di entity: la versione di partenza e' nel reason
            "entity": [{"role": "source", "what": {"reference": "SupplyDelivery/" + rid}}],
            "extension": [e for e in delivery.get("extension", []) if e.get("url") == GROUP_IDS_URL]}
    return {"resourceType": "Bundle", "type": "transaction", "entry": [
        {"resource": new, "request": {"method": "PUT", "url": "SupplyDelivery/" + rid, "ifMatch": 'W/"%s"' % vid}},
        {"fullUrl": "urn:uuid:" + str(uuid.uuid4()), "resource": prov, "request": {"method": "POST", "url": "Provenance"}}]}


class Fhir:
    def __init__(self, base, token):
        self.base = base.rstrip("/")
        self.token = token
        p = urllib.parse.urlparse(self.base)
        self.host, self.path = p.netloc, p.path.rstrip("/")

    def _req(self, method, url, body=None):
        h = {"Accept": "application/fhir+json"}
        if body is not None:
            h["Content-Type"] = "application/fhir+json"
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        data = json.dumps(body).encode() if body is not None else None
        with urllib.request.urlopen(urllib.request.Request(url, data, h, method=method), timeout=60) as r:
            return json.loads(r.read().decode() or "{}")

    def get(self, rel):
        return self._req("GET", self.base + "/" + rel.lstrip("/"))

    def rebase(self, link):
        """Il link next diventa un percorso relativo al fhir-url dato: mai un host diverso."""
        p = urllib.parse.urlparse(link)
        path = p.path[len(self.path):] if self.path and p.path.startswith(self.path) else p.path
        return path.lstrip("/") + ("?" + p.query if p.query else "")

    def search(self, rel):
        out, nxt = [], rel
        while nxt:
            b = self.get(nxt)
            out += [e["resource"] for e in b.get("entry", []) if "resource" in e]
            link = next((l["url"] for l in b.get("link", []) if l.get("relation") == "next"), None)
            nxt = self.rebase(link) if link else None
        return out

    def transaction(self, bundle):
        return self._req("POST", self.base, bundle)


def lots_by_study(fhir, only=None):
    q = urllib.parse.urlencode({"_tag": CODE_SYSTEM + "|" + TAG_CODE, "_count": PAGE_SIZE})
    out = {}
    for m in fhir.search("Medication?" + q):
        for i in m.get("identifier", []):
            s = i.get("system") or ""
            if s.startswith(LOT_OF_STUDY_PREFIX) and (only is None or s[len(LOT_OF_STUDY_PREFIX):] == only):
                out.setdefault(s[len(LOT_OF_STUDY_PREFIX):], []).append(m)
    return out


def process_study(fhir, study, lots, apply, now, rows, log=print):
    q = urllib.parse.urlencode({"identifier": DELIVERY_LINK_PREFIX + study + "|", "_count": PAGE_SIZE})
    requests, aliases = {}, {}
    for d in fhir.search("SupplyDelivery?" + q):
        if not d.get("partOf") or contained_lot(d) is None:
            continue
        _, order = study_of_delivery(d)
        lot = contained_lot(d).get("batch", {}).get("lotNumber", "")
        row = lambda esito: rows.append([d.get("id"), study, order, lot, esito])
        if has_lot_link(d, study):
            row(GIA_OK)
            continue
        try:
            rid = next((id_part(b.get("reference"), "SupplyRequest") for b in d.get("basedOn", [])
                        if id_part(b.get("reference"), "SupplyRequest")), None)
            if rid and rid not in requests:
                requests[rid] = fhir.get("SupplyRequest/" + rid)
            if not drug_of_request(requests.get(rid)):  # riga vecchia: servono i farmaci di catalogo dei lotti
                for m in lots:
                    pid = drug_of_lot(m)
                    if pid and pid not in aliases:
                        aliases[pid] = drug_aliases(fhir.get("Medication/" + pid))
            esito, drug = resolve_drug(requests.get(rid), aliases)
            if esito == OK:
                esito, m = match_lot(d, drug, lots)
            if esito != OK:
                row(esito)
                continue
            if not apply:
                row("da-aggiornare")
                continue
            fhir.transaction(build_transaction(d, study, lot_key(lot), now))
            # annullata con merce rientrata: stesso trattamento (solo identifier), esito distinto per il report
            row(OK_ANNULLATA if is_returned(d) else OK)
        except urllib.error.HTTPError as e:
            row(CONFLITTO if e.code in (409, 412) else ERRORE)
            log("studio %s spedizione %s: HTTP %s" % (study, d.get("id"), e.code))
        except (urllib.error.URLError, OSError, ValueError) as e:
            row(ERRORE)
            log("studio %s spedizione %s: %s" % (study, d.get("id"), type(e).__name__))


def main(argv=None, fhir_factory=Fhir):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fhir-url", required=True)
    ap.add_argument("--study", help="limita a un solo studio (id ResearchStudy)")
    ap.add_argument("--apply", action="store_true", help="scrive (default: dry-run)")
    ap.add_argument("--yes", action="store_true", help="non chiede conferma con --apply")
    ap.add_argument("--report", default="backfill-spedizioni-lotti.csv")
    a = ap.parse_args(argv)
    fhir = fhir_factory(a.fhir_url, os.environ.get("FHIR_TOKEN"))
    if a.apply and not a.yes:
        try:
            risposta = input("Scrivere su %s? Digitare 'si' per confermare: " % fhir.host).strip().lower()
        except EOFError:
            risposta = ""
        if risposta != "si":
            print("Annullato.")
            return 2
    lots = lots_by_study(fhir, a.study)
    if a.apply and not any(lots.values()):
        print("ERRORE: nessun lotto nel registro: URL del gateway al posto dell'HAPI diretto? Stop.")
        return 3
    studies = [a.study] if a.study else sorted(lots)
    rows, tot = [], {}
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    with open(a.report, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["spedizione", "studio", "ordine", "lotto", "esito"])
        for s in studies:
            if not lots.get(s):
                print("studio %s: nessun lotto nel registro" % s)
            n = len(rows)
            try:
                process_study(fhir, s, lots.get(s, []), a.apply, now, rows)
            except (urllib.error.URLError, OSError, ValueError) as e:
                print("studio %s: errore di lettura (%s)" % (s, type(e).__name__))
                rows.append(["", s, "", "", ERRORE])
            w.writerows(rows[n:])
            f.flush()
    for r in rows:
        tot[r[4]] = tot.get(r[4], 0) + 1
    print("%s su %s: %s (report: %s)" % ("APPLY" if a.apply else "DRY-RUN", fhir.host, tot or "nessuna spedizione", a.report))
    return 1 if tot.get(ERRORE) else 0


if __name__ == "__main__":
    sys.exit(main())
