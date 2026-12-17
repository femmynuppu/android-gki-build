"""Offline fixtures only. No Repo, Bazel, runner, network or kernel required."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import gki

TARGET = gki.TARGETS[gki.DEFAULT_TARGET]


class BuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.output = self.root / "bundle"

    def fixture(self, tree):
        folder = tree / gki.DIST
        folder.mkdir(parents=True)
        (folder / "Image").write_bytes(bytes(56) + b"ARMd" + bytes(8))
        (tree / "resolved.xml").write_text(
            '<manifest><project name="kernel/common" path="common" revision="'
            + "a" * 40 + '"/></manifest>')

    def test_plan_is_offline(self):
        script = Path(gki.__file__).resolve()
        plan = subprocess.check_output(
            [sys.executable, "-B", str(script), "plan"], cwd=self.root, text=True)
        self.assertIn(TARGET.manifest_commit, plan)
        self.assertIn("//common:kernel_aarch64_dist", plan)
        self.assertFalse(list(self.root.iterdir()))

    def test_pipeline(self):
        invocations = []

        def simulate(args, **kwargs):
            invocations.append(args)
            self.assertTrue(kwargs["check"])
            if args[:2] == ["repo", "manifest"]:
                self.fixture(kwargs["cwd"])

        with patch.object(gki, "preflight"), \
                patch("subprocess.run", side_effect=simulate), \
                patch("subprocess.check_output", return_value=TARGET.manifest_commit):
            gki.build(self.output, TARGET)
        self.assertEqual(invocations, gki.commands(TARGET))
        self.assertEqual(list(self.root.iterdir()), [self.output])
        record = json.loads((self.output / "build.json").read_text())
        self.assertEqual(record["common_commit"], "a" * 40)
        sums = (self.output / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(sums), 3)
        for line in sums:
            checksum, filename = line.split("  ")
            data = (self.output / filename).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), checksum)

    def test_preserve_existing_output(self):
        self.output.write_text("do not replace")
        with self.assertRaises(FileExistsError):
            gki.build(self.output, TARGET)
        self.assertEqual(self.output.read_text(), "do not replace")

    def test_manifest_pin_mismatch_stops_before_sync(self):
        with patch.object(gki, "preflight"), patch("subprocess.run") as run, \
                patch("subprocess.check_output", return_value="b" * 40):
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                gki.build(self.output, TARGET)
        self.assertEqual(run.call_count, 1)
        self.assertFalse(list(self.root.iterdir()))

    def test_no_bundle_after_command_error(self):
        with patch.object(gki, "preflight"), \
                patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "repo")):
            with self.assertRaises(subprocess.CalledProcessError):
                gki.build(self.output, TARGET)
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_header(self):
        self.fixture(self.root)
        (self.root / gki.DIST / "Image").write_bytes(bytes(64))
        with self.assertRaisesRegex(ValueError, "ARM64"):
            gki.collect(self.root, self.output, TARGET)
        self.assertFalse(self.output.exists())

    def test_no_indirect_image(self):
        self.fixture(self.root)
        image = self.root / gki.DIST / "Image"
        image.rename(self.root / "real")
        image.symlink_to(self.root / "real")
        with self.assertRaisesRegex(ValueError, "invalid output"):
            gki.collect(self.root, self.output, TARGET)

    def test_no_unresolved_project(self):
        self.fixture(self.root)
        manifest = self.root / "resolved.xml"
        manifest.write_text(manifest.read_text().replace("a" * 40, "android16-6.12"))
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            gki.collect(self.root, self.output, TARGET)

    def test_targets_and_pin_shape(self):
        self.assertEqual(len(gki.TARGETS), 5)
        pins = set()
        for key, target in gki.TARGETS.items():
            self.assertRegex(target.manifest_commit, r"^[0-9a-f]{40}$")
            self.assertNotIn(target.manifest_commit, pins)
            pins.add(target.manifest_commit)
            init, sync, manifest, compile_image = gki.commands(target)
            self.assertIn(target.manifest_commit, init)
            self.assertIn("refs/heads/common-" + key, init)
            self.assertIn("--no-manifest-update", sync)
            self.assertIn("-r", manifest)
            if key == "android12-5.10":
                self.assertIn("build/build.sh", compile_image)
                self.assertIn("BUILD_CONFIG=" + gki.LEGACY, compile_image)
            else:
                self.assertIn(gki.KLEAF, compile_image)

    def test_cli_rejects_unknown_target(self):
        script = Path(gki.__file__).resolve()
        result = subprocess.run(
            [sys.executable, "-B", str(script), "plan", "--target", "other"],
            cwd=self.root, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid choice", result.stderr)

    def test_environment_report_lists_each_blocker(self):
        with patch("platform.system", return_value="Darwin"), \
                patch("platform.machine", return_value="arm64"), \
                patch("shutil.which", side_effect=[None, "/usr/bin/git"]), \
                patch("shutil.disk_usage") as disk:
            disk.return_value.free = 40 * 2**30
            with self.assertRaises(RuntimeError) as err:
                gki.preflight(self.root)
        message = str(err.exception)
        self.assertIn("Host: Darwin arm64", message)
        self.assertIn("40.0 GiB", message)
        self.assertIn("Required commands unavailable: repo", message)
        self.assertIn("80 GiB", message)

    def test_supported_build_host_summary(self):
        with patch("platform.system", return_value="Linux"), \
                patch("platform.machine", return_value="x86_64"), \
                patch("shutil.which", return_value="/usr/bin/tool"), \
                patch("shutil.disk_usage") as disk:
            disk.return_value.free = 80 * 2**30
            self.assertIn("Free space: 80.0 GiB", gki.preflight(self.root))

    def test_check_refuses_existing_output_without_contacting_source(self):
        self.output.write_text("keep this")
        script = Path(gki.__file__).resolve()
        result = subprocess.run(
            [sys.executable, "-B", str(script), "check", "--output", str(self.output)],
            cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Choose a new output path", result.stderr)
        self.assertEqual(self.output.read_text(), "keep this")

    def test_bounded_disk(self):
        with patch("platform.system", return_value="Linux"), \
                patch("platform.machine", return_value="x86_64"), \
                patch("shutil.which", return_value="/usr/bin/tool"), \
                patch("shutil.disk_usage") as usage:
            usage.return_value.free = 1024
            with self.assertRaisesRegex(RuntimeError, "GiB"):
                gki.preflight(self.root)
