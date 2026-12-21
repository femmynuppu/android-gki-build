"""Tests for feature verification against the packaged compiled configuration."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_features


BASE_CONFIG = """\
CONFIG_ARM64=y
CONFIG_ARM64_4K_PAGES=y
CONFIG_ARM64_PAGE_SHIFT=12
CONFIG_KSU_SUSFS=y
CONFIG_NOMOUNT=y
CONFIG_VPNHIDE=y
CONFIG_ZRAM=y
CONFIG_TCP_CONG_BBR=y
CONFIG_BBG=y
CONFIG_LSM=\"selinux,baseband_guard,apparmor\"
"""


class FeatureVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.spec_path = self.root / "build-specifications.json"
        self.config_path = self.root / "kernel.config"
        self.inputs = {
            "kernel_version": "6.6",
            "sub_level": "118",
            "enable_susfs": True,
            "add_nomount": True,
            "add_vpnhide": True,
            "use_zram": True,
            "use_bbg": True,
        }
        self.report = {
            "schema_version": 1,
            "inputs": self.inputs,
            "image": {
                "source_version": "6.6.118",
                "page_kib": 4,
                "arm64": True,
            },
        }
        self.write_config(BASE_CONFIG)

    def write_config(self, config):
        raw = config.encode()
        self.config_path.write_bytes(raw)
        self.report["image"]["config_sha256"] = hashlib.sha256(raw).hexdigest()
        self.spec_path.write_text(json.dumps(self.report), encoding="utf-8")

    def test_accepts_requested_compiled_features_and_bbr3(self):
        self.write_config(BASE_CONFIG.replace("CONFIG_TCP_CONG_BBR=y\n", "CONFIG_TCP_CONG_BBR3=y\n")
                          .replace("CONFIG_ZRAM=y", "CONFIG_ZRAM=m"))

        result = verify_features.verify(self.spec_path)

        self.assertIn("ZRAM: module (CONFIG_ZRAM)", result)
        self.assertIn("BBR: built in (CONFIG_TCP_CONG_BBR3)", result)
        self.assertIn("BBG: built in (CONFIG_BBG)", result)

    def test_disabled_inputs_are_skipped(self):
        for flag in ("enable_susfs", "add_nomount", "add_vpnhide", "use_zram", "use_bbg"):
            self.inputs[flag] = False
        self.write_config("""\
CONFIG_ARM64=y
CONFIG_ARM64_4K_PAGES=y
CONFIG_ARM64_PAGE_SHIFT=12
CONFIG_TCP_CONG_BBR=y
""")

        result = verify_features.verify(self.spec_path)

        self.assertEqual(sum("disabled by build input" in row for row in result), 5)
        self.assertEqual(result[-1], "BBR: built in (CONFIG_TCP_CONG_BBR)")

    def test_requested_feature_must_exist_in_compiled_config(self):
        self.write_config(BASE_CONFIG.replace("CONFIG_NOMOUNT=y\n", "# CONFIG_NOMOUNT is not set\n"))

        with self.assertRaisesRegex(ValueError, "NoMount was requested but CONFIG_NOMOUNT=y or m is absent"):
            verify_features.verify(self.spec_path)

    def test_bbg_needs_the_compiled_baseband_guard_lsm(self):
        self.write_config(BASE_CONFIG.replace("baseband_guard,", ""))

        with self.assertRaisesRegex(ValueError, "CONFIG_LSM does not include baseband_guard"):
            verify_features.verify(self.spec_path)

    def test_requires_bbr_or_bbr3(self):
        self.write_config(BASE_CONFIG.replace("CONFIG_TCP_CONG_BBR=y\n", ""))

        with self.assertRaisesRegex(ValueError, "no compiled BBR congestion control"):
            verify_features.verify(self.spec_path)

    def test_configuration_digest_must_match(self):
        self.config_path.write_text(BASE_CONFIG + "CONFIG_EXTRA=y\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "kernel.config SHA-256"):
            verify_features.verify(self.spec_path)

    def test_source_version_must_match_requested_release(self):
        self.report["image"]["source_version"] = "6.6.117"
        self.spec_path.write_text(json.dumps(self.report), encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "source version mismatch"):
            verify_features.verify(self.spec_path)

    def test_page_size_must_match_compiled_config(self):
        self.report["image"]["page_kib"] = 16
        self.spec_path.write_text(json.dumps(self.report), encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "page size mismatch"):
            verify_features.verify(self.spec_path)

    def test_requires_arm64_report_and_config(self):
        self.report["image"]["arm64"] = False
        self.spec_path.write_text(json.dumps(self.report), encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "does not confirm an ARM64"):
            verify_features.verify(self.spec_path)

    def test_cli_prints_concise_success(self):
        from contextlib import redirect_stdout
        from io import StringIO

        output = StringIO()
        with redirect_stdout(output):
            status = verify_features.main([str(self.spec_path)])

        self.assertEqual(status, 0)
        self.assertIn("Verified compiled features for Linux 6.6.118 (ARM64, 4 KiB pages).", output.getvalue())


if __name__ == "__main__":
    unittest.main()
