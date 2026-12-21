"""Offline tests for multi-target build report aggregation."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import batch_summary as summary


class BatchSummary(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.reports = self.root / "reports"
        self.reports.mkdir()
        self.output = self.root / "out"
        self.step_summary = self.root / "step-summary.md"
        self.matrix = [
            {
                "android": "android14", "family": "6.1", "sub": "57", "patch": "2024-01",
                "revision": "", "target": "android14-6.1.57", "code": "android14-6.1@2024-01", "full": False,
            },
            {
                "android": "android16", "family": "6.12", "sub": "38", "patch": "2025-09",
                "revision": "", "target": "android16-6.12.38", "code": "android16-6.12@2025-09", "full": True,
            },
        ]
        self.run_id = "7451"
        self.sha = "a" * 40

    def write_matrix(self):
        path = self.root / "matrix.json"
        path.write_text(json.dumps({"include": self.matrix}), encoding="utf-8")
        return path

    def report(self, target, attempt="1", status="success", **changes):
        inputs = {
            "android_version": target["android"], "kernel_version": target["family"],
            "sub_level": target["sub"], "os_patch_level": target["patch"], "revision": target["revision"],
        }
        version = f"{target['family']}.{target['sub']}"
        report = {
            "schema_version": 1,
            "run": {
                "repository": "owner/repo", "run_id": self.run_id, "sha": self.sha,
                "run_number": self.run_id, "run_attempt": attempt, "build_status": status,
                "url": f"https://github.com/owner/repo/actions/runs/{self.run_id}",
            },
            "inputs": inputs,
            "image": {
                "source_version": version, "release": version + "-android",
                "banner": "Linux version " + version + "-android (builder)",
                "arm64": True, "image_sha256": "b" * 64, "bytes": 123456,
                "flags": "LTO=thin BUILD_CONFIG=common/build.config.gki.aarch64",
            },
            "features": [
                {"name": "KernelSU", "requested": "BakaSU", "state": "Built in"},
                {"name": "SUSFS", "requested": True, "state": "Built in"},
                {"name": "ZRAM", "requested": target["full"], "state": "Module" if target["full"] else "Not selected"},
            ],
            "steps": {"compile": "success"},
            "config": {"DEFAULT_TCP_CONG": '"cubic"', "ZRAM_DEF_COMP": '"lzo"'},
            "artifacts": {
                "AnyKernel3": {"id": "98001", "url": "https://github.com/owner/repo/actions/runs/7451/artifacts/98001", "sha256": "c" * 64},
            },
        }
        for key, value in changes.items():
            if key in ("run", "image", "inputs"):
                report[key].update(value)
            else:
                report[key] = value
        return report

    def write_report(self, target, attempt="1", status="success", **changes):
        suffix = "-KMI-Bypass" if target["full"] else ""
        directory = self.reports / (
            f"nested/Specifications-{target['target']}-{target['patch']}{suffix}-attempt-{attempt}"
        )
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "build-specifications.json"
        path.write_text(json.dumps(self.report(target, attempt, status, **changes)), encoding="utf-8")
        return path

    def test_aggregates_all_targets_and_keeps_original_downloads(self):
        for row in self.matrix:
            self.write_report(row)
        rows = summary.load_matrix(self.write_matrix())
        index = summary.build_index(rows, self.reports)
        markdown = summary.write_outputs(index, self.output, str(self.step_summary))

        self.assertFalse(index["failed"])
        self.assertEqual(index["counts"]["succeeded"], 2)
        self.assertEqual([item["result"] for item in index["targets"]], ["Succeeded", "Succeeded"])
        self.assertIn("| QEMU radio tests |", markdown)
        self.assertIn("android16-6.12.38", markdown)
        self.assertIn("[AnyKernel3](https://github.com/owner/repo/actions/runs/7451/artifacts/98001)", markdown)
        self.assertIn("ZRAM", markdown)
        self.assertIn("cubic", markdown)
        self.assertIn("lzo", markdown)
        self.assertEqual(index["targets"][0]["defaults"]["tcp"], "cubic")
        self.assertTrue((self.output / "SUMMARY.md").is_file())
        saved = json.loads((self.output / "index.json").read_text())
        self.assertEqual(saved["targets"][0]["artifacts"]["AnyKernel3"]["url"],
                         "https://github.com/owner/repo/actions/runs/7451/artifacts/98001")
        self.assertEqual(self.step_summary.read_text(), markdown + "\n")

    def test_latest_retry_wins_even_when_it_failed(self):
        target = self.matrix[0]
        self.write_report(target, attempt="1", status="success")
        self.write_report(target, attempt="2", status="failure")
        rows = summary.load_matrix(self.write_matrix())
        index = summary.build_index(rows[:1], self.reports)

        entry = index["targets"][0]
        self.assertEqual(entry["result"], "Failed")
        self.assertEqual(entry["attempt"], 2)
        self.assertNotIn("[AnyKernel3]", summary.render(index))
        self.assertIn(target["code"], summary.render(index))
        self.assertEqual([attempt["attempt"] for attempt in entry["attempts"]], [1, 2])
        self.assertTrue(index["failed"])

    def test_missing_target_is_reported_and_cli_fails_after_writing_outputs(self):
        self.write_report(self.matrix[0])
        matrix_path = self.write_matrix()
        argv = ["--target-matrix", str(matrix_path), "--reports", str(self.reports), "--out", str(self.output)]
        env = {"GITHUB_RUN_ID": self.run_id, "GITHUB_SHA": self.sha, "GITHUB_STEP_SUMMARY": str(self.step_summary)}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(summary.main(argv), 1)

        saved = json.loads((self.output / "index.json").read_text())
        self.assertEqual(saved["targets"][1]["result"], "Missing")
        self.assertIn("no matching Specifications report", saved["targets"][1]["errors"][0])
        self.assertIn("android16-6.12.38", (self.output / "SUMMARY.md").read_text())
        self.assertIn("android16-6.12.38", self.step_summary.read_text())

    def test_rejects_wrong_run_commit_and_kernel_header(self):
        target = self.matrix[0]
        self.write_report(target, run={"run_id": "99", "sha": "d" * 40}, image={"arm64": False})
        rows = summary.load_matrix(self.write_matrix())
        index = summary.build_index(rows[:1], self.reports, self.run_id, self.sha)
        entry = index["targets"][0]

        self.assertEqual(entry["result"], "Invalid")
        errors = " ".join(entry["errors"])
        self.assertIn("different GitHub Actions run", errors)
        self.assertIn("different workflow commit", errors)
        self.assertIn("verified ARM64 Image header", errors)

    def test_rejects_matrix_type_and_tuple_errors(self):
        matrix_path = self.write_matrix()
        self.matrix[0]["full"] = "false"
        matrix_path.write_text(json.dumps({"include": self.matrix}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "boolean full flag"):
            summary.load_matrix(matrix_path)

    def test_conflicting_downloads_for_same_retry_are_invalid(self):
        target = self.matrix[0]
        first = self.write_report(target, attempt="1")
        clone = self.reports / first.parent.name / "nested" / "Specifications-copy" / "build-specifications.json"
        clone.parent.mkdir(parents=True)
        report = self.report(target, "1")
        report["run"]["run_number"] = "different"
        clone.write_text(json.dumps(report), encoding="utf-8")
        rows = summary.load_matrix(self.write_matrix())
        index = summary.build_index(rows[:1], self.reports)
        self.assertEqual(index["targets"][0]["result"], "Invalid")
        self.assertIn("multiple different specifications files", index["targets"][0]["errors"][0])


if __name__ == "__main__":
    unittest.main()
