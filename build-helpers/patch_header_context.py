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
    keep = []
    removed = set()
    for line in lines:
        if line.startswith("diff --git "):
            name = line.split()[2].removeprefix("a/")
            anchor = None
            match = None
            if name in ANCHORS and ANCHORS[name] not in (root / name).read_text().splitlines():
                anchor = ANCHORS[name]
        if line.startswith("@@ "):
            match = HEADER.match(line)
            start = len(keep)
        if match and anchor and line.rstrip("\n") == " " + anchor:
            if name in removed:
                raise ValueError(f"Repeated context anchor in {name}")
            a, b, c, d, rest = match.groups()
            if min(int(b), int(d)) < 2:
                raise ValueError(f"Invalid context in {name}")
            keep[start] = f"@@ -{a},{int(b)-1} +{c},{int(d)-1} @@{rest}\n"
            removed.add(name)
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
