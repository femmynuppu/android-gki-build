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
        self.assertIn(gki.REVISION, plan)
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
                patch("subprocess.check_output", return_value=gki.REVISION):
            gki.build(self.output)
        self.assertEqual(invocations, gki.commands())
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
            gki.build(self.output)
        self.assertEqual(self.output.read_text(), "do not replace")

    def test_manifest_pin_mismatch_stops_before_sync(self):
        with patch.object(gki, "preflight"), patch("subprocess.run") as run, \
                patch("subprocess.check_output", return_value="b" * 40):
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                gki.build(self.output)
        self.assertEqual(run.call_count, 1)
        self.assertFalse(list(self.root.iterdir()))

    def test_no_bundle_after_command_error(self):
        with patch.object(gki, "preflight"), \
                patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "repo")):
            with self.assertRaises(subprocess.CalledProcessError):
                gki.build(self.output)
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_header(self):
        self.fixture(self.root)
        (self.root / gki.DIST / "Image").write_bytes(bytes(64))
        with self.assertRaisesRegex(ValueError, "ARM64"):
            gki.collect(self.root, self.output)
        self.assertFalse(self.output.exists())

    def test_no_indirect_image(self):
        self.fixture(self.root)
        image = self.root / gki.DIST / "Image"
        image.rename(self.root / "real")
        image.symlink_to(self.root / "real")
        with self.assertRaisesRegex(ValueError, "invalid output"):
            gki.collect(self.root, self.output)

    def test_no_unresolved_project(self):
        self.fixture(self.root)
        manifest = self.root / "resolved.xml"
        manifest.write_text(manifest.read_text().replace("a" * 40, "android16-6.12"))
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            gki.collect(self.root, self.output)

    def test_bounded_disk(self):
        with patch("platform.system", return_value="Linux"), \
                patch("platform.machine", return_value="x86_64"), \
                patch("shutil.which", return_value="/usr/bin/tool"), \
                patch("shutil.disk_usage") as usage:
            usage.return_value.free = 1024
            with self.assertRaisesRegex(RuntimeError, "GiB"):
                gki.preflight(self.root)
