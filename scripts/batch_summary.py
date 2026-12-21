#!/usr/bin/env python3
"""Aggregate downloaded per-target Android GKI build specifications."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlparse


FIELDS = ("android", "family", "sub", "patch", "revision", "target", "code", "full")
TARGET_FIELDS = ("android", "family", "sub", "patch", "revision")
INPUT_FIELDS = {
    "android": "android_version",
    "family": "kernel_version",
    "sub": "sub_level",
    "patch": "os_patch_level",
    "revision": "revision",
}
ANDROID_FAMILIES = {
    "android12": {"5.10"},
    "android13": {"5.10", "5.15"},
    "android14": {"5.15", "6.1"},
    "android15": {"6.6"},
    "android16": {"6.12"},
}
MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])\Z")
SHA = re.compile(r"[0-9a-fA-F]{40}\Z")
HEX256 = re.compile(r"[0-9a-f]{64}\Z")


def load_matrix(path: str | Path) -> list[dict[str, object]]:
    """Load and check the stable include matrix contract."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("include"), list) or not raw["include"]:
        raise ValueError("target matrix must be an object with a non-empty include array")

    rows: list[dict[str, object]] = []
    seen: set[tuple[str, ...]] = set()
    for number, item in enumerate(raw["include"], 1):
        if not isinstance(item, dict):
            raise ValueError(f"matrix target {number} must be an object")
        missing = [key for key in FIELDS if key not in item]
        if missing:
            raise ValueError(f"matrix target {number} is missing: {', '.join(missing)}")
        if any(not isinstance(item[key], str) for key in FIELDS[:-1]) or not isinstance(item["full"], bool):
            raise ValueError(f"matrix target {number} must use strings except for its boolean full flag")

        row = {key: item[key] for key in FIELDS}
        if (any(not row[key] for key in ("android", "family", "sub", "patch", "target", "code"))
                or any(any(ch in row[key] for ch in "\r\n\0") for key in FIELDS[:-1])):
            raise ValueError(f"matrix target {number} contains an empty or unsafe string field")
        android, family = row["android"], row["family"]
        sub, patch, revision = row["sub"], row["patch"], row["revision"]
        if family not in ANDROID_FAMILIES.get(android, set()):
            raise ValueError(f"matrix target {number} has an invalid Android/family pair")
        if not re.fullmatch(r"[0-9]+", sub) or int(sub) < 1:
            raise ValueError(f"matrix target {number} has an invalid sublevel")
        if patch != "lts" and not MONTH.fullmatch(patch):
            raise ValueError(f"matrix target {number} has an invalid source patch")
        if row["target"] != f"{android}-{family}.{sub}" or row["code"] != f"{android}-{family}@{patch}":
            raise ValueError(f"matrix target {number} has inconsistent target or code fields")
        expected_full = (android, family, sub, patch) == ("android16", "6.12", "38", "2025-09")
        if row["full"] is not expected_full:
            raise ValueError(f"matrix target {number} has an inconsistent full-profile flag")
        key = tuple(row[field] for field in TARGET_FIELDS)
        if key in seen:
            raise ValueError(f"duplicate matrix target {row['target']} at {patch}")
        seen.add(key)
        rows.append(row)
    return rows


def report_tuple(report: dict[str, object]) -> tuple[str, ...] | None:
    inputs = report.get("inputs")
    if not isinstance(inputs, dict):
        return None
    values = tuple(inputs.get(INPUT_FIELDS[field]) for field in TARGET_FIELDS)
    if any(not isinstance(value, str) for value in values):
        return None
    return values


def matrix_tuple(row: dict[str, object]) -> tuple[str, ...]:
    return tuple(row[field] for field in TARGET_FIELDS)


def run_attempt(report: dict[str, object]) -> int | None:
    run = report.get("run")
    value = run.get("run_attempt") if isinstance(run, dict) else None
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value):
        return int(value)
    return None


def clean_text(value: object, limit: int = 500) -> str:
    if value is None:
        return "N/A"
    text = " ".join(str(value).split())
    if not text:
        return "N/A"
    return html.escape(text[:limit], quote=False).replace("|", "&#124;").replace("`", "&#96;")


def code(value: object) -> str:
    return "<code>" + clean_text(value, 2048) + "</code>"


def valid_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and not any(ch in value for ch in "\r\n<> ")


def artifact_links(report: dict[str, object]) -> dict[str, dict[str, object]]:
    """Keep the original per-build artifact URLs and digests from build-report."""
    raw = report.get("artifacts")
    if not isinstance(raw, dict):
        return {}
    links: dict[str, dict[str, object]] = {}
    for name, item in raw.items():
        if not isinstance(name, str) or not isinstance(item, dict) or not valid_url(item.get("url")):
            continue
        digest = item.get("sha256")
        links[name] = {
            "url": item["url"],
            "id": str(item["id"]) if item.get("id") is not None else None,
            "sha256": digest if isinstance(digest, str) and HEX256.fullmatch(digest) else None,
        }
    return links


def validate_report(
    report: dict[str, object], row: dict[str, object], artifact_dir: str,
    expected_run_id: str | None = None, expected_sha: str | None = None,
) -> list[str]:
    errors: list[str] = []
    if report.get("schema_version") != 1:
        errors.append("unsupported or missing specifications schema version")
    if report_tuple(report) != matrix_tuple(row):
        errors.append("report input tuple does not match the matrix target")

    expected_dir = f"Specifications-{row['target']}-{row['patch']}"
    if row["full"]:
        expected_dir += "-KMI-Bypass"
    attempt = run_attempt(report)
    if attempt is None:
        errors.append("report has no valid run attempt")
    else:
        expected_dir += f"-attempt-{attempt}"
    if artifact_dir != expected_dir:
        errors.append("Specifications artifact directory does not match its target and attempt")

    run = report.get("run")
    if not isinstance(run, dict):
        errors.append("report has no run identity")
        run = {}
    run_id = run.get("run_id")
    revision = run.get("sha")
    repository = run.get("repository")
    if not isinstance(run_id, str) or not re.fullmatch(r"[1-9][0-9]*", run_id):
        errors.append("report has an invalid GitHub Actions run ID")
    if not isinstance(revision, str) or not SHA.fullmatch(revision):
        errors.append("report has an invalid workflow commit SHA")
    if not isinstance(repository, str) or not re.fullmatch(r"[^/\s]+/[^/\s]+", repository):
        errors.append("report has an invalid repository")
    if expected_run_id and run_id != expected_run_id:
        errors.append("report belongs to a different GitHub Actions run")
    if expected_sha and (not isinstance(revision, str) or revision.lower() != expected_sha.lower()):
        errors.append("report belongs to a different workflow commit")
    run_url = run.get("url")
    if not valid_url(run_url) or not isinstance(repository, str) or not isinstance(run_id, str):
        errors.append("report has no valid downloadable Actions run URL")
    elif not urlparse(run_url).path.rstrip("/").endswith(f"/{repository}/actions/runs/{run_id}"):
        errors.append("Actions run URL does not match the report run identity")

    status = run.get("build_status")
    if status not in ("success", "failure", "cancelled"):
        errors.append("report has an unknown build status")
    if status == "success":
        image = report.get("image")
        if not isinstance(image, dict):
            errors.append("successful build report has no image metadata")
        else:
            expected_version = f"{row['family']}.{row['sub']}"
            release = image.get("release")
            banner = image.get("banner")
            if image.get("arm64") is not True:
                errors.append("successful build does not have a verified ARM64 Image header")
            if image.get("source_version") != expected_version:
                errors.append("compiled kernel source version does not match the matrix target")
            if not isinstance(release, str) or not release.startswith(expected_version + "-"):
                errors.append("compiled kernel release header does not match the matrix target")
            if not isinstance(banner, str) or not banner.startswith("Linux version ") or release not in banner:
                errors.append("Linux version banner is missing or inconsistent")
            image_sha = image.get("image_sha256")
            if not isinstance(image_sha, str) or not HEX256.fullmatch(image_sha):
                errors.append("successful build has no valid Image SHA-256")
            size = image.get("bytes")
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                errors.append("successful build has no valid Image size")
    return errors


def feature_summary(report: dict[str, object] | None) -> tuple[str, dict[str, object]]:
    if not report or not isinstance(report.get("features"), list):
        return "N/A", {}
    enabled = []
    flags: dict[str, object] = {}
    for item in report["features"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        requested = item.get("requested")
        flags[item["name"]] = {"requested": requested, "result": item.get("state")}
        if requested is True or requested == "on":
            enabled.append(item["name"])
    return ", ".join(enabled) if enabled else "none", flags


def select_reports(rows: list[dict[str, object]], reports_dir: Path) -> tuple[dict[tuple[str, ...], list[dict[str, object]]], list[str]]:
    targets = {matrix_tuple(row): row for row in rows}
    groups: dict[tuple[str, ...], list[dict[str, object]]] = {key: [] for key in targets}
    scan_errors: list[str] = []
    paths = sorted(reports_dir.rglob("Specifications-*/build-specifications.json")) if reports_dir.is_dir() else []
    for path in paths:
        try:
            raw_bytes = path.read_bytes()
            report = json.loads(raw_bytes)
        except (OSError, json.JSONDecodeError) as error:
            scan_errors.append(f"Could not read {path}: {error}")
            continue
        if not isinstance(report, dict):
            scan_errors.append(f"Specifications report is not a JSON object: {path}")
            continue
        key = report_tuple(report)
        if key not in targets:
            scan_errors.append(f"Specifications report did not match a matrix target: {path}")
            continue
        attempt = run_attempt(report)
        groups[key].append({
            "path": path,
            "report": report,
            "bytes": raw_bytes,
            "attempt": attempt if attempt is not None else 0,
            "directory": path.parent.name,
        })
    return groups, scan_errors


def build_index(
    rows: list[dict[str, object]], reports_dir: Path,
    expected_run_id: str | None = None, expected_sha: str | None = None,
) -> dict[str, object]:
    groups, scan_errors = select_reports(rows, reports_dir)
    chosen: list[dict[str, object]] = []
    identities: list[tuple[str, str, str, tuple[str, ...]]] = []

    for row in rows:
        key = matrix_tuple(row)
        candidates = sorted(groups[key], key=lambda item: (item["attempt"], str(item["path"])))
        report = None
        path = None
        errors: list[str] = []
        history: list[dict[str, object]] = []
        if not candidates:
            result = "Missing"
            status = "missing"
            errors.append("no matching Specifications report was downloaded")
        else:
            latest_attempt = candidates[-1]["attempt"]
            latest = [candidate for candidate in candidates if candidate["attempt"] == latest_attempt]
            # Identical duplicate downloads are harmless; conflicting files at
            # the same retry number are ambiguous and must not be guessed at.
            unique: dict[bytes, dict[str, object]] = {}
            for candidate in latest:
                unique.setdefault(candidate["bytes"], candidate)
            selected = next(iter(unique.values()))
            path = selected["path"]
            report = selected["report"]
            status = report.get("run", {}).get("build_status") if isinstance(report.get("run"), dict) else None
            for candidate in candidates:
                candidate_report = candidate["report"]
                candidate_run = candidate_report.get("run", {})
                candidate_status = candidate_run.get("build_status") if isinstance(candidate_run, dict) else None
                history.append({
                    "attempt": candidate["attempt"],
                    "status": candidate_status or "invalid",
                    "report": str(candidate["path"].relative_to(reports_dir)),
                })
            if len(unique) > 1:
                errors.append(f"multiple different specifications files exist for retry {latest_attempt}")
            else:
                errors.extend(validate_report(report, row, selected["directory"], expected_run_id, expected_sha))
            if isinstance(status, str):
                run = report.get("run", {})
                repository = run.get("repository", "")
                run_id = run.get("run_id", "")
                workflow_sha = run.get("sha", "")
                if isinstance(repository, str) and isinstance(run_id, str) and isinstance(workflow_sha, str):
                    identities.append((repository, run_id, workflow_sha, key))
            result = {"success": "Succeeded", "failure": "Failed", "cancelled": "Cancelled"}.get(status, "Invalid")
            if errors:
                result = "Invalid"
            elif result == "Invalid":
                errors.append("unknown build status")

        links = artifact_links(report) if report else {}
        features, flag_details = feature_summary(report)
        image = report.get("image", {}) if report else {}
        config = report.get("config", {}) if report else {}
        if not isinstance(config, dict):
            config = {}
        run = report.get("run", {}) if report else {}
        steps = report.get("steps", {}) if report else {}
        failed_steps = [name for name, outcome in steps.items()
                        if outcome in ("failure", "cancelled")] if isinstance(steps, dict) else []
        entry = {
            "matrix": row,
            "result": result,
            "build_status": status,
            "attempt": run_attempt(report) if report else None,
            "attempts": history,
            "run": ({key: run.get(key) for key in ("repository", "run_id", "sha", "run_number", "url")}
                    if report is not None and isinstance(run, dict) else {}),
            "image": {
                "release": image.get("release"),
                "arm64": image.get("arm64"),
                "sha256": image.get("image_sha256"),
                "bytes": image.get("bytes"),
            } if isinstance(image, dict) else {},
            "features": flag_details,
            "defaults": {
                "tcp": str(config.get("DEFAULT_TCP_CONG") or "").strip('"') or None,
                "zram": str(config.get("ZRAM_DEF_COMP") or "").strip('"') or None,
                "page_kib": image.get("page_kib") if isinstance(image, dict) else None,
            },
            "enabled_features": features,
            "build_flags": image.get("flags") if isinstance(image, dict) else None,
            "steps": steps if isinstance(steps, dict) else {},
            "failed_steps": failed_steps,
            "artifacts": links,
            "report": str(path.relative_to(reports_dir)) if path else None,
            "errors": errors,
        }
        chosen.append(entry)

    # Without workflow environment variables, still require every selected
    # report to describe one coherent Actions run and commit.
    if identities:
        baseline_repo, baseline_id, baseline_sha, _ = identities[0]
        for entry in chosen:
            identity = entry["run"]
            if not identity:
                continue
            mismatch = []
            if identity.get("repository") != baseline_repo or identity.get("run_id") != baseline_id:
                mismatch.append("target reports do not share one GitHub Actions run ID")
            if str(identity.get("sha", "")).lower() != baseline_sha.lower():
                mismatch.append("target reports do not share one workflow commit SHA")
            if mismatch:
                entry["errors"].extend(mismatch)
                entry["result"] = "Invalid"

    failed = any(item["result"] not in ("Succeeded",) for item in chosen) or bool(scan_errors)
    run_identity = next((entry["run"] for entry in chosen if entry["run"]), {})
    successes = sum(item["result"] == "Succeeded" for item in chosen)
    return {
        "schema_version": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "run": run_identity,
        "expected_run_id": expected_run_id,
        "expected_sha": expected_sha,
        "counts": {"total": len(chosen), "succeeded": successes, "failed_or_invalid": sum(
            item["result"] in ("Failed", "Cancelled", "Invalid") for item in chosen),
            "missing": sum(item["result"] == "Missing" for item in chosen)},
        "failed": failed,
        "scan_errors": scan_errors,
        "targets": chosen,
    }


def render(index: dict[str, object]) -> str:
    counts = index["counts"]
    lines = ["# Android GKI build results", "",
             f"**{counts['succeeded']} of {counts['total']} targets succeeded.** "
             f"{counts['failed_or_invalid']} failed or returned invalid results. "
             f"{counts['missing']} reports are missing.", ""]
    run = index.get("run", {})
    if isinstance(run, dict) and run.get("url"):
        lines.extend([f"[Open run {clean_text(run.get('run_id'))}]({run['url']})", ""])
    lines += ["## Packages", "",
              "| Android and Linux | Google source | Result | Attempt | Files |",
              "|---|---|---|---:|---|"]
    for item in index["targets"]:
        row = item["matrix"]
        downloads = []
        for name, artifact in item["artifacts"].items():
            if item["result"] == "Succeeded" or name == "Rejects":
                downloads.append(f"[{clean_text(name)}]({artifact['url']})")
        lines.append("| " + " | ".join((
            code(row["target"]), code(row["patch"]), clean_text(item["result"]),
            clean_text(item["attempt"]), " · ".join(downloads) or "See job log",
        )) + " |")

    lines += ["", "## Compiled features", "",
              "Each entry comes from the final configuration. Check the individual specifications "
              "for the requested switches, source revisions, compiler settings and test results.", ""]
    columns = ("SUSFS", "NoMount", "VPNHide", "ZRAM", "BBR", "Baseband Guard")
    lines += ["| Source | SUSFS | NoMount | VPNHide | ZRAM | BBR | BBG |", "|---|---|---|---|---|---|---|"]
    for item in index["targets"]:
        values = [item["features"].get(name, {}).get("result") for name in columns]
        lines.append("| " + code(item["matrix"]["code"]) + " | " + " | ".join(clean_text(x) for x in values) + " |")
    lines += ["", "## Kernel defaults", "", "A compiled feature may be available without being the default.",
              "", "| Source | TCP | ZRAM | Page size | QEMU radio tests |", "|---|---|---|---|---|"]
    for item in index["targets"]:
        conf = item["defaults"]
        size = conf.get("page_kib")
        lines.append("| " + " | ".join((code(item["matrix"]["code"]), code(conf.get("tcp")),
                     code(conf.get("zram")), (str(size) + " KiB" if size else "N/A"),
                     clean_text(item["steps"].get("radio_check", "Not run")))) + " |")

    issues = []
    retry = []
    for item in index["targets"]:
        label = item["matrix"]["code"]
        if item["result"] != "Succeeded":
            retry.append(label)
        for error in item["errors"]:
            issues.append(f"{label} - {error}")
        if item["result"] in ("Failed", "Cancelled"):
            detail = ", ".join(item.get("failed_steps", [])) or "Check the job log"
            issues.append(f"{label} - {item['result']}. {detail}")
    issues.extend(index["scan_errors"])
    if issues:
        lines.extend(["", "## Jobs to inspect", ""])
        lines.extend("- " + clean_text(issue) for issue in issues)
    if retry:
        lines.extend(["", "Copy these source codes into **Exact sources** to retry only affected targets.", "",
                      "```text", ",".join(retry), "```"])
    lines += ["", "The JSON index includes full build flags, image hashes and links to the original artifacts.", ""]
    return "\n".join(lines)


def write_outputs(index: dict[str, object], out_dir: str | Path, step_summary: str | None = None) -> str:
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    markdown = render(index)
    (output / "SUMMARY.md").write_text(markdown, encoding="utf-8")
    (output / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary_path = step_summary or os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as summary:
            summary.write(markdown)
            summary.write("\n")
    return markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-matrix", required=True, metavar="PATH_JSON")
    parser.add_argument("--reports", required=True, metavar="DIR")
    parser.add_argument("--out", required=True, metavar="DIR")
    args = parser.parse_args(argv)
    try:
        rows = load_matrix(args.target_matrix)
        report_dir = Path(args.reports)
        index = build_index(rows, report_dir, os.getenv("GITHUB_RUN_ID"), os.getenv("GITHUB_SHA"))
        write_outputs(index, args.out)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"batch_summary.py: error: {error}", file=sys.stderr)
        return 2
    print(f"Wrote {len(index['targets'])} target results to {Path(args.out) / 'SUMMARY.md'}")
    if index["failed"]:
        print("One or more matrix targets failed, were missing, or had invalid specifications.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
