"""Select Android GKI releases and emit a GitHub Actions build matrix."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "google-releases.json"
ANDROID_FAMILIES = {
    "android12": {"5.10"},
    "android13": {"5.10", "5.15"},
    "android14": {"5.15", "6.1"},
    "android15": {"6.6"},
    "android16": {"6.12"},
}
FAMILIES = ("5.10", "5.15", "6.1", "6.6", "6.12")
FEATURES = ("susfs", "nomount", "vpnhide", "zram", "bbr", "bbg")
MONTH_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])\Z")
VERSION_RE = re.compile(r"(?:(android1[2-6])-)?(5\.10|5\.15|6\.1|6\.6|6\.12)\.([0-9]+)\Z")
REQUIRED_FIELDS = (
    "android", "family", "patch", "sub", "branch", "commit", "manifest",
    "manifest_commit", "revision",
)


def read_releases(path: str | Path = DEFAULT_CONFIG) -> list[dict[str, str]]:
    """Load and validate the release catalog's stable string-valued schema."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("The Google release catalog must be a non-empty JSON array")

    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError(f"Release entry {index + 1} must be an object")
        missing = [name for name in REQUIRED_FIELDS if name not in entry]
        if missing:
            raise ValueError(f"Release entry {index + 1} is missing: {', '.join(missing)}")
        if any(not isinstance(entry[name], str) for name in REQUIRED_FIELDS):
            raise ValueError(f"Release entry {index + 1} fields must all be strings")

        row = {name: entry[name] for name in REQUIRED_FIELDS}
        android, family, patch, sub = (row[name] for name in ("android", "family", "patch", "sub"))
        if family not in ANDROID_FAMILIES.get(android, set()):
            raise ValueError(f"Release entry {index + 1} has an invalid Android/family pair")
        if not re.fullmatch(r"[0-9]+", sub) or int(sub) <= 0:
            raise ValueError(f"Release entry {index + 1} must have a numeric kernel sublevel")
        if patch != "lts" and not MONTH_RE.fullmatch(patch):
            raise ValueError(f"Release entry {index + 1} has an invalid source month")
        if not re.fullmatch(r"[0-9a-fA-F]{40}", row["commit"]):
            raise ValueError(f"Release entry {index + 1} has an invalid kernel commit")
        if not re.fullmatch(r"[0-9a-fA-F]{40}", row["manifest_commit"]):
            raise ValueError(f"Release entry {index + 1} has an invalid manifest commit")

        key = (android, family, patch)
        if key in seen:
            raise ValueError(f"Duplicate release entry for {android}-{family}@{patch}")
        seen.add(key)
        rows.append(row)

    return rows


def _release_sort_key(
    row: dict[str, str], newest_by_pair: dict[tuple[str, str], str]
) -> tuple[int, int, int, int, int]:
    """Prioritize newest monthly sources, then LTS, then older months."""
    patch = row["patch"]
    pair = (row["android"], row["family"])
    rank = 1 if patch == "lts" else 0 if patch == newest_by_pair[pair] else 2
    month = 0 if patch == "lts" else -int(patch.replace("-", ""))
    return (
        FAMILIES.index(row["family"]),
        int(row["android"].removeprefix("android")),
        rank,
        month,
        int(row["sub"]),
    )


def _to_matrix_row(row: dict[str, str]) -> dict[str, object]:
    target = f"{row['android']}-{row['family']}.{row['sub']}"
    code = f"{row['android']}-{row['family']}@{row['patch']}"
    full = (
        row["android"] == "android16"
        and row["family"] == "6.12"
        and row["sub"] == "38"
        and row["patch"] == "2025-09"
    )
    return {
        "android": row["android"],
        "family": row["family"],
        "sub": row["sub"],
        "patch": row["patch"],
        "revision": row["revision"],
        "target": target,
        "full": full,
        "code": code,
    }


def _choose_full_version(rows: list[dict[str, str]], version: str, family: str) -> list[dict[str, str]]:
    match = VERSION_RE.fullmatch(version)
    if not match:
        raise ValueError("Release must be all, latest, lts, YYYY-MM, or a full kernel version")
    android, version_family, sub = match.groups()
    if family != "all" and family != version_family:
        raise ValueError(f"Version {version} does not belong to family {family}")
    if android and version_family not in ANDROID_FAMILIES.get(android, set()):
        raise ValueError(f"Version {version} has an invalid Android/family pair")
    matches = [
        row for row in rows
        if row["family"] == version_family
        and row["sub"] == sub
        and (android is None or row["android"] == android)
    ]
    if not matches:
        raise ValueError(f"No catalog release matches kernel version {version}")

    # The same kernel sublevel can be published in consecutive monthly source
    # branches. A version-only selector resolves to the newest matching branch.
    newest_patch = max((r["patch"] for r in matches if r["patch"] != "lts"), default=None)
    if newest_patch is not None:
        matches = [r for r in matches if r["patch"] == newest_patch]
    return matches


def select_releases(
    catalog: Iterable[dict[str, str]],
    family: str = "all",
    release: str = "latest",
    selection: str | None = None,
) -> list[dict[str, object]]:
    """Resolve CLI selectors to matrix rows; explicit retry selections win."""
    all_rows = list(catalog)
    if family != "all" and family not in FAMILIES:
        raise ValueError("Family must be all, 5.10, 5.15, 6.1, 6.6, or 6.12")
    if not all_rows:
        raise ValueError("The Google release catalog has no releases")

    if selection is not None:
        selected: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in selection.split(","):
            item = item.strip()
            if not item:
                raise ValueError("Selection entries cannot be empty")
            if item in seen:
                raise ValueError(f"Duplicate retry selection: {item}")
            seen.add(item)
            match = re.fullmatch(r"(android1[2-6])-(5\.10|5\.15|6\.1|6\.6|6\.12)@(lts|[0-9]{4}-(?:0[1-9]|1[0-2]))", item)
            if not match:
                raise ValueError(f"Invalid retry selection: {item}")
            android, selected_family, patch = match.groups()
            if selected_family not in ANDROID_FAMILIES.get(android, set()):
                raise ValueError(f"Invalid Android/family pair in retry selection: {item}")
            row = next((r for r in all_rows if (r["android"], r["family"], r["patch"]) == (android, selected_family, patch)), None)
            if row is None:
                raise ValueError(f"Retry selection is not present in the release catalog: {item}")
            selected.append(row)
    else:
        candidates = [row for row in all_rows if family == "all" or row["family"] == family]
        if release == "all":
            selected = candidates
        elif release == "latest":
            monthly = [r for r in candidates if r["patch"] != "lts"]
            newest_by_family: dict[tuple[str, str], str] = {}
            for row in monthly:
                key = (row["android"], row["family"])
                newest_by_family[key] = max(newest_by_family.get(key, ""), row["patch"])
            selected = [r for r in monthly if r["patch"] == newest_by_family[(r["android"], r["family"])]]
        elif release == "lts":
            selected = [row for row in candidates if row["patch"] == "lts"]
        elif MONTH_RE.fullmatch(release):
            selected = [row for row in candidates if row["patch"] == release]
        else:
            selected = _choose_full_version(candidates, release, family)

    if not selected:
        raise ValueError(f"No releases match family={family}, release={release}")
    if selection is None:
        newest_by_pair: dict[tuple[str, str], str] = {}
        for row in all_rows:
            if row["patch"] == "lts":
                continue
            pair = (row["android"], row["family"])
            newest_by_pair[pair] = max(newest_by_pair.get(pair, ""), row["patch"])
        selected = sorted(selected, key=lambda row: _release_sort_key(row, newest_by_pair))
    return [_to_matrix_row(row) for row in selected]


def parse_features(value: str) -> dict[str, bool]:
    """Return a complete feature map, rejecting typos and repeated flags."""
    if value.strip().lower() == "none":
        enabled: set[str] = set()
    else:
        tokens = [item.strip().lower() for item in value.split(",")]
        if any(not token for token in tokens):
            raise ValueError("Feature lists cannot contain empty values; use 'none' for no features")
        unknown = sorted(set(tokens) - set(FEATURES))
        if unknown:
            raise ValueError(f"Unknown feature(s): {', '.join(unknown)}")
        if len(set(tokens)) != len(tokens):
            raise ValueError("Feature lists cannot contain duplicates")
        enabled = set(tokens)
    return {feature: feature in enabled for feature in FEATURES}


def describe(rows: list[dict[str, object]], mode: str, features: dict[str, bool]) -> str:
    lines = ["## Android GKI batch plan", ""]
    if mode == "plan":
        lines.append("Preview only. The selected builds will not download or compile kernel sources.")
    else:
        lines.append("Each selected release will be built and packaged by the workflow.")
    lines += ["", "| Target | Source release | Revision | Code | Additional QEMU tests |", "|---|---|---|---|---|"]
    for row in rows:
        lines.append(
            f"| {row['target']} | {row['patch']} | {row['revision'] or 'default'} | "
            f"`{row['code']}` | {'yes' if row['full'] else 'no'} |"
        )
    enabled = ", ".join(feature for feature, value in features.items() if value) or "none"
    lines += ["", f"Enabled features: {enabled}.", "", f"Selected releases: {len(rows)}.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=("all", *FAMILIES), default="all")
    parser.add_argument("--release", default="latest", metavar="RELEASE",
                        help="all, latest, lts, YYYY-MM, or a full kernel version such as 6.12.38")
    parser.add_argument("--mode", choices=("plan", "build"), default="plan")
    parser.add_argument("--selection", help="comma-separated exact release codes for a retry")
    parser.add_argument("--features", default="none",
                        help="comma-separated feature names, or 'none' (default: none)")
    args = parser.parse_args(argv)
    try:
        catalog = read_releases()
        rows = select_releases(catalog, args.family, args.release, args.selection)
        features = parse_features(args.features)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"batch_plan.py: error: {error}", file=sys.stderr)
        return 2

    matrix = json.dumps({"include": rows}, separators=(",", ":"))
    summary = describe(rows, args.mode, features)
    print(summary)

    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"matrix={matrix}", file=out)
            for feature, enabled in features.items():
                print(f"{feature}={'true' if enabled else 'false'}", file=out)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            print(summary, file=out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
