"""Offline tests for the Google Android kernel source release catalog."""

import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import google_releases as releases


def row(android, family, patch_name, sub, branch, common_sha, manifest_sha=""):
    manifest = f"common-{android}-{family}-{patch_name}" if manifest_sha else ""
    return {
        "android": android,
        "family": family,
        "patch": patch_name,
        "sub": str(sub),
        "branch": branch,
        "commit": common_sha,
        "manifest": manifest,
        "manifest_commit": manifest_sha,
        "revision": "",
    }


def fixture_catalog():
    rows = []
    for android, family, month, sub, seed in (
        ("android16", "6.12", "2025-06", "23", "1"),
        ("android15", "6.6", "2024-07", "30", "2"),
        ("android14", "6.1", "2023-06", "25", "3"),
        ("android14", "5.15", "2023-06", "44", "4"),
        ("android13", "5.15", "2022-06", "41", "5"),
        ("android13", "5.10", "2022-04", "130", "6"),
        ("android12", "5.10", "2021-08", "43", "7"),
    ):
        branch = f"{android}-{family}-{month}"
        if android == "android12":
            branch = f"deprecated/{branch}"
        rows.append(row(android, family, month, sub, branch, seed * 40, "e" * 40))
    for android, family, sub, seed in (
        ("android16", "6.12", "122", "6"),
        ("android15", "6.6", "165", "7"),
        ("android14", "6.1", "195", "8"),
        ("android14", "5.15", "222", "9"),
        ("android13", "5.15", "227", "a"),
        ("android13", "5.10", "250", "b"),
        ("android12", "5.10", "276", "c"),
    ):
        rows.append(row(android, family, "lts", sub, f"{android}-{family}-lts", seed * 40, "f" * 40))
    rows[-1]["revision"] = "r1"
    return sorted(rows, key=releases.sort_key)


class GoogleReleaseCatalogTests(unittest.TestCase):
    def test_repository_catalog_is_valid_and_has_all_families(self):
        rows = releases.validate_file()
        self.assertGreaterEqual(len(rows), 141)
        self.assertEqual(
            {(item["android"], item["family"]) for item in rows if item["patch"] == "lts"},
            set(releases.TARGETS),
        )
        self.assertEqual(rows[0]["android"], "android16")
        self.assertEqual(rows[-1]["patch"], "lts")

    def test_catalog_requires_exact_string_fields(self):
        rows = fixture_catalog()
        rows[0]["sub"] = 23
        with self.assertRaisesRegex(ValueError, "must be a string"):
            releases.validate_rows(rows)

    def test_catalog_rejects_bad_common_or_manifest_pin(self):
        rows = fixture_catalog()
        rows[0]["commit"] = "not-a-sha"
        with self.assertRaisesRegex(ValueError, "invalid common commit"):
            releases.validate_rows(rows)

        rows = fixture_catalog()
        rows[0]["manifest_commit"] = ""
        with self.assertRaisesRegex(ValueError, "invalid manifest name or commit"):
            releases.validate_rows(rows)

    def test_catalog_rejects_malformed_identity_and_order(self):
        rows = fixture_catalog()
        rows[0]["branch"] = "android15-6.6-2025-06"
        with self.assertRaisesRegex(ValueError, "branch does not match"):
            releases.validate_rows(rows)

        rows = fixture_catalog()
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "sort by Android descending"):
            releases.validate_rows(rows)

    def test_catalog_keeps_empty_common_branch_for_verified_pin(self):
        rows = fixture_catalog()
        pinned = row("android13", "5.15", "2025-10", "191", "", "c" * 40, "d" * 40)
        rows.append(pinned)
        rows.sort(key=releases.sort_key)
        self.assertIn(pinned, releases.validate_rows(rows))

    def test_catalog_requires_lts_per_family_with_actual_numeric_sublevel(self):
        rows = fixture_catalog()
        rows = [item for item in rows if (item["android"], item["patch"]) != ("android13", "lts")]
        rows.sort(key=releases.sort_key)
        with self.assertRaisesRegex(ValueError, "exactly one LTS row per family"):
            releases.validate_rows(rows)

        rows = fixture_catalog()
        next(item for item in rows if item["patch"] == "lts")["sub"] = "X"
        with self.assertRaisesRegex(ValueError, "sub must be the numeric"):
            releases.validate_rows(rows)

    def test_workflow_revisions_are_read_for_only_the_5_10_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            workflow = Path(temporary) / "kernel-a12.yml"
            workflow.write_text(
                '          - sub_level: "43"\n'
                '            os_patch_level: "2021-08"\n'
                '            revision: "r9"\n'
                '          - sub_level: "X"\n'
                '            os_patch_level: "lts"\n'
                '            revision: "r2"\n'
            )
            self.assertEqual(releases.workflow_revisions(workflow), {"2021-08": "r9", "lts": "r2"})

    def test_pinned_common_commit_uses_superproject_gitlink(self):
        xml = (
            b'<?xml version="1.0"?><manifest>'
            b'<superproject name="kernel/superproject" revision="common-android13-5.15-lts" />'
            b'<project name="kernel/common" path="common" revision="android13-5.15-lts" />'
            b'</manifest>'
        )
        superproject_sha = "c" * 40
        tree = b')]}\'\n{"entries":[{"name":"common","type":"commit","id":"' + superproject_sha.encode() + b'"}]}'

        def fetch(url):
            return base64.b64encode(xml) if "default.xml" in url else tree

        with patch.object(releases, "_fetch", side_effect=fetch):
            commit = releases.pinned_common_commit("common-android13-5.15-lts", "a" * 40)
        self.assertEqual(commit, "c" * 40)

    def test_refresh_adds_manifest_only_month_and_lts_rows(self):
        common = {
            "android16-6.12-2025-06": "1" * 40,
            "android15-6.6-2024-07": "2" * 40,
            "android14-6.1-2023-06": "3" * 40,
            "android13-5.15-2022-06": "4" * 40,
            "android12-5.10-2021-08": "5" * 40,
            "android16-6.12-lts": "6" * 40,
            "android15-6.6-lts": "7" * 40,
            "android14-6.1-lts": "8" * 40,
            "android13-5.15-lts": "9" * 40,
            "android12-5.10-lts": "a" * 40,
        }
        manifest = {
            f"common-{android}-{family}-{month}": f"{seed}a" * 20
            for android, family, month, seed in (
            ("android16", "6.12", "2025-06", "1"),
            ("android15", "6.6", "2024-07", "2"),
            ("android14", "6.1", "2023-06", "3"),
            ("android13", "5.15", "2022-06", "4"),
            ("android12", "5.10", "2021-08", "5"),
            )
        }
        for android, family, seed in (
            ("android16", "6.12", "6"),
            ("android15", "6.6", "7"),
            ("android14", "6.1", "8"),
            ("android14", "5.15", "9"),
            ("android13", "5.15", "a"),
            ("android13", "5.10", "b"),
            ("android12", "5.10", "c"),
        ):
            manifest[f"common-{android}-{family}-lts"] = seed * 40
        # The common head was removed, but the manifest and its superproject pin remain.
        manifest["common-android13-5.15-2025-10"] = "c" * 40
        with tempfile.TemporaryDirectory() as temporary:
            workflow = Path(temporary) / "workflow.yml"
            workflow.write_text(
                '          - sub_level: "43"\n'
                '            os_patch_level: "2021-08"\n'
                '            revision: "r9"\n'
                '          - sub_level: "X"\n'
                '            os_patch_level: "lts"\n'
                '            revision: "r2"\n'
            )
            with patch.object(
                releases, "pinned_common_commit", return_value="d" * 40
            ) as pin, patch.object(
                releases, "kernel_sublevel", side_effect=lambda commit, _android, family: family.split(".")[-1]
            ):
                rows = releases.refresh_rows(common, manifest, workflow)
        missing = next(item for item in rows if item["patch"] == "2025-10" and item["family"] == "5.15")
        self.assertEqual(missing["branch"], "")
        self.assertEqual(missing["commit"], "d" * 40)
        self.assertEqual(missing["manifest_commit"], "c" * 40)
        self.assertEqual(pin.call_args.args[0], "common-android13-5.15-2025-10")
        self.assertEqual(next(item for item in rows if item["android"] == "android12")["revision"], "r9")
        self.assertEqual(next(item for item in rows if item["android"] == "android13" and item["family"] == "5.15" and item["patch"] == "lts")["sub"], "15")

    def test_cli_validate_uses_nonzero_for_invalid_catalog(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "bad.json"
            path.write_text(json.dumps([{"android": "android13"}]))
            result = subprocess.run(
                [sys.executable, str(Path(releases.__file__)), "validate", "--file", str(path)],
                capture_output=True,
                text=True,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected exactly these fields", result.stderr)

    def test_write_catalog_is_validated_and_readable(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "catalog.json"
            releases.write_catalog(fixture_catalog(), path)
            self.assertEqual(releases.validate_file(path), fixture_catalog())
            self.assertFalse(path.with_name(path.name + ".tmp").exists())


if __name__ == "__main__":
    unittest.main()
