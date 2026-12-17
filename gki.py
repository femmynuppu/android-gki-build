"""Orchestrate a stock AOSP GKI build; never patch or install a kernel."""
import argparse
from dataclasses import dataclass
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
DEFAULT_TARGET = "android16-6.12"
KLEAF = "//common:kernel_aarch64_dist"
LEGACY = "common/build.config.gki.aarch64"
DIST = "out/gki-dist"
MIN_FREE_GIB = 80
ARM64_MAGIC = b"ARM\x64"


@dataclass(frozen=True)
class Target:
    key: str
    manifest_commit: str
    legacy: bool = False

    @property
    def branch(self):
        return "common-" + self.key

    @property
    def build_target(self):
        return LEGACY if self.legacy else KLEAF


TARGETS = {
    t.key: t for t in (
        Target("android12-5.10", "d49bde80eee9eaa27ad83e92a36d27cf08dcfa17", True),
        Target("android13-5.15", "85294008d635da40e774c362a9e5d16a1b21e8fd"),
        Target("android14-6.1", "044de8a1852fcf7cba788c633baf538e440f4f82"),
        Target("android15-6.6", "1863b57ae47bf254a3a08d21ba6c8c2ac13ff239"),
        Target(DEFAULT_TARGET, "1e6983be370c1baf010f37ca80f93abb419ebc39"),
    )
}


def commands(target):
    if target.legacy:
        compile_image = [
            "env", "BUILD_CONFIG=" + LEGACY, "DIST_DIR=" + DIST,
            "build/build.sh", "-j4",
        ]
    else:
        compile_image = [
            "tools/bazel", "run", KLEAF, "--jobs=4", "--", "--destdir=" + DIST,
        ]
    return [
        ["repo", "init", "-u", MANIFEST, "-b", target.manifest_commit,
         "--manifest-upstream-branch", "refs/heads/" + target.branch],
        ["repo", "sync", "--no-manifest-update", "--current-branch",
         "--fail-fast", "-j4"],
        ["repo", "manifest", "-r", "-o", "resolved.xml"],
        compile_image,
    ]


def preflight(root):
    host = (platform.system(), platform.machine())
    missing = [name for name in ("repo", "git") if not shutil.which(name)]
    free_bytes = shutil.disk_usage(root).free
    problems = []
    if host != ("Linux", "x86_64"):
        problems.append("Use a dedicated x86-64 Linux build host.")
    if missing:
        problems.append("Required commands unavailable: " + ", ".join(missing))
    if free_bytes < MIN_FREE_GIB * 2**30:
        problems.append(f"Reserve at least {MIN_FREE_GIB} GiB on the work volume.")
    summary = f"Host: {' '.join(host)}. Free space: {free_bytes / 2**30:.1f} GiB."
    if problems:
        raise RuntimeError(summary + "\n" + "\n".join(problems))
    return summary


def output_parent(output):
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new output path: {output}")
    parent = output.parent.resolve(strict=True)
    if not parent.is_dir():
        raise NotADirectoryError(f"Output parent is not a directory: {parent}")
    if not os.access(parent, os.W_OK | os.X_OK):
        raise PermissionError(f"Cannot write to output parent: {parent}")
    return parent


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


def collect(tree, stage, target):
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
    record = {"manifest_url": MANIFEST, "manifest_commit": target.manifest_commit,
              "manifest_branch": target.branch, "common_commit": revision,
              "target": target.build_target, "architecture": "arm64"}
    (stage / "build.json").write_text(json.dumps(record, indent=2) + "\n")
    names = ("Image", "resolved.xml", "build.json")
    (stage / "SHA256SUMS").write_text(
        "".join(f"{digest(stage / name)}  {name}\n" for name in names))


def build(output, target):
    parent = output_parent(output)
    preflight(parent)
    with tempfile.TemporaryDirectory(prefix="aosp-gki-", dir=parent) as temp:
        tree = Path(temp) / "src"
        tree.mkdir()
        init, sync, snapshot, compile_image = commands(target)
        for args in (init, sync, snapshot, compile_image):
            subprocess.run(args, cwd=tree, check=True, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            if args == init:
                actual = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=tree / ".repo/manifests",
                    text=True).strip()
                if actual != target.manifest_commit:
                    raise ValueError("AOSP manifest revision mismatch.")
            if args == snapshot:
                common_revision(tree / "resolved.xml")
        stage = Path(temp) / "bundle"
        collect(tree, stage, target)
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Refusing to replace: {output}")
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "check", "build"))
    parser.add_argument("--target", choices=TARGETS, default=DEFAULT_TARGET)
    parser.add_argument("--output", type=Path, default=Path("gki-output"))
    opts = parser.parse_args()
    target = TARGETS[opts.target]
    if opts.command == "plan":
        for args in commands(target):
            print(" ".join(args))
        return
    output = opts.output.absolute()
    if opts.command == "check":
        try:
            print(preflight(output_parent(output)))
        except (OSError, RuntimeError) as exc:
            parser.exit(1, f"Build preflight failed: {exc}\n")
        print("Preflight passed; no source was downloaded or built.")
        return
    build(output, target)


if __name__ == "__main__":
    main()
