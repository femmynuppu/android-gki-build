"""Reconcile include-only hunks when two upstream patches share an include anchor."""
import re
import sys
from pathlib import Path

HEADER = re.compile(r"^@@ -(\d+),(\d+) \+(\d+),(\d+) @@(.*)$")


def align(patch, root):
    """Extend context across adjacent include guards without modifying code lines."""
    lines = patch.splitlines(keepends=True)
    output = lines[:]
    start = source = None
    for i, line in enumerate(lines):
        if line.startswith("+++ b/"):
            name = line[6:].split()[0]
            if not re.fullmatch(r"fs/(namei|readdir)\.c", name):
                source = None
                continue
            source = (root / name).read_text().splitlines(keepends=True)
        elif line.startswith("@@ "):
            start = i
        elif source and start is not None and line.startswith("+#include "):
            if i < 2 or lines[i-1] != " #include <linux/uaccess.h>\n" or lines[i+1] != " \n":
                continue
            marker = lines[i-1][1:]
            if source.count(marker) != 1:
                raise ValueError("Expected a single source header")
            k = source.index(marker) + 1
            context = source[k:k+3]
            if not (len(context) == 3 and context[0].startswith("#if")
                    and context[1].startswith("#include <") and context[2].startswith("#endif")):
                continue
            if source[k+3] != "\n":
                continue
            match = HEADER.match(lines[start])
            if not match or any(x.startswith(("+","-")) for x in lines[start+1:i]):
                raise ValueError("Expected a single include addition")
            a,b,c,d,tail = match.groups()
            output[start] = f"@@ -{a},{int(b)+3} +{c},{int(d)+3} @@{tail}\n"
            output[i] = line + "".join(" "+s for s in context)
    return "".join(output)


if __name__ == "__main__":
    sys.stdout.write(align(Path(sys.argv[1]).read_text(), Path.cwd()))
