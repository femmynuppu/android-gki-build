#!/usr/bin/env python3
"""Pin, validate and compare unmodified Android 16 4K radio test modules."""

import base64
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
LOCK = HERE / "radio-modules.json"
SPEC = json.loads(LOCK.read_text())
RADIO_SYMBOLS = ("rfkill_", "cfg80211_", "wiphy_", "wireless_", "mac80211_",
                 "ieee80211_", "hci_", "bt_", "nfc_", "mt76_", "mt76x02_")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch(directory):
    directory.mkdir(parents=True, exist_ok=True)

    def download(item):
        name = item["file"]
        path = directory / name
        source = SPEC["sources"][item["source"]]
        url = ("https://android.googlesource.com/{repository}/+/{revision}/"
               .format(**source) + name + "?format=TEXT")
        if path.exists():
            require(sha(path.read_bytes()) == item["sha256"], f"bad cached {name}")
            return
        response = subprocess.check_output(["curl", "-fsSL", "--retry", "4", "--max-time", "75", url])
        data = base64.b64decode(response)
        require(sha(data) == item["sha256"], f"digest mismatch for {name}")
        path.write_bytes(data)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, SPEC["modules"]))


def elf_sections(data):
    require(data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", data, 16) == (1, 183),
            "expected a little-endian ARM64 relocatable module")
    off, = struct.unpack_from("<Q", data, 40)
    size, count, strings = struct.unpack_from("<HHH", data, 58)
    require(size == 64 and 0 < strings < count and off + count * size <= len(data), "bad ELF header")
    entries = [struct.unpack_from("<IIQQQQIIQQ", data, off + i * size) for i in range(count)]

    def section(entry):
        start, length = entry[4:6]
        require(start + length <= len(data), "truncated ELF section")
        return data[start:start + length]

    names = section(entries[strings])
    wanted = {".modinfo", "__version_ext_names", "__version_ext_crcs"}
    result = {}
    for entry in entries:
        name = names[entry[0]:].split(b"\0", 1)[0].decode()
        if name in wanted:
            require(name not in result, "duplicate ELF section")
            result[name] = section(entry)
    require(result.keys() == wanted, "missing module metadata")
    return result


def read_modules(directory):
    modules = {}
    seen = set()
    for item in SPEC["modules"]:
        name = item["file"]
        data = (directory / name).read_bytes()
        require(sha(data) == item["sha256"], f"unrecognized {name}")
        elf = elf_sections(data)
        fields = dict(s.split("=", 1) for s in elf[".modinfo"].decode().split("\0") if "=" in s)
        require(fields["vermagic"].split()[0] == SPEC["release"], f"unexpected vermagic of {name}")
        require(fields["name"] == Path(name).stem.replace("-", "_"), f"wrong module name {name}")
        deps = {s.replace("-", "_") for s in fields["depends"].split(",") if s}
        require(deps <= seen, f"{name} missing dependencies {deps - seen}")
        seen.add(fields["name"])
        symbols = elf["__version_ext_names"].rstrip(b"\0").decode().split("\0")
        crcs = [c for c, in struct.iter_unpack("<I", elf["__version_ext_crcs"])]
        require(len(symbols) == len(crcs) and len(set(symbols)) == len(symbols)
                and "module_layout" in symbols, f"missing symbol versions for {name}")
        modules[name] = dict(zip(symbols, crcs))
    require(len(modules) == 27, "radio regression set incomplete")
    return modules


def reference_table(modules):
    table = {}
    for versions in modules.values():
        for name, crc in versions.items():
            if name.startswith(RADIO_SYMBOLS):
                require(re.fullmatch(r"[a-zA-Z0-9_]+", name), "bad symbol name")
                require(table.setdefault(name, crc) == crc, f"conflicting CRC for {name}")
    require("rfkill_alloc" in table and "module_layout" not in table, "invalid radio scope")
    return table


def header(modules):
    table = reference_table(modules)
    return "".join(f'\t{{ "{name}", 0x{table[name]:08x}U }},\n' for name in sorted(table))


def compare(directory, symvers, output):
    modules = read_modules(directory)
    table = reference_table(modules)
    exports = {}
    for line in symvers.read_text().splitlines():
        crc, name, owner, *_ = line.split()
        exports[name] = (int(crc, 16), owner)
    require("module_layout" in exports and "rfkill_alloc" in exports, "missing core export metadata")
    report = {"release": SPEC["release"], "count": len(modules), "exports": len(exports),
              "symvers_sha256": sha(symvers.read_bytes()), "radio_crc_entries": len(table),
              "module_layout_crc": f"0x{exports['module_layout'][0]:08x}", "modules": {}}
    for filename, imports in modules.items():
        require(exports["module_layout"][0] == imports["module_layout"], f"unsafe module layout: {filename}")
        mismatches = {}
        for name, expected in imports.items():
            if name in exports and exports[name][0] != expected:
                mismatches[name] = {"module": f"0x{expected:08x}", "build": f"0x{exports[name][0]:08x}",
                                    "radio_exception": table.get(name) == expected}
        external = sorted(imports.keys() - exports.keys())
        report["modules"][filename] = {
            "imports": len(imports), "kernel_or_gki": len(imports) - len(external),
            "other_providers": external, "crc_differences": mismatches}
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Checked {len(modules)} reference modules against {len(exports)} exports; "
          f"{sum(len(m['crc_differences']) for m in report['modules'].values())} differing CRCs")


if __name__ == "__main__":
    mode = sys.argv[1]
    args = [Path(p) for p in sys.argv[2:]]
    if mode == "fetch":
        fetch(args[0])
        modules = read_modules(args[0])
        print(f"Validated {len(modules)} Android 16 modules, {len(reference_table(modules))} radio symbols")
    elif mode == "compare":
        compare(*args)
    else:
        raise ValueError(mode)
