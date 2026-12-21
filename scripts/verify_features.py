#!/usr/bin/env python3
"""Verify requested build features against the emitted compiled kernel config."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


REQUESTED_FEATURES = (
    ("SUSFS", "enable_susfs", "KSU_SUSFS"),
    ("NoMount", "add_nomount", "NOMOUNT"),
    ("VPNHide", "add_vpnhide", "VPNHIDE"),
    ("ZRAM", "use_zram", "ZRAM"),
    ("BBG", "use_bbg", "BBG"),
)
PAGE_SIZES = (4, 16, 64)


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read build specification {path}: {error}") from error
    if not isinstance(value, dict):
        raise ValueError("build specification must be a JSON object")
    return value


def parse_config(data: bytes) -> dict[str, str]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("compiled kernel.config is not valid UTF-8") from error

    values: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r"CONFIG_([A-Z0-9_]+)=(.*)", line)
        if match:
            name, value = match.groups()
        else:
            match = re.fullmatch(r"# CONFIG_([A-Z0-9_]+) is not set", line)
            if not match:
                continue
            name, value = match[1], "n"
        if name in values and values[name] != value:
            raise ValueError(f"compiled kernel.config has conflicting values for CONFIG_{name}")
        values[name] = value
    if not values:
        raise ValueError("compiled kernel.config has no CONFIG_ entries")
    return values


def flag_value(inputs: dict, name: str):
    """Return True, False, or None for omitted request fields."""
    if name not in inputs or inputs[name] is None:
        return None
    value = inputs[name]
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ("true", "yes", "on", "enabled", "y", "1"):
            return True
        if normalized in ("false", "no", "off", "disabled", "n", "0"):
            return False
    raise ValueError(f"build input {name!r} is not a valid enabled/disabled flag: {value!r}")


def compiled_state(config: dict[str, str], symbols: tuple[str, ...]) -> str | None:
    if any(config.get(symbol) == "y" for symbol in symbols):
        return "built in"
    for symbol in symbols:
        value = config.get(symbol)
        if value == "m":
            return "module"
    return None


def verify(spec_path: Path) -> list[str]:
    report = read_json(spec_path)
    inputs = report.get("inputs")
    image = report.get("image")
    if not isinstance(inputs, dict) or not isinstance(image, dict):
        raise ValueError("build specification is missing its inputs or image object")

    kernel_version = inputs.get("kernel_version")
    sub_level = inputs.get("sub_level")
    source_version = image.get("source_version")
    if not all(isinstance(item, str) and item for item in (kernel_version, sub_level, source_version)):
        raise ValueError("build specification is missing kernel_version, sub_level, or source_version")
    expected_version = f"{kernel_version}.{sub_level}"
    if source_version != expected_version:
        raise ValueError(
            f"source version mismatch: compiled source is {source_version!r}, "
            f"requested {expected_version!r}"
        )

    if image.get("arm64") is not True:
        raise ValueError("image report does not confirm an ARM64 kernel")

    config_path = spec_path.with_name("kernel.config")
    try:
        config_bytes = config_path.read_bytes()
    except OSError as error:
        raise ValueError(f"compiled configuration evidence is missing: {config_path}") from error

    expected_digest = image.get("config_sha256")
    actual_digest = hashlib.sha256(config_bytes).hexdigest()
    if not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("build specification has no valid compiled configuration SHA-256")
    if actual_digest != expected_digest:
        raise ValueError("kernel.config SHA-256 does not match the build specification")
    config = parse_config(config_bytes)

    if config.get("ARM64") != "y":
        raise ValueError("compiled kernel.config does not contain CONFIG_ARM64=y")

    page_kib = image.get("page_kib")
    if type(page_kib) is not int or page_kib not in PAGE_SIZES:
        raise ValueError(f"unsupported or missing ARM64 page size in report: {page_kib!r}")
    enabled_page_sizes = [size for size in PAGE_SIZES if config.get(f"ARM64_{size}K_PAGES") == "y"]
    if enabled_page_sizes != [page_kib]:
        raise ValueError(
            f"page size mismatch: report says {page_kib} KiB, "
            f"compiled ARM64 config enables {enabled_page_sizes or 'no page size'}"
        )
    page_shift = config.get("ARM64_PAGE_SHIFT")
    if page_shift is not None and page_shift != str(page_kib.bit_length() + 9):
        raise ValueError(
            f"page size mismatch: CONFIG_ARM64_PAGE_SHIFT={page_shift}, report says {page_kib} KiB"
        )

    results = []
    for display_name, input_name, symbol in REQUESTED_FEATURES:
        requested = flag_value(inputs, input_name)
        if requested is False:
            results.append(f"{display_name}: disabled by build input")
            continue
        if requested is None:
            results.append(f"{display_name}: not requested")
            continue
        state = compiled_state(config, (symbol,))
        if state is None:
            raise ValueError(f"{display_name} was requested but CONFIG_{symbol}=y or m is absent")
        if display_name == "BBG":
            lsm = config.get("LSM", "")
            lsm_names = lsm.strip('"').split(",")
            if "baseband_guard" not in lsm_names:
                raise ValueError("BBG was requested but compiled CONFIG_LSM does not include baseband_guard")
        results.append(f"{display_name}: {state} (CONFIG_{symbol})")

    if flag_value(inputs, "use_bbr") is False:
        results.append("BBR tuning was not requested")
        return results
    bbr = compiled_state(config, ("TCP_CONG_BBR", "TCP_CONG_BBR3"))
    if bbr is None:
        raise ValueError("no compiled BBR congestion control found (CONFIG_TCP_CONG_BBR or CONFIG_TCP_CONG_BBR3)")
    bbr_symbols = [f"CONFIG_{name}" for name in ("TCP_CONG_BBR", "TCP_CONG_BBR3") if config.get(name) in ("y", "m")]
    results.append(f"BBR: {bbr} ({' or '.join(bbr_symbols)})")
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Verify requested features against the compiled kernel.config")
    parser.add_argument("specification", type=Path, help="path to build-specifications.json")
    args = parser.parse_args(argv)
    try:
        results = verify(args.specification)
    except (OSError, ValueError) as error:
        print(f"Feature verification failed: {error}", file=sys.stderr)
        return 1

    for result in results:
        print(result)
    image = read_json(args.specification)["image"]
    print(f"Verified compiled features for Linux {image['source_version']} (ARM64, {image['page_kib']} KiB pages).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
