#!/usr/bin/env python3
"""Refresh and validate Google Android GKI source release pins."""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "config" / "google-releases.json"
WORKFLOW = ROOT / ".github" / "workflows" / "kernel-a12-5-10.yml"
COMMON_URL = "https://android.googlesource.com/kernel/common"
MANIFEST_URL = "https://android.googlesource.com/kernel/manifest"
SUPERPROJECT_URL = "https://android.googlesource.com/kernel/superproject"

TARGETS = (
    ("android12", "5.10"),
    ("android13", "5.10"),
    ("android13", "5.15"),
    ("android14", "5.15"),
    ("android14", "6.1"),
    ("android15", "6.6"),
    ("android16", "6.12"),
)
FAMILIES_BY_ANDROID: dict[str, set[str]] = {}
for _android, _family in TARGETS:
    FAMILIES_BY_ANDROID.setdefault(_android, set()).add(_family)
ANDROID_ORDER = {"android12": 12, "android13": 13, "android14": 14, "android15": 15, "android16": 16}
FIELDS = (
    "android",
    "family",
    "patch",
    "sub",
    "branch",
    "commit",
    "manifest",
    "manifest_commit",
    "revision",
)
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
MONTH_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
COMMON_BRANCH_RE = re.compile(
    r"^(?:deprecated/)?(android\d+)-(\d+\.\d+)-(\d{4}-\d{2}|lts)$"
)
MANIFEST_BRANCH_RE = re.compile(
    r"^common-(android\d+)-(\d+\.\d+)-(\d{4}-\d{2}|lts)$"
)
MAKEFILE_VALUE_RE = re.compile(
    r"(?m)^(VERSION|PATCHLEVEL|SUBLEVEL)\s*=\s*(\d+)\s*$"
)
WORKFLOW_ENTRY_RE = re.compile(
    r'(?m)^          - sub_level: "([^\"]+)"\n'
    r'            os_patch_level: "([^\"]+)"\n'
    r'            revision: "([^\"]+)"\s*$'
)


def _fetch(url: str, attempts: int = 5) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "android-gki-release-catalog/1.0"}
    )
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt + 1 == attempts:
                raise
            retry_after = error.headers.get("Retry-After", "")
            delay = float(retry_after) if retry_after.isdecimal() else 2**attempt
            time.sleep(min(delay, 20))
        except (TimeoutError, urllib.error.URLError):
            if attempt + 1 == attempts:
                raise
            time.sleep(min(2**attempt, 20))
    raise RuntimeError(f"failed to fetch {url}")


def ls_remote_heads(repository: str) -> dict[str, str]:
    """Read branch heads without cloning the remote repository."""
    result = subprocess.run(
        ["git", "ls-remote", "--heads", repository],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    heads: dict[str, str] = {}
    for line in result.stdout.splitlines():
        commit, ref = line.split("\t", 1)
        if ref.startswith("refs/heads/"):
            name = ref.removeprefix("refs/heads/")
            if not SHA_RE.fullmatch(commit):
                raise ValueError(f"invalid commit for {repository}:{name}: {commit}")
            heads[name] = commit
    if not heads:
        raise RuntimeError(f"no branch heads returned for {repository}")
    return heads


def workflow_revisions(path: Path = WORKFLOW) -> dict[str, str]:
    """Return the 5.10 source revision labels from the Android 12 workflow."""
    text = path.read_text(encoding="utf-8")
    revisions: dict[str, str] = {}
    for sub, patch, revision in WORKFLOW_ENTRY_RE.findall(text):
        if patch in revisions:
            raise ValueError(f"duplicate Android 12 workflow patch {patch}")
        if not re.fullmatch(r"\d+|X", sub) or not re.fullmatch(r"r\d+", revision):
            raise ValueError(f"invalid Android 12 workflow row {patch}: {sub}, {revision}")
        revisions[patch] = revision
    if "lts" not in revisions:
        raise ValueError("Android 12 workflow does not define an LTS revision")
    return revisions


def _manifest_info(
    manifest_heads: dict[str, str], android: str, family: str, patch: str
) -> tuple[str, str]:
    name = f"common-{android}-{family}-{patch}"
    return (name, manifest_heads[name]) if name in manifest_heads else ("", "")


def _decode_gitiles_json(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8")
    if text.startswith(")]}'"):
        text = text.split("\n", 1)[1]
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Gitiles tree response is not an object")
    return value


def pinned_common_commit(manifest: str, manifest_commit: str) -> str:
    """Resolve kernel/common's exact gitlink from the manifest superproject."""
    manifest_url = f"{MANIFEST_URL}/+/{manifest_commit}/default.xml?format=TEXT"
    root = ET.fromstring(base64.b64decode(_fetch(manifest_url)))
    project = next(
        (
            item
            for item in root.findall("project")
            if item.get("name") == "kernel/common" or item.get("path") == "common"
        ),
        None,
    )
    if project is None:
        raise ValueError(f"{manifest}: default.xml has no kernel/common project")
    project_revision = project.get("revision", "")
    if SHA_RE.fullmatch(project_revision):
        return project_revision

    superproject = root.find("superproject")
    if superproject is None or not superproject.get("revision"):
        raise ValueError(f"{manifest}: default.xml has no superproject revision")
    revision = superproject.get("revision", "").removeprefix("refs/heads/")
    tree_url = f"{SUPERPROJECT_URL}/+/{revision}/?format=JSON"
    tree = _decode_gitiles_json(_fetch(tree_url))
    common = next(
        (
            entry
            for entry in tree.get("entries", [])
            if entry.get("name") == "common" and entry.get("type") == "commit"
        ),
        None,
    )
    if common is None or not SHA_RE.fullmatch(common.get("id", "")):
        raise ValueError(f"{manifest}: superproject {revision} has no common gitlink")
    return common["id"]


def kernel_sublevel(commit: str, android: str, family: str) -> str:
    """Read and validate VERSION/PATCHLEVEL/SUBLEVEL at an exact common commit."""
    url = f"{COMMON_URL}/+/{commit}/Makefile?format=TEXT"
    try:
        text = base64.b64decode(_fetch(url)).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        tree_url = f"{COMMON_URL}/+/{commit}/?format=JSON"
        tree = _decode_gitiles_json(_fetch(tree_url))
        if not tree.get("entries"):
            return ""
        raise ValueError(
            f"{android}-{family}@{commit}: non-empty source has no Makefile"
        ) from error
    values = {name: value for name, value in MAKEFILE_VALUE_RE.findall(text)}
    if set(values) != {"VERSION", "PATCHLEVEL", "SUBLEVEL"}:
        raise ValueError(f"{android}-{family}@{commit}: missing Makefile version fields")
    expected = tuple(family.split("."))
    if (values["VERSION"], values["PATCHLEVEL"]) != expected:
        raise ValueError(
            f"{android}-{family}@{commit}: unexpected kernel version "
            f"{values['VERSION']}.{values['PATCHLEVEL']}"
        )
    return values["SUBLEVEL"]


def sort_key(row: dict[str, str]) -> tuple[int, int, bool, int, int]:
    android_number = ANDROID_ORDER[row["android"]]
    family_number = tuple(int(part) for part in row["family"].split("."))
    if row["patch"] == "lts":
        return (-android_number, -family_number[0], -family_number[1], True, 0)
    year, month = (int(part) for part in row["patch"].split("-"))
    return (-android_number, -family_number[0], -family_number[1], False, -(year * 100 + month))


def validate_rows(rows: Any) -> list[dict[str, str]]:
    """Validate catalog fields, pins, family mapping, and required ordering."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("Google release catalog must be a non-empty JSON array")
    seen: set[tuple[str, str, str, str]] = set()
    lts_families: set[tuple[str, str]] = set()
    normalized: list[dict[str, str]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise ValueError(f"row {index}: expected exactly these fields: {', '.join(FIELDS)}")
        if any(not isinstance(row[field], str) for field in FIELDS):
            raise ValueError(f"row {index}: every catalog field must be a string")
        android = row["android"]
        family = row["family"]
        patch = row["patch"]
        branch = row["branch"]
        manifest = row["manifest"]
        manifest_commit = row["manifest_commit"]
        revision = row["revision"]
        if family not in FAMILIES_BY_ANDROID.get(android, set()):
            raise ValueError(f"row {index}: unsupported Android/family pair {android}/{family}")
        if patch != "lts" and not MONTH_RE.fullmatch(patch):
            raise ValueError(f"row {index}: invalid release month {patch!r}")
        if not re.fullmatch(r"\d+", row["sub"]):
            raise ValueError(f"row {index}: sub must be the numeric kernel sublevel")
        if branch:
            match = COMMON_BRANCH_RE.fullmatch(branch)
            if not match or match.group(1) != android or match.group(2) != family or match.group(3) != patch:
                raise ValueError(f"row {index}: branch does not match release identity: {branch}")
        if not SHA_RE.fullmatch(row["commit"]):
            raise ValueError(f"row {index}: invalid common commit {row['commit']!r}")
        expected_manifest = f"common-{android}-{family}-{patch}"
        if manifest:
            if manifest != expected_manifest or not SHA_RE.fullmatch(manifest_commit):
                raise ValueError(f"row {index}: invalid manifest name or commit")
        elif manifest_commit:
            raise ValueError(f"row {index}: manifest commit exists without a manifest")
        if android == "android12":
            if revision and not re.fullmatch(r"r\d+", revision):
                raise ValueError(f"row {index}: invalid Android 12 revision {revision!r}")
        elif revision:
            raise ValueError(f"row {index}: only Android 12 / 5.10 has workflow revisions")
        if patch == "lts":
            lts_families.add((android, family))
        identity = (android, family, patch, branch)
        if identity in seen:
            raise ValueError(f"row {index}: duplicate release identity {identity}")
        seen.add(identity)
        normalized.append(row)

    expected_families = set(TARGETS)
    if lts_families != expected_families:
        missing = sorted(expected_families - lts_families)
        extra = sorted(lts_families - expected_families)
        raise ValueError(f"catalog must contain exactly one LTS row per family; missing={missing}, extra={extra}")
    if normalized != sorted(normalized, key=sort_key):
        raise ValueError("catalog rows must sort by Android descending, months descending, then LTS")
    return normalized


def refresh_rows(
    common_heads: dict[str, str] | None = None,
    manifest_heads: dict[str, str] | None = None,
    revision_path: Path = WORKFLOW,
    skipped: list[str] | None = None,
    known_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Build rows from live Gitiles refs and verified superproject pins."""
    if common_heads is None:
        common_heads = ls_remote_heads(COMMON_URL)
    if manifest_heads is None:
        manifest_heads = ls_remote_heads(MANIFEST_URL)
    revisions = workflow_revisions(revision_path)
    known_sublevels = {
        (row.get("android"), row.get("family"), row.get("patch"), row.get("branch"), row.get("commit")): row.get("sub")
        for row in (known_rows or [])
        if isinstance(row, dict)
        and all(isinstance(row.get(field), str) for field in ("android", "family", "patch", "branch", "commit", "sub"))
        and SHA_RE.fullmatch(row.get("commit", ""))
        and re.fullmatch(r"\d+", row.get("sub", ""))
    }

    candidates: list[dict[str, str]] = []
    common_keys: set[tuple[str, str, str]] = set()
    for branch, commit in common_heads.items():
        match = COMMON_BRANCH_RE.fullmatch(branch)
        if not match:
            continue
        android, family, patch = match.groups()
        if family not in FAMILIES_BY_ANDROID.get(android, set()):
            continue
        common_keys.add((android, family, patch))
        manifest, manifest_commit = _manifest_info(manifest_heads, android, family, patch)
        candidates.append(
            {
                "android": android,
                "family": family,
                "patch": patch,
                "sub": "",
                "branch": branch,
                "commit": commit,
                "manifest": manifest,
                "manifest_commit": manifest_commit,
                "revision": revisions.get(patch, "") if android == "android12" else "",
            }
        )

    for manifest_name, manifest_commit in manifest_heads.items():
        match = MANIFEST_BRANCH_RE.fullmatch(manifest_name)
        if not match:
            continue
        android, family, patch = match.groups()
        if family not in FAMILIES_BY_ANDROID.get(android, set()):
            continue
        key = (android, family, patch)
        if key in common_keys:
            continue
        commit = pinned_common_commit(manifest_name, manifest_commit)
        candidates.append(
            {
                "android": android,
                "family": family,
                "patch": patch,
                "sub": "",
                "branch": "",
                "commit": commit,
                "manifest": manifest_name,
                "manifest_commit": manifest_commit,
                "revision": revisions.get(patch, "") if android == "android12" else "",
            }
        )

    if not candidates:
        raise RuntimeError("no Google monthly or LTS release refs found")
    candidates.sort(key=sort_key)
    invalid: list[dict[str, str]] = []
    pending: dict[concurrent.futures.Future[str], dict[str, str]] = {}
    # Gitiles throttles bursts of many tiny Makefile requests, so keep the
    # refresh fan-out low while allowing independent exact pins to overlap.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for row in candidates:
            identity = (row["android"], row["family"], row["patch"], row["branch"], row["commit"])
            cached_sub = known_sublevels.get(identity)
            if cached_sub:
                row["sub"] = cached_sub
            else:
                pending[pool.submit(kernel_sublevel, row["commit"], row["android"], row["family"])] = row
        for future in concurrent.futures.as_completed(pending):
            row = pending[future]
            sub = future.result()
            if not sub:
                invalid.append(row)
                continue
            row["sub"] = sub
    if skipped is not None:
        skipped.extend(
            f"{row['android']}-{row['family']}-{row['patch']} ({row['branch'] or row['manifest']}): "
            f"empty/missing kernel/common source at {row['commit']}"
            for row in sorted(invalid, key=sort_key)
        )
    candidates = [row for row in candidates if row["sub"]]
    return validate_rows(candidates)


def cached_rows(path: Path) -> list[dict[str, str]]:
    """Read usable prior rows as sublevel cache entries for unchanged exact pins."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return value if isinstance(value, list) else []


def write_catalog(rows: list[dict[str, str]], path: Path = DEFAULT_CATALOG) -> None:
    validated = validate_rows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(validated, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def validate_file(path: Path = DEFAULT_CATALOG) -> list[dict[str, str]]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    return validate_rows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    refresh_parser = commands.add_parser("refresh", help="fetch and write current Google source pins")
    refresh_parser.add_argument("--output", type=Path, default=DEFAULT_CATALOG)
    validate_parser = commands.add_parser("validate", help="validate a saved Google release catalog")
    validate_parser.add_argument("--file", type=Path, default=DEFAULT_CATALOG)
    args = parser.parse_args(argv)

    try:
        if args.command == "refresh":
            skipped: list[str] = []
            rows = refresh_rows(skipped=skipped, known_rows=cached_rows(args.output))
            write_catalog(rows, args.output)
            print(f"Refreshed {len(rows)} Google monthly/LTS releases into {args.output}")
            for ref in skipped:
                print(f"Skipped source placeholder: {ref}")
        else:
            rows = validate_file(args.file)
            print(f"Validated {len(rows)} Google monthly/LTS releases in {args.file}")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ET.ParseError) as error:
        print(f"google_releases: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
