#!/usr/bin/env python3
"""Start one Android GKI build on GitHub Actions, or retrieve an existing run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import zipfile

PROFILE = "manual-6.12.38.yml"
CUSTOM = "kernel-custom.yml"
REPOSITORY = r"[\w.-]+/[\w.-]+"


def run(*args, data=None):
    return subprocess.run(args, input=data, capture_output=True, text=True, check=True).stdout.strip()


def origin():
    try:
        remote = run("git", "remote", "get-url", "origin")
    except (OSError, subprocess.CalledProcessError):
        return ""
    match = re.fullmatch(r"(?:https://(?:[^/@]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])"
                         f"({REPOSITORY})", remote.rstrip("/"), re.ASCII)
    return match[1].removesuffix(".git") if match else ""


def inputs(path):
    obj = json.loads(path.read_text(encoding="utf-8"))
    required = {"android_version", "kernel_version", "sub_level", "os_patch_level"}
    if not isinstance(obj, dict) or not required <= obj.keys():
        raise ValueError("Custom JSON needs " + ", ".join(sorted(required)))
    if not all(isinstance(v, (str, bool, int)) for v in obj.values()):
        raise ValueError("Use strings, integers or booleans in the custom JSON.")
    # gh workflow run --json expects a map of string values.
    return json.dumps({key: str(v).lower() if isinstance(v, bool) else str(v) for key, v in obj.items()})


def dispatch(repo, ref, payload, dry_run, target=None, plan=False):
    workflow = CUSTOM if payload else PROFILE
    cmd = ["gh", "workflow", "run", workflow, "--repo", repo, "--ref", ref]
    if payload:
        cmd.append("--json")
    if not payload:
        cmd.extend(["-f", f"target={target or 'android16-6.12.38'}", "-f", "mode=plan" if plan else "mode=build"])
    if dry_run:
        print(shlex.join(cmd))
        if payload:
            print(payload)
        return None
    print(f"Starting {workflow} on {repo} at {ref}", flush=True)
    output = run(*cmd, data=payload)
    # Never select the most recent run. Someone else may have started one.
    match = re.search(rf"https://github\.com/{re.escape(repo)}/actions/runs/([0-9]+)", output, re.I)
    if match:
        return int(match[1])
    print("Dispatch accepted. This gh version did not return a run URL.")
    print(f"https://github.com/{repo}/actions/workflows/{workflow}")
    return None


def download(repo, run_id, base):
    """Preserve the original artifact ZIPs, including the actual AnyKernel installer."""
    path = f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100"
    pages = json.loads(run("gh", "api", "--paginate", "--slurp", path))
    artifacts = [item for page in pages for item in page["artifacts"] if not item["expired"]]
    if not artifacts:
        raise ValueError("No unexpired artifacts found. Check the run status and retention date.")
    folder = base / f"run-{run_id}"
    folder.mkdir(parents=True, exist_ok=True)
    for item in artifacts:
        name = item["name"]
        if not re.fullmatch(r"[\w .()+-]+", name) or name in {".", ".."}:
            raise ValueError("Unexpected artifact name. Use the run page to inspect this artifact.")
        output = folder / (name + ".zip")
        expected = (item.get("digest") or "").removeprefix("sha256:")
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError(f"No GitHub SHA-256 digest for {name}.")
        if output.is_symlink():
            raise ValueError(f"Refusing a symbolic link at {output}.")
        if output.exists():
            if sha256(output) == expected:
                print(f"Already verified {output}")
                continue
            raise ValueError(f"Existing file has another digest. Choose a different directory for {output}.")
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            tmp = Path(temp) / "artifact.zip"
            with tmp.open("wb") as stream:
                subprocess.run(["gh", "api", f"repos/{repo}/actions/artifacts/{int(item['id'])}/zip"],
                               stdout=stream, check=True)
            if sha256(tmp) != expected:
                raise ValueError(f"GitHub SHA-256 mismatch for {name}.")
            with zipfile.ZipFile(tmp) as archive:
                if archive.testzip():
                    raise ValueError(f"ZIP integrity check failed for {name}.")
            os.link(tmp, output)
        print(f"Verified {output}  SHA-256 {expected}", flush=True)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", metavar="OWNER/REPO", help="GitHub repository, defaults to this clone's origin")
    parser.add_argument("--ref", default="main", help="branch or tag for dispatch (default main)")
    parser.add_argument("--inputs", type=Path, metavar="FILE", help="use kernel-custom.yml with this JSON file")
    options = json.loads(Path(__file__).resolve().parents[1].joinpath("config/build-targets.json").read_text())
    parser.add_argument("--target", choices=[row["target"] for row in options] + ["all"],
                        help="choose one preset or all five (default android16-6.12.38)")
    parser.add_argument("--plan", action="store_true", help="run the remote input checks without compiling")
    parser.add_argument("--watch", action="store_true", help="wait for this exact run and return its exit status")
    parser.add_argument("--download", type=Path, metavar="DIR", help="wait and save verified ZIPs under DIR/run-ID")
    parser.add_argument("--run-id", type=int, help="resume a run without starting another build")
    parser.add_argument("--dry-run", action="store_true", help="show dispatch command without contacting GitHub")
    args = parser.parse_args(argv)
    if (args.target or args.plan) and (args.inputs or args.run_id is not None):
        parser.error("--target and --plan are for new preset runs only.")
    if args.plan and args.download:
        parser.error("A plan has no ZIPs to download. Use --watch to follow the check.")
    repo = args.repo or origin()
    if not re.fullmatch(REPOSITORY, repo, re.ASCII) or any(s.startswith(("-", ".")) for s in repo.split("/")):
        parser.error("Run in a GitHub clone or specify --repo OWNER/REPO, usually your fork.")
    if args.run_id is not None and (args.run_id <= 0 or args.dry_run or args.inputs):
        parser.error("--run-id needs a positive number and cannot be combined with --inputs or --dry-run.")
    if not args.ref.strip() or args.ref.startswith("-"):
        parser.error("Expected a branch or tag for --ref.")
    payload = inputs(args.inputs) if args.inputs else None
    run_id = args.run_id or dispatch(repo, args.ref, payload, args.dry_run, args.target, args.plan)
    if args.dry_run:
        return 0
    if run_id is None:
        if args.watch or args.download:
            raise ValueError("Do not dispatch again. Use --run-id ID to continue with the run shown on GitHub.")
        return 0
    print(f"https://github.com/{repo}/actions/runs/{run_id}", flush=True)
    if not (args.watch or args.download):
        return 0
    status = subprocess.run(["gh", "run", "watch", str(run_id), "--repo", repo,
                             "--exit-status", "--interval", "15"]).returncode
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
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        sys.exit(f"Build helper failed. {error}")
    except KeyboardInterrupt:
        sys.exit("Stopped watching. Any dispatched GitHub run continues.")
