import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/test-design"
EXAMPLE = ROOT / "examples/shopping-cart"
sys.path.insert(0, str(SKILL / "scripts"))
import render_tree as tree
import reports


class TreeTests(unittest.TestCase):
    def setUp(self):
        self.data = tree.prepare(tree.read_data((EXAMPLE / "tree.json").read_text()))

    def test_single_feature_and_documented_example(self):
        doc = (SKILL / "references/tree.md").read_text()
        for source in (re.search(r"```json\n(.*?)\n```", doc, re.S)[1],
                       (ROOT / "examples/notification-service/tree.json").read_text()):
            data = tree.prepare(tree.read_data(source))
            self.assertEqual(tree.read_data(tree.render(data)), data)
            self.assertEqual(len(data["cases"][0]["path"]), 2)

    def test_validation(self):
        for field, value in (("root",""), ("selected",["missing"]), ("cuts",[{"ids":["Q1"]}]),
                             ("cases", self.data["cases"]*2), ("checks", self.data["checks"][:1]),
                             ("results",[{"id":"Q1","check":"Order processing","status":"pass","evidence":"a"}])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                tree.prepare(dict(self.data, **{field:value}))

    def test_escape_and_size(self):
        self.data["root"] = "</template><script>alert(1)</script> &lt;"
        html = tree.render(self.data, "en", True)
        self.assertEqual(html.count("<script>"), 1)
        self.assertEqual(tree.read_data(html), self.data)
        with self.assertRaises(ValueError):
            tree.render(dict(self.data, root="a"*1_000_000))

    def test_language_labels(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fr.json"
            labels = tree.translations("en")
            labels.update({"取消":"Annuler", "预期":"Résultat attendu", "操作":"Étapes",
                           "本轮未选":"Hors sélection", "通过":"L'essai </script>"})
            path.write_text(json.dumps(labels))
            labels = tree.translations("fr-CA", path)
            page = tree.render(self.data, "fr-CA", True, labels)
            self.assertIn('lang="fr-CA"', page)
            self.assertIn(">Annuler<", page)
            self.assertEqual(page.count("</script>"), 1)
            self.assertEqual(tree.read_data(page), self.data)
            self.assertIn("Résultat attendu", reports.markdown(self.data, labels))
            self.assertIn("本轮未选", reports.markdown(self.data, {}))
            with self.assertRaises(ValueError):
                tree.translations("fr")
            with self.assertRaises(ValueError):
                tree.translations("fr", EXAMPLE / "tree.json")

    def test_restore(self):
        data = self.data
        selection = dict(version=data["version"],cuts=[dict(ids=["Q2"],reason="later")],selected=[])
        trimmed = tree.restore_selection(data,selection)
        self.assertEqual(reports.outcomes(trimmed)[0]["planned"],0)
        self.assertEqual(tree.prepare(trimmed,[dict(ids=["Q2"],kind="恢复")])["cuts"],[])
        with self.assertRaises(ValueError):
            tree.restore_selection(data,dict(selection,version="other"))

    def test_defer_without_pruning(self):
        self.data["checks"][1]["recommended"] = False
        stats, states = reports.outcomes(self.data)
        self.assertEqual((stats["designed"],stats["kept"],stats["planned"]), (5,5,3))
        self.assertEqual(states["P1"], "unverified")
        self.assertIn("Outside this run 2", reports.markdown(self.data))
        self.data["selected"] = ["Order processing"]
        self.assertEqual(reports.outcomes(self.data)[0]["planned"], 2)
        self.data["selected"] = []
        self.assertEqual(reports.outcomes(self.data)[0]["planned"], 0)

    def test_recommendation_change_preserves_choices(self):
        old = dict(self.data, selected=["Form feedback"])
        new = copy.deepcopy(self.data)
        new["checks"][0].update(recommended=True, detail="Boundary risk")
        new["checks"][2]["recommended"] = False
        reports.carry(new, old)
        self.assertEqual(new["selected"], ["Form feedback"])
        self.assertIn("|  | Cart limits (Recommended) |", reports.markdown(new))

    def test_partial_recommendations_and_evidence(self):
        self.data["checks"][0]["recommended"] = ["Q1", "Q3"]
        self.data["checks"][1]["recommended"] = False
        data = tree.prepare(self.data)
        self.assertEqual(reports.outcomes(data)[0]["planned"], 2)
        chosen = [{"name": "Form feedback", "ids": ["Q1"]}]
        old = tree.restore_selection(data, dict(version=data["version"], cuts=[], selected=chosen))
        old["results"] = reports.junit(EXAMPLE / "sample.xml", old)
        stats, states = reports.outcomes(old)
        self.assertEqual((stats["planned"], states["Q1"], states["Q3"]), (1, "partial", "passed"))
        self.assertIn("Recommended: Q1, Q3", reports.markdown(old))
        reports.carry(data, old)
        self.assertEqual(data["selected"], chosen)
        with self.assertRaises(ValueError):
            tree.prepare(dict(data, selected=[dict(name="Cart limits", ids=["P1"])]))
        data["checks"][0]["recommended"] = ["P1"]
        with self.assertRaises(ValueError):
            tree.prepare(data)

    def test_incremental(self):
        old = tree.prepare(dict(self.data, selected=["Cart limits"],
                          cuts=[dict(ids=["Q1","Q2"], reason="later")]))
        old["results"] = reports.junit(EXAMPLE / "sample.xml", old)
        new = copy.deepcopy(self.data)
        new["cases"][0]["expect"]="Changed"
        new["cases"][4]["id"]="P3"
        for check in new["checks"]:
            if "P2" in check["ids"]:
                check["ids"].remove("P2")
                check["ids"].append("P3")
                del check["tests"]["P2"]
        reports.carry(new,old)
        new=tree.prepare(new)
        self.assertEqual(new["changes"],dict(added=["P3"],removed=["P2"],changed=["Q1"],review=["Q1"]))
        self.assertEqual(new["cuts"][0]["ids"],["Q2"])
        self.assertEqual({r["id"] for r in new["history"]},{"Q2","Q3","P1"})
        self.assertEqual(reports.outcomes(new)[0]["executed"],0)

    def test_results(self):
        self.data["results"]=reports.junit(EXAMPLE / "sample.xml",self.data)
        stats,states=reports.outcomes(self.data)
        self.assertEqual(stats,dict(designed=5,kept=5,planned=5,executed=4,passed=3,
                                    failed=1,partial=0,unverified=1))
        self.assertEqual(states["P1"],"failed")
        self.data["selected"]=reports.defaults(self.data)+["Form feedback"]
        self.assertEqual(reports.outcomes(self.data)[0]["partial"],2)
        self.assertNotIn("Two orders",tree.render(self.data))

    def test_unsafe_or_ambiguous_xml(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"test.xml"
            for xml in ['<!DOCTYPE x><x/>','<x/>','<x><testcase name="Cart.over"/><testcase name="Cart.over"/></x>']:
                path.write_text(xml)
                with self.assertRaises(ValueError):
                    reports.junit(path,self.data)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            for fmt in ("json","html","md","fragment"):
                out=Path(folder)/fmt
                args=[sys.executable,"-B",str(SKILL/"scripts/render_tree.py"),str(EXAMPLE/"tree.json"),
                      str(out),"--format",fmt,"--lang","en","--junit",str(EXAMPLE/"sample.xml")]
                subprocess.run(args,check=True)
                text=out.read_text()
                self.assertIn("Cart.over",text)
                self.assertNotIn("sendFollowUpMessage",text)
                self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
                if fmt != "md":
                    self.assertEqual(len(tree.read_data(text)["results"]),5)
