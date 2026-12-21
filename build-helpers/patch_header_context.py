"""Align unmodified trace include context with the headers in an ACK checkout."""
from pathlib import Path
import re
import sys
from lts_context import adjust as align_stat

HEADER = re.compile(r"^@@ -(\d+),(\d+) \+(\d+),(\d+) @@(.*)$")
ANCHORS = {"fs/namespace.c": "#include <trace/hooks/blk.h>",
           "fs/proc/task_mmu.c": "#include <trace/hooks/mm.h>"}


def adjust(patch, root):
    """Only remove absent context lines. Never modify additions or deletions."""
    lines = patch.splitlines(keepends=True)
    start = match = anchor = None
    removed_in_hunk = 0
    keep = []
    removed = set()
    for line in lines:
        if line.startswith("diff --git "):
            name = line.split()[2].removeprefix("a/")
            anchor = None
            match = None
            if name in ANCHORS:
                source = set((root / name).read_text().splitlines())
                anchor = {ANCHORS[name]} - source
                if name == "fs/namespace.c":
                    anchor |= {"#include <trace/hooks/fs.h>"} - source
        if line.startswith("@@ "):
            match = HEADER.match(line)
            start = len(keep)
            removed_in_hunk = 0
        if match and anchor and line.startswith(" ") and line[1:].rstrip("\n") in anchor:
            if (name, line) in removed:
                raise ValueError(f"Repeated context anchor in {name}")
            a, b, c, d, rest = match.groups()
            removed_in_hunk += 1
            if min(int(b), int(d)) <= removed_in_hunk:
                raise ValueError(f"Invalid context in {name}")
            keep[start] = f"@@ -{a},{int(b)-removed_in_hunk} +{c},{int(d)-removed_in_hunk} @@{rest}\n"
            removed.add((name,line))
            continue
        keep.append(line)
    return "".join(keep)


if __name__ == "__main__":
    target = Path(sys.argv[1])
    before = target.read_text()
    after = adjust(before, Path.cwd())
    if ("-5.15.patch" in target.name or "-5.10.patch" in target.name) and (
            "error = vfs_getattr(&path, stat, request_mask, flags);\n\tif (error)\n\t\tgoto out_path;"
            in Path("fs/stat.c").read_text()):
        after = align_stat(after)
    if before != after:
        target.write_text(after)
        print("Aligned the patch context with this branch's trace header list.")
