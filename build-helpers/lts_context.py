#!/usr/bin/env python3
"""Preserve LTS vfs_statx's existing error exit in the SUSFS stat patch."""
from pathlib import Path
import re
import sys

TARGET = "diff --git a/fs/stat.c b/fs/stat.c"
GETATTR = " \terror = vfs_getattr(&path, stat, request_mask, flags);\n"
ERROR_CONTEXT = " \tif (error)\n \t\tgoto out_path;\n"


def adjust(patch: str) -> str:
    start = patch.find(TARGET)
    if start < 0:
        raise ValueError("fs/stat.c diff not found")
    end = patch.find("\ndiff --git ", start + len(TARGET))
    if end < 0:
        end = len(patch)
    section = patch[start:end]

    # The LTS tree already has this check; the non-LTS patch does not.
    if ERROR_CONTEXT in section:
        return patch

    hunk_re = re.compile(
        r"(?m)^(@@ -(\d+),(\d+) \+(\d+),(\d+) @@[^\n]*\n)([\s\S]*?)(?=^@@ |^diff --git |\Z)"
    )
    found = False

    def update(match: re.Match[str]) -> str:
        nonlocal found
        body = match.group(6)
        if GETATTR not in body:
            return match.group(0)
        if body.count(GETATTR) != 1:
            raise ValueError("unexpected vfs_getattr context count")
        found = True
        body = body.replace(GETATTR, GETATTR + ERROR_CONTEXT, 1)
        old_count = int(match.group(3)) + 2
        new_count = int(match.group(5)) + 2
        header = f"@@ -{match.group(2)},{old_count} +{match.group(4)},{new_count} @@{match.group(1).split('@@', 2)[2]}"
        return header + body

    section = hunk_re.sub(update, section)
    if not found:
        raise ValueError("vfs_statx hunk or expected vfs_getattr context not found")
    return patch[:start] + section + patch[end:]


def main() -> int:
    if len(sys.argv) != 3:
        print(f"usage: {sys.argv[0]} INPUT.patch OUTPUT.patch", file=sys.stderr)
        return 2
    source, output = map(Path, sys.argv[1:])
    output.write_text(adjust(source.read_text(encoding="utf-8")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print(f"adjust_lts_stat_patch: {error}", file=sys.stderr)
        raise SystemExit(1)
