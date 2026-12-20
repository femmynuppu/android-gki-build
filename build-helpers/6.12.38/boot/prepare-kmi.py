#!/usr/bin/env python3
"""Prepare only the 6.12.38 ARM64 KMI compatibility build and its reference data."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import radio

PROFILE = Path(__file__).resolve().parents[1]

# Pinned ACK files. Do not apply this adapter to a different loader.
PRISTINE = {
    "main.c": "4aee1e6e6f0fe3ba14bd03e36f4e0382a906eec69f0b08d967df2358bf8be5c1",
    "version.c": "87acf846c68e0ac7678924b1faecd1ebaa666c9093b8df0ef7f58f6e8e49388e",
    "internal.h": "bc8c8a4542d277f7c16f52aa11aceccdab3106b3f45f7f65d0cfb35e0143194a",
    "signing.c": "b6dac3fb2527b3a2b897bf1279f056479d888be82cbdb612225c49568962e938",
}


def test_scope(loader, table):
    # Exercise the exact C predicate that runs in the kernel. No test module
    # or modified signature is loaded into a live system.
    crc = table["rfkill_alloc"]
    test = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <string.h>
#include <assert.h>
typedef uint32_t u32;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define GKI_RADIO_KMI_VERSIONS
#include "radio-kmi.h"
int main(void) {
    assert(radio_kmi_release("6.12.38-android16-5-g501f58f107ab-ab13974591-4k SMP"));
    assert(!radio_kmi_release(NULL));
    assert(!radio_kmi_release("6.12.38-android16-5-16k SMP"));
    assert(!radio_kmi_release("6.12.38-android16-50-4k SMP"));
    assert(!radio_kmi_release("6.12.38-android16-6-4k SMP"));
    assert(!radio_kmi_release("6.12.30-android16-5-4k SMP"));
    assert(!radio_kmi_release("6.12.38-android16-5-other SMP"));
    assert(radio_kmi_version("rfkill_alloc", REF_CRC));
    assert(!radio_kmi_version("rfkill_alloc", REF_CRC ^ 1));
    assert(!radio_kmi_version("module_layout", REF_CRC));
    assert(!radio_kmi_version("unlisted", REF_CRC));
    return 0;
}
'''
    with TemporaryDirectory() as tmp:
        binary = Path(tmp) / "check"
        subprocess.run(["cc", "-x", "c", "-std=c11", "-Wall", "-Werror",
                        f"-DREF_CRC={crc}U", "-I", loader, "-o", binary, "-"],
                       input=test, text=True, check=True)
        subprocess.run([binary], check=True)


def prepare(common, modules, evidence):
    loader = common / "kernel/module"
    for name, expected in PRISTINE.items():
        radio.require(radio.sha((loader / name).read_bytes()) == expected, f"ACK drift in {name}")
    versions = radio.read_modules(modules)
    table = radio.reference_table(versions)
    radio.require(len(table) == 334, "unexpected number of scoped radio CRC pairs")
    patch = PROFILE / "radio-kmi.patch"
    subprocess.run(["git", "apply", "--check", patch], cwd=common, check=True)
    subprocess.run(["git", "apply", patch], cwd=common, check=True)
    shutil.copyfile(PROFILE / "radio-kmi.h", loader / "radio-kmi.h")
    (loader / "radio-kmi-versions.inc").write_text(radio.header(versions))
    test_scope(loader, table)
    radio.require(radio.sha((loader / "signing.c").read_bytes()) == PRISTINE["signing.c"],
                  "unexpected signing change")
    evidence.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(radio.LOCK, evidence / radio.LOCK.name)
    report = {
        "profile": "android16-6.12.38-kmi-bypass",
        "reference_release": radio.SPEC["release"],
        "crc_scope": "6.12.38-android16-5-*-4k, reference radio symbol and CRC pairs only",
        "crc_pairs": len(table),
        "loader_sha256": {name: radio.sha((loader / name).read_bytes()) for name in
                          [*PRISTINE, "radio-kmi-versions.inc", "radio-kmi.h"]},
        "stock_signing_sha256": PRISTINE["signing.c"],
        "reference_lock_sha256": radio.sha(radio.LOCK.read_bytes()),
    }
    (evidence / "kmi-profile.json").write_text(json.dumps(report, indent=2) + "\n")
    print("PASS: radio KMI scope, layout exclusion, wrong release/page and mismatched CRC controls")


if __name__ == "__main__":
    prepare(*[Path(a).resolve() for a in sys.argv[1:]])
