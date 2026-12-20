"""Verify original GitHub artifact ZIPs on a clean runner without executing their contents."""
import argparse
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile
import zlib

from gki_plan import ROOT, read, select

LIMIT = 256 * 1024 * 1024
RADIO = ROOT / "build-helpers/6.12.38/boot/radio-modules.json"


def expect(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def api(path):
    # A just-completed matrix may have uploaded the last ZIP seconds ago.
    for wait in (0, 3, 8):
        time.sleep(wait)
        try:
            return subprocess.check_output(["gh", "api", path], timeout=90)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if wait == 8:
                raise


def archive(meta, data):
    expect(len(data) == meta["size_in_bytes"] <= LIMIT, "Unexpected ZIP size")
    expect(meta["digest"] == "sha256:" + sha(data), "GitHub ZIP digest mismatch")
    file = zipfile.ZipFile(io.BytesIO(data))
    names = file.namelist()
    expect(names and len(names) == len(set(names)), "Empty ZIP or repeated entries")
    expect(all(not name.startswith("/") and ".." not in name.split("/") and "\\" not in name
               for name in names), "Unsafe ZIP member name")
    expect(sum(entry.file_size for entry in file.infolist()) <= LIMIT, "Expanded ZIP is too large")
    expect(file.testzip() is None, "Damaged ZIP member")
    return file


def choose_report(rows, target, attempt):
    suffix = "-KMI-Bypass" if target["full"] else ""
    prefix = "Specifications-" + target["target"] + "-" + target["patch"] + suffix + "-attempt-"
    # A rerun of only the final job legitimately reuses earlier successful uploads.
    matches = [(int(item["name"][len(prefix):]), item) for item in rows
               if item["name"].startswith(prefix) and item["name"][len(prefix):].isdigit()]
    expect(matches, "Missing specifications. Inspect the build job.")
    latest = max(n for n, item in matches)
    selected = [item for n, item in matches if n == latest]
    expect(0 < latest <= attempt and len(selected) == 1, "Ambiguous build attempt")
    return str(latest), selected[0]


def check_profile(details, evidence, config, image_id):
    checks = details["checks"]
    for step in ("kmi_check", "radio_check", "boot_check"):
        expect(details["steps"].get(step) == "success", f"Missing check for {step}")
    expected = [Path(m["file"]).stem for m in json.loads(RADIO.read_text())["modules"]]
    log = evidence.read("radio-qemu.log").decode().splitlines()
    boot = evidence.read("qemu.log").decode().splitlines()
    for lines in (boot, log):
        expect("Image SHA-256 " + image_id in lines, "QEMU tested a different Image")
    loaded = [line.removeprefix("GKI-RADIO LOADED ") for line in log if line.startswith("GKI-RADIO LOADED ")]
    expect(loaded == checks["radio_loaded"] == expected, "Reference modules differ or loaded out of order")
    expect(checks["radio_result"] == "true" and "GKI-RADIO FINISH success=true" in log, "Radio test failed")
    for test in ("HCI", "NFC", "WIFI"):
        expect(f"GKI-RADIO TEST {test} OK" in log, f"Missing {test} guest test")
    expect(checks["feature_result"] == "true" and "GKI-CHECK FINISH success=true" in boot, "Boot test failed")
    expect(checks["patch_rejects"] == checks["crc_differences"] == 0, "Patch rejects or symbol differences")
    expect(len({row[0] for row in checks["codec_roundtrips"]}) >= 10, "Missing ZRAM round trips")
    lock = read("config/upstream-lock-6.12.38.json")
    expect(json.loads(evidence.read("upstream-lock.json")) == lock, "Source lock drift")
    for key, value in lock.items():
        if isinstance(value, dict):
            expect(details["sources"][key]["commit"] == value["commit"], f"Revision mismatch for {key}")
    expect(details["image"]["page_kib"] == 4 and details["image"]["kmi"] == "android16-5",
           "Unexpected page size or KMI")
    expect({"CONFIG_ARM64_4K_PAGES=y", 'CONFIG_DEFAULT_TCP_CONG="bbr3"', "CONFIG_KSU_SUSFS=y",
            "CONFIG_BBG=y"} <= set(config.decode().splitlines()), "Missing profile options")


def check_package(details, spec, installer, evidence, target):
    required = {"Image", "anykernel.sh", "META-INF/com/google/android/update-binary", "tools/ak3-core.sh"}
    expect(required <= set(installer.namelist()), "AnyKernel3 installer files missing from the ZIP root")
    expect(not any(name.endswith((".rej", ".pem", ".zip")) for name in installer.namelist()),
           "Unexpected patch reject, key or nested ZIP")
    expect(installer.read("anykernel.sh") == (ROOT / "build-helpers/anykernel.sh").read_bytes(),
           "Installer script differs from the selected revision")
    image = installer.read("Image")
    info = details["image"]
    image_id = sha(image)
    expect(image[56:60] == b"ARM\x64" and info["arm64"] is True, "Invalid ARM64 Image header")
    expect(image_id == info["image_sha256"] and len(image) == info["bytes"], "Image digest or size differs")
    version = target["family"] + "." + target["sub"]
    expect(info["source_version"] == version and info["release"].startswith(version + "-")
           and ("Linux version " + info["release"] + " ").encode() in image, "Wrong kernel release")
    report = spec.read("BUILD-SPECIFICATIONS.md")
    expect(image_id.encode() in report and info["release"].encode() in report, "Markdown and JSON disagree")
    config = spec.read("kernel.config")
    expect(config and sha(config) == info["config_sha256"], "Configuration digest differs")
    start = image.find(b"IKCFG_ST\x1f\x8b\x08")
    if start != -1:
        decoder = zlib.decompressobj(31)
        blob = decoder.decompress(image[start + 8:], len(config) + 1)
        expect(blob == config and decoder.eof and decoder.unused_data.startswith(b"IKCFG_ED"),
               "Embedded kernel configuration differs")
    elif target["full"] or info["configuration_source"] == "Image IKCONFIG":
        raise ValueError("Embedded kernel configuration is missing")
    if evidence:
        result = json.loads(evidence.read("build.json"))
        expect(result["image_sha256"] == image_id and evidence.read("kernel.config") == config,
               "BuildEvidence and installer disagree")
        expect(result["required_config"] and set(result["required_config"]) <= set(config.decode().splitlines()),
               "Missing compiled options")
    if target["full"]:
        check_profile(details, evidence, config, image_id)
    return image_id


def verify(rows, target, repo, run_id, commit, attempt, download):
    sequence, meta = choose_report(rows, target, attempt)
    spec = archive(meta, download(meta))
    details = json.loads(spec.read("build-specifications.json"))
    run = details["run"]
    expect(details["schema_version"] == 1 and run["build_status"] == "success", "Build did not succeed")
    expect((run["repository"], run["run_id"], run["sha"], run["run_attempt"]) ==
           (repo, run_id, commit, sequence), "Wrong repository, run, commit or attempt")
    inputs = details["inputs"]
    expect((inputs["android_version"], inputs["kernel_version"], inputs["sub_level"], inputs["os_patch_level"],
            inputs["revision"]) == (target["android"], target["family"], target["sub"], target["patch"],
                                    target["revision"]), "Wrong target in the specifications")
    expect(inputs["ksu_variant"] == "BakaSU" and inputs["enable_susfs"] is True, "Unexpected build options")
    for flag in ("use_zram", "use_bbg", "add_nomount", "add_vpnhide"):
        expect(inputs[flag] is target["full"], f"Preset mismatch for {flag}")
    result = {"Specifications": meta}
    files = {}
    for kind in ("AnyKernel3", "BuildEvidence"):
        if kind == "BuildEvidence" and not (target["full"] or target["family"].startswith("5.")):
            continue
        ref = details["artifacts"][kind]
        choices = [item for item in rows if str(item["id"]) == str(ref["id"])]
        expect(len(choices) == 1, f"{kind} belongs to another run or has expired")
        item = choices[0]
        expect(item["name"].endswith("-" + kind) and item["digest"] == "sha256:" + ref["sha256"],
               f"{kind} digest or name differs from the report")
        files[kind] = archive(item, download(item))
        result[kind] = item
    image_id = check_package(details, spec, files["AnyKernel3"], files.get("BuildEvidence"), target)
    return result, image_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    targets = select(args.target)
    repo, run_id = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    commit, attempt = os.environ["GITHUB_SHA"], int(os.environ["GITHUB_RUN_ATTEMPT"])
    api_root = f"repos/{repo}/actions"
    run_url = f"https://github.com/{repo}/actions/runs/{run_id}"
    lines = ["## Download checks", "", "Only verified ZIPs have download links in this table.",
             "Sign in to GitHub to download them. Keep the AnyKernel3 ZIP intact.", ""]
    failed = False

    def download(item):
        expect(not item["expired"] and 0 < item["size_in_bytes"] <= LIMIT, "Expired or oversized artifact")
        return api(f"{api_root}/artifacts/{int(item['id'])}/zip")

    rows = []
    for page in range(1, 101):
        items = json.loads(api(f"{api_root}/runs/{run_id}/artifacts?per_page=100&page={page}"))["artifacts"]
        rows.extend(items)
        if len(items) < 100:
            break

    for target in targets:
        lines += ["### " + target["target"], ""]
        try:
            files, image_id = verify(rows, target, repo, run_id, commit, attempt, download)
        except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError, zipfile.BadZipFile,
                zlib.error) as error:
            failed = True
            message = html.escape((str(error) or type(error).__name__).splitlines()[0][:220])
            lines += [f"**Verification failed.** {message}", "Review the build log and specifications before using this package.", ""]
            print(f"::error::{target['target']} failed verification. See the job summary.")
            continue
        lines += ["| Download | Size | SHA-256 of ZIP |", "|---|---:|---|"]
        for title, meta in files.items():
            link = f"{run_url}/artifacts/{int(meta['id'])}"
            lines.append(f"| [{title}]({link}) | {meta['size_in_bytes']/1048576:.2f} MiB | "
                         f"<code>{meta['digest'][7:]}</code> |")
        lines += ["", f"ARM64 Image SHA-256 <code>{image_id}</code>", ""]
        if target["full"]:
            lines += ["QEMU checked two-way Wi-Fi traffic, the virtual Bluetooth controller, the NFC device "
                      "query and ZRAM compression. Physical radio hardware remains untested.", ""]
    summary = "\n".join(lines)
    print(summary)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as output:
        print(summary, file=output)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
