"""Test unitari con dati finti (nessun server). Esecuzione dalla radice del repo:
python3 -I -m unittest discover -s data-import/requestable-identifier-migration -p test_migra.py -v"""
from unittest import mock
import contextlib, csv, importlib.util, io, json, os, tempfile, unittest, urllib.error

spec = importlib.util.spec_from_file_location(
    "mg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "migra-richiedibile-identifier.py"))
mg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mg)


def ing(active, name="x"):
    i = {"itemCodeableConcept": {"text": name}}
    if active is not None:
        i["isActive"] = active
    return i


def med(mid, actives, tag=None, identifier=None, groups=None, ver="4"):
    m = {"resourceType": "Medication", "id": mid, "meta": {"versionId": ver},
         "ingredient": [ing(a, "p%d" % n) for n, a in enumerate(actives)]}
    if tag:
        m["meta"]["tag"] = [{"system": mg.CODE_SYSTEM, "code": tag}]
    if identifier:
        m["identifier"] = [{"system": mg.NOT_REQUESTABLE, "value": "true"}]
    if groups:
        m["extension"] = [{"url": "group_ids", "valueString": groups}]
    return m


class FakeFhir:
    host = "finto.test"

    def __init__(self, meds, fail=None):
        self.meds, self.fail, self.tx = meds, fail, []

    software, lots = "HAPI FHIR Server", 1

    def get(self, rel):
        return {"software": {"name": self.software}} if rel == "metadata" else {"total": self.lots}

    def search(self, rel):
        return self.meds

    def transaction(self, b):
        if self.fail:
            raise urllib.error.HTTPError("u", self.fail, "x", {}, None)
        self.tx.append(b)


class Test(unittest.TestCase):
    def run_it(self, meds, apply=True, fail=None):
        f, rows = FakeFhir(meds, fail), []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            mg.process(f, apply, "2026-01-01T00:00:00+00:00", rows)
        return f, rows, out.getvalue()

    def test_selezione_catalogo_anche_misto(self):
        sel = lambda m: mg.needs_migration(m)
        self.assertTrue(sel(med("a", [False])))
        self.assertTrue(sel(med("a", [True, False])))
        self.assertFalse(sel(med("a", [True])))
        self.assertFalse(sel(med("a", [None])))
        self.assertFalse(sel(med("a", [])))

    def test_trasformazione(self):
        m = med("a", [True, False, None])
        n = mg.migrate_catalog(m)
        self.assertEqual(n["identifier"], [{"system": mg.NOT_REQUESTABLE, "value": "true"}])
        self.assertEqual([i.get("isActive") for i in n["ingredient"]], [True, None, None])
        self.assertEqual(n["ingredient"][1]["itemCodeableConcept"], m["ingredient"][1]["itemCodeableConcept"])
        self.assertIn(False, [i.get("isActive") for i in m["ingredient"]])  # originale intatto

    def test_identifier_gia_presente_non_duplicato(self):
        n = mg.migrate_catalog(med("a", [False], identifier=True))
        self.assertEqual(len(n["identifier"]), 1)

    def test_lotti_solo_pulizia(self):
        f, rows, _ = self.run_it([med("l1", [False], tag=mg.TAG_LOT)])
        self.assertEqual(rows[0][-1], "lotto-pulito")
        res = f.tx[0]["entry"][0]["resource"]
        self.assertNotIn("identifier", res)
        self.assertNotIn("isActive", res["ingredient"][0])

    def test_lotto_senza_isactive_ignorato(self):
        f, rows, _ = self.run_it([med("l1", [None], tag=mg.TAG_LOT)])
        self.assertEqual(rows, [])
        self.assertEqual(f.tx, [])

    def test_dry_run_non_scrive(self):
        f, rows, _ = self.run_it([med("a", [False]), med("l1", [False], tag=mg.TAG_LOT)], apply=False)
        self.assertEqual(f.tx, [])
        self.assertEqual([r[-1] for r in rows], ["da-aggiornare", "da-aggiornare"])

    def test_apply_provenance(self):
        f, rows, _ = self.run_it([med("a", [False], ver="7")])
        self.assertEqual(rows[0][-1], "aggiornata")
        put, prov = f.tx[0]["entry"]
        self.assertEqual(put["request"], {"method": "PUT", "url": "Medication/a", "ifMatch": 'W/"7"'})
        p = prov["resource"]
        self.assertEqual(p["activity"]["coding"][0]["code"], "requestable-identifier-migration")
        self.assertEqual(p["activity"]["coding"][0]["system"], mg.ACTION_SYSTEM)
        self.assertIn("7", p["reason"][0]["text"])
        self.assertEqual(p["agent"][0]["type"]["coding"][0]["code"], "assembler")
        self.assertEqual(p["agent"][0]["type"]["coding"][0]["system"],
                         "http://terminology.hl7.org/CodeSystem/provenance-participant-type")
        self.assertEqual(p["entity"][0]["what"]["reference"], "Medication/a")
        self.assertEqual(p["extension"], [])

    def test_group_ids_solo_se_presenti(self):
        f, _, _ = self.run_it([med("a", [False], groups="g1")])
        self.assertEqual(f.tx[0]["entry"][1]["resource"]["extension"], [{"url": "group_ids", "valueString": "g1"}])

    def test_idempotenza(self):
        m = mg.migrate_catalog(med("a", [False]))
        f, rows, _ = self.run_it([m])
        self.assertEqual(f.tx, [])
        self.assertEqual([r[-1] for r in rows], ["gia-migrata"])

    def test_412_saltato(self):
        _, rows, out = self.run_it([med("a", [False])], fail=412)
        self.assertEqual(rows[0][-1], "conflitto-412")
        self.assertNotIn("Bearer", out)

    def test_errore_rete(self):
        _, rows, _ = self.run_it([med("a", [False])], fail=500)
        self.assertEqual(rows[0][-1], "errore")

    def test_paginazione_non_segue_altri_host(self):
        calls = []

        class P(mg.Fhir):
            def get(self, rel):
                calls.append(rel)
                return {"entry": [], "link": [{"relation": "next", "url": "http://evil.test/fhir?_getpages=1"}]} \
                    if len(calls) == 1 else {"entry": []}

        P("http://hapi:8080/fhir", "tok").search("Medication?_count=100")
        self.assertEqual(calls[1], "?_getpages=1")  # ricostruito sull'host dato

    def test_token_solo_da_env_e_non_nei_log(self):
        seen = {}

        def factory(url, tok):
            seen["tok"] = tok
            return FakeFhir([med("a", [False])])

        with mock.patch.dict(os.environ, {"FHIR_TOKEN": "SEGRETO"}), tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            rep = os.path.join(d, "r.csv")
            rc = mg.main(["--fhir-url", "http://x/fhir", "--report", rep], fhir_factory=factory)
            csvtxt = open(rep).read()
        self.assertEqual(rc, 0)
        self.assertEqual(seen["tok"], "SEGRETO")
        self.assertNotIn("SEGRETO", out.getvalue() + csvtxt)
        self.assertIn("da-aggiornare", csvtxt)

    def test_apply_senza_conferma_annulla(self):
        with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", return_value="no"):
            rc = mg.main(["--fhir-url", "http://x/fhir", "--apply", "--report", os.devnull],
                         fhir_factory=lambda u, t: FakeFhir([]))
        self.assertEqual(rc, 2)  # stdin non interattivo -> nessuna conferma

    def test_exit_1_con_conflitti_o_errori(self):
        for code in (412, 500):
            with contextlib.redirect_stdout(io.StringIO()), mock.patch("builtins.input", return_value="si"):
                rc = mg.main(["--fhir-url", "http://x/fhir", "--apply", "--report", os.devnull],
                             fhir_factory=lambda u, t, c=code: FakeFhir([med("a", [False])], fail=c))
            self.assertEqual(rc, 1)

    def apply_main(self, f, *extra):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = mg.main(["--fhir-url", "http://x/fhir", "--apply", "--yes", "--report", os.devnull, *extra],
                         fhir_factory=lambda u, t: f)
        return rc, out.getvalue()

    def test_gateway_non_hapi_stop(self):
        f = FakeFhir([med("a", [False])])
        f.software = "Quarkus gateway"
        rc, _ = self.apply_main(f)
        self.assertEqual((rc, f.tx), (3, []))

    def test_dry_run_avviso_su_stderr_exit_0(self):
        f = FakeFhir([med("a", [False])])
        f.software = "Quarkus gateway"
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = mg.main(["--fhir-url", "http://x/fhir", "--report", os.devnull], fhir_factory=lambda u, t: f)
        self.assertEqual(rc, 0)
        self.assertIn("AVVISO", err.getvalue())
        self.assertIn("HAPI diretto", err.getvalue())

    def test_zero_lotti_stop_salvo_senza_lotti(self):
        f = FakeFhir([med("a", [False])])
        f.lots = 0
        rc, _ = self.apply_main(f)
        self.assertEqual((rc, f.tx), (3, []))
        rc, _ = self.apply_main(f, "--senza-lotti")
        self.assertEqual((rc, len(f.tx)), (0, 1))

    def test_lotto_isactive_true_pulito(self):
        f, rows, _ = self.run_it([med("l1", [True], tag=mg.TAG_LOT)])
        self.assertEqual(rows[0][-1], "lotto-pulito")
        self.assertNotIn("isActive", f.tx[0]["entry"][0]["resource"]["ingredient"][0])

    def test_identifier_valore_errato(self):
        bad = med("a", [False])
        bad["identifier"] = [{"system": mg.NOT_REQUESTABLE, "value": "false"}]
        n = mg.migrate_catalog(bad)
        self.assertEqual(n["identifier"], [{"system": mg.NOT_REQUESTABLE, "value": "true"}])
        # senza isActive=false il farmaco non viene toccato (non diventa non richiedibile)
        ok = med("b", [True])
        ok["identifier"] = [{"system": mg.NOT_REQUESTABLE, "value": "false"}]
        f, rows, _ = self.run_it([ok])
        self.assertEqual((rows, f.tx), ([], []))


if __name__ == "__main__":
    unittest.main()
