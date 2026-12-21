"""Offline tests for the catalog-build GitHub CLI companion."""

import contextlib
import importlib.util
import io
import json
import shlex
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-catalog.py"
spec = importlib.util.spec_from_file_location("build_catalog", SCRIPT)
catalog_cli = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = catalog_cli
spec.loader.exec_module(catalog_cli)


def release(android="android16", family="6.12", patch="2025-09", sub="38"):
    branch = f"{android}-{family}-{patch}"
    return {
        "android": android,
        "family": family,
        "patch": patch,
        "sub": sub,
        "branch": branch,
        "commit": "a" * 40,
        "manifest": "common-" + branch,
        "manifest_commit": "b" * 40,
        "revision": "",
    }


class CatalogCliTests(unittest.TestCase):
    def setUp(self):
        self.releases = [release()]

    def read_catalog(self):
        return self.releases

    def test_dry_run_dispatches_default_family_release_and_all_features(self):
        output = io.StringIO()
        with patch.object(catalog_cli.batch_plan, "read_releases", side_effect=self.read_catalog), \
                contextlib.redirect_stdout(output):
            result = catalog_cli.main(["--repo", "acme/kernel", "--ref", "topic/catalog", "--dry-run"])

        self.assertEqual(result, 0)
        command = shlex.split(output.getvalue())
        self.assertEqual(command[:7], [
            "gh", "workflow", "run", "build-catalog.yml", "--repo", "acme/kernel", "--ref",
        ])
        args = dict(item.split("=", 1) for item in command if item.startswith(("family=", "release=", "selection=", "mode=")))
        self.assertEqual(args, {"family": "all", "release": "latest", "selection": "", "mode": "build"})
        self.assertTrue(all(f"{feature}=true" in command for feature in catalog_cli.batch_plan.FEATURES))
        self.assertFalse(any("token" in item.lower() or "password" in item.lower() for item in command))

    def test_plan_and_feature_flags_become_workflow_dispatch_inputs(self):
        output = io.StringIO()
        with patch.object(catalog_cli.batch_plan, "read_releases", side_effect=self.read_catalog), \
                contextlib.redirect_stdout(output):
            result = catalog_cli.main([
                "--repo", "acme/kernel", "--family", "6.12", "--release", "6.12.38",
                "--selection", "android16-6.12@2025-09", "--features", "susfs,zram", "--plan", "--dry-run",
            ])

        self.assertEqual(result, 0)
        command = shlex.split(output.getvalue())
        self.assertIn("mode=plan", command)
        self.assertIn("selection=android16-6.12@2025-09", command)
        self.assertEqual(
            {feature: f"{feature}=true" in command for feature in catalog_cli.batch_plan.FEATURES},
            {"susfs": True, "nomount": False, "vpnhide": False, "zram": True, "bbr": False, "bbg": False},
        )

    def test_dispatch_watch_uses_only_the_run_url_for_the_requested_repo(self):
        output = io.StringIO()
        with patch.object(catalog_cli.batch_plan, "read_releases", side_effect=self.read_catalog), \
                patch.object(catalog_cli, "run", return_value="https://github.com/acme/kernel/actions/runs/12345\n"), \
                patch.object(catalog_cli, "watch", return_value=0) as watch, \
                contextlib.redirect_stdout(output):
            result = catalog_cli.main(["--repo", "acme/kernel", "--watch"])

        self.assertEqual(result, 0)
        watch.assert_called_once_with("acme/kernel", 12345)
        self.assertIn("https://github.com/acme/kernel/actions/runs/12345", output.getvalue())

    def test_dispatch_refuses_run_url_from_another_repository(self):
        stderr = io.StringIO()
        with patch.object(catalog_cli.batch_plan, "read_releases", side_effect=self.read_catalog), \
                patch.object(catalog_cli, "run", return_value="https://github.com/other/repo/actions/runs/12345\n"), \
                contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            catalog_cli.main(["--repo", "acme/kernel"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("different repository", stderr.getvalue())

    def test_run_id_checks_api_repo_workflow_and_id_before_watching(self):
        details = {
            "id": 12345,
            "repository": {"full_name": "acme/kernel"},
            "path": ".github/workflows/build-catalog.yml@refs/heads/main",
        }
        with patch.object(catalog_cli, "run", return_value=json.dumps(details)) as run, \
                patch.object(catalog_cli, "watch", return_value=0) as watch:
            result = catalog_cli.main(["--repo", "acme/kernel", "--run-id", "12345", "--watch"])

        self.assertEqual(result, 0)
        run.assert_called_once_with("gh", "api", "repos/acme/kernel/actions/runs/12345")
        watch.assert_called_once_with("acme/kernel", 12345)

    def test_run_id_rejects_a_different_repository_or_workflow(self):
        cases = [
            ({"id": 9, "repository": {"full_name": "other/repo"},
              "path": ".github/workflows/build-catalog.yml@refs/heads/main"}, "does not belong"),
            ({"id": 9, "repository": {"full_name": "acme/kernel"},
              "path": ".github/workflows/manual-6.12.38.yml@refs/heads/main"}, "not from build-catalog.yml"),
            ({"id": 10, "repository": {"full_name": "acme/kernel"},
              "path": ".github/workflows/build-catalog.yml@refs/heads/main"}, "requested run ID"),
        ]
        for details, message in cases:
            with self.subTest(message=message), patch.object(catalog_cli, "run", return_value=json.dumps(details)), \
                    self.assertRaisesRegex(ValueError, message):
                catalog_cli.verify_run("acme/kernel", 9)

    def test_invalid_selectors_fail_before_dispatch(self):
        for argv in (
            ["--repo", "acme/kernel", "--selection", "android16-6.6@lts"],
            ["--repo", "acme/kernel", "--features", "susfs,unknown"],
            ["--repo", "bad/repo/shape"],
            ["--repo", "acme/kernel", "--ref", " bad-ref"],
        ):
            with self.subTest(argv=argv), patch.object(catalog_cli.batch_plan, "read_releases", side_effect=self.read_catalog), \
                    patch.object(catalog_cli, "run") as run:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    catalog_cli.main(argv)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
