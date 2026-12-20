"""Tests for dispatch, raw ZIP preservation and English kernel summaries."""

import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent.parent


def module(path):
    spec = importlib.util.spec_from_file_location(Path(path).stem, ROOT / path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


cli = module("scripts/build-manual.py")
report = module("build-helpers/build-report.py")


class DispatchTests(unittest.TestCase):
    def test_fork_origin(self):
        for url in ["git@github.com:friend/GKI.git", "https://github.com/friend/GKI",
                    "ssh://git@github.com/friend/GKI.git"]:
            with patch.object(cli, "run", return_value=url):
                self.assertEqual(cli.origin(), "friend/GKI")

    def test_dry_run_is_offline(self):
        with patch.object(cli, "run", side_effect=AssertionError), patch("sys.stdout", new_callable=io.StringIO) as log:
            self.assertEqual(cli.main(["--repo", "friend/GKI", "--dry-run"]), 0)
            self.assertIn("manual-6.12.38.yml --repo friend/GKI --ref main", log.getvalue())
            self.assertIn("target=android16-6.12.38 -f mode=build", log.getvalue())

    def test_preview_is_explicit(self):
        with patch.object(cli, "run", side_effect=AssertionError), patch("sys.stdout", new_callable=io.StringIO) as log:
            self.assertEqual(cli.main(["--repo", "friend/GKI", "--dry-run", "--target", "all", "--plan"]), 0)
            self.assertIn("-f target=all -f mode=plan", log.getvalue())

    def test_custom_booleans(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "inputs.json"
            p.write_text(json.dumps(dict(android_version="android16", kernel_version="6.12",
                                         sub_level=38, os_patch_level="2025-09", use_zram=True)))
            payload = cli.inputs(p)
            self.assertEqual(json.loads(payload)["use_zram"], "true")
            self.assertEqual(json.loads(payload)["sub_level"], "38")
            with patch.object(cli, "run", return_value="https://github.com/user/repo/actions/runs/123") as call:
                self.assertEqual(cli.dispatch("user/repo", "main", payload, False), 123)
                self.assertIn("kernel-custom.yml", call.call_args.args)
                self.assertEqual(call.call_args.kwargs["data"], payload)

    def test_no_ambiguous_latest_run(self):
        with patch.object(cli, "run", return_value="https://github.com/different/repo/actions/runs/123") as call:
            self.assertIsNone(cli.dispatch("user/repo", "main", None, False))
            self.assertEqual(call.call_count, 1)

    def test_resuming_never_dispatches(self):
        with patch.object(cli, "dispatch", side_effect=AssertionError), patch.object(cli.subprocess, "run") as watch:
            watch.return_value.returncode = 1
            self.assertEqual(cli.main(["--repo", "user/repo", "--run-id", "99", "--watch"]), 1)
            self.assertIn("99", watch.call_args.args[0])

    def test_download_preserves_original_archive(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Image", b"raw kernel")
        archive = buf.getvalue()
        item = dict(id=45, name="AnyKernel3", digest="sha256:" + hashlib.sha256(archive).hexdigest(), expired=False)

        def send(args, stdout, check):
            stdout.write(archive)

        with tempfile.TemporaryDirectory() as tmp, patch.object(cli, "run") as listing, \
                patch.object(subprocess, "run", side_effect=send) as fetch:
            listing.return_value = json.dumps([{"artifacts": [item]}])
            for _ in range(2):
                cli.download("user/repo", 42, Path(tmp))
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual((Path(tmp) / "run-42/AnyKernel3.zip").read_bytes(), archive)
            listing.return_value = json.dumps([{"artifacts": [dict(item, digest="0"*64)]}])
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                cli.download("user/repo", 43, Path(tmp))
            self.assertFalse((Path(tmp) / "run-43/AnyKernel3.zip").exists())


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {"GITHUB_RUN_ID": "222", "GITHUB_REPOSITORY": "user/repo", "GITHUB_SHA": "a"*40,
                    "BUILD_STATUS": "success", "GITHUB_RUN_ATTEMPT": "1",
                    "GITHUB_REF_NAME": "feature|name", "PRIVATE_TOKEN": "sensitive-value"}
        self.inputs = {"android_version": "android14", "kernel_version": "6.1", "sub_level": "X",
                       "os_patch_level": "lts", "ksu_variant": "BakaSU", "use_zram": True}
        self.steps = {"compile": {"outcome": "success"},
                      "installer": {"outcome": "success", "outputs": {"artifact-id": "112",
                                    "artifact-digest": "c"*64, "other": "sensitive-value"}}}
        self.cfg = b'CONFIG_ARM64=y\nCONFIG_ARM64_4K_PAGES=y\nCONFIG_ZRAM=m\nCONFIG_HZ=250\n# CONFIG_BBG is not set\n'
        self.image = self.root / "AnyKernel3/Image"
        self.image.parent.mkdir()
        self.image.write_bytes(b"\0"*56 + b"ARM\x64\0Linux version 6.1.1-android14-11-4k (host) clang\0IKCFG_ST"
                               + gzip.compress(self.cfg) + b"IKCFG_ED")

    def result(self):
        return report.collect(self.root, self.env, self.steps, self.inputs, self.root)

    def test_unverified_matrix_reads_embedded_configuration(self):
        data = self.result()
        self.assertEqual(data["image"]["release"], "6.1.1-android14-11-4k")
        self.assertEqual(data["image"]["configuration_source"], "Image IKCONFIG")
        self.assertEqual(data["image"]["page_kib"], 4)
        self.assertEqual((self.root / "kernel.config").read_bytes(), self.cfg)
        zram = next(row for row in data["features"] if row["name"] == "ZRAM")
        self.assertEqual(zram["state"], "Module")
        self.assertEqual(data["checks"]["checked_options"], None)
        self.assertEqual(data["artifacts"]["AnyKernel3"]["sha256"], "c"*64)
        self.assertNotIn("sensitive-value", json.dumps(data))

    def test_failure_does_not_claim_success(self):
        self.env["BUILD_STATUS"] = "failure"
        self.steps["compile"]["outcome"] = "failure"
        self.steps["installer"]["outcome"] = "skipped"
        data = self.result()
        self.assertIsNone(data["image"]["release"])
        markdown = report.render(data)
        for text in ("Build failed", "Kernel compilation", "No AnyKernel3 installer"):
            self.assertIn(text, markdown)
        self.assertNotIn("Build succeeded", markdown)
        self.assertNotIn("artifacts/112", markdown)

    def test_missing_or_invalid_ikconfig(self):
        self.image.write_bytes(self.image.read_bytes()[:-2])
        data = self.result()
        self.assertFalse(data["config"])
        self.assertTrue(any("No reliable" in w for w in data["warnings"]))

    def test_stock_override_does_not_prove_features(self):
        (self.root / "config").mkdir()
        (self.root / "config/stock_defconfig").touch()
        data = self.result()
        self.assertFalse(data["config"])
        self.assertIn("stock_defconfig", report.render(data))

    def test_report_escapes_untrusted_labels(self):
        self.inputs["version"] = "test | <img src=x>\n[bad](https://invalid)"
        self.assertNotIn("<img", report.render(self.result()))
        self.assertIn("feature&#124;name", report.render(self.result()))

    def test_archive_hash_must_match_evidence(self):
        d = self.root / "build-evidence"
        d.mkdir()
        (d / "build.json").write_text(json.dumps({"image_sha256": "0"*64}))
        with self.assertRaisesRegex(ValueError, "Staged Image"):
            self.result()

    def test_legacy_configuration_without_radio_claims(self):
        self.inputs.update(kernel_version="5.10", android_version="android12", sub_level="236")
        d = self.root / "build-evidence"
        d.mkdir()
        (d / "kernel.config").write_bytes(self.cfg)
        (d / "build.json").write_text(json.dumps({"required_config": ["CONFIG_ZRAM=m"]}))
        self.steps["legacy_check"] = {"outcome": "success"}
        data = self.result()
        self.assertEqual(data["checks"]["checked_options"], 1)
        self.assertNotIn("KMI and radio module checks", report.render(data))
        self.assertNotIn("QEMU features and boot</code> | <code>success", report.render(data))

    def test_job_summary_and_download_are_identical(self):
        self.env.update(REPORT_STEPS=json.dumps(self.steps), REPORT_INPUTS=json.dumps(self.inputs),
                        GITHUB_STEP_SUMMARY=str(self.root / "summary.md"))
        cwd = Path.cwd()
        try:
            os.chdir(self.root)
            with patch.dict(os.environ, self.env, clear=True):
                report.main()
        finally:
            os.chdir(cwd)
        artifact = self.root / "build-specifications"
        self.assertEqual((artifact / "BUILD-SPECIFICATIONS.md").read_bytes(), (self.root / "summary.md").read_bytes())
        self.assertIn("build-specifications.json", [f.name for f in artifact.iterdir()])


if __name__ == "__main__":
    unittest.main()
