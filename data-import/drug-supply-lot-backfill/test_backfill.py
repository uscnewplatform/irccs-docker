"""Test unitari con dati finti (nessun server). Esecuzione: python3 -I -m unittest discover -s . -p "test_backfill.py" -v"""
import contextlib, importlib.util, io, json, os, tempfile, unittest, urllib.error
from contextlib import redirect_stdout

spec = importlib.util.spec_from_file_location("bf", os.path.join(os.path.dirname(os.path.abspath(__file__)), "backfill-spedizioni-lotti.py"))
bf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bf)

S = "st1"


def delivery(rid="d1", number="L-001", expiry="2027-05-31", outcome=None, status="in-progress", linked=False):
    d = {"resourceType": "SupplyDelivery", "id": rid, "meta": {"versionId": "3"}, "status": status,
         "identifier": [{"system": bf.DELIVERY_LINK_PREFIX + S, "value": "ORD-9"}],
         "basedOn": [{"reference": "SupplyRequest/r1"}], "partOf": [{"reference": "SupplyDelivery/x"}],
         "extension": [{"url": "group_ids", "valueString": "g1"}],
         "contained": [{"resourceType": "Medication", "id": "lotto", "batch": {"lotNumber": number, "expirationDate": expiry}}]}
    if outcome:
        d["extension"].append({"url": bf.EXT_CANCEL_OUTCOME, "valueCode": outcome})
    if linked:
        d["identifier"].append({"system": bf.SHIPPED_LOT_PREFIX + S, "value": "L-001"})
    return d


def lot(lid, number="l- 001", drug="m1", expiry="2027-05-31"):
    return {"resourceType": "Medication", "id": lid, "batch": {"lotNumber": number, "expirationDate": expiry},
            "extension": [{"url": bf.EXT_PRODUCT, "valueReference": {"reference": "Medication/" + drug}}]}


REQ = {"resourceType": "SupplyRequest", "id": "r1",
       "itemCodeableConcept": {"coding": [{"system": bf.MEDICATION_SYSTEM, "code": "m1"}]}}


class FakeFhir:
    host = "finto.test"

    def __init__(self, deliveries, lots, fail=None):
        self.deliveries, self.lots, self.fail, self.tx = deliveries, lots, fail, []

    meds = {}

    def get(self, rel):
        return self.meds[rel] if rel.startswith("Medication/") else self.req if hasattr(self, "req") else REQ

    def search(self, rel):
        return self.deliveries

    def transaction(self, b):
        if self.fail:
            raise urllib.error.HTTPError("u", self.fail, "x", {}, None)
        self.tx.append(b)


class Test(unittest.TestCase):
    def test_lot_key_parita_java(self):
        # Java: trim + replaceAll("\\s+","") + toUpperCase(ROOT)
        for inp, exp in [("  ab 12\tc ", "AB12C"), (None, ""), ("", ""), ("x-1", "X-1"), ("a\u00a0b", "A\u00a0B")]:
            self.assertEqual(bf.lot_key(inp), exp)

    def run_study(self, ds, lots, apply=True, fail=None):
        f, rows = FakeFhir(ds, lots, fail), []
        bf.process_study(f, S, lots, apply, "2026-01-01T00:00:00+00:00", rows, log=lambda *_: None)
        return f, rows

    def test_aggiorna_con_identifier_e_provenance(self):
        f, rows = self.run_study([delivery()], [lot("a")])
        self.assertEqual(rows[0][4], bf.OK)
        e = f.tx[0]["entry"]
        put, prov = e[0], e[1]["resource"]
        self.assertEqual(put["request"]["ifMatch"], 'W/"3"')
        r = put["resource"]
        self.assertIn({"system": bf.SHIPPED_LOT_PREFIX + S, "value": "L-001"}, r["identifier"])
        self.assertFalse(any(x["url"] == bf.EXT_LOT for x in r["extension"]))
        self.assertEqual(r["meta"], {"versionId": "3"})
        self.assertEqual(prov["extension"], [{"url": "group_ids", "valueString": "g1"}])
        self.assertNotIn("identifier", prov["agent"][0]["who"])
        self.assertIn("versione di partenza 3", prov["reason"][0]["text"])
        self.assertEqual(prov["entity"][0]["what"]["reference"], "SupplyDelivery/d1")

    def test_dry_run_non_scrive(self):
        f, rows = self.run_study([delivery()], [lot("a")], apply=False)
        self.assertEqual(f.tx, [])
        self.assertEqual(rows[0][4], "da-aggiornare")

    def test_idempotente(self):
        f, rows = self.run_study([delivery(linked=True)], [lot("a")])
        self.assertEqual((f.tx, rows[0][4]), ([], bf.GIA_OK))

    def test_nessuno_ambiguo(self):
        self.assertEqual(self.run_study([delivery()], [])[1][0][4], bf.NESSUNO)
        self.assertEqual(self.run_study([delivery()], [lot("a", expiry="2028-01-01")])[1][0][4], bf.NESSUNO)
        self.assertEqual(self.run_study([delivery()], [lot("a", drug="m2")])[1][0][4], bf.NESSUNO)
        f, rows = self.run_study([delivery()], [lot("a"), lot("b", number="L-001")])
        self.assertEqual((f.tx, rows[0][4]), ([], bf.AMBIGUO))

    def test_rientrata_aggiornata(self):
        f, rows = self.run_study([delivery(outcome="returned", status="abandoned")], [lot("a")])
        self.assertEqual((len(f.tx), rows[0][4]), (1, bf.OK_ANNULLATA))
        # distrutta: si tratta normalmente
        self.assertEqual(self.run_study([delivery(outcome="destroyed", status="abandoned")], [lot("a")])[1][0][4], bf.OK)

    def test_412_salta(self):
        self.assertEqual(self.run_study([delivery()], [lot("a")], fail=412)[1][0][4], bf.CONFLITTO)

    def test_paginazione_stesso_host(self):
        c = bf.Fhir("https://a.test/fhir", None)
        self.assertEqual(c.rebase("http://evil.test/fhir/?_getpages=x"), "?_getpages=x")
        self.assertNotIn("evil", c.rebase("http://evil.test/fhir/SupplyDelivery?_page=2"))

    def test_main_dry_run_report(self):
        f = FakeFhir([delivery()], [lot("a")])
        f.search = lambda rel: [dict(lot("a"), identifier=[{"system": bf.LOT_OF_STUDY_PREFIX + S, "value": "l- 001"}])] if rel.startswith("Medication") else [delivery()]
        with tempfile.TemporaryDirectory() as t, redirect_stdout(io.StringIO()):
            rep = os.path.join(t, "r.csv")
            self.assertEqual(bf.main(["--fhir-url", "http://x/fhir", "--report", rep], lambda *_: f), 0)
            self.assertIn("da-aggiornare", open(rep).read())
        self.assertEqual(f.tx, [])

    def test_errore_di_rete_non_ferma(self):
        f = FakeFhir([delivery("d1"), delivery("d2")], [lot("a")])
        f.get = lambda rel: (_ for _ in ()).throw(urllib.error.URLError("x"))
        rows = []
        bf.process_study(f, S, [lot("a")], True, "t", rows, log=lambda *_: None)
        self.assertEqual([r[4] for r in rows], [bf.ERRORE, bf.ERRORE])

    def test_apply_senza_lotti_stop(self):
        f = FakeFhir([], [])
        f.search = lambda rel: []
        with redirect_stdout(io.StringIO()):
            self.assertEqual(bf.main(["--fhir-url", "http://x/fhir", "--apply", "--yes", "--report", os.devnull], lambda *_: f), 3)

    def test_provenance_fullurl(self):
        b = bf.build_transaction(delivery(), S, "L-001", "t")
        self.assertTrue(b["entry"][1]["fullUrl"].startswith("urn:uuid:"))

    OLD_REQ = {"resourceType": "SupplyRequest", "id": "r1", "itemCodeableConcept": {
        "text": " Metformina  ", "coding": [{"system": bf.DRUG_SYSTEM, "code": "Metformina"}]}}

    def run_old(self, meds, lots):
        f, rows = FakeFhir([delivery()], lots), []
        f.req, f.meds = self.OLD_REQ, meds
        bf.process_study(f, S, lots, True, "t", rows, log=lambda *_: None)
        return f, rows

    @staticmethod
    def med(name):
        return {"resourceType": "Medication", "ingredient": [{"itemCodeableConcept": {"text": name}}]}

    def test_riga_vecchia_solo_testo_combacia(self):
        f, rows = self.run_old({"Medication/m1": self.med("metformina")}, [lot("a")])
        self.assertEqual((rows[0][4], len(f.tx)), (bf.OK, 1))

    def test_riga_vecchia_due_farmaci_stesso_nome_ambiguo(self):
        f, rows = self.run_old({"Medication/m1": self.med("Metformina"), "Medication/m2": self.med("METFORMINA")},
                               [lot("a"), lot("b", drug="m2")])
        self.assertEqual((rows[0][4], f.tx), (bf.AMBIGUO, []))

    def test_riga_vecchia_nome_diverso_nessuno(self):
        f, rows = self.run_old({"Medication/m1": self.med("Aspirina")}, [lot("a")])
        self.assertEqual((rows[0][4], f.tx), (bf.NESSUNO, []))

    def test_fhir_url_obbligatorio(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            bf.main([])


if __name__ == "__main__":
    unittest.main()
