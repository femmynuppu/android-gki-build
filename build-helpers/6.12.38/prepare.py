#!/usr/bin/env python3
"""Apply the locked source adapters. Run from the Android common kernel directory."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE.parents[1] / "config/upstream-lock-6.12.38.json").read_text())
PATCHES = Path(os.environ["KERNEL_PATCHES"])


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one occurrence of {old!r}")
    return text.replace(old, new)


def checked_text(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected contents in {path}")
    return data.decode()


def susfs():
    """Use the upstream 6.12 compatibility hunks for the older smaps API."""
    file = Path("50_add_susfs_in_gki-android16-6.12.patch")
    patch = checked_text(file, LOCK["susfs"]["patch_sha256"])
    compat = PATCHES / "next/susfs_fix_patches/stable/v2.4.0" / ("fix_" + file.name)
    # The rollup iterator changed upstream after 6.12.38. Replace exactly the
    # three conflicting hunks before applying the patch, never ignore rejects.
    start = patch.index("@@ -1549,6 +1591,13 @@ static int show_smap(")
    end = patch.index("@@ -2449,6 +2506,9 @@ static ssize_t pagemap_read", start)
    if len(re.findall(r"^@@ ", patch[start:end], re.M)) != 3:
        raise ValueError("unexpected SUSFS patch layout")
    patch = patch[:start] + patch[end:]
    if "#include <linux/dma-buf.h>" not in Path("fs/exec.c").read_text():
        patch = replace_once(patch, "@@ -70,6 +70,9 @@\n #include <linux/rseq.h>\n #include <linux/ksm.h>\n #include <linux/dma-buf.h>\n",
                             "@@ -69,6 +69,9 @@\n #include <linux/user_events.h>\n #include <linux/rseq.h>\n #include <linux/ksm.h>\n")
    file.write_text(patch)
    # ACK renamed the page counter before adopting the new iterator.
    # Adjust only the unchanged context around the upstream hunk.
    compat_text = compat.read_text()
    if "if (!vma_data_pages(vma))" in Path("fs/proc/task_mmu.c").read_text():
        compat_text = replace_once(compat_text, " \tif (!vma_pages(vma))\n", " \tif (!vma_data_pages(vma))\n")
    subprocess.run(["git", "apply", "-"], text=True, input=compat_text, check=True)


def bbr():
    """Use the Android 6.12 TCP plumbing and the current Google BBRv3 algorithm."""
    patch = checked_text(PATCHES / "common/bbrv3/0001-net-tcp-backport-BBRv3-to-android16-6.12.patch",
                         LOCK["kernel_patches"]["bbr3_sha256"])
    # Keep the ACK notification present on the 2025-09 GKI branch.
    patch = replace_once(patch, " \ttcp_rack_update_reo_wnd(sk, &rs);\n \n \tif (tp->tlp_high_seq)",
                         " \ttcp_in_ack_event(sk, flag);\n \n \tif (tp->tlp_high_seq)")
    patch = replace_once(patch, '+\tdefault "bbr3" if DEFAULT_BBR\n', '+\tdefault "bbr3" if DEFAULT_BBR3\n')
    # Use the new implementation below, not the version bundled in the backport.
    start = patch.index("diff --git a/net/ipv4/tcp_bbr3.c ")
    end = patch.index("diff --git a/net/ipv4/tcp_cong.c ", start)
    patch = patch[:start] + patch[end:]
    subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], input=patch, text=True, check=True)
    src = Path("net/ipv4/tcp_bbr3.c")
    checked_text(src, LOCK["bbr3"]["sha256"])
    subprocess.run(["git", "apply", str(HERE / "bbr3-ack.patch")], check=True)


def zram():
    """6.12 uses zcomp_ops instead of the pre-6.12 crypto compressor list."""
    vendor = Path(os.environ["SUKISU_PATCHES"]) / "other/zram"
    directory = Path("drivers/block/zram")
    for name in ("lz4k", "lz4kd"):
        shutil.copyfile(vendor / f"lz4k/include/linux/{name}.h", f"include/linux/{name}.h")
        for file in (vendor / "lz4k/lib" / name).glob("*"):
            if file.suffix == ".h" or file.name in (f"{name}_encode.c", f"{name}_decode.c"):
                shutil.copyfile(file, directory / file.name)
    for file in ("lz4k.h", "lz4k_compress.c", "lz4k_decompress.c"):
        shutil.copyfile(vendor / "lz4k_oplus" / file, directory / file)
    # The codecs expand short-distance matches with fixed-width copies.
    # Their ranges can overlap, which is undefined for __builtin_memcpy.
    for header in ("lz4k_private.h", "lz4kd_private.h", "lz4k.h"):
        path = directory / header
        path.write_text(replace_once(path.read_text(), "__builtin_memcpy(", "__builtin_memmove("))
    template = (HERE / "backend_lz4k.c.in").read_text()
    for name in ("lz4k", "lz4kd", "lz4k_oplus"):
        oplus = name == "lz4k_oplus"
        text = template.replace("@NAME@", name)
        text = text.replace("@HEADER@", '"lz4k.h"' if oplus else f"<linux/{name}.h>")
        text = text.replace("@SIZE@", "2 * PAGE_SIZE" if oplus else f"{name}_encode_state_bytes_min()")
        text = text.replace("@ENCODE@", "lz4k_compress" if oplus else f"{name}_encode")
        text = text.replace("@LIMIT@", "" if oplus else ", 0")
        text = text.replace("@DECODE@", "lz4k_decompress" if oplus else f"{name}_decode")
        (directory / f"backend_{name}.c").write_text(text)
    patch = (HERE / "zram-6.12.patch").read_text()
    ioctl = next((line for line in (directory / "Makefile").read_text().splitlines()
                  if line.startswith("zram-$(CONFIG_ZRAM_ANDROID_IOCTL)")), None)
    if ioctl:
        patch = replace_once(patch, "@@ -9,4 +9,8 @@", "@@ -9,5 +9,9 @@")
        patch = replace_once(patch, "backend_842.o\n \n", "backend_842.o\n " + ioctl + "\n \n")
    subprocess.run(["git", "apply", "-"], input=patch, text=True, check=True)
    # A built-in compressor stack no longer produces these two loadable modules.
    modules = Path("modules.bzl")
    data, removed = re.subn(r'(?m)^[ \t]*"(drivers/block/zram/zram|mm/zsmalloc)\.ko",\n', "", modules.read_text())
    if removed != 4:
        raise ValueError(f"unexpected modules.bzl layout ({removed} entries)")
    modules.write_text(data)


if __name__ == "__main__":
    {"susfs": susfs, "bbr": bbr, "zram": zram}[sys.argv[1]]()
