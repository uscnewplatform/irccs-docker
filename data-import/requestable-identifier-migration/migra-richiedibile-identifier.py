#!/usr/bin/env python3
"""PASTRL-798: migrazione del flag "farmaco non richiedibile" da Medication.ingredient.isActive all'identifier.

Catalogo (Medication SENZA tag drug-supply|drug-supply-lot): ogni farmaco con ALMENO UN ingrediente isActive=false
(anche misto) riceve l'identifier <BASE>drug-supply/not-requestable | "true" (se manca) e perde i valori
isActive=false dagli ingredienti (quelli con isActive=true restano). Lotti (tag drug-supply|drug-supply-lot) con
isActive=false copiato: si toglie solo isActive, senza identifier (esito 'lotto-pulito').

Per ogni risorsa modificata scrive, nella stessa transaction, una Provenance (attivita' requestable-identifier-migration).
Scrittura con If-Match sulla versione letta (412 = modificata da altri: salta e riporta). Idempotente.

Uso (dry-run di default):
    FHIR_TOKEN=... python3 migra-richiedibile-identifier.py --fhir-url http://host:8080/fhir
    FHIR_TOKEN=... python3 migra-richiedibile-identifier.py --fhir-url http://host:8080/fhir --apply [--yes]
--fhir-url deve essere l'HAPI DIRETTO, NON il gateway del microservizio (DrugSupplyEnforcer toglie i lotti dai
Bundle e rifiuta le scritture). Il token si legge SOLO dalla variabile d'ambiente FHIR_TOKEN.
"""
import argparse, csv, datetime, json, os, sys, urllib.error, urllib.parse, urllib.request, uuid

BASE = "http://irccs.pascale.it/fhir/"
CODE_SYSTEM = BASE + "CodeSystem/drug-supply"
ACTION_SYSTEM = BASE + "CodeSystem/drug-supply-action"
TAG_LOT = "drug-supply-lot"
NOT_REQUESTABLE = BASE + "drug-supply/not-requestable"
GROUP_IDS_URL = "group_ids"
MIGRATION_ACTION = "requestable-identifier-migration"
PAGE_SIZE = 100

DA_AGGIORNARE, AGGIORNATA, GIA_MIGRATA, LOTTO_PULITO, CONFLITTO, ERRORE = (
    "da-aggiornare", "aggiornata", "gia-migrata", "lotto-pulito", "conflitto-412", "errore")


def is_lot(m):
    return any(t.get("system") == CODE_SYSTEM and t.get("code") == TAG_LOT for t in m.get("meta", {}).get("tag", []))


def has_inactive(m):
    return any(i.get("isActive") is False for i in m.get("ingredient", []))


def has_identifier(m):
    """Il segnale conta solo con value esattamente "true"."""
    return any(i.get("system") == NOT_REQUESTABLE and i.get("value") == "true" for i in m.get("identifier", []))


def needs_migration(m):
    """Farmaco di catalogo con almeno un ingrediente isActive=false."""
    return not is_lot(m) and has_inactive(m)


def strip_inactive(m):
    new = json.loads(json.dumps(m))
    for i in new.get("ingredient", []):
        if i.get("isActive") is False:
            del i["isActive"]
    return new


def strip_lot(m):
    """Lotto: toglie isActive qualunque valore (come newLot del servizio)."""
    new = json.loads(json.dumps(m))
    for i in new.get("ingredient", []):
        i.pop("isActive", None)
    return new


def has_lot_flag(m):
    return any("isActive" in i for i in m.get("ingredient", []))


def migrate_catalog(m):
    """Solo per farmaci con isActive=false: identifier portato a "true" (valori diversi dello stesso system
    sostituiti). Un farmaco senza isActive=false non viene mai toccato, nemmeno se ha un identifier anomalo."""
    new = strip_inactive(m)
    new["identifier"] = [i for i in new.get("identifier", []) if i.get("system") != NOT_REQUESTABLE]
    new["identifier"].append({"system": NOT_REQUESTABLE, "value": "true"})
    return new


def build_transaction(old, new, now):
    """Bundle transaction: PUT con If-Match + POST della Provenance."""
    vid, rid = old["meta"]["versionId"], old["id"]
    prov = {"resourceType": "Provenance",
            "target": [{"reference": "Medication/" + rid}],
            "recorded": now,
            "activity": {"coding": [{"system": ACTION_SYSTEM, "code": MIGRATION_ACTION, "display": MIGRATION_ACTION}]},
            "agent": [{"type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/provenance-participant-type",
                                            "code": "assembler", "display": "Assembler"}]},
                       "who": {"display": "Script di migrazione PASTRL-798"}}],
            "reason": [{"text": "Migrazione del flag non richiedibile da ingredient.isActive all'identifier "
                                "(versione di partenza %s)" % vid}],
            # HAPI toglie la versione dai riferimenti: la versione di partenza e' nel reason
            "entity": [{"role": "source", "what": {"reference": "Medication/" + rid}}],
            "extension": [e for e in old.get("extension", []) if e.get("url") == GROUP_IDS_URL]}
    return {"resourceType": "Bundle", "type": "transaction", "entry": [
        {"resource": new, "request": {"method": "PUT", "url": "Medication/" + rid, "ifMatch": 'W/"%s"' % vid}},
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
        """Il link next diventa relativo al fhir-url dato: mai un host diverso."""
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


def process(fhir, apply, now, rows, log=print):
    # tutte le Medication: la selezione catalogo/lotti si fa qui (tag), non sul server
    for m in fhir.search("Medication?" + urllib.parse.urlencode({"_count": PAGE_SIZE})):
        lot = is_lot(m)
        if lot and has_lot_flag(m):
            new, ok = strip_lot(m), LOTTO_PULITO
        elif not lot and has_inactive(m):
            new, ok = migrate_catalog(m), AGGIORNATA
        elif not lot and has_identifier(m):
            rows.append([m.get("id"), "catalogo", GIA_MIGRATA])
            continue
        else:
            continue
        kind = "lotto" if lot else "catalogo"
        if not apply:
            rows.append([m.get("id"), kind, DA_AGGIORNARE])
            continue
        try:
            fhir.transaction(build_transaction(m, new, now))
            rows.append([m.get("id"), kind, ok])
        except urllib.error.HTTPError as e:
            rows.append([m.get("id"), kind, CONFLITTO if e.code in (409, 412) else ERRORE])
            log("Medication %s: HTTP %s" % (m.get("id"), e.code))
        except (urllib.error.URLError, OSError, ValueError) as e:
            rows.append([m.get("id"), kind, ERRORE])
            log("Medication %s: %s" % (m.get("id"), type(e).__name__))


def check_hapi(fhir, senza_lotti):
    """Prima di scrivere: server HAPI diretto (non gateway) e lotti presenti. Ritorna un messaggio d'errore o None."""
    try:
        name = (fhir.get("metadata").get("software") or {}).get("name", "")
        if "HAPI" not in name:
            return "ERRORE: il server non e' un HAPI diretto (gateway del microservizio?). Stop."
        q = urllib.parse.urlencode({"_tag": CODE_SYSTEM + "|" + TAG_LOT, "_summary": "count"})
        if fhir.get("Medication?" + q).get("total", 0) == 0 and not senza_lotti:
            return "ERRORE: nessun lotto nel registro: URL del gateway al posto dell'HAPI diretto? Usare --senza-lotti se e' normale. Stop."
    except (urllib.error.URLError, OSError, ValueError) as e:
        return "ERRORE: controllo del server fallito (%s). Stop." % type(e).__name__
    return None


def main(argv=None, fhir_factory=Fhir):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fhir-url", required=True, help="HAPI diretto, non il gateway")
    ap.add_argument("--apply", action="store_true", help="scrive (default: dry-run)")
    ap.add_argument("--yes", action="store_true", help="non chiede conferma con --apply")
    ap.add_argument("--senza-lotti", action="store_true", help="con --apply accetta un registro senza lotti (es. in locale)")
    ap.add_argument("--report", default="migra-richiedibile-identifier.csv")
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
    err = check_hapi(fhir, a.senza_lotti)
    if err and a.apply:
        print(err)
        return 3
    if err:  # dry-run: solo avviso, exit code invariato
        print("AVVISO: " + err.replace("ERRORE: ", "").replace(" Stop.", "")
              + " Puntare all'HAPI diretto, non al gateway del microservizio.", file=sys.stderr)
    rows = []
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    try:
        process(fhir, a.apply, now, rows)
    except (urllib.error.URLError, OSError, ValueError) as e:
        print("errore di lettura (%s)" % type(e).__name__)
        rows.append(["", "", ERRORE])
    with open(a.report, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["medication", "tipo", "esito"])
        w.writerows(rows)
    tot = {}
    for r in rows:
        tot[r[2]] = tot.get(r[2], 0) + 1
    print("%s su %s: %s (report: %s)" % ("APPLY" if a.apply else "DRY-RUN", fhir.host, tot or "nessuna modifica", a.report))
    return 1 if tot.get(ERRORE) or tot.get(CONFLITTO) else 0


if __name__ == "__main__":
    sys.exit(main())
