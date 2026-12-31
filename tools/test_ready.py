#!/usr/bin/env python3
"""Tests of ready.py. Each breaks a good model in one way and expects the check to say so. Run: python tools/test_ready.py"""
import json, shutil, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ready

GOOD = ready.ROOT / "models" / "extran4-weir"


class Check(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.f = Path(self.t.name) / "a-model"; shutil.copytree(GOOD, self.f)
        j = json.loads((self.f / "model.json").read_text()); j["source"] = "Own work, for a test"; (self.f / "model.json").write_text(json.dumps(j))

    def tearDown(self): self.t.cleanup()

    def edit(self, old, new):
        p = self.f / "model.inp"; s = p.read_text(); self.assertIn(old, s); p.write_text(s.replace(old, new, 1))

    def says(self, words, **k):
        bad, _, _ = ready.check(self.f, **k); self.assertTrue(any(words in b for b in bad), f"{words!r} not in {bad}")

    def test_a_good_model_passes_and_nothing_is_written(self):
        before = (self.f / "expected.json").read_bytes(); self.assertEqual(ready.check(self.f)[0], []); self.assertEqual((self.f / "expected.json").read_bytes(), before)

    def test_a_changed_model_is_noticed(self):
        w = next(l for l in (self.f / "model.inp").read_text().splitlines() if l.startswith("90010") and "TRANSVERSE" in l); self.edit(w, w.replace("3.0 ", "2.0 ", 1)); self.says("peaks differ")

    def test_a_changed_model_passes_after_writing(self):
        w = next(l for l in (self.f / "model.inp").read_text().splitlines() if l.startswith("90010") and "TRANSVERSE" in l); self.edit(w, w.replace("3.0 ", "2.0 ", 1))
        self.assertEqual(ready.check(self.f, write=True)[0], []); self.assertEqual(ready.check(self.f)[0], [])

    def test_an_error_of_the_engine_is_reported(self): self.edit("82309            15009            TRANSVERSE", "82309            nowhere          TRANSVERSE"); self.says("ERROR 209")
    def test_a_missing_source(self): (self.f / "model.json").write_text('{"title": "x"}'); self.says('needs "source"')
    def test_a_source_that_isnt_there(self):
        if not ready.in_repository("no/such/file.inp"): j = json.loads((self.f / "model.json").read_text()); j["source"] = "no/such/file.inp"; (self.f / "model.json").write_text(json.dumps(j)); self.says("neither a web page")
    def test_results_are_left_out(self): (self.f / "model.rpt").write_text("x"); self.says("is a result")
    def test_a_path_on_a_computer(self): self.edit("[TITLE]", "[TITLE]\nC:\\Users\\someone\\model"); self.says("somebody's computer")
    def test_a_missing_file(self): self.edit("[TITLE]", "[FILES]\nUSE HOTSTART \"start.hsf\"\n\n[TITLE]"); self.says("start.hsf")
    def test_a_model_that_saves_a_file(self): self.edit("[TITLE]", "[FILES]\nSAVE Outflows/Calibration \"D:\\results\\x.txt\"\n\n[TITLE]"); self.says("saves a file"); self.says("without a path")
    def test_a_file_that_nothing_uses(self): (self.f / "notes.txt").write_text("x"); self.says("nothing uses notes.txt")
    def test_results_without_every_element(self): self.edit("NODES ALL", "NODES NONE"); self.says("node_depth")
    def test_a_bad_name(self): g = self.f.with_name("A Model"); self.f.rename(g); self.f = g; self.says("small letters")
    def test_an_endless_run_is_stopped(self): self.assertIn("didn't finish", ready.run(self.f / "model.inp", self.t.name, timeout=0.01)[2][0])

    def test_a_copy_is_found_when_only_its_title_differs(self):
        self.edit("[TITLE]", "[TITLE]\nAnother name"); self.assertEqual(ready.twins([GOOD, self.f]), [(GOOD.name, "a-model")])

    def test_noise_is_left_out_and_a_missing_element_never(self):
        a = {"node_depth": {"n": 0.001, "m": 2.0}, "link_flow": {}, "subcatchment_runoff": {}}
        b = {"node_depth": {"n": 0.004, "m": 2.0}, "link_flow": {"l": 1.0}, "subcatchment_runoff": {}}
        self.assertEqual([r[1] for r in ready.apart(a, b, 0.01)], ["l"]); self.assertEqual(ready.apart(a, a, 0), [])


if __name__ == "__main__": unittest.main()
