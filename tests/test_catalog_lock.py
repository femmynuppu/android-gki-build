import sys
from pathlib import Path
import json
import unittest
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root / "scripts"))
from catalog_lock import resolve, COMMON

class CatalogLockTests(unittest.TestCase):
    def test_all_branches_have_matching_locks(self):
        rows = json.loads((root / "config/google-releases.json").read_text())
        for key in {r["android"] + "-" + r["family"] for r in rows}:
            self.assertEqual(resolve(key)["susfs"]["ref"],"gki-"+key)
            for name in COMMON:
                self.assertRegex(resolve(key)[name]["commit"],"^[a-f0-9]{40}$")
    def test_reject_other_series(self):
        with self.assertRaises(ValueError):
            resolve("android12-6.6")
