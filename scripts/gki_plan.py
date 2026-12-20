"""Resolve the manual build selector into validated Android release tuples."""
import argparse
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = "android16-6.12.38"
FAMILIES = {"android16": "6.12", "android15": "6.6", "android14": "6.1",
            "android13": "5.15", "android12": "5.10"}


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def targets():
    rows = read("config/build-targets.json")
    seen = set()
    result = []
    for row in rows:
        name = row["target"]
        android, _, version = name.partition("-")
        family, _, sub = version.rpartition(".")
        if (android in seen or FAMILIES.get(android) != family or
                not re.fullmatch(r"[0-9]+", sub)):
            raise ValueError(f"Invalid or duplicate Android family in {name}")
        seen.add(android)
        releases = read(f"data/{android}/{family}.json")["entries"]
        if not any(d["kernel"] == version and d["date"] == row["patch"] for d in releases):
            raise ValueError(f"Unknown kernel and patch combination for {name}")
        full = name == DEFAULT
        if row["profile"] != ("KMI Bypass" if full else "Standard"):
            raise ValueError(f"Unexpected profile for {name}")
        if not re.fullmatch(r"r[0-9]+" if android == "android12" else "", row["revision"]):
            raise ValueError(f"Unexpected revision for {name}")
        if full:
            lock = read("config/upstream-lock-6.12.38.json")
            branch = f"{android}-{family}-{row['patch']}"
            if (lock["kernel"]["version"] != version or lock["kernel"]["ref"] != branch
                    or lock["manifest"]["ref"] != "common-" + branch):
                raise ValueError("The default target and source lock disagree")
            for component, item in lock.items():
                if isinstance(item, dict) and not re.fullmatch("[0-9a-f]{40}", item["commit"]):
                    raise ValueError(f"Invalid revision for {component}")
        result.append({**row, "android": android, "family": family, "sub": sub, "full": full})
    if seen != set(FAMILIES) or rows[0]["target"] != DEFAULT:
        raise ValueError("Expected one preset per family, starting with the default target")
    return result


def select(name):
    choices = [row for row in targets() if name in ("all", row["target"])]
    if not choices:
        raise ValueError("Choose a target from config/build-targets.json or use all")
    return choices


def describe(rows, mode):
    lines = ["## Android GKI build plan", ""]
    if mode == "plan":
        lines += ["Preview only. This run checks the inputs and stops before downloading kernel sources.", ""]
    else:
        lines += ["Each target builds on its own runner. A separate runner checks the uploaded ZIPs.", ""]
    lines += ["| Target | Source month | Profile | Output checks |", "|---|---|---|---|"]
    for row in rows:
        checks = "ARM64, KMI, QEMU radio and ZRAM" if row["full"] else "ARM64 and package contents"
        lines.append(f"| {row['target']} | {row['patch']} | {row['profile']} | {checks} |")
    lines += ["", "All presets use BakaSU and SUSFS. Only the 6.12.38 preset requests NoMount, "
              "VPNHide, Baseband Guard and additional ZRAM codecs.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=DEFAULT)
    parser.add_argument("--mode", choices=("plan", "build"), default="plan")
    args = parser.parse_args()
    rows = select(args.target)
    matrix = json.dumps({"include": rows}, separators=(",", ":"))
    summary = describe(rows, args.mode)
    print(summary)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print(f"matrix={matrix}", file=out)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            print(summary, file=out)


if __name__ == "__main__":
    main()
