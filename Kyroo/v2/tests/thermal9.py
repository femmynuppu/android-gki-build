"""Offline fixtures for Alpha 9 read-only thermal and display diagnostics."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "module/lib/sample.sh"


def write(root: Path, rel: str, data: str, *, executable: bool = False) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    if executable:
        path.chmod(0o700)
    return path


def run_sample(root: Path, mode: str, detail: str = "brief") -> tuple[dict, list[str]]:
    (root / "calls").write_text("")
    env = dict(os.environ)
    env.update(
        SYSROOT=str(root),
        STATE=str(root / "state"),
        MODDIR=str(root / "module"),
        BB=str(root / "bin/busybox"),
        PATH=f"{root / 'bin'}:{os.environ.get('PATH', '')}",
    )
    completed = subprocess.run(
        ["/bin/sh", "-c", '. "$1"; sample "$2" "$3"', "sh", str(LIB), mode, detail],
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=5,
    )
    if completed.returncode:
        raise AssertionError(f"sample failed: {completed.stderr}")
    calls = (root / "calls").read_text().splitlines() if (root / "calls").exists() else []
    return json.loads(completed.stdout), calls


def setup(root: Path) -> None:
    (root / "state").mkdir()
    write(root, "state/reason", "none\n")
    write(root, "bin/busybox", """#!/bin/sh
set -eu
[ "$1" = timeout ] || exit 2
shift
shift
exec "$@"
""", executable=True)
    write(root, "module/bin/kyroo-metrics", """#!/bin/sh
printf '%s\\n' '{"time":1000,"cpu":[],"temps":[]}'
""", executable=True)
    write(root, "bin/dumpsys", """#!/bin/sh
set -eu
printf '%s\\n' "$*" >> "$SYSROOT/calls"
case "$1" in
  thermalservice) cat "$SYSROOT/thermal.txt"; [ ! -f "$SYSROOT/thermal-fail" ] ;;
  display) cat "$SYSROOT/display.txt" ;;
  SurfaceFlinger) cat "$SYSROOT/surfaceflinger.txt" ;;
  *) exit 2 ;;
esac
""", executable=True)
    write(root, "display.txt", """DisplayDeviceInfo{"Built-in Screen": x, modeId 2, supportedModes [{id=1,fps=60.0},{id=2,fps=120.0}]}
  mVotesByDisplay:
    -1:
      PRIORITY_THERMAL_LIMIT_REFRESH_RATE -> RenderVote{ mMaxRefreshRate=60.0 }
      PRIORITY_MIUI_REFRESH_RATE -> RenderVote{ mMaxRefreshRate=120.0 }
  SensorObserver
""")
    write(root, "surfaceflinger.txt", """Display 4
    connectionType=Internal
    activeMode={id=1, hwcId=0, vsyncRate=60.00 Hz, group=0}
""")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="kyroo-thermal9-") as temporary:
        root = Path(temporary)
        setup(root)

        write(root, "thermal.txt", """IsStatusOverride: true
Thermal Status: 3
HAL Ready: true
Last temperatures from HAL:
Temperature{mValue=99.0, mType=3, mName=SKIN, mStatus=6}
Current temperatures from HAL:
Temperature{mValue=58.0, mType=3, mName=SKIN, mStatus=2}
Temperature{mValue=048.0, mType=3, mName=SKIN, mStatus=3}
Temperature{mValue=049.0, mType=3, mName=SKIN, mStatus=3}
Temperature{mValue=44.0, mType=2, mName=CPU, mStatus=0}
Current cooling devices from HAL:
Temperature{mValue=100.0, mType=3, mName=SKIN, mStatus=6}
""")
        write(root, "sys/class/thermal/thermal_zone0/mode", "enabled\n")
        write(root, "sys/class/thermal/thermal_zone1/mode", "disabled\n")
        write(root, "sys/class/thermal/thermal_zone2/mode", "unknown\n")

        sample, calls = run_sample(root, "panel", "brief")
        expected = {
            "severity": 3, "statusOverride": True,
            "halReady": True,
            "skinC": 49.0,
            "skinSeverity": 3,
            "zonesEnabled": 1,
            "zonesKnown": 2,
            "displayHz": 60,
            "displayManagerHz": 120,
            "surfaceHz": 60,
            "thermalHz": 60,
            "miuiHz": 120,
            "reason": "none",
        }
        for key, value in expected.items():
            assert sample[key] == value, (key, sample[key], value)
        assert calls.count("thermalservice") == 1, calls
        assert calls.count("display") == 1, calls
        assert calls.count("SurfaceFlinger --displays") == 1, calls

        # The framework severity can still be available without explicit HAL
        # readiness or a current HAL section. Never reuse prior HAL readings.
        write(root, "thermal.txt", """Thermal Status: 2
Last temperatures from HAL:
Temperature{mValue=99.0, mType=3, mName=SKIN, mStatus=6}
""")
        write(root, "state/reason", "thermalUnknown\n")
        write(root, "sys/class/thermal/thermal_zone0/mode", "malformed\n")
        write(root, "sys/class/thermal/thermal_zone1/mode", "\n")
        sample, calls = run_sample(root, "panel")
        assert sample["severity"] == 2
        assert sample["statusOverride"] is None
        assert sample["halReady"] is None
        assert sample["skinC"] is None and sample["skinSeverity"] is None
        assert sample["zonesEnabled"] is None and sample["zonesKnown"] is None
        assert sample["reason"] == "thermalUnknown"
        assert calls.count("thermalservice") == 1

        # Explicit HAL readiness is independent of the available current
        # temperature rows.
        write(root, "thermal.txt", """Thermal Status: 1
HAL Ready: true
Current temperatures from HAL:
Temperature{mValue=invalid, mType=3, mName=SKIN, mStatus=2}
Current cooling devices from HAL:
""")
        sample, _ = run_sample(root, "panel")
        assert sample["halReady"] is True
        assert sample["skinC"] is None and sample["skinSeverity"] is None

        # Explicit HAL false wins even if stale-looking rows are present.
        write(root, "thermal.txt", """IsStatusOverride: false
Thermal Status: 1
HAL Ready: false
Current temperatures from HAL:
Temperature{mValue=99.0, mType=3, mName=SKIN, mStatus=6}
""")
        sample, _ = run_sample(root, "panel")
        assert sample["halReady"] is False
        assert sample["statusOverride"] is False
        assert sample["skinC"] is None and sample["skinSeverity"] is None

        # A failed thermalservice command discards its output and all readings
        # from the preceding successful call rather than reusing stale values.
        write(root, "thermal.txt", """Thermal Status: 6
Current temperatures from HAL:
Temperature{mValue=100.0, mType=3, mName=SKIN, mStatus=6}
""")
        write(root, "thermal-fail", "fail")
        sample, calls = run_sample(root, "panel")
        assert sample["severity"] is None
        assert sample["halReady"] is None
        assert sample["skinC"] is None and sample["skinSeverity"] is None
        assert calls.count("thermalservice") == 1

        # Brief and full non-panel samples never call dumpsys or carry cached
        # display/HAL state. Only panel requests pay for display diagnostics.
        (root / "calls").unlink()
        sample, calls = run_sample(root, "sample", "brief")
        assert calls == []
        for key in ("statusOverride","severity", "halReady", "skinC", "skinSeverity", "zonesEnabled", "zonesKnown",
                    "displayHz", "displayManagerHz", "surfaceHz", "thermalHz", "miuiHz"):
            assert sample[key] is None, (key, sample[key])
        assert sample["reason"] == "thermalUnknown"

        print("thermal9 PASS: one ThermalService read per panel sample, explicit HAL ready state, current HAL SKIN severity, JSON-safe temperatures, zone counts, separate DM/SF rates, null/error semantics, thermalUnknown trigger, no brief-sample dumpsys")


if __name__ == "__main__":
    main()
