#!/usr/bin/env python3
"""Verify the raw ARM64 Image, including its in-band IKCONFIG, before packaging."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zlib

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE.parents[1] / "config/upstream-lock-6.12.38.json").read_text())


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decode_image(data):
    check(data[56:60] == b"ARM\x64", "not an arm64 Image")
    pattern = rb"Linux version (6\.12\.38(?:-[^ \0\n]+)?) \([^\0\n]{1,2048}"
    matches = {m.group(0): m.group(1) for m in re.finditer(pattern, data)}
    check(len(matches) == 1, "expected a single 6.12.38 banner")
    banner, release = matches.popitem()
    marker = b"IKCFG_ST\x1f\x8b\x08"
    check(data.count(marker) == 1, "IKCONFIG missing or ambiguous")
    start = data.index(marker) + 8
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    config = stream.decompress(data[start:], 4 * 1024 * 1024)
    check(stream.eof and stream.unused_data.startswith(b"IKCFG_ED"), "incomplete IKCONFIG")
    return release.decode(), banner.decode(), config.decode()


KMI_REQUIRED = [
    "CONFIG_MODULES=y", "CONFIG_MODVERSIONS=y", "CONFIG_EXTENDED_MODVERSIONS=y",
    "CONFIG_MODULE_SIG=y", "CONFIG_MODULE_SIG_ALL=y", "# CONFIG_MODULE_FORCE_LOAD is not set",
    "CONFIG_ANDROID_KABI_RESERVE=y", "CONFIG_CFI_CLANG=y", "CONFIG_RUST=y",
    "CONFIG_LTO_NONE=y", "CONFIG_RFKILL=m", "CONFIG_BT=m", "CONFIG_NFC=m",
    "# CONFIG_TRIM_UNUSED_KSYMS is not set",
]


def verify_config(config):
    lines = set(config.splitlines())
    required = ["CONFIG_ARM64=y", "CONFIG_ARM64_4K_PAGES=y", "CONFIG_KSU=y", "CONFIG_IKCONFIG=y"]
    if os.getenv("VERIFY_BBR", "true") == "true":
        required += ['CONFIG_DEFAULT_TCP_CONG="bbr3"']
        required += (HERE / "bbr.fragment").read_text().splitlines()
    options = {"SUSFS": ["CONFIG_KSU_SUSFS=y"], "BBG": ["CONFIG_BBG=y", "CONFIG_BPF_LSM=y", "CONFIG_SECURITY_SELINUX=y"],
               "NOMOUNT": ["CONFIG_NOMOUNT=y"],
               "VPNHIDE": ["CONFIG_VPNHIDE=y", "CONFIG_VPNHIDE_FS_HIDING=y"],
               "ZRAM": (HERE / "zram.fragment").read_text().splitlines() +
                       ['CONFIG_ZRAM_DEF_COMP="lz4kd"']}
    for key, values in options.items():
        if os.environ["VERIFY_" + key] == "true":
            required += values
    required.extend(KMI_REQUIRED)
    check(not any(key in lines for key in ["CONFIG_TRIM_UNUSED_KSYMS=y", "CONFIG_MODULE_SIG_PROTECT=y",
                                          "CONFIG_MODULE_FORCE_LOAD=y", "CONFIG_CFI_PERMISSIVE=y"]),
          "unexpected KMI export policy, forced loading or permissive CFI")
    check(not re.search(r'^CONFIG_MODULE_SIG_PROTECT_LIST=".+"$', config, re.M),
          "unexpected nonempty protected module names list")
    missing = sorted(set(required) - lines)
    check(not missing, "missing Image options: " + ", ".join(missing))
    if os.environ["VERIFY_BBG"] == "true":
        match = re.search(r'^CONFIG_LSM="([^"]+)"$', config, re.M)
        check(match and {"selinux", "baseband_guard", "bpf"} <= set(match[1].split(",")),
              "CONFIG_LSM must retain SELinux, Baseband Guard and BPF")
        required.append(match[0])
    return required


def verify(root, out):
    workspace = root.parent
    common = root / "common"
    image = (root / "bazel-bin/common/kernel_aarch64/Image").read_bytes()
    release, banner, config = decode_image(image)
    print(banner, flush=True)
    check(release.startswith("6.12.38-android16-5-") and release.endswith("-4k"), "unexpected KMI or page size")
    check(b"GKI radio KMI: " in image, "radio KMI adapter missing from Image")
    profile = json.loads((out / "kmi-profile.json").read_text())
    for name, expected in profile["loader_sha256"].items():
        check(digest((common / "kernel/module" / name).read_bytes()) == expected, f"loader drift: {name}")
    check(profile["loader_sha256"]["signing.c"] == profile["stock_signing_sha256"],
          "stock signing code changed")
    required = verify_config(config)
    sources = {
        "kernel": common, "manifest": root / ".repo/manifests", "bakasu": root / "KernelSU",
        "susfs": workspace / "susfs4ksu", "nomount": workspace / "locked/nomount",
        "vpnhide": workspace / "locked/vpnhide", "bbg": root / "Baseband-guard",
        "sukisu_patches": workspace / "SukiSU_patch", "kernel_patches": workspace / "kernel_patches",
        "action_build": workspace / "Action-Build",
    }
    observed = {}
    for name, repo in sources.items():
        if name == "bbg" and os.environ["VERIFY_BBG"] != "true":
            continue
        rev = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
        check(rev == LOCK[name]["commit"], f"wrong {name} commit {rev}")
        observed[name] = rev
    check(digest((workspace / "locked/tcp_bbr3.c").read_bytes()) == LOCK["bbr3"]["sha256"],
          "unrecognized Google TCP source")
    version = ".".join(re.search(rf"^{name} = (\d+)$", (common / "Makefile").read_text(), re.M)[1]
                       for name in ("VERSION", "PATCHLEVEL", "SUBLEVEL"))
    check(version == LOCK["kernel"]["version"], "kernel Makefile mismatch")
    status = json.loads((out / "patch-status.json").read_text())
    check(status["stage"] == "post-compile" and status["reject_count"] == 0, "unresolved patch rejects")
    check(json.loads((workspace / "config/upstream-lock.json").read_text()) == LOCK, "lock drift")
    if os.environ["VERIFY_NOMOUNT"] == "true":
        for name in ("nomount.c", "nomount.h", "Kconfig", "Makefile"):
            check((common / "fs/nomount" / name).read_bytes() ==
                  (sources["nomount"] / "kernel/src" / name).read_bytes(), f"NoMount drift in {name}")
    result = {"source_version": version, "source_commit": observed["kernel"],
              "workflow_commit": os.getenv("GITHUB_SHA"), "run_id": os.getenv("GITHUB_RUN_ID"),
              "image_sha256": digest(image), "config_sha256": digest(config.encode()),
              "release": release, "banner": banner, "required_config": required,
              "observed_revisions": observed, "bbr3_source_sha256": LOCK["bbr3"]["sha256"]}
    (out / "kernel.config").write_text(config)
    (out / "upstream-lock.json").write_text(json.dumps(LOCK, indent=2) + "\n")
    (out / "build.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    print(f"Verified {len(required)} options from compiled Image")


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:]))
