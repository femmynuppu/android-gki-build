#!/usr/bin/env python3
"""Render a self-contained English build report from this job's outputs only."""

import datetime as dt
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import zlib


FEATURES = [
    ("KernelSU", "ksu_variant", "KSU"),
    ("SUSFS", "enable_susfs", "KSU_SUSFS"),
    ("NoMount", "add_nomount", "NOMOUNT"),
    ("VPNHide", "add_vpnhide", "VPNHIDE"),
    ("VPNHide filesystem support", None, "VPNHIDE_FS_HIDING"),
    ("Baseband Guard", "use_bbg", "BBG"),
    ("ZRAM", "use_zram", "ZRAM"),
    ("ZRAM writeback", None, "ZRAM_WRITEBACK"),
    ("ZRAM recompression", None, "ZRAM_MULTI_COMP"),
    ("ZSMALLOC", None, "ZSMALLOC"),
    ("BBR", "use_bbr", "TCP_CONG_BBR"),
    ("BBRv3", None, "TCP_CONG_BBR3"),
    ("Fair queueing", None, "NET_SCH_FQ"),
    ("Re-Kernel", "use_rekernel", "REKERNEL"),
    ("KernelPatch modules", "use_kpm", "KPM"),
    ("ZeroMount", "add_zeromount", "ZEROMOUNT"),
    ("Droidspaces slot / IPC namespaces", "droidspaces", "IPC_NS"),
    ("NTSync", "droidspaces_ntsync", "NTSYNC"),
    ("OnePlus 8E patch", "supp_op", None),
    ("Extra SELinux hooks", "add_selinux_evasion", None),
    ("Ghostlock mitigations", "add_ghostlock", None),
]
PATCH_STEPS = {"supp_op": "oneplus", "add_selinux_evasion": "selinux_patch", "add_ghostlock": "ghostlock"}
COMPONENTS = {
    "kernel": "Android Common Kernel", "manifest": "Android manifest", "bakasu": "BakaSU",
    "susfs": "SUSFS", "nomount": "NoMount", "vpnhide": "VPNHide", "bbg": "Baseband Guard",
    "bbr3": "Google BBRv3", "sukisu_patches": "SukiSU patches", "kernel_patches": "WildKernels patches",
    "action_build": "Action-Build", "anykernel3": "AnyKernel3", "droidspaces": "Droidspaces",
    "rekernel": "Re-Kernel",
}
CHECKS = {
    "sources": "Kernel source sync", "integrate_ksu": "KernelSU integration",
    "precheck": "Pre-build patch check", "compile": "Kernel compilation",
    "postcheck": "Post-build patch check", "legacy_check": "Legacy kernel verification",
    "kmi_check": "KMI profile and configuration", "radio_check": "QEMU radio modules",
    "boot_check": "QEMU features and boot", "package": "AnyKernel3 staging and installer checks",
    "feature_check": "Compare requested features against the compiled configuration",
    "installer": "AnyKernel3 upload", "evidence": "Evidence upload",
}
DETAIL_FLAGS = (
    "ARM64", "ARM64_4K_PAGES", "ARM64_16K_PAGES", "ARM64_64K_PAGES", "ARM64_VA_BITS",
    "HZ", "SMP", "PREEMPT", "LTO_NONE", "LTO_CLANG_THIN", "LTO_CLANG_FULL", "CFI_CLANG",
    "CFI_PERMISSIVE", "RUST", "ANDROID_KABI_RESERVE", "GKI_TASK_STRUCT_VENDOR_SIZE_MAX",
    "KALLSYMS", "IKCONFIG", "MODULES", "MODULE_UNLOAD", "MODVERSIONS", "EXTENDED_MODVERSIONS",
    "BASIC_MODVERSIONS", "MODULE_SIG", "MODULE_SIG_ALL", "MODULE_SIG_FORCE", "MODULE_SIG_PROTECT",
    "MODULE_SIG_PROTECT_LIST", "MODULE_FORCE_LOAD", "TRIM_UNUSED_KSYMS", "UNUSED_KSYMS_WHITELIST",
    "RFKILL", "BT", "NFC", "CFG80211", "MAC80211", "WLAN", "SECURITY_SELINUX", "BPF_LSM",
    "LSM", "BBG", "BBG_BLOCK_BOOT", "BBG_BLOCK_RECOVERY", "DEFAULT_TCP_CONG",
    "ZRAM_DEF_COMP", "ZRAM_MULTI_COMP", "ZRAM_WRITEBACK", "SYSVIPC", "POSIX_MQUEUE", "IPC_NS",
    "TMPFS_XATTR", "TMPFS_POSIX_ACL",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return path.read_text(errors="replace") if path.is_file() else ""


def lookup(text, pattern):
    found = re.search(pattern, text, re.MULTILINE)
    return found[1] if found else None


def git_head(path):
    # Git would otherwise walk up to the workflow repository on partial checkouts.
    if not (path / ".git").exists():
        return None
    try:
        rev = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"],
                                      stderr=subprocess.DEVNULL, timeout=5, text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return rev if re.fullmatch("[a-f0-9]{40}", rev) else None


def embedded_config(image):
    start = image.find(b"IKCFG_ST\x1f\x8b\x08")
    if start < 0:
        return b""
    stream = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        data = stream.decompress(image[start + 8:], 4 * 1024 * 1024)
    except zlib.error:
        return b""
    return data if stream.eof and stream.unused_data.startswith(b"IKCFG_ED") else b""


def config_values(data):
    text = data.decode(errors="replace")
    values = dict(re.findall(r"^CONFIG_([A-Z0-9_]+)=(.*)$", text, re.M))
    values.update({key: "n" for key in re.findall(r"^# CONFIG_([A-Z0-9_]+) is not set$", text, re.M)})
    return values


def collect(workspace, env, steps, inputs, output):
    evidence = workspace / "build-evidence"
    root = Path(env.get("KERNEL_ROOT") or workspace / ".no-kernel-tree")
    alerts = []

    def get(path):
        if not path.is_file():
            return {}
        try:
            return json.loads(path.read_bytes())
        except (ValueError, OSError):
            alerts.append("Could not read " + path.name)
            return {}

    def outcome(step):
        return steps.get(step, {}).get("outcome", "not run")

    info = get(evidence / "build.json")
    kmi = get(evidence / "kmi-profile.json")
    comparison = get(evidence / "kmi-comparison.json")
    patches = get(evidence / "patch-status.json")
    radio = read(evidence / "radio-qemu.log")
    boot = read(evidence / "qemu.log")
    codecs = read(evidence / "zram-test.txt")
    profile = env.get("GKI_61238") == "true"
    android, kernel = inputs["android_version"], inputs["kernel_version"]
    release_branch = f"{android}-{kernel}-{inputs['os_patch_level']}"
    run = {key: env.get("GITHUB_" + key.upper()) for key in
           ("repository", "ref_name", "sha", "run_id", "run_number", "run_attempt", "workflow", "event_name")}
    run["url"] = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{run['repository']}/actions/runs/{run['run_id']}"
    run["build_status"] = env["BUILD_STATUS"]
    run["reported_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    run["started_at"] = env.get("BUILD_STARTED")
    run["runner"] = " / ".join(v for v in [env.get("RUNNER_OS"), env.get("RUNNER_ARCH"),
                                           env.get("ImageOS"), env.get("ImageVersion")] if v)
    outcomes = {key: value.get("outcome", "not run") for key, value in steps.items()}
    run["failed_steps"] = [k for k, v in outcomes.items() if v in ("failure", "cancelled")]
    artifacts = {}
    for key, title in [("installer", "AnyKernel3"), ("evidence", "BuildEvidence"), ("rejects", "Rejects")]:
        fields = steps.get(key, {}).get("outputs", {})
        number = fields.get("artifact-id", "")
        if outcome(key) != "success" or not str(number).isdigit():
            continue
        digest = fields.get("artifact-digest", "").removeprefix("sha256:")
        artifacts[title] = {"url": f"{run['url']}/artifacts/{number}", "id": number,
                            "sha256": digest if re.fullmatch("[0-9a-f]{64}", digest) else None}

    compiled = outcome("compile") == "success"
    candidates = [workspace / "AnyKernel3/Image", workspace / "Image", workspace / "bootimgs/Image",
                  root / "bazel-bin/common/kernel_aarch64/Image", root / f"out/{android}-{kernel}/dist/Image"]
    image_file = next((f for f in candidates if f.is_file()), None) if compiled else None
    data = image_file.read_bytes() if image_file else b""
    banner_bytes = re.search(rb"Linux version [0-9][^\x00\r\n]{1,2048}", data)
    banner = banner_bytes[0].decode(errors="replace") if banner_bytes else info.get("banner")
    release = lookup(banner or "", r"Linux version (\S+)") or info.get("release")
    common = root / "common"
    parts = [lookup(read(common / "Makefile"), rf"^{key}\s*=\s*(\d+)$")
             for key in ("VERSION", "PATCHLEVEL", "SUBLEVEL")]
    source_version = info.get("source_version") or (".".join(parts) if all(parts) else None)
    config = evidence / "kernel.config"
    stock = (workspace / "config/stock_defconfig").is_file()
    cfg_data = config.read_bytes() if config.is_file() else b""
    config_source = ("Verified kernel.config" if outcome("legacy_check") == "success"
                     else "Image IKCONFIG from BuildEvidence") if cfg_data else None
    if not cfg_data and data and not stock:
        cfg_data = embedded_config(data)
        if cfg_data:
            config_source = "Image IKCONFIG"
    if stock:
        alerts.append("A stock_defconfig override was present. The embedded configuration may differ from the build configuration.")
        if outcome("legacy_check") != "success":
            cfg_data, config_source = b"", None
    if cfg_data:
        (output / "kernel.config").write_bytes(cfg_data)
    cfg = config_values(cfg_data)
    if info.get("image_sha256") and data and info["image_sha256"] != sha(data):
        raise ValueError("Staged Image differs from build.json")
    if info.get("config_sha256") and cfg_data and info["config_sha256"] != sha(cfg_data):
        raise ValueError("kernel.config differs from build.json")
    if compiled and not cfg:
        alerts.append("No reliable final configuration was available. Requested options alone do not verify compiled features.")
    if profile and (inputs.get("version") or inputs.get("build_time") not in (None, "", "n", "N")):
        alerts.append("This profile uses Kleaf source metadata. Custom release and timestamp inputs do not override the kernel banner.")
    required = info.get("required_config", [])
    config_lines = set(cfg_data.decode(errors="replace").splitlines())
    if required and cfg_data and set(required) - config_lines:
        raise ValueError("Required options are absent from the reported configuration")

    # Keep the profile lock, observed git heads and vendored metadata distinct.
    lock_name = "upstream-lock-6.12.38.json" if profile else "upstream-lock.json"
    lock = get(workspace / "config" / lock_name) or get(evidence / "upstream-lock.json")
    paths = {"kernel": common, "manifest": root / ".repo/manifests", "bakasu": root / "KernelSU",
             "susfs": workspace / "susfs4ksu", "bbg": root / "Baseband-guard",
             "nomount": workspace / "locked/nomount", "vpnhide": workspace / "locked/vpnhide",
             "kernel_patches": workspace / "kernel_patches", "sukisu_patches": workspace / "SukiSU_patch",
             "action_build": workspace / "Action-Build", "droidspaces": Path("/tmp/Droidspaces-OSS"),
             "rekernel": Path("/tmp/rekernel")}
    actual = dict(info.get("observed_revisions", {}))
    if info.get("source_commit"):
        actual["kernel"] = info["source_commit"]
    if env.get("AK3_REVISION"):
        actual["anykernel3"] = env["AK3_REVISION"]
    if info.get("bbr3_source_sha256") and info["bbr3_source_sha256"] == lock.get("bbr3", {}).get("sha256"):
        actual["bbr3"] = lock["bbr3"]["commit"]
    components = {}
    for key, title in COMPONENTS.items():
        entry = lock.get(key, {})
        if key == "rekernel" and not inputs.get("use_rekernel"):
            continue
        if key == "droidspaces" and inputs.get("droidspaces", "off") == "off":
            continue
        observed = actual.get(key) or (git_head(paths[key]) if key in paths else None)
        if not entry and not observed:
            continue
        version = None
        label = "Checkout" if observed else "Lock only"
        if key == "bbr3" and observed:
            label = "Source SHA-256 checked"
        if key == "anykernel3" and observed:
            label = "Installer base"
        if not profile and not observed and key in ("nomount", "vpnhide"):
            entry = get(workspace / "src" / key / "UPSTREAM.json") or entry
            label = "Vendored source"
        if not observed or observed == entry.get("commit"):
            version = entry.get("version") or entry.get("base_version")
        if key == "kernel":
            version = source_version
        if key == "susfs":
            header = read(workspace / "susfs4ksu/kernel_patches/include/linux/susfs.h")
            version = lookup(header, r'#define\s+SUSFS_VERSION\s+"([^"]+)"') or version
        if key == "bakasu" and observed:
            found = re.search(rb"\x00(v?[0-9]+\.[0-9]+(?:\.[0-9]+)?[-\w.]*-" +
                              observed[:8].encode() + rb"(?:-dirty)?)\x00", data)
            if found:
                version = found[1].decode()
        if key == "bakasu" and observed and observed != entry.get("commit"):
            entry = dict(entry, ref=inputs.get("ksu_branch"))
        if key in ("susfs", "manifest", "kernel") and not profile:
            entry = dict(entry, ref={"susfs": f"gki-{android}-{kernel}", "manifest": "common-" + release_branch,
                                     "kernel": release_branch}[key])
            if key == "susfs" and not observed:
                version = None
                entry["commit"] = lookup(read(workspace / "config/config"), rf"^{re.escape(entry['ref'])}=([a-f0-9]{{40}})$")
        components[key] = {"name": title, "ref": entry.get("ref"), "version": version,
                           "commit": observed or entry.get("commit"), "basis": label}

    features = []
    for name, option, symbol in FEATURES:
        requested = inputs.get(option) if option else None
        status = {"y": "Built in", "m": "Module", "n": "Disabled"}.get(cfg.get(symbol), "Unconfirmed")
        if status == "Unconfirmed" and cfg and requested in (False, "off", "disabled"):
            status = "Not selected"
        if option in PATCH_STEPS:
            status = {"success": "Patch step completed", "failure": "Patch step failed",
                      "skipped": "Skipped"}.get(outcome(PATCH_STEPS[option]), "Not run")
        features.append({"name": name, "requested": requested, "symbol": symbol, "state": status})

    pages = next((n for n in (4, 16, 64) if cfg.get(f"ARM64_{n}K_PAGES") == "y"), None)
    if "module verification failed: signature" in radio:
        alerts.append("The guest reported an untrusted or missing module signature and marked the kernel tainted. See radio-qemu.log.")
    if "regulatory.db failed" in radio:
        alerts.append("The minimal QEMU guest lacked regulatory.db. Real channel availability was not tested.")
    if profile:
        alerts.append("The KMI Bypass profile relaxes symbol export restrictions. A matching device ABI is still necessary.")
    if "-dirty" in (release or ""):
        alerts.append("Kleaf marked the patched Android source tree as dirty. The kernel banner date can differ from the Actions run date.")
    reference = get(evidence / "radio-modules.json")
    loaded = re.findall(r"^GKI-RADIO LOADED (\S+)", radio, re.M)
    tests = {
        "checked_options": len(required) if required and cfg else None,
        "patch_rejects": patches.get("reject_count"), "patch_stage": patches.get("stage"),
        "raw_reject_files": env.get("REJ_COUNT"),
        "radio_reference": reference.get("release"), "radio_expected": len(reference.get("modules", [])) or None,
        "radio_loaded": loaded, "radio_result": lookup(radio, r"^GKI-RADIO FINISH success=(\w+)"),
        "radio_probes": re.findall(r"^GKI-RADIO ((?:SOCKET|WIFI|BLUETOOTH|NFC|TEST) .+)$", radio, re.M),
        "feature_result": lookup(boot, r"^GKI-CHECK FINISH success=(\w+)"),
        "lsms": lookup(boot, r"^GKI-CHECK LSMs (.+)$"), "tcp": lookup(boot, r"^GKI-CHECK TCP available (.+)$"),
        "loopback": lookup(boot, r"^GKI-CHECK TCP loopback (.+)$"),
        "zram": lookup(boot, r"^GKI-CHECK zram (.+)$"),
        "codec_roundtrips": re.findall(r"^GKI-CHECK roundtrip ([\w-]+) (\d+) -> (\d+) bytes", boot, re.M),
        "host_codec_checks": re.findall(r"^PASS ([\w-]+): (\d+) compressed round trips, (\d+) uncompressed pages", codecs, re.M),
        "exports": comparison.get("exports"), "layout_crc": comparison.get("module_layout_crc"),
        "crc_scope": kmi.get("crc_scope"), "crc_pairs": kmi.get("crc_pairs"),
        "imports_compared": sum(row["kernel_or_gki"] for row in comparison["modules"].values()) if comparison else None,
        "crc_differences": sum(len(row["crc_differences"]) for row in comparison["modules"].values()) if comparison else None,
        "crc_exceptions": len(set(re.findall(r"GKI radio KMI: (.+)", radio))) if radio else None,
    }
    image = {"ksu_code": env.get("KSU_VERSION_CODE"),
             "kmi": lookup(release or "", r"-(android[0-9]+-[0-9]+)(?:-|$)"),
             "source_version": source_version, "release": release, "banner": banner,
             "image_sha256": sha(data) if data else None, "bytes": len(data) if data else None,
             "page_kib": pages, "config_sha256": sha(cfg_data) if cfg_data else None,
             "configuration_source": config_source, "config_symbols": len(cfg) if cfg else None,
             "compiler": cfg.get("CC_VERSION_TEXT", "").strip('"') or None,
             "linker": lookup(banner or "", r"\b(LLD [0-9.]+)"),
             "engine": env.get("BUILD_ENGINE"), "flags": env.get("BUILD_FLAGS"),
             "arm64": data[56:60] == b"ARM\x64" if data else None}
    focus = {k: v for k, v in cfg.items() if k in DETAIL_FLAGS or k.startswith((
        "KSU_", "NOMOUNT", "VPNHIDE", "TCP_CONG_", "ZRAM_", "NET_SCH_FQ", "CRYPTO_LZ", "CRYPTO_842"))}
    return {"schema_version": 1, "run": run, "inputs": inputs, "image": image, "features": features,
            "profile": "Android 16 KMI Bypass" if profile else "Standard GKI",
            "sources": components, "lock_date": lock.get("checked_at"), "config": focus, "checks": tests,
            "steps": outcomes, "artifacts": artifacts, "warnings": alerts}



def cell(value):
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    text = " ".join(str(value).split())
    if not text:
        return "N/A"
    # Only explicitly constructed URLs become links. Treat refs, labels, flags
    # and source-derived strings as text even when they contain Markdown.
    return ("<code>" + html.escape(text[:2048], quote=False).replace("|", "&#124;")
            .replace(chr(96), "&#96;") + "</code>")


def render(report):
    run, image, inputs = (report[k] for k in ("run", "image", "inputs"))
    config, checks = report["config"], report["checks"]
    release = image["source_version"] or f"{inputs['kernel_version']}.{inputs['sub_level']}"
    status = {"success": "Build succeeded", "failure": "Build failed", "cancelled": "Build cancelled"}
    lines = [
        f"## GKI {cell(release)} · {report['profile']}",
        "",
        f"**{status.get(run['build_status'], 'Build incomplete')}** · "
        f"[Run {run['run_id']}]({run['url']}) · Attempt {cell(run['run_attempt'])}",
        "",
    ]
    if run["failed_steps"]:
        lines += ["**Failed or cancelled steps**  ",
                  ", ".join(cell(CHECKS.get(k, k.replace("_", " "))) for k in run["failed_steps"]), ""]
    if not report["artifacts"].get("AnyKernel3"):
        lines += ["**No AnyKernel3 installer was published for this target.**", ""]
    if report["artifacts"]:
        lines += ["### Downloads", "", "| Artifact | ZIP SHA-256 |", "| --- | --- |"]
        for name, artifact in report["artifacts"].items():
            lines.append(f"| [{name}]({artifact['url']}) | {cell(artifact['sha256'])} |")
        lines += ["", "Only AnyKernel3 is an installer. Keep the other archives for verification.", ""]

    def table(headers, rows):
        lines.extend(["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"])
        lines.extend("| " + " | ".join(cell(x) for x in row) + " |" for row in rows)
        lines.append("")

    def section(title, rows):
        lines.extend(["### " + title, ""])
        table(["Field", "Observed value"], rows)

    def more(title):
        lines.extend(["<details>", f"<summary>{title}</summary>", ""])

    def end():
        lines.extend(["</details>", ""])

    def cfg(name):
        value = config.get(name)
        return value.strip('"') if value is not None else None

    section("Kernel and build identity", [
        ("Target", f"{inputs['android_version']} · {inputs['kernel_version']}.{inputs['sub_level']} · {inputs['os_patch_level']}"),
        ("Linux source version", image["source_version"]), ("Compiled release", image["release"]),
        ("Architecture", "ARM64" if image["arm64"] or cfg("ARM64") == "y" else None),
        ("Page size", f"{image['page_kib']} KiB" if image["page_kib"] else None),
        ("Android KMI generation", image["kmi"]), ("BakaSU version code", image["ksu_code"]),
        ("Build system", image["engine"]), ("Build options", image["flags"]),
        ("Compiler", image["compiler"]), ("Linker", image["linker"]),
        ("Kernel banner", image["banner"]),
        ("Uncompressed Image", f"{image['bytes']:,} bytes" if image["bytes"] else None),
        ("Image SHA-256", image["image_sha256"]), ("Configuration source", image["configuration_source"]),
        ("Configuration SHA-256", image["config_sha256"]), ("Configuration entries", image["config_symbols"]),
        ("Default TCP control", cfg("DEFAULT_TCP_CONG")), ("Default ZRAM codec", cfg("ZRAM_DEF_COMP")),
        ("Repository", run["repository"]), ("Workflow", run["workflow"]), ("Git ref", run["ref_name"]),
        ("Workflow commit", run["sha"]), ("Runner", run["runner"]), ("Started", run["started_at"]),
        ("Report generated", run["reported_at"]),
    ])
    lines += ["### Features", "",
              "Built in and Module refer to the compiled configuration. A patch step alone does not prove runtime behavior. "
              "N/A marks a field without an applicable input or measurement.", ""]
    table(["Feature", "Requested", "Build result", "Config symbol"],
          [(row["name"], row["requested"], row["state"], "CONFIG_" + row["symbol"] if row["symbol"] else None)
           for row in report["features"]])
    lines += ["### Source revisions", "",
              f"Dependency lock date {cell(report['lock_date'])}. Lock-only entries describe intended sources. "
              "The feature table shows which options were compiled.", ""]
    table(["Component", "Version or base", "Ref", "Commit", "Evidence"],
          [(item["name"], item["version"], item["ref"], item["commit"], item["basis"])
           for item in report["sources"].values()])
    lines += ["### Verification", ""]
    table(["Check", "Outcome"], [(name, report["steps"].get(key, "not run")) for key, name in CHECKS.items()])
    section("Configuration and patch results", [
        ("Required configuration entries confirmed", checks["checked_options"]),
        ("Patch check stage", checks["patch_stage"]), ("Unresolved patch rejects", checks["patch_rejects"]),
        ("Raw reject files before exclusions", checks["raw_reject_files"]),
    ])
    if checks["crc_scope"] or checks["radio_result"] or checks["exports"]:
        section("KMI and radio module checks", [
            ("KMI compatibility scope", checks["crc_scope"]), ("Reference symbol and CRC pairs", checks["crc_pairs"]),
            ("Exported symbols", checks["exports"]), ("Module layout CRC", checks["layout_crc"]),
            ("Imports compared against Module.symvers", checks["imports_compared"]),
            ("CRC differences in those imports", checks["crc_differences"]),
            ("Unique compatibility exceptions logged", checks["crc_exceptions"]),
            ("Reference module release", checks["radio_reference"]),
            ("Modules loaded in QEMU", f"{len(checks['radio_loaded'])} of {checks['radio_expected']}"
             if checks["radio_expected"] and checks["radio_result"] is not None else None),
            ("Radio probes in the guest", " · ".join(checks["radio_probes"]).replace(
                "SOCKET 31 OK", "Bluetooth socket OK").replace("SOCKET 39 OK", "NFC socket OK")),
            ("Loaded modules", ", ".join(checks["radio_loaded"])),
        ])
    if checks["feature_result"] is not None or checks["host_codec_checks"]:
        section("Runtime checks", [
            ("Registered security modules", checks["lsms"]), ("TCP algorithms", checks["tcp"]),
            ("TCP loopback", checks["loopback"]), ("ZRAM codecs, default in brackets", checks["zram"]),
        ])
        if checks["codec_roundtrips"]:
            table(["ZRAM codec", "Test bytes", "Compressed bytes"], checks["codec_roundtrips"])
        if checks["host_codec_checks"]:
            table(["AddressSanitizer test", "Compressed round trips", "Uncompressed pages"], checks["host_codec_checks"])

    lines += ["### Limits and warnings", "",
              "- An Actions build and guest tests cannot confirm phone compatibility. Check the device KMI, page size and vendor modules.",
              "- No physical Wi-Fi association, Bluetooth pairing or NFC tag read is verified by this workflow."]
    lines.extend("- " + warning for warning in report["warnings"])
    lines.append("")
    more("Effective workflow inputs")
    table(["Input", "Value"], sorted(inputs.items()))
    end()
    if config:
        more("Selected compiled kernel options")
        table(["Option", "Value"], [("CONFIG_" + k, v) for k, v in sorted(config.items())])
        end()
    return "\n".join(lines) + "\n"


def main():
    output = Path("build-specifications")
    output.mkdir(exist_ok=True)
    inputs = json.loads(os.environ["REPORT_INPUTS"])
    steps = json.loads(os.environ["REPORT_STEPS"])
    report = collect(Path.cwd(), os.environ, steps, inputs, output)
    markdown = render(report)
    if len(markdown.encode()) > 1024 * 1024:
        raise ValueError("Build summary exceeds the GitHub step limit")
    (output / "BUILD-SPECIFICATIONS.md").write_text(markdown)
    (output / "build-specifications.json").write_text(json.dumps(report, indent=2) + "\n")
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        summary.write(markdown)
    print(f"Published English build specifications, {len(markdown.encode())} bytes")


if __name__ == "__main__":
    main()
