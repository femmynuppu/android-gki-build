#!/usr/bin/env python3
"""Offline fixtures for Kyroo's read-only hardware profile generator."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "module/lib/generate.sh"


def put(root: Path, path: str, data: str) -> None:
    target = root / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(data)


def policy(root: Path, ident: int, cpus: str, current: int, maximum: int,
           minimum: int, steps: str) -> None:
    base = f"sys/devices/system/cpu/cpufreq/policy{ident}"
    put(root, f"{base}/related_cpus", cpus + "\n")
    put(root, f"{base}/scaling_max_freq", f"{current}\n")
    put(root, f"{base}/cpuinfo_max_freq", f"{maximum}\n")
    put(root, f"{base}/scaling_min_freq", f"{minimum}\n")
    put(root, f"{base}/scaling_available_frequencies", steps + "\n")


def run(root: Path, state: Path) -> dict:
    env = os.environ.copy()
    env.update(SYSROOT=str(root), STATE=str(state))
    result = subprocess.run(
        ["sh", "-c", f'. "{LIB}"; generate_profile'],
        env=env, text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise AssertionError(f"generator exit {result.returncode}: {result.stderr}")
    return json.loads(result.stdout)


def assert_equal(actual, expected, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def make_gpu(root: Path, base: str = "13000000.mali") -> None:
    node = f"sys/class/devfreq/{base}"
    put(root, f"{node}/name", "Mali-G610\n")
    put(root, f"{node}/max_freq", "950000000\n")
    put(root, f"{node}/min_freq", "219000000\n")
    put(root, f"{node}/available_frequencies",
        "219000000 350000000 500000000 650000000 800000000 950000000\n")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="kyroo-generate8-") as work:
        base = Path(work)
        root, state = base / "root", base / "state"
        root.mkdir()
        state.mkdir()
        put(root, "proc/sys/kernel/random/boot_id", "01234567-89ab-cdef-0123-456789abcdef\n")
        put(root, "proc/meminfo", "MemTotal: 11728120 kB\nMemAvailable: 7000000 kB\n")
        for number, capacity in enumerate((512, 512, 512, 512, 768, 768, 1024, 1024)):
            put(root, f"sys/devices/system/cpu/cpu{number}/cpu_capacity", f"{capacity}\n")
        policy(root, 0, "0 1 2 3", 1_500_000, 2_000_000, 450_000,
               "450000 1000000 1500000 2000000")
        policy(root, 4, "4 5 6", 2_500_000, 3_000_000, 200_000,
               "200000 500000 1000000 1500000 2000000 2500000 3000000")
        policy(root, 7, "7", 3_100_000, 3_100_000, 500_000,
               "500000 1000000 1500000 2000000 2600000 3100000")
        make_gpu(root)
        # A matching per-boot Kyroo record restores only its known baseline.
        put(state, "clock_cpu_policy0",
            "2000000 1500000 01234567-89ab-cdef-0123-456789abcdef\n")
        put(state, "clock_gpu_mali",
            "950000000 800000000 01234567-89ab-cdef-0123-456789abcdef\n")
        before = {path.relative_to(state): path.read_bytes() for path in state.rglob("*") if path.is_file()}

        data = run(root, state)
        assert_equal([v["cpus"] for v in data["cpu"]], ["0-3","4-6","7"], "Android space-delimited CPU lists")
        assert_equal(data["schema"], 1, "schema")
        assert_equal(data["topology"], "tri-cluster", "dynamic policy topology")
        assert_equal(data["capacityLayout"], "heterogeneous", "CPU capacity layout")
        assert_equal(data["ram"]["profileClass"], "above_8_gib", "RAM class")
        assert_equal(data["ram"]["zramGiB"], 8, "suggested ZRAM size")
        assert_equal(len(data["cpu"]), 3, "CPU policy count")
        assert_equal(data["cpu"][0]["ceilingKHz"], 2_000_000, "owned CPU baseline")
        assert_equal(data["cpu"][1]["ceilingKHz"], 2_500_000, "runtime CPU cap")
        assert_equal(data["cpu"][0]["profiles"],
                     {"balanced": 1_500_000, "battery": 1_000_000, "eco": 1_000_000},
                     "discrete CPU OPP suggestions")
        assert_equal(data["gpu"][0]["ceilingHz"], 950_000_000, "owned GPU baseline")
        assert_equal(data["customLimits"]["compatible"], True, "13T custom format compatibility")
        assert_equal(data["customLimits"]["limits"]["balanced"],
                     "1500000,2000000,2600000,800000000", "custom balanced limits")
        assert_equal(before,
                     {path.relative_to(state): path.read_bytes() for path in state.rglob("*") if path.is_file()},
                     "read-only state")

        # Without a matching record, a transient live cap remains the ceiling.
        put(state, "clock_cpu_policy0", "2000000 1400000 01234567-89ab-cdef-0123-456789abcdef\n")
        capped = run(root, state)
        assert_equal(capped["cpu"][0]["ceilingKHz"], 1_500_000, "stale ownership rejected")

        # A missing lower-profile OPP must not leak a malformed partial CSV.
        root4, state4 = base / "root4", base / "state4"
        shutil.copytree(root, root4)
        state4.mkdir()
        put(root4, "sys/devices/system/cpu/cpufreq/policy0/scaling_min_freq", "1000000\n")
        partial = run(root4, state4)
        assert_equal(partial["cpu"][0]["profiles"]["eco"], None,
                     "profile without a discrete OPP")
        assert_equal(partial["customLimits"], {"compatible": False, "limits": None},
                     "partial 13T mapping rejected")

        # Arbitrary dual-cluster policies remain discoverable, with no fixed 13T mapping.
        root2, state2 = base / "root2", base / "state2"
        root2.mkdir()
        state2.mkdir()
        put(root2, "proc/meminfo", "MemTotal: 7864320 kB\n")
        policy(root2, 2, "0-3", 1_600_000, 1_800_000, 400_000,
               "400000 800000 1200000 1600000 1800000")
        policy(root2, 6, "4-7", 2_100_000, 2_400_000, 500_000,
               "500000 1000000 1500000 2100000 2400000")
        dual = run(root2, state2)
        assert_equal(dual["topology"], "dual-cluster", "dual-cluster discovery")
        assert_equal([item["id"] for item in dual["cpu"]], ["policy2", "policy6"],
                     "non-fixed cpufreq policy IDs")
        assert_equal(dual["capacityLayout"], "unknown", "missing CPU capacity data")
        assert_equal(dual["ram"]["profileClass"], "up_to_8_gib", "low RAM class")
        assert_equal(dual["ram"]["zramGiB"], 4, "low RAM suggestion")
        assert_equal(dual["gpu"], [], "missing GPU")
        assert_equal(dual["customLimits"], {"compatible": False, "limits": None},
                     "non-13T custom format")

        # Single policy and malformed capability files never infer extra clusters.
        root3, state3 = base / "root3", base / "state3"
        root3.mkdir()
        state3.mkdir()
        put(root3, "proc/meminfo", "MemTotal: invalid kB\n")
        policy(root3, 0, "0-7", 1_000_000, 1_500_000, 300_000,
               "300000 700000 1000000 1500000")
        put(root3, "sys/devices/system/cpu/cpufreq/policy0/scaling_available_frequencies",
            "300000 700000 invalid 1500000\n")
        env = os.environ.copy()
        env.update(SYSROOT=str(root3), STATE=str(state3))
        malformed = subprocess.run(
            ["sh", "-c", f'. "{LIB}"; generate_profile'],
            env=env, text=True, capture_output=True, check=False,
        )
        assert_equal(malformed.returncode, 1, "malformed-only capability status")
        assert_equal(malformed.stdout, "", "malformed-only output")

    print("generate8 PASS: discovered policy topology, cap ownership, discrete OPP profiles, 13T custom limits, RAM recommendation, missing GPU, read-only state, malformed nodes")


if __name__ == "__main__":
    main()
