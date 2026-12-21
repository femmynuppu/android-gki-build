#!/bin/bash
# fix-susfs-compat.sh — Runtime SUSFS kernel compatibility fixes
# Called by build workflows after patches are applied.
# Fixes sublevel-dependent issues that can't be in static patches.
# Idempotent: safe to run multiple times on the same tree.
#
# Usage: fix-susfs-compat.sh <kernel_common_dir> <sublevel> <android_ver> <kernel_ver> <kernel_patches_dir>

KERNEL_DIR="$1"   # e.g., /path/to/common
SUBLEVEL="$2"     # e.g., 107, 209, 246
ANDROID_VER="$3"  # e.g., android12
KERNEL_VER="$4"   # e.g., 5.10
PATCHES_DIR="$5"  # reserved — not currently used

if [ -z "$KERNEL_DIR" ] || [ ! -d "$KERNEL_DIR" ]; then
    echo "fix-susfs-compat: ERROR: kernel dir '$KERNEL_DIR' not found" >&2
    exit 1
fi

echo "fix-susfs-compat: kernel=$KERNEL_DIR sublevel=$SUBLEVEL android=$ANDROID_VER kver=$KERNEL_VER"

# ---------------------------------------------------------------------------
# Fix 1: show_pad: label missing from fs/proc/task_mmu.c
# Needed when the 50_ patch adds a 'goto show_pad;' but the label itself
# isn't present in the source (android12-5.10 sublevels < 218).
# ---------------------------------------------------------------------------
TMU="$KERNEL_DIR/fs/proc/task_mmu.c"
if [ -f "$TMU" ]; then
    # Earlier ACKs use vm_end directly. Only use the unpadded end when
    # the target tree has no page-size migration API at all.
    if grep -qF 'VMA_PAD_START(vma)' "$TMU" && ! grep -rq 'define VMA_PAD_START' "$KERNEL_DIR/include/linux"; then
        sed -i 's/VMA_PAD_START(vma)/vma->vm_end/g' "$TMU"
    fi
    if grep -q 'goto show_pad;' "$TMU" && ! grep -q '^show_pad:' "$TMU"; then
        echo "fix-susfs-compat: injecting show_pad: label in task_mmu.c (sublevel $SUBLEVEL)"
        sed -i '/show_smap_vma_flags(m, vma);/,/return 0;/{/return 0;/i\show_pad:
        }' "$TMU"
    fi
    # Suppress -Wunused-label on show_pad regardless of goto presence
    if grep -q '^show_pad:' "$TMU" && ! grep -q 'show_pad:.*__attribute__' "$TMU"; then
        echo "fix-susfs-compat: marking show_pad: as maybe-unused in task_mmu.c"
        sed -i 's/^show_pad:$/show_pad: __attribute__((__unused__));/' "$TMU"
    fi
else
    echo "fix-susfs-compat: task_mmu.c not found — skipping show_pad fix"
fi

# ---------------------------------------------------------------------------
# Fix 2: fdinfo.c — inotify_mark_user_mask() fallback
# The helper was backported mid-stable (~5.10.68+). On older sublevels
# the function is absent, causing a link error. Replace the call with
# the direct field access it wraps.
# Guard: only act when the call-site is present but the definition is absent.
# ---------------------------------------------------------------------------
FDINFO="$KERNEL_DIR/fs/notify/fdinfo.c"
if [ -f "$FDINFO" ]; then
    if grep -q 'inotify_mark_user_mask(mark)' "$FDINFO"; then
        if ! grep -rq 'static.*inotify_mark_user_mask\|^u32 inotify_mark_user_mask' "$KERNEL_DIR/fs/notify/"; then
            echo "fix-susfs-compat: replacing inotify_mark_user_mask(mark) with mark->mask in fdinfo.c"
            sed -i 's/inotify_mark_user_mask(mark)/mark->mask/g' "$FDINFO"
        else
            echo "fix-susfs-compat: inotify_mark_user_mask defined — no fallback needed"
        fi
    fi
else
    echo "fix-susfs-compat: fdinfo.c not found — skipping inotify_mark_user_mask fix"
fi

# ---------------------------------------------------------------------------
# Fix 3: fdinfo.c — old-style 'u32 mask' declaration (sublevel ≤ 117)
# Early 5.10 sublevels declare 'u32 mask = mark->mask & IN_ALL_EVENTS;'
# before the SUSFS injected code, producing a C89 "declaration after
# statement" error. Delete the declaration and replace bare 'mask' refs.
# ---------------------------------------------------------------------------
if [ -f "$FDINFO" ]; then
    if grep -q 'u32 mask = mark->mask & IN_ALL_EVENTS;' "$FDINFO"; then
        echo "fix-susfs-compat: fixing u32 mask declaration in fdinfo.c (sublevel $SUBLEVEL)"
        # Remove the declaration
        sed -i '/u32 mask = mark->mask & IN_ALL_EVENTS;/d' "$FDINFO"
        # Single-line seq_printf variant: s_dev, mask)
        sed -i 's/s_dev, mask)/s_dev, mark->mask)/g' "$FDINFO"
        # Multi-line seq_printf variant: leading whitespace + mask, mark->ignored_mask
        sed -i 's/^\([[:space:]]*\)mask, mark->ignored_mask/\1mark->mask, mark->ignored_mask/' "$FDINFO"
    else
        echo "fix-susfs-compat: fdinfo.c u32 mask declaration not present — OK"
    fi
fi

# ---------------------------------------------------------------------------
# Fix 4: fdinfo.c — 'out_seq_printf:' label missing trailing semicolon
# C requires a statement after a label. The SUSFS patch may inject the
# label without a semicolon on older sublevels.
# ---------------------------------------------------------------------------
if [ -f "$FDINFO" ]; then
    # Match lines that have ONLY the label (no trailing semicolon)
    if grep -qE '^[[:space:]]*out_seq_printf:[[:space:]]*$' "$FDINFO"; then
        echo "fix-susfs-compat: adding semicolon after out_seq_printf: label in fdinfo.c"
        sed -i 's/^\([[:space:]]*\)out_seq_printf:[[:space:]]*$/\1out_seq_printf: ;/' "$FDINFO"
    else
        echo "fix-susfs-compat: out_seq_printf: label OK (already has semicolon or absent)"
    fi
fi

# ---------------------------------------------------------------------------
# Fix 5: susfs.c — i_uid_into_mnt / i_user_ns() fallback
# These helpers were backported mid-5.15 and are absent from 5.10 kernels
# that don't carry the backport. Fall back to direct i_uid field access.
# Guard: check for i_user_ns in include/linux/fs.h.
# ---------------------------------------------------------------------------
SUSFS_C="$KERNEL_DIR/fs/susfs.c"
if [ -f "$SUSFS_C" ]; then
    if ! grep -q 'i_user_ns' "$KERNEL_DIR/include/linux/fs.h" 2>/dev/null; then
        if grep -q 'i_uid_into_mnt' "$SUSFS_C"; then
            echo "fix-susfs-compat: replacing i_uid_into_mnt() calls in susfs.c (i_user_ns absent)"
            sed -i 's/i_uid_into_mnt(i_user_ns(&fi->inode), &fi->inode)\.val/fi->inode.i_uid.val/g' "$SUSFS_C"
            sed -i 's/i_uid_into_mnt(i_user_ns(inode), inode)\.val/inode->i_uid.val/g' "$SUSFS_C"
        fi
    else
        echo "fix-susfs-compat: i_user_ns present — i_uid_into_mnt fix not needed"
    fi
else
    echo "fix-susfs-compat: susfs.c not found — skipping i_uid_into_mnt fix"
fi

# ---------------------------------------------------------------------------
# Fix 6: setuid_hook.c — duplicate ksu_handle_setresuid on >= 6.8 kernels
# SukiSU builtin branch defines ksu_handle_setresuid in both the SUSFS
# #else block AND a separate 6.8+ MANUAL_HOOK block. When both
# CONFIG_KSU_SUSFS and CONFIG_KSU_MANUAL_HOOK are defined, both compile,
# causing a redefinition error. Remove the 6.8+ block.
# ---------------------------------------------------------------------------
SETUID="$KERNEL_DIR/drivers/kernelsu/setuid_hook.c"
if [ -f "$SETUID" ]; then
    DUPS=$(grep -c 'int ksu_handle_setresuid' "$SETUID")
    if [ "$DUPS" -gt 1 ]; then
        echo "fix-susfs-compat: removing duplicate ksu_handle_setresuid (6.8+ MANUAL_HOOK block)"
        python3 - "$SETUID" << 'PYEOF'
import sys
path = sys.argv[1]
with open(path) as f:
    lines = f.readlines()
start = next((i for i, l in enumerate(lines) if 'KERNEL_VERSION(6, 8, 0)' in l), None)
if start is not None:
    depth, end = 0, None
    for i in range(start, len(lines)):
        stripped = lines[i].strip()
        if stripped.startswith('#if'):
            depth += 1
        elif stripped.startswith('#endif'):
            depth -= 1
            if depth == 0:
                end = i
                break
    if end is not None:
        del lines[start:end+1]
        while lines and lines[-1].strip() == '':
            lines.pop()
        lines.append('\n')
        with open(path, 'w') as f:
            f.writelines(lines)
        print(f"  removed lines {start+1}-{end+1}")
PYEOF
    else
        echo "fix-susfs-compat: setuid_hook.c — no duplicate ksu_handle_setresuid"
    fi
else
    echo "fix-susfs-compat: setuid_hook.c not found — skipping"
fi

# ---------------------------------------------------------------------------
# Fix 7: susfs_compat.mk — strip upstream intentional build suspension directives
# ---------------------------------------------------------------------------
for mk in "$KERNEL_DIR/drivers/kernelsu/tools/susfs_compat.mk" "$KERNEL_DIR/../KernelSU/kernel/tools/susfs_compat.mk"; do
    if [ -f "$mk" ]; then
        if grep -q "Please wait susfs update" "$mk"; then
            sed -i '/Please wait susfs update/d' "$mk"
            echo "fix-susfs-compat: sanitized upstream build suspension in $mk"
        fi
    fi
done

# ---------------------------------------------------------------------------
# Fix 8: susfs.c — prevent sus_path self-lockout regression (SUSFS v2.4.0)
# In SUSFS v2.4.0, susfs_is_inode_sus_path() hides paths from all UIDs >= 10000
# unless susfs_is_uid_allowed_for_sus_path(uid) returns true. When the supercall
# dispatcher lacks CMD_SUSFS_SET_SUS_PATH_UID_FILTER (e.g. BakaSU), the bitmap
# is never populated and all apps are locked out of their own files.
# Restore the inode ownership check inside susfs_is_inode_sus_path() so that an
# application is never locked out of its own files/directories if it owns the inode.
# ---------------------------------------------------------------------------
SUSFS_C="$KERNEL_DIR/fs/susfs.c"
if [ -f "$SUSFS_C" ]; then
    if grep -q "susfs_is_inode_sus_path" "$SUSFS_C"; then
        if grep -q "Prevent self-lockout" "$SUSFS_C"; then
            echo "fix-susfs-compat: susfs.c — self-lockout fix already applied"
        else
            echo "fix-susfs-compat: restoring inode ownership check in susfs.c (prevent self-lockout)"
            python3 - "$SUSFS_C" << 'PYEOF'
import sys, re

path = sys.argv[1]
with open(path, "r") as f:
    content = f.read()

if "Prevent self-lockout" in content:
    sys.exit(0)

fn_idx = content.find("susfs_is_inode_sus_path")
if fn_idx == -1:
    sys.exit(0)

open_brace = content.find("{", fn_idx)
if open_brace == -1:
    sys.exit(0)

depth = 0
close_brace = -1
for i in range(open_brace, len(content)):
    if content[i] == "{":
        depth += 1
    elif content[i] == "}":
        depth -= 1
        if depth == 0:
            close_brace = i
            break

if close_brace == -1:
    sys.exit(0)

fn_body = content[fn_idx:close_brace+1]

# 1. Non-FUSE / general inode check right after `if (uid < 10000) { return false; }`
p1 = r"([ \t]*if\s*\(\s*uid\s*<\s*10000\s*\)\s*\{[\s\S]*?return\s+false\s*;\s*\n[ \t]*\})"
m1 = re.search(p1, fn_body)
if not m1:
    print("  warning: uid < 10000 check not found in susfs_is_inode_sus_path()")
    sys.exit(0)

first_line1 = m1.group(0).split("\n")[0]
indent1 = first_line1[:len(first_line1) - len(first_line1.lstrip())] or "\t"
sub_indent1 = indent1 + ("\t" if "\t" in indent1 else "    ")
inject1 = f"\n\n{indent1}/* Prevent self-lockout: never hide sus_path from the inode owner */\n{indent1}if (uid_eq(inode->i_uid, current_fsuid())) {{\n{sub_indent1}return false;\n{indent1}}}"

# 2. FUSE fi->inode check right after `if (!fi || !fi->inode.i_mapping) { ... return false; }`
p2 = r"([ \t]*if\s*\(\s*!fi\s*\|\|\s*!fi->inode\.i_mapping\s*\)\s*\{[\s\S]*?return\s+false\s*;\s*\n[ \t]*\})"
m2 = re.search(p2, fn_body)
if m2:
    first_line2 = m2.group(0).split("\n")[0]
    indent2 = first_line2[:len(first_line2) - len(first_line2.lstrip())] or (indent1 + "\t")
    sub_indent2 = indent2 + ("\t" if "\t" in indent2 else "    ")
    inject2 = f"\n\n{indent2}if (uid_eq(fi->inode.i_uid, current_fsuid())) {{\n{sub_indent2}return false;\n{indent2}}}"
    fn_body = fn_body[:m2.end()] + inject2 + fn_body[m2.end():]

fn_body = fn_body[:m1.end()] + inject1 + fn_body[m1.end():]

new_content = content[:fn_idx] + fn_body + content[close_brace+1:]
with open(path, "w") as f:
    f.write(new_content)
print("  injected inode ownership checks in susfs_is_inode_sus_path()")
PYEOF
        fi
    else
        echo "fix-susfs-compat: susfs_is_inode_sus_path not found in susfs.c — skipping self-lockout fix"
    fi
else
    echo "fix-susfs-compat: susfs.c not found — skipping self-lockout fix"
fi

echo "fix-susfs-compat: done"
exit 0
