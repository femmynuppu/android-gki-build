"""Offline contract tests for matrix selection and ZIP verification."""
import gzip
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import gki_plan as plan
import verify_packages as verify


def zipped(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as output:
        for name, data in files.items():
            output.writestr(name, data)
    return stream.getvalue()


def meta(data, id_, name):
    return {"name": name, "id": id_, "size_in_bytes": len(data), "expired": False,
            "digest": "sha256:" + verify.sha(data)}


class Plans(unittest.TestCase):
    def test_presets(self):
        rows = plan.select("all")
        self.assertEqual([r["android"] for r in rows], list(plan.FAMILIES))
        self.assertEqual([r for r in rows if r["full"]], plan.select(plan.DEFAULT))
        self.assertEqual(len(rows), 5)
        self.assertIn("Preview only", plan.describe(rows, "plan"))

    def test_form_matches_presets(self):
        form = (ROOT / ".github/workflows/manual-6.12.38.yml").read_text()
        options = form.split("options:\n", 1)[1].split("      mode:\n", 1)[0]
        self.assertEqual([s.strip()[2:] for s in options.splitlines()],
                         [x["target"] for x in plan.targets()] + ["all"])

    def test_invalid_target(self):
        for name in ["android12-6.12.38", "unknown", "foo\nbar", ""]:
            with self.assertRaises(ValueError):
                plan.select(name)

    def test_drift_in_source_month(self):
        rows = plan.read("config/build-targets.json")
        rows[0]["patch"] = "2025-10"
        reader = plan.read
        with patch.object(plan, "read", side_effect=lambda p: rows if p.endswith("targets.json") else reader(p)):
            with self.assertRaisesRegex(ValueError, "combination"):
                plan.targets()


class Packages(unittest.TestCase):
    def setUp(self):
        self.row = plan.select("android15-6.6.118")[0]
        self.cfg = b"CONFIG_ARM64=y\nCONFIG_IKCONFIG=y\n"
        self.image = (b"\0" * 56 + b"ARM\x64" + b"\0Linux version 6.6.118-android15 (kernel)\0IKCFG_ST"
                      + gzip.compress(self.cfg) + b"IKCFG_ED")
        self.tree = {"Image": self.image, "META-INF/com/google/android/update-binary": b"data",
                     "tools/ak3-core.sh": b"data",
                     "anykernel.sh": (ROOT / "build-helpers/anykernel.sh").read_bytes()}
        self.inputs = dict(android_version="android15", kernel_version="6.6", sub_level="118",
                           os_patch_level="2026-01", revision="", ksu_variant="BakaSU", enable_susfs=True,
                           use_zram=False, use_bbg=False, add_nomount=False, add_vpnhide=False)
        self.run = dict(repository="a/b", run_id="2", sha="a"*40, run_attempt="1", build_status="success")
        self.title = "Specifications-android15-6.6.118-2026-01-attempt-"
        self.info = dict(image_sha256=verify.sha(self.image), config_sha256=verify.sha(self.cfg),
                         release="6.6.118-android15", source_version="6.6.118", arm64=True, bytes=len(self.image))

    def fixture(self, bad_digest=False):
        ak = zipped(self.tree)
        item = meta(ak, 1, "fixture-AnyKernel3")
        report = dict(schema_version=1, image=self.info, inputs=self.inputs, run=self.run,
                      artifacts={"AnyKernel3": {"id": "1", "sha256": verify.sha(ak)}})
        spec = zipped({"build-specifications.json": json.dumps(report), "kernel.config": self.cfg,
                       "BUILD-SPECIFICATIONS.md": self.info["image_sha256"] + " 6.6.118-android15"})
        rows = [item, meta(spec, 2, self.title+"1")]
        if bad_digest:
            ak = ak[:-1] + b"x"
        return verify.verify(rows, self.row, "a/b", "2", "a"*40, 2, lambda m: {1: ak, 2: spec}[m["id"]])

    def test_rerun_checks_only(self):
        files, digest = self.fixture()
        self.assertEqual(set(files), {"Specifications", "AnyKernel3"})
        self.assertEqual(digest, verify.sha(self.image))

    def test_report_from_different_run(self):
        self.run["run_id"] = "3"
        with self.assertRaisesRegex(ValueError, "Wrong repository"):
            self.fixture()

    def test_failed_report(self):
        self.run["build_status"] = "failure"
        with self.assertRaisesRegex(ValueError, "did not succeed"):
            self.fixture()

    def test_latest_failed_attempt_is_not_hidden(self):
        reports = [{"name": self.title + str(n)} for n in [1, 2, 10]]
        self.assertEqual(verify.choose_report(reports, self.row, 10)[0], "10")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            verify.choose_report(reports, self.row, 9)

    def test_changed_archive(self):
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.fixture(bad_digest=True)

    def test_unsafe_zip(self):
        raw = zipped({"../kernel": b""})
        with self.assertRaisesRegex(ValueError, "Unsafe ZIP"):
            verify.archive(meta(raw, 1, "test"), raw)

    def test_wrong_zip_layout(self):
        self.tree["AnyKernel3/Image"] = self.tree.pop("Image")
        with self.assertRaisesRegex(ValueError, "ZIP root"):
            self.fixture()

    def test_changed_embedded_config(self):
        self.cfg += b"CONFIG_MODULES=y\n"
        self.info["config_sha256"] = verify.sha(self.cfg)
        with self.assertRaisesRegex(ValueError, "Embedded kernel"):
            self.fixture()

    def test_incorrect_features(self):
        self.inputs["use_bbg"] = True
        with self.assertRaisesRegex(ValueError, "Preset mismatch"):
            self.fixture()


if __name__ == "__main__":
    unittest.main()
