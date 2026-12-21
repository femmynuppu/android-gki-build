#!/usr/bin/env python3
"""Dispatch and monitor Android GKI catalog builds on GitHub Actions."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import batch_plan


WORKFLOW = "build-catalog.yml"
REPOSITORY = r"[\w.-]+/[\w.-]+"
DEFAULT_FEATURES = ",".join(batch_plan.FEATURES)
RUN_URL = re.compile(
    r"https://github\.com/([^/\s]+)/([^/\s]+)/actions/runs/([0-9]+)(?=$|[/\s?#),])",
    re.IGNORECASE,
)


def _load_build_manual():
    """Load helpers from the hyphenated existing manual-build script."""
    path = SCRIPT_DIR / "build-manual.py"
    spec = importlib.util.spec_from_file_location("_android_gki_build_manual", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load build helpers from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


build_manual = _load_build_manual()


def run(*args: str) -> str:
    """Run a GitHub CLI command through the shared manual-build helper."""
    return build_manual.run(*args)


def origin() -> str:
    return build_manual.origin()


def download(repo: str, run_id: int, base: Path) -> None:
    """Save digest-checked artifacts using the existing manual-build helper."""
    build_manual.download(repo, run_id, base)


def validate_repo(repo: str) -> str:
    if (not re.fullmatch(REPOSITORY, repo, re.ASCII)
            or any(part.startswith(("-", ".")) for part in repo.split("/"))):
        raise ValueError("Expected a GitHub repository in OWNER/REPO form")
    return repo


def validate_ref(ref: str) -> str:
    if not ref or ref != ref.strip() or ref.startswith("-") or any(ch in ref for ch in "\r\n\0"):
        raise ValueError("Expected a branch or tag for --ref")
    return ref


def validate_selection(
    family: str,
    release: str,
    selection: str | None,
    features: str,
) -> tuple[list[dict[str, object]], dict[str, bool]]:
    """Resolve all inputs locally so invalid requests never reach GitHub."""
    catalog = batch_plan.read_releases()
    rows = batch_plan.select_releases(catalog, family, release, selection)
    feature_map = batch_plan.parse_features(features)
    return rows, feature_map


def dispatch(
    repo: str,
    ref: str,
    family: str,
    release: str,
    selection: str | None,
    mode: str,
    features: dict[str, bool],
    dry_run: bool = False,
) -> int | None:
    """Dispatch the catalog workflow and accept only a run URL for this repo."""
    cmd = ["gh", "workflow", "run", WORKFLOW, "--repo", repo, "--ref", ref]
    values = [
        ("family", family),
        ("release", release),
        ("selection", selection or ""),
        ("mode", mode),
        *((feature, "true" if features[feature] else "false") for feature in batch_plan.FEATURES),
    ]
    for name, value in values:
        cmd.extend(["-f", f"{name}={value}"])

    if dry_run:
        print(shlex.join(cmd))
        return None

    print(f"Starting {WORKFLOW} on {repo} at {ref}", flush=True)
    output = run(*cmd)
    links = RUN_URL.findall(output)
    if links:
        if any(f"{owner}/{name}".casefold() != repo.casefold() for owner, name, _ in links):
            raise ValueError("GitHub returned a run URL for a different repository")
        exact = {int(run_id) for _, _, run_id in links}
        if len(exact) != 1:
            raise ValueError("GitHub returned multiple run IDs; resume the intended run with --run-id")
        run_id = exact.pop()
        if run_id <= 0:
            raise ValueError("GitHub returned an invalid run ID")
        return run_id

    print("Dispatch accepted. This gh version did not return a run URL.")
    print(f"https://github.com/{repo}/actions/workflows/{WORKFLOW}")
    return None


def verify_run(repo: str, run_id: int) -> None:
    """Ensure a resumed run belongs to this repository and this workflow."""
    raw = run("gh", "api", f"repos/{repo}/actions/runs/{run_id}")
    try:
        details = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError("GitHub did not return valid run details") from error
    if not isinstance(details, dict) or details.get("id") != run_id:
        raise ValueError(f"GitHub did not return the requested run ID {run_id}")
    repository = details.get("repository")
    actual_repo = repository.get("full_name") if isinstance(repository, dict) else None
    if not isinstance(actual_repo, str) or actual_repo.casefold() != repo.casefold():
        raise ValueError(f"Run {run_id} does not belong to repository {repo}")
    path = details.get("path")
    workflow_path = path.split("@", 1)[0] if isinstance(path, str) else ""
    if workflow_path.casefold() != f".github/workflows/{WORKFLOW}".casefold():
        raise ValueError(f"Run {run_id} is not from {WORKFLOW}")


def watch(repo: str, run_id: int) -> int:
    """Wait for one exact run and return gh's exit status."""
    return subprocess.run(
        ["gh", "run", "watch", str(run_id), "--repo", repo, "--exit-status", "--interval", "15"],
        check=False,
    ).returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", choices=("all", *batch_plan.FAMILIES), default="all")
    parser.add_argument(
        "--release", default="latest", metavar="RELEASE",
        help="all, latest, lts, YYYY-MM, or a full kernel version such as 6.12.38",
    )
    parser.add_argument("--selection", help="comma-separated exact release codes, e.g. android16-6.12@2025-09")
    parser.add_argument(
        "--features", default=DEFAULT_FEATURES,
        help="comma-separated feature names, or 'none' (default: all six features)",
    )
    parser.add_argument("--plan", action="store_true", help="run the remote plan checks without compiling")
    parser.add_argument("--watch", action="store_true", help="wait for this exact run and return its exit status")
    parser.add_argument("--download", type=Path, metavar="DIR", help="wait and save verified ZIPs under DIR/run-ID")
    parser.add_argument("--run-id", type=int, help="resume an existing build-catalog workflow run")
    parser.add_argument("--dry-run", action="store_true", help="show the dispatch command without contacting GitHub")
    parser.add_argument("--repo", metavar="OWNER/REPO", help="GitHub repository, defaults to this clone's origin")
    parser.add_argument("--ref", default="main", help="branch or tag for dispatch (default main)")
    args = parser.parse_args(argv)

    try:
        repo = validate_repo(args.repo if args.repo is not None else origin())
        ref = validate_ref(args.ref)
        if args.run_id is not None:
            if args.run_id <= 0:
                parser.error("--run-id must be a positive number")
            if args.dry_run:
                parser.error("--run-id cannot be combined with --dry-run")
            if args.plan or args.family != "all" or args.release != "latest" or args.selection is not None:
                parser.error("Selectors and --plan apply to new runs, not --run-id")
            if args.features != DEFAULT_FEATURES:
                parser.error("--features applies to new runs, not --run-id")
            run_id = args.run_id
            verify_run(repo, run_id)
        else:
            if args.dry_run and (args.watch or args.download):
                parser.error("--dry-run cannot be combined with --watch or --download")
            if args.plan and args.download:
                parser.error("A plan has no ZIPs to download")
            _, features = validate_selection(args.family, args.release, args.selection, args.features)
            mode = "plan" if args.plan else "build"
            run_id = dispatch(repo, ref, args.family, args.release, args.selection, mode, features, args.dry_run)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))

    if args.dry_run:
        return 0
    if run_id is None:
        if args.watch or args.download:
            raise ValueError("Do not dispatch again. Use --run-id ID to continue with the run shown on GitHub.")
        return 0

    print(f"https://github.com/{repo}/actions/runs/{run_id}", flush=True)
    if not (args.watch or args.download):
        return 0
    status = watch(repo, run_id)
    if args.download:
        download(repo, run_id, args.download)
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr.strip(), file=sys.stderr)
        sys.exit(error.returncode)
    except (OSError, ValueError) as error:
        sys.exit(f"Build helper failed. {error}")
    except KeyboardInterrupt:
        sys.exit("Stopped watching. Any dispatched GitHub run continues.")
