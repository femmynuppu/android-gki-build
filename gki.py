"""Orchestrate a stock AOSP GKI build; never patch or install a kernel."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

MANIFEST = "https://android.googlesource.com/kernel/manifest"
BRANCH = "common-android16-6.12"
REVISION = "1e6983be370c1baf010f37ca80f93abb419ebc39"
TARGET = "//common:kernel_aarch64_dist"
DIST = "out/gki-dist"
MIN_FREE_GIB = 80
ARM64_MAGIC = b"ARM\x64"


def commands():
    return [
        ["repo", "init", "-u", MANIFEST, "-b", REVISION,
         "--manifest-upstream-branch", "refs/heads/" + BRANCH],
        ["repo", "sync", "--no-manifest-update", "--current-branch",
         "--fail-fast", "-j4"],
        ["repo", "manifest", "-r", "-o", "resolved.xml"],
        ["tools/bazel", "run", TARGET, "--jobs=4", "--", "--destdir=" + DIST],
    ]


def preflight(root):
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise RuntimeError("Use a dedicated x86-64 Linux build host.")
    for name in ("repo", "git"):
        if not shutil.which(name):
            raise RuntimeError(f"Required command unavailable: {name}")
    if shutil.disk_usage(root).free < MIN_FREE_GIB * 2**30:
        raise RuntimeError(f"Reserve at least {MIN_FREE_GIB} GiB on the work volume.")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def common_revision(xml):
    projects = ET.parse(xml).getroot().findall("project")
    for project in projects:
        if not re.fullmatch("[0-9a-f]{40}", project.get("revision", "")):
            raise ValueError("Unresolved checkout in source manifest.")
    matches = [p for p in projects if p.get("path") == "common"
               and p.get("name") == "kernel/common"]
    if len(matches) != 1:
        raise ValueError("Expected one AOSP kernel/common checkout.")
    return matches[0].get("revision")


def collect(tree, stage):
    image = tree / DIST / "Image"
    manifest = tree / "resolved.xml"
    for path in (image, manifest):
        if not path.is_file() or path.is_symlink() or tree not in path.resolve().parents:
            raise ValueError(f"Missing or invalid output: {path.name}")
    with image.open("rb") as src:
        header = src.read(64)
    if len(header) != 64 or header[56:60] != ARM64_MAGIC:
        raise ValueError("Expected an uncompressed ARM64 Linux Image header.")
    revision = common_revision(manifest)
    stage.mkdir()
    shutil.copyfile(image, stage / "Image")
    shutil.copyfile(manifest, stage / "resolved.xml")
    record = {"manifest_url": MANIFEST, "manifest_commit": REVISION,
              "manifest_branch": BRANCH, "common_commit": revision,
              "target": TARGET, "architecture": "arm64"}
    (stage / "build.json").write_text(json.dumps(record, indent=2) + "\n")
    names = ("Image", "resolved.xml", "build.json")
    (stage / "SHA256SUMS").write_text(
        "".join(f"{digest(stage / name)}  {name}\n" for name in names))


def build(output):
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new output path: {output}")
    parent = output.parent.resolve(strict=True)
    preflight(parent)
    with tempfile.TemporaryDirectory(prefix="aosp-gki-", dir=parent) as temp:
        tree = Path(temp) / "src"
        tree.mkdir()
        init, sync, snapshot, compile_image = commands()
        for args in (init, sync, snapshot, compile_image):
            subprocess.run(args, cwd=tree, check=True, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            if args == init:
                actual = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=tree / ".repo/manifests",
                    text=True).strip()
                if actual != REVISION:
                    raise ValueError("AOSP manifest revision mismatch.")
            if args == snapshot:
                common_revision(tree / "resolved.xml")
        stage = Path(temp) / "bundle"
        collect(tree, stage)
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Refusing to replace: {output}")
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "build"))
    parser.add_argument("--output", type=Path, default=Path("gki-output"))
    opts = parser.parse_args()
    if opts.command == "plan":
        for args in commands():
            print(" ".join(args))
    else:
        build(opts.output.absolute())


if __name__ == "__main__":
    main()
