"""Offline tests for pinned Google kernel repo sync and evidence recording."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import sync_google


COMMON = "a" * 40
MANIFEST = "b" * 40
OTHER = "c" * 40


def row(**overrides):
    result = {
        "android": "android13",
        "family": "5.15",
        "patch": "2026-06",
        "sub": "206",
        "branch": "android13-5.15-2026-06",
        "commit": COMMON,
        "manifest": "common-android13-5.15-2026-06",
        "manifest_commit": MANIFEST,
        "revision": "android13-5.15-2026-06_r1",
    }
    result.update(overrides)
    return result


class CatalogTests(unittest.TestCase):
    def test_accepts_extra_string_metadata_for_5_10_revision(self):
        release = sync_google.Release.from_row(
            row(android="android12", family="5.10",
                manifest="common-android12-5.10-2026-06",
                revision="android12-5.10_r1"), 1
        )
        self.assertEqual(release.metadata, {"revision": "android12-5.10_r1"})
        self.assertEqual(release.manifest_ref, "common-android12-5.10-2026-06")

    def test_rejects_invalid_catalog_fields(self):
        bad_rows = [
            row(commit="not-a-sha"),
            row(sub="x"),
            row(manifest="", manifest_commit=MANIFEST),
            row(revision=1),
        ]
        for bad in bad_rows:
            with self.subTest(bad=bad):
                with self.assertRaises(sync_google.SyncError):
                    sync_google.Release.from_row(bad, 4)

    def test_selects_exact_month_and_rejects_unknown_or_bad_sublevel(self):
        releases = [sync_google.Release.from_row(row(), 1)]
        self.assertEqual(
            sync_google.select_release(releases, "android13", "5.15", "2026-06", "206"),
            releases[0],
        )
        with self.assertRaisesRegex(sync_google.SyncError, "conflicts with catalog"):
            sync_google.select_release(releases, "android13", "5.15", "2026-06", "216")
        with self.assertRaisesRegex(sync_google.SyncError, "no catalog release"):
            sync_google.select_release(releases, "android13", "5.15", "2026-07", None)

    def test_lts_accepts_x_and_resolves_catalog_sublevel(self):
        release = sync_google.Release.from_row(
            row(patch="lts", sub="227", branch="android13-5.15-lts",
                manifest="", manifest_commit=""), 1
        )
        self.assertIs(
            sync_google.select_release([release], "android13", "5.15", "lts", "X"),
            release,
        )
        self.assertEqual(
            sync_google.select_release([release], "android13", "5.15", "lts", None).sub,
            "227",
        )
        with self.assertRaisesRegex(sync_google.SyncError, "invalid sublevel"):
            sync_google.select_release([release], "android13", "5.15", "lts", "Xx")


class ParsingTests(unittest.TestCase):
    def test_makefile_version_and_sublevel(self):
        self.assertEqual(
            sync_google.parse_makefile("VERSION = 5\nPATCHLEVEL = 15\nSUBLEVEL = 206\n"),
            (5, 15, 206),
        )
        with self.assertRaisesRegex(sync_google.SyncError, "missing"):
            sync_google.parse_makefile("VERSION = 5\nPATCHLEVEL = 15\n")

    def test_manifest_project_supports_namespace_and_missing_path(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "default.xml"
            manifest.write_text(
                '<manifest xmlns="urn:repo"><project name="kernel/common" revision="x"/>'
                '</manifest>', encoding="utf-8"
            )
            self.assertEqual(sync_google.manifest_project(manifest),
                             ("kernel/common", "kernel/common"))
            manifest.write_text(
                '<manifest><project name="kernel/common" path="common"/></manifest>',
                encoding="utf-8",
            )
            self.assertEqual(sync_google.manifest_project(manifest),
                             ("kernel/common", "common"))

    def test_missing_lts_manifest_uses_newest_pinned_family_template(self):
        monthly = sync_google.Release.from_row(row(), 1)
        lts = sync_google.Release.from_row(
            row(patch="lts", sub="227", branch="android13-5.15-lts",
                manifest="", manifest_commit=""), 2
        )
        name, commit, source = sync_google.resolve_manifest([monthly, lts], lts)
        self.assertEqual(name, monthly.manifest)
        self.assertEqual(commit, MANIFEST)
        self.assertEqual(source, "catalog-family-template:2026-06")


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.write_text("#!/bin/sh\n", encoding="utf-8")
        self.repo.chmod(0o755)
        self.common = self.root / "common"
        self.common.mkdir()
        (self.common / "Makefile").write_text(
            "VERSION = 5\nPATCHLEVEL = 15\nSUBLEVEL = 206\n", encoding="utf-8"
        )
        self.defconfig = self.common / "arch/arm64/configs/gki_defconfig"
        self.defconfig.parent.mkdir(parents=True)
        self.defconfig.write_text("CONFIG_TEST=y\n", encoding="utf-8")
        self.catalog = self.root / "google-releases.json"
        self.catalog.write_text(json.dumps([row()]), encoding="utf-8")
        self.evidence = self.root / "evidence"
        self.args = sync_google.make_parser().parse_args([
            "--repo", str(self.repo), "--android", "android13", "--family", "5.15",
            "--patch", "2026-06", "--sub", "206", "--catalog", str(self.catalog),
            "--evidence", str(self.evidence), "--defconfig", str(self.defconfig),
        ])

    def test_verified_sync_pins_and_records_evidence(self):
        commands = []

        def runner(args, **kwargs):
            commands.append((args, kwargs))
            if args[:2] == [str(self.repo), "init"]:
                manifest_checkout = self.root / ".repo/manifests"
                manifest_checkout.mkdir(parents=True, exist_ok=True)
                (manifest_checkout / "default.xml").write_text(
                    '<manifest><project name="kernel/common" path="common"/></manifest>',
                    encoding="utf-8",
                )
            elif args[:2] == [str(self.repo), "manifest"]:
                output = Path(args[args.index("-o") + 1])
                output.write_text(
                    f'<manifest><project name="kernel/common" path="common" revision="{COMMON}"/></manifest>',
                    encoding="utf-8",
                )
            stdout = ""
            if args[:2] == ["git", "-C"]:
                stdout = MANIFEST if args[2].endswith(".repo/manifests") else COMMON
            return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

        with patch("pathlib.Path.cwd", return_value=self.root):
            record = sync_google.sync(self.args, runner=runner)

        self.assertTrue((self.defconfig.with_name("gki_defconfig.orig")).is_file())
        self.assertTrue((self.evidence / "manifest.xml").is_file())
        evidence = json.loads((self.evidence / "google-source.json").read_text())
        self.assertEqual(evidence["resolved"]["common_commit"], COMMON)
        self.assertEqual(evidence["resolved"]["manifest_commit"], MANIFEST)
        self.assertEqual(evidence["selection"]["sub"], "206")
        self.assertTrue(all(evidence["verification"].values()))
        init = next(args for args, _kwargs in commands if args[1] == "init")
        self.assertIn("common-android13-5.15-2026-06", init)
        self.assertEqual(init[init.index("-b") + 1], "common-android13-5.15-2026-06")
        self.assertIn("--no-use-superproject", init)
        self.assertNotIn("--repo-rev=v2.16", init)
        sync_command = next(args for args, _kwargs in commands if args[1] == "sync")
        self.assertIn("--no-use-superproject", sync_command)
        pin = self.root / ".repo/local_manifests/00-google-source-pin.xml"
        self.assertIn(f'revision="{COMMON}"', pin.read_text())
        self.assertEqual(record["catalog"]["metadata"]["revision"], "android13-5.15-2026-06_r1")

    def test_existing_defconfig_original_is_preserved(self):
        original = self.defconfig.with_name("gki_defconfig.orig")
        original.write_text("original config\n", encoding="utf-8")
        self.assertEqual(sync_google.preserve_defconfig(self.args, self.root), original)
        self.assertEqual(original.read_text(encoding="utf-8"), "original config\n")

    def test_manifest_branch_drift_retries_by_catalog_sha(self):
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            if args[:2] == [str(self.repo), "init"]:
                manifest_checkout = self.root / ".repo/manifests"
                manifest_checkout.mkdir(parents=True, exist_ok=True)
                (manifest_checkout / "default.xml").write_text("<manifest/>", encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
            if args[:2] == ["git", "-C"]:
                init_count = len([item for item in calls
                                  if item[:2] == [str(self.repo), "init"]])
                head = OTHER if init_count == 1 else MANIFEST
                return subprocess.CompletedProcess(args, 0, stdout=head, stderr="")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

        commit = sync_google.initialize_repo(str(self.repo), self.root,
                                             row()["manifest"], MANIFEST, runner)
        init_commands = [args for args in calls if args[:2] == [str(self.repo), "init"]]
        self.assertEqual(len(init_commands), 2)
        self.assertEqual(init_commands[0][init_commands[0].index("-b") + 1], row()["manifest"])
        self.assertEqual(init_commands[1][init_commands[1].index("-b") + 1], MANIFEST)
        self.assertEqual(commit, MANIFEST)

    def test_sha_retry_uses_deprecated_branch_redirect_after_fetch_failure(self):
        release = sync_google.Release.from_row(row(branch="android13-5.15-2026-06"), 1)
        manifests = self.root / ".repo/manifests/default.xml"
        manifests.parent.mkdir(parents=True)
        manifests.write_text(
            '<manifest><project name="kernel/common" path="common"/></manifest>',
            encoding="utf-8",
        )
        calls = []

        def runner(args, **kwargs):
            calls.append(args)
            sync_calls = [call for call in calls if len(call) > 1 and call[1] == "sync"]
            if len(sync_calls) <= 3:
                raise subprocess.CalledProcessError(1, args, stderr="SHA not advertised")
            if args[:2] == ["git", "-C"] and args[-2:] == ["rev-parse", "HEAD"]:
                pin = (self.root / ".repo/local_manifests/00-google-source-pin.xml").read_text()
                head = COMMON if "revision=\"deprecated/" in pin else OTHER
                return subprocess.CompletedProcess(args, 0, stdout=head, stderr="")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

        with patch.object(sync_google.time, "sleep"):
            result = sync_google.retry_repo_sync(str(self.repo), self.root, release,
                                                 manifests, runner=runner)
        self.assertEqual(result, f"verified-branch:deprecated/{release.branch}")
        local = (self.root / ".repo/local_manifests/00-google-source-pin.xml").read_text()
        self.assertIn(f'revision="deprecated/{release.branch}"', local)
        self.assertEqual(len([call for call in calls if call[1] == "sync"]), 5)

    def test_empty_branch_stops_after_sha_failure(self):
        release = sync_google.Release.from_row(row(branch=""), 1)
        manifests = self.root / ".repo/manifests/default.xml"
        manifests.parent.mkdir(parents=True)
        manifests.write_text('<manifest/>', encoding="utf-8")

        def runner(args, **_kwargs):
            raise subprocess.CalledProcessError(1, args, stderr="SHA not advertised")

        with patch.object(sync_google.time, "sleep"):
            with self.assertRaisesRegex(sync_google.SyncError, "branch is empty"):
                sync_google.retry_repo_sync(str(self.repo), self.root, release,
                                            manifests, runner=runner)

    def test_wrong_synced_sublevel_fails_catalog_validation_before_init(self):
        self.args.sub = "216"
        with patch("pathlib.Path.cwd", return_value=self.root), \
                patch.object(sync_google, "run_checked") as run:
            with self.assertRaisesRegex(sync_google.SyncError, "conflicts with catalog"):
                sync_google.sync(self.args)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
