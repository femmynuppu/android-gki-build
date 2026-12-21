"""Offline tests for release selection and Actions output contracts."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import batch_plan as plan


def release(android, family, patch, sub, revision=""):
    branch = f"{android}-{family}-{patch}"
    return {
        "android": android,
        "family": family,
        "patch": patch,
        "sub": str(sub),
        "branch": branch,
        "commit": "a" * 40,
        "manifest": "common-" + branch,
        "manifest_commit": "b" * 40,
        "revision": revision,
    }


class BatchPlanTests(unittest.TestCase):
    def setUp(self):
        self.catalog = [
            release("android12", "5.10", "2025-09", 245, "r1"),
            release("android12", "5.10", "2025-10", 246, "r1"),
            release("android12", "5.10", "lts", 276, "r1"),
            release("android13", "5.10", "2024-12", 199),
            release("android13", "5.10", "lts", 205),
            release("android13", "5.15", "2025-11", 223),
            release("android13", "5.15", "lts", 227),
            release("android14", "5.15", "2025-12", 260),
            release("android14", "5.15", "lts", 271),
            release("android14", "6.1", "2025-12", 182),
            release("android14", "6.1", "lts", 195),
            release("android15", "6.6", "2025-10", 143),
            release("android15", "6.6", "lts", 165),
            release("android16", "6.12", "2025-08", 38),
            release("android16", "6.12", "2025-09", 38),
            release("android16", "6.12", "2025-10", 40),
            release("android16", "6.12", "lts", 122),
        ]

    def test_catalog_requires_string_fields_and_numeric_lts_sublevel(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "google-releases.json"
            path.write_text(json.dumps(self.catalog), encoding="utf-8")
            self.assertEqual(plan.read_releases(path), self.catalog)

            bad = [dict(self.catalog[-1], sub="X")]
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "numeric kernel sublevel"):
                plan.read_releases(path)

            bad = [dict(self.catalog[-1], revision=1)]
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fields must all be strings"):
                plan.read_releases(path)

            missing_commit = [dict(self.catalog[-1], manifest_commit="")]
            path.write_text(json.dumps(missing_commit), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest commit"):
                plan.read_releases(path)

    def test_supported_additional_android_family_pairs_allow_missing_branch(self):
        rows = [
            release("android13", "5.10", "2025-01", 210),
            release("android14", "5.15", "2025-01", 280),
        ]
        rows[0]["branch"] = ""
        rows[1]["branch"] = ""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "google-releases.json"
            path.write_text(json.dumps(rows), encoding="utf-8")
            self.assertEqual(plan.read_releases(path), rows)
        self.assertEqual(
            [row["code"] for row in plan.select_releases(rows, release="all")],
            ["android13-5.10@2025-01", "android14-5.15@2025-01"],
        )

    def test_empty_branch_still_requires_real_commits(self):
        row = release("android13", "5.10", "2025-01", 210)
        row["branch"] = ""
        row["commit"] = "not-a-commit"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "google-releases.json"
            path.write_text(json.dumps([row]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "kernel commit"):
                plan.read_releases(path)

    def test_latest_selects_newest_month_per_family(self):
        rows = plan.select_releases(self.catalog, family="all", release="latest")
        self.assertEqual(
            [row["code"] for row in rows],
            [
                "android12-5.10@2025-10",
                "android13-5.10@2024-12",
                "android13-5.15@2025-11",
                "android14-5.15@2025-12",
                "android14-6.1@2025-12",
                "android15-6.6@2025-10",
                "android16-6.12@2025-10",
            ],
        )

    def test_all_and_lts_keep_lts_sublevel_numeric(self):
        rows = plan.select_releases(self.catalog, family="6.12", release="lts")
        self.assertEqual(rows[0]["sub"], "122")
        self.assertEqual(rows[0]["target"], "android16-6.12.122")
        self.assertEqual(rows[0]["code"], "android16-6.12@lts")
        all_rows = plan.select_releases(self.catalog, family="6.12", release="all")
        self.assertEqual(len(all_rows), 4)
        self.assertEqual(
            [row["patch"] for row in all_rows],
            ["2025-10", "lts", "2025-09", "2025-08"],
        )

    def test_month_filter_and_full_version_resolve_to_newest_source_month(self):
        month = plan.select_releases(self.catalog, family="6.12", release="2025-08")
        self.assertEqual(month[0]["code"], "android16-6.12@2025-08")
        version = plan.select_releases(self.catalog, family="all", release="6.12.38")
        self.assertEqual(version[0]["code"], "android16-6.12@2025-09")
        self.assertTrue(version[0]["full"])
        self.assertEqual(version[0]["target"], "android16-6.12.38")

    def test_only_reviewed_full_release_gets_full_profile(self):
        rows = plan.select_releases(self.catalog, family="6.12", release="all")
        full = [row["code"] for row in rows if row["full"]]
        self.assertEqual(full, ["android16-6.12@2025-09"])

    def test_retry_selection_is_exact_and_preserves_requested_order(self):
        rows = plan.select_releases(
            self.catalog,
            family="all",
            release="latest",
            selection="android16-6.12@lts,android12-5.10@2025-09",
        )
        self.assertEqual(
            [row["code"] for row in rows],
            ["android16-6.12@lts", "android12-5.10@2025-09"],
        )
        self.assertEqual([row["revision"] for row in rows], ["", "r1"])
        for bad in (
            "android12-5.10@2024-01",
            "android16-6.12@2025-13",
            "android16-6.6@lts",
            "android16-6.12@lts,android16-6.12@lts",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan.select_releases(self.catalog, selection=bad)

    def test_features_returns_complete_boolean_map(self):
        enabled = plan.parse_features("susfs, nomount,bbg")
        self.assertEqual(enabled, {
            "susfs": True, "nomount": True, "vpnhide": False,
            "zram": False, "bbr": False, "bbg": True,
        })
        self.assertEqual(sum(plan.parse_features("none").values()), 0)
        for invalid in ("susfs,unknown", "susfs,,bbr", "susfs,susfs"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                plan.parse_features(invalid)

    def test_actions_output_contains_contract_matrix_and_each_feature(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "github-output"
            summary = Path(tmp) / "step-summary"
            env = {"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}
            with patch.object(plan, "read_releases", return_value=self.catalog), patch.dict(os.environ, env, clear=True):
                with contextlib.redirect_stdout(io.StringIO()):
                    result = plan.main([
                        "--family", "6.12", "--release", "6.12.38", "--mode", "build",
                        "--features", "susfs,zram",
                    ])
            self.assertEqual(result, 0)
            values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
            matrix = json.loads(values["matrix"])
            self.assertEqual(len(matrix["include"]), 1)
            self.assertEqual(
                set(matrix["include"][0]),
                {"android", "family", "sub", "patch", "revision", "target", "full", "code"},
            )
            self.assertEqual(matrix["include"][0]["code"], "android16-6.12@2025-09")
            self.assertEqual(
                {key: values[key] for key in plan.FEATURES},
                {"susfs": "true", "nomount": "false", "vpnhide": "false",
                 "zram": "true", "bbr": "false", "bbg": "false"},
            )
            self.assertIn("android16-6.12.38", summary.read_text(encoding="utf-8"))
            self.assertIn("Enabled features: susfs, zram.", summary.read_text(encoding="utf-8"))
            self.assertIn("Additional QEMU tests", summary.read_text(encoding="utf-8"))
            self.assertNotIn("Full profile", summary.read_text(encoding="utf-8"))

    def test_empty_selection_fails_instead_of_emitting_empty_matrix(self):
        with self.assertRaisesRegex(ValueError, "No releases match"):
            plan.select_releases(self.catalog, family="5.10", release="2024-01")


if __name__ == "__main__":
    unittest.main()
