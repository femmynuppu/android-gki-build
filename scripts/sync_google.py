#!/usr/bin/env python3
"""Sync and verify a pinned Google Android kernel release."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable


MANIFEST_URL = "https://android.googlesource.com/kernel/manifest"
CATALOG_PATH = Path(__file__).resolve().parents[1] / "config" / "google-releases.json"
SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
PATCH_RE = re.compile(r"^(?:\d{4}-\d{2}|lts)$")
FAMILY_RE = re.compile(r"^\d+\.\d+$")
VERSION_RE = re.compile(r"^(VERSION|PATCHLEVEL|SUBLEVEL)\s*=\s*(\d+)\s*$", re.MULTILINE)
RETRY_ATTEMPTS = 3


class SyncError(RuntimeError):
    """A release or repository verification error suitable for the CLI."""


@dataclass(frozen=True)
class Release:
    android: str
    family: str
    patch: str
    sub: str
    branch: str
    commit: str
    manifest: str
    manifest_commit: str
    metadata: dict[str, str]

    @property
    def manifest_ref(self) -> str:
        return self.manifest or f"common-{self.android}-{self.family}-{self.patch}"

    @classmethod
    def from_row(cls, row: Any, index: int) -> "Release":
        prefix = f"catalog row {index}"
        if not isinstance(row, dict):
            raise SyncError(f"{prefix} must be an object")
        if any(not isinstance(key, str) or not isinstance(value, str)
               for key, value in row.items()):
            raise SyncError(f"{prefix} must contain only string keys and values")
        required = ("android", "family", "patch", "sub", "branch", "commit",
                    "manifest", "manifest_commit")
        missing = [key for key in required if key not in row]
        if missing:
            raise SyncError(f"{prefix} is missing required string fields: {', '.join(missing)}")

        values = {key: row[key] for key in required}
        if not values["android"] or not FAMILY_RE.fullmatch(values["family"]):
            raise SyncError(f"{prefix} has invalid android/family metadata")
        if not PATCH_RE.fullmatch(values["patch"]):
            raise SyncError(f"{prefix} has invalid patch metadata {values['patch']!r}")
        if not values["sub"].isdigit():
            raise SyncError(f"{prefix} has invalid sublevel {values['sub']!r}")
        if not SHA_RE.fullmatch(values["commit"]):
            raise SyncError(f"{prefix} has invalid common commit SHA")
        if values["manifest_commit"] and not SHA_RE.fullmatch(values["manifest_commit"]):
            raise SyncError(f"{prefix} has invalid manifest commit SHA")
        if values["manifest_commit"] and not values["manifest"]:
            raise SyncError(f"{prefix} has a manifest commit without a manifest ref")

        metadata = {key: value for key, value in row.items() if key not in required}
        return cls(**values, metadata=metadata)


def load_catalog(path: Path) -> list[Release]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SyncError(f"cannot read release catalog {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SyncError(f"invalid JSON in release catalog {path}: {exc}") from exc
    if not isinstance(raw, list):
        raise SyncError(f"release catalog {path} must be a JSON array")
    return [Release.from_row(row, index) for index, row in enumerate(raw, start=1)]


def select_release(rows: Iterable[Release], android: str, family: str,
                   patch: str, sub: str | None) -> Release:
    if sub is not None and sub.lower() != "x" and not sub.isdigit():
        raise SyncError(f"invalid sublevel {sub!r}; use a number or X for LTS")
    matches = [row for row in rows
               if (row.android, row.family, row.patch) == (android, family, patch)]
    if not matches:
        raise SyncError(
            f"no catalog release for {android}/{family}/{patch}; "
            "custom or unpublished combinations are not synced without a verified catalog pin"
        )
    if sub and sub.lower() == "x" and patch != "lts":
        raise SyncError("--sub X is supported only for --patch lts")
    if sub and sub.lower() != "x":
        matches = [row for row in matches if row.sub == sub]
        if not matches:
            known = ", ".join(sorted({row.sub for row in rows
                                       if (row.android, row.family, row.patch)
                                       == (android, family, patch)}))
            raise SyncError(
                f"requested sublevel {sub} conflicts with catalog sublevel(s) {known} "
                f"for {android}/{family}/{patch}"
            )
    if len(matches) != 1:
        known = ", ".join(sorted(row.sub for row in matches))
        raise SyncError(
            f"catalog selection for {android}/{family}/{patch} is ambiguous "
            f"(sublevels: {known}); pass --sub with an exact catalog value"
        )
    return matches[0]


def resolve_manifest(rows: list[Release], release: Release) -> tuple[str, str, str]:
    """Resolve an omitted LTS/legacy manifest pin from another catalog row."""
    if release.manifest and release.manifest_commit:
        return release.manifest, release.manifest_commit.lower(), "catalog"

    if release.manifest:
        candidates = [row for row in rows if row.manifest == release.manifest
                      and row.manifest_commit]
    else:
        # LTS releases sometimes have no dedicated manifest ref. The latest
        # catalogued manifest for this Android/family supplies its project graph;
        # a local manifest extension pins kernel/common to the exact LTS SHA.
        candidates = [row for row in rows
                      if row.android == release.android and row.family == release.family
                      and row.patch != "lts" and row.manifest and row.manifest_commit]
        candidates.sort(key=lambda row: row.patch, reverse=True)
    if not candidates:
        raise SyncError(
            f"catalog has no pinned manifest for {release.android}/{release.family}/"
            f"{release.patch} and no catalogued family template"
        )
    chosen = candidates[0]
    source = "catalog" if release.manifest else f"catalog-family-template:{chosen.patch}"
    return chosen.manifest, chosen.manifest_commit.lower(), source


def parse_makefile(text: str) -> tuple[int, int, int]:
    fields = dict(VERSION_RE.findall(text))
    if set(fields) != {"VERSION", "PATCHLEVEL", "SUBLEVEL"}:
        raise SyncError("common/Makefile is missing VERSION, PATCHLEVEL, or SUBLEVEL")
    return int(fields["VERSION"]), int(fields["PATCHLEVEL"]), int(fields["SUBLEVEL"])


def run_checked(args: list[str], cwd: Path, *, capture: bool = False,
                retries: int = 1, delay: float = 1.0,
                runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run
                ) -> subprocess.CompletedProcess[str]:
    """Run a command with bounded retries for transient fetch failures."""
    last_error: BaseException | None = None
    for attempt in range(1, retries + 1):
        try:
            return runner(args, cwd=str(cwd), check=True, text=True,
                          capture_output=capture)
        except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(delay * attempt)
    raise SyncError(f"command failed after {retries} attempt(s): {args[0]} ({last_error})")


def manifest_project(manifest_path: Path) -> tuple[str, str]:
    """Find kernel/common in current and legacy repo manifest XML layouts."""
    try:
        root = ET.parse(manifest_path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise SyncError(f"cannot parse manifest XML {manifest_path}: {exc}") from exc
    candidates: list[tuple[str, str]] = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "project":
            continue
        name = element.get("name", "")
        path = element.get("path", name)
        if name == "kernel/common" or path == "common":
            candidates.append((name or "kernel/common", path or "common"))
    if not candidates:
        raise SyncError(f"manifest {manifest_path} has no kernel/common project")
    candidates.sort(key=lambda pair: pair[0] != "kernel/common")
    return candidates[0]


def manifest_checkout_commit(repo: str, kernel_root: Path,
                             runner: Callable[..., subprocess.CompletedProcess[str]]) -> str:
    manifests = kernel_root / ".repo" / "manifests"
    if not manifests.is_dir():
        raise SyncError(f"repo init did not create {manifests}")
    return run_checked(["git", "-C", str(manifests), "rev-parse", "HEAD"],
                       kernel_root, capture=True, retries=2, runner=runner
                       ).stdout.strip().lower()


def initialize_repo(repo: str, kernel_root: Path, manifest_ref: str,
                    manifest_commit: str,
                    runner: Callable[..., subprocess.CompletedProcess[str]]) -> str:
    """Initialize by manifest branch, then pin by SHA if the branch has moved."""
    base = [repo, "init", "--depth=1", "-u", MANIFEST_URL,
            "--no-use-superproject"]
    branch_error: SyncError | None = None
    try:
        run_checked(base + ["-b", manifest_ref], kernel_root,
                    retries=RETRY_ATTEMPTS, delay=2, runner=runner)
        actual = manifest_checkout_commit(repo, kernel_root, runner)
        if actual == manifest_commit.lower():
            return actual
        branch_error = SyncError(
            f"manifest branch {manifest_ref!r} resolved to {actual or '(empty)'}, "
            f"expected {manifest_commit.lower()}"
        )
    except SyncError as exc:
        branch_error = exc

    try:
        run_checked(base + ["-b", manifest_commit.lower()], kernel_root,
                    retries=RETRY_ATTEMPTS, delay=2, runner=runner)
        actual = manifest_checkout_commit(repo, kernel_root, runner)
    except SyncError as exc:
        raise SyncError(
            f"could not initialize manifest branch {manifest_ref!r} or pinned commit "
            f"{manifest_commit.lower()}: {exc}"
        ) from branch_error
    if actual != manifest_commit.lower():
        raise SyncError(
            f"manifest pin mismatch after SHA init: expected {manifest_commit.lower()}, "
            f"found {actual or '(empty)'}"
        )
    return actual


def write_local_pin(kernel_root: Path, manifest_path: Path, commit: str,
                    revision: str | None = None) -> Path:
    name, project_path = manifest_project(manifest_path)
    local_dir = kernel_root / ".repo" / "local_manifests"
    local_dir.mkdir(parents=True, exist_ok=True)
    pin_path = local_dir / "00-google-source-pin.xml"
    root = ET.Element("manifest")
    if revision and not SHA_RE.fullmatch(revision):
        pinned_revision = revision
    else:
        pinned_revision = (revision or commit).lower()
    ET.SubElement(root, "extend-project", {
        "name": name,
        "path": project_path,
        "revision": pinned_revision,
        "upstream": pinned_revision,
    })
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(pin_path, encoding="utf-8", xml_declaration=True)
    return pin_path


def retry_repo_sync(repo: str, kernel_root: Path, release: Release,
                    manifest_path: Path,
                    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run
                    ) -> str:
    """Sync a pinned common SHA; try current/deprecated branch aliases if needed."""
    command = [repo, "sync", "-c", "-j4", "--no-tags", "--no-clone-bundle",
               "--retry-fetches=3", "--no-use-superproject"]
    try:
        run_checked(command, kernel_root, retries=RETRY_ATTEMPTS, delay=2, runner=runner)
        actual = run_checked(["git", "-C", str(kernel_root / "common"), "rev-parse", "HEAD"],
                             kernel_root, capture=True, retries=2, runner=runner
                             ).stdout.strip().lower()
        if actual == release.commit.lower():
            return "commit"
    except SyncError as sha_error:
        last_error: SyncError = sha_error
    else:
        last_error = SyncError(f"SHA sync resolved to unexpected common commit {actual!r}")

    if not release.branch:
        raise SyncError(
            f"could not sync pinned kernel/common commit {release.commit}; "
            "the catalog has no branch fallback (branch is empty)"
        ) from last_error
    candidates = ([release.branch, release.branch.removeprefix("deprecated/")]
                  if release.branch.startswith("deprecated/") else
                  [release.branch, f"deprecated/{release.branch}"])
    for branch in dict.fromkeys(candidates):
        write_local_pin(kernel_root, manifest_path, release.commit, revision=branch)
        try:
            run_checked(command, kernel_root, retries=RETRY_ATTEMPTS, delay=2, runner=runner)
            actual = run_checked(["git", "-C", str(kernel_root / "common"), "rev-parse", "HEAD"],
                                 kernel_root, capture=True, retries=2, runner=runner
                                 ).stdout.strip().lower()
            if actual == release.commit.lower():
                return f"verified-branch:{branch}"
            last_error = SyncError(
                f"common ref {branch!r} resolved to {actual or '(empty)'}, "
                f"expected {release.commit.lower()}"
            )
        except SyncError as exc:
            last_error = exc
    raise SyncError(
        f"pinned common SHA {release.commit} and current/deprecated branch aliases "
        f"failed verification: {last_error}"
    )


def repo_output(repo: str, kernel_root: Path, output: Path,
                runner: Callable[..., subprocess.CompletedProcess[str]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    run_checked([repo, "manifest", "-r", "-o", str(output)], kernel_root,
                retries=2, delay=1, runner=runner)


def verified_manifest_commit(path: Path) -> str:
    _name, project_path = manifest_project(path)
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise SyncError(f"cannot parse resolved manifest {path}: {exc}") from exc
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "project":
            continue
        if element.get("name") == "kernel/common" or element.get("path") == project_path:
            revision = element.get("revision", "").lower()
            if not SHA_RE.fullmatch(revision):
                raise SyncError(f"resolved kernel/common revision is not a commit SHA: {revision!r}")
            return revision
    raise SyncError(f"resolved manifest {path} has no kernel/common project")


def prepare_evidence_dir(args: argparse.Namespace, kernel_root: Path) -> Path:
    if args.evidence:
        evidence = Path(args.evidence).expanduser()
    elif os.environ.get("GITHUB_WORKSPACE"):
        evidence = Path(os.environ["GITHUB_WORKSPACE"]) / "build-evidence"
    else:
        evidence = kernel_root / "build-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    return evidence.resolve()


def preserve_defconfig(args: argparse.Namespace, kernel_root: Path) -> Path:
    source_value = args.defconfig or os.environ.get("DEFCONFIG")
    source = Path(source_value).expanduser() if source_value else (
        kernel_root / "common/arch/arm64/configs/gki_defconfig"
    )
    if not source.is_absolute():
        source = kernel_root / source
    source = source.resolve()
    if not source.is_file():
        raise SyncError(f"defconfig does not exist after sync: {source}")
    original = source.with_name(source.name + ".orig")
    if original.exists():
        if not original.is_file():
            raise SyncError(f"DEFCONFIG.orig already exists and is not a file: {original}")
        return original
    shutil.copy2(source, original)
    return original


def sync(args: argparse.Namespace,
         runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run) -> dict[str, Any]:
    kernel_root = Path.cwd().resolve()
    repo_path = Path(args.repo).expanduser()
    repo = str(repo_path.resolve()) if repo_path.exists() else args.repo
    if os.path.sep in repo and not Path(repo).is_file():
        raise SyncError(f"repo launcher is not executable or missing: {repo}")

    rows = load_catalog(Path(args.catalog).expanduser() if args.catalog else CATALOG_PATH)
    release = select_release(rows, args.android, args.family, args.patch, args.sub)
    manifest_ref, manifest_commit, manifest_pin_source = resolve_manifest(rows, release)
    evidence_dir = prepare_evidence_dir(args, kernel_root)
    resolved_manifest = evidence_dir / "manifest.xml"

    actual_manifest_commit = initialize_repo(
        repo, kernel_root, manifest_ref, manifest_commit, runner
    )
    manifest_path = kernel_root / ".repo" / "manifests" / "default.xml"
    # Old manifests often point both revision and upstream at a deleted
    # branch. Use the live alias when available. Check its SHA after sync.
    write_local_pin(kernel_root, manifest_path, release.commit,
                    revision=release.branch if release.branch.startswith("deprecated/") else None)
    common_sync_source = retry_repo_sync(repo, kernel_root, release, manifest_path,
                                         runner=runner)

    common = kernel_root / "common"
    common_commit = run_checked(
        ["git", "-C", str(common), "rev-parse", "HEAD"], kernel_root,
        capture=True, retries=2, runner=runner,
    ).stdout.strip().lower()
    if common_commit != release.commit.lower():
        raise SyncError(
            f"kernel/common pin mismatch: expected {release.commit.lower()}, "
            f"found {common_commit or '(empty)'}"
        )
    try:
        makefile_text = (common / "Makefile").read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise SyncError(f"cannot read synced common/Makefile: {exc}") from exc
    major, minor, sublevel = parse_makefile(makefile_text)
    expected_major, expected_minor = (int(part) for part in release.family.split("."))
    if (major, minor) != (expected_major, expected_minor):
        raise SyncError(
            f"synced Makefile version {major}.{minor}.{sublevel} does not match "
            f"catalog family {release.family}"
        )
    if str(sublevel) != release.sub:
        raise SyncError(
            f"synced Makefile sublevel {sublevel} conflicts with catalog sublevel "
            f"{release.sub} for {release.android}/{release.family}/{release.patch}"
        )

    repo_output(repo, kernel_root, resolved_manifest, runner=runner)
    resolved_common_commit = verified_manifest_commit(resolved_manifest)
    if resolved_common_commit != release.commit.lower():
        raise SyncError(
            f"resolved manifest pin mismatch: expected {release.commit.lower()}, "
            f"found {resolved_common_commit}"
        )
    defconfig_original = preserve_defconfig(args, kernel_root)

    record = {
        "schema_version": 1,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "selection": {
            "android": release.android,
            "family": release.family,
            "patch": release.patch,
            "sub": release.sub,
        },
        "catalog": {
            "branch": release.branch,
            "commit": release.commit.lower(),
            "manifest": release.manifest,
            "manifest_commit": release.manifest_commit.lower(),
            "metadata": release.metadata,
        },
        "resolved": {
            "manifest_ref": manifest_ref,
            "manifest_commit": actual_manifest_commit,
            "manifest_pin_source": manifest_pin_source,
            "common_commit": common_commit,
            "common_version": f"{major}.{minor}.{sublevel}",
            "common_revision_source": common_sync_source,
            "defconfig_original": defconfig_original.name,
            "manifest_xml": resolved_manifest.name,
            "manifest_kernel_common_revision": resolved_common_commit,
        },
        "verification": {
            "manifest_commit_matches_catalog_or_template": actual_manifest_commit == manifest_commit.lower(),
            "common_commit_matches_catalog": common_commit == release.commit.lower(),
            "makefile_matches_selection": True,
            "resolved_manifest_matches_common_commit": resolved_common_commit == common_commit,
        },
    }
    record_path = evidence_dir / "google-source.json"
    temp_path = record_path.with_suffix(record_path.suffix + ".tmp")
    temp_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp_path.replace(record_path)
    return record


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="path to the installed repo launcher")
    parser.add_argument("--android", required=True, help="Android release family, such as android13")
    parser.add_argument("--family", required=True, help="kernel family, such as 5.15")
    parser.add_argument("--patch", required=True, help="monthly patch YYYY-MM or lts")
    parser.add_argument("--sub", help="expected kernel sublevel; use X only for LTS")
    parser.add_argument("--catalog", help="override config/google-releases.json (mainly for tests)")
    parser.add_argument("--evidence", help="evidence directory; defaults to build-evidence")
    parser.add_argument("--defconfig", help="defconfig path; defaults to DEFCONFIG or common/gki_defconfig")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        record = sync(args)
    except SyncError as exc:
        print(f"sync_google: error: {exc}", file=sys.stderr)
        return 1
    print(
        "Verified Google kernel source: "
        f"{record['selection']['android']}/{record['selection']['family']}/"
        f"{record['selection']['patch']} sub {record['selection']['sub']} "
        f"(common {record['resolved']['common_commit']}, "
        f"manifest {record['resolved']['manifest_commit']})"
    )
    print(f"Evidence: {record['resolved']['manifest_xml']} and "
          f"{Path(record['resolved']['manifest_xml']).with_name('google-source.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
