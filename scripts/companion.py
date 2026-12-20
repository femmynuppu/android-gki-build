"""Fetch an optional release companion from a named successful upstream push."""
import argparse
import io
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode
import zipfile

from verify_packages import api, archive, expect, sha

SOURCES = {
    "manager": ("Baka-SU/BakaSU", "build-manager.yml", r"Manager-release"),
    "module": ("sidex15/susfs4ksu-module", "build.yml", r"release-[0-9a-zA-Z._+-]+"),
}


def select(kind):
    repo, workflow, pattern = SOURCES[kind]
    root = "repos/" + repo
    branch = json.loads(api(root))["default_branch"]
    query = urlencode(dict(branch=branch, status="success", event="push", per_page=1))
    recent = json.loads(api(f"{root}/actions/workflows/{workflow}/runs?{query}"))["workflow_runs"]
    expect(recent, "No successful upstream push on the default branch")
    run = recent[0]
    expect(run["event"] == "push" and run["head_branch"] == branch and run["conclusion"] == "success"
           and run["head_repository"]["full_name"].lower() == repo.lower(), "Unexpected upstream run")
    run_id = int(run["id"])
    rows = json.loads(api(f"{root}/actions/runs/{run_id}/artifacts?per_page=100"))
    expect(rows["total_count"] == len(rows["artifacts"]), "Incomplete list of upstream artifacts")
    candidates = [item for item in rows["artifacts"] if not item["expired"] and re.fullmatch(pattern, item["name"])]
    expect(len(candidates) == 1, "Expected a single available upstream release artifact")
    item = candidates[0]
    expect(re.fullmatch("[0-9a-f]{40}", run["head_sha"]) and item["workflow_run"]["head_sha"] == run["head_sha"],
           "Upstream revision mismatch")
    return repo, run_id, run["head_sha"], item


def prepare(kind, data, meta):
    with archive(meta, data) as package:
        if kind == "manager":
            # The upstream release archive also contains other ABIs. Never
            # substitute a debug, Wear OS, mapping or intermediate APK.
            matches = [name for name in package.namelist()
                       if re.fullmatch(r"BakaSU_[\w.+-]+_[0-9]+-arm64-v8a-release\.apk", name, re.ASCII)
                       and "-wear-" not in name.lower()]
            expect(len(matches) == 1, "Expected one mobile ARM64 release APK")
            filename = matches[0]
            payload = package.read(filename)
            with zipfile.ZipFile(io.BytesIO(payload)) as apk:
                expect("AndroidManifest.xml" in apk.namelist() and
                       any(n.startswith("lib/arm64-v8a/") for n in apk.namelist()), "Wrong manager APK architecture")
            version = filename.rsplit("_", 1)[1].split("-")[0]
            return filename, version, payload
        if "module.prop" not in package.namelist():
            # Older upstream uploads wrap a module ZIP in the artifact ZIP.
            inner = [name for name in package.namelist() if re.fullmatch(r"[\w.+-]+\.zip", name)]
            expect(len(inner) == 1, "No unambiguous module ZIP")
            data = package.read(inner[0])
        with zipfile.ZipFile(io.BytesIO(data)) as module:
            expect(module.namelist().count("module.prop") == 1, "Missing SUSFS module properties")
            expect(module.getinfo("module.prop").file_size <= 65536, "Oversized module properties")
            props = dict(line.split("=", 1) for line in module.read("module.prop").decode().splitlines() if "=" in line)
            expect(props.get("id") == "susfs4ksu", "Wrong SUSFS module ID")
            version = props["version"]
            expect(re.fullmatch(r"[a-zA-Z0-9.+_-]{1,80}", version), "Unexpected SUSFS module version")
            return "ksu_module_susfs.zip", version, data


def fetch(kind):
    repo, run_id, revision, item = select(kind)
    expect(0 < item["size_in_bytes"] <= 256 * 1024 * 1024, "Invalid upstream artifact size")
    data = api(f"repos/{repo}/actions/artifacts/{int(item['id'])}/zip")
    name, version, payload = prepare(kind, data, item)
    folder = Path("companions") / kind
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / name).open("xb") as out:
        out.write(payload)
    link = f"https://github.com/{repo}/actions/runs/{run_id}"
    print(f"Verified {name} from {link} at {revision}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"version={version}", file=out)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
        print(f"### {name}\n", file=out)
        print(f"[Upstream run {run_id}]({link}) · [Source {revision[:10]}](https://github.com/{repo}/commit/{revision})\n", file=out)
        print(f"Version \x60{version}\x60 · Upstream artifact \x60{item['name']}\x60\n", file=out)
        print(f"- Archive SHA-256 \x60{sha(data)}\x60\n- File SHA-256 \x60{sha(payload)}\x60\n", file=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=SOURCES)
    args = parser.parse_args()
    try:
        fetch(args.kind)
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"Could not verify the optional {args.kind}: {exc}") from exc
