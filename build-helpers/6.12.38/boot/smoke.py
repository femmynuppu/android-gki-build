#!/usr/bin/env python3
"""Boot the compiled ARM64 Image in TCG with no host disk, network or shared mounts."""

import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

import radio


def initramfs(binary, modules=None):
    """Write a newc initramfs without privileged host device nodes."""
    archive = bytearray()

    def add(name, mode, data=b"", device=(0, 0)):
        encoded = name.encode() + b"\0"
        fields = (len(archive) + 1, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1,
                  0, len(data), 0, 0, *device, len(encoded), 0)
        archive.extend(b"070701" + "".join(f"{n:08x}" for n in fields).encode() + encoded)
        archive.extend(b"\0" * (-len(archive) % 4))
        archive.extend(data)
        archive.extend(b"\0" * (-len(archive) % 4))

    for name in ("dev", "proc", "sys", "run", "tmp", "etc"):
        add(name, stat.S_IFDIR | 0o755)
    for name, major, minor in (("console", 5, 1), ("null", 1, 3), ("ttyAMA0", 204, 64),
                               ("urandom", 1, 9)):
        add("dev/" + name, stat.S_IFCHR | 0o600, device=(major, minor))
    if modules:
        names = radio.read_modules(modules)
        add("modules", stat.S_IFDIR | 0o755)
        add("load-order", stat.S_IFREG | 0o444, "\n".join(Path(n).stem for n in names).encode())
        for name in names:
            add("modules/" + name, stat.S_IFREG | 0o444, (modules / name).read_bytes())
    add("init", stat.S_IFREG | 0o755, binary)
    add("TRAILER!!!", 0)
    archive.extend(b"\0" * (-len(archive) % 512))
    return archive


def boot(image, log, modules=None):
    image = image.resolve()
    with TemporaryDirectory() as tmp:
        init = Path(tmp) / "init"
        archive = Path(tmp) / "ram.cpio"
        src = Path(__file__).resolve().parent / ("radio/init.go" if modules else "init.go")
        env = dict(os.environ, GOOS="linux", GOARCH="arm64", CGO_ENABLED="0", GOTOOLCHAIN="local")
        subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w",
                        "-o", init, src],
                       cwd=tmp, env=env, check=True)
        archive.write_bytes(initramfs(init.read_bytes(), modules))
        cmd = ["qemu-system-aarch64", "-no-user-config", "-nodefaults",
               "-machine", "virt,gic-version=3", "-cpu", "max", "-accel", "tcg,thread=multi",
               "-m", "1536", "-smp", "2", "-display", "none", "-monitor", "none",
               "-serial", "stdio", "-nic", "none", "-no-reboot",
               "-kernel", image, "-initrd", archive, "-append",
               "console=ttyAMA0,115200 earlycon=pl011,0x09000000 keep_bootcon "
               "rdinit=/init panic=-1 gki_smoketest=1 loglevel=6"]
        with log.open("wb") as out:
            out.write(f"Image SHA-256 {hashlib.sha256(image.read_bytes()).hexdigest()}\n".encode())
            out.flush()
            try:
                result = subprocess.run(cmd, cwd=tmp, stdout=out, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, timeout=180).returncode
            except subprocess.TimeoutExpired:
                result = 124
    text = log.read_text(errors="replace")
    print(text)
    bad = re.search(r"call trace:|kernel panic|\bBUG: |WARNING: CPU:|GKI-CHECK FAIL|Oops:|"
                    r"Unhandled fault|Unable to handle kernel|out of LSM static calls", text, re.I)
    if modules:
        expected = [Path(m["file"]).stem for m in radio.SPEC["modules"]]
        loaded = re.findall(r"^GKI-RADIO LOADED (\S+)", text, re.M)
        problem = re.search(r"GKI-RADIO FAIL|exports protected symbol|Unknown symbol|"
                            r"disagrees about version|version magic .* should be", text, re.I)
        markers = ["GKI-RADIO FINISH success=true", "SOCKET 31 OK", "SOCKET 39 OK",
                   "WIFI wlan0 up/down OK", "WIFI wlan1 up/down OK",
                   "GKI-RADIO TEST HCI OK", "GKI-RADIO TEST NFC OK", "GKI-RADIO TEST WIFI OK",
                   "WIFI wlan0 -> wlan1 3 x 608 bytes verified", "WIFI wlan1 -> wlan0 3 x 608 bytes verified"]
        if result or bad or problem or loaded != expected or any(m not in text for m in markers):
            raise SystemExit(f"radio test failed: {len(loaded)}/{len(expected)} loaded, "
                             f"QEMU exit {result}, diagnostic {bad or problem}")
        print(f"PASS: {len(loaded)} modules, two-way virtual Wi-Fi, virtual Bluetooth controller and NFC query")
        return
    if result or bad or "GKI-CHECK FINISH success=true" not in text:
        raise SystemExit(f"boot verification failed, QEMU exit {result}, diagnostic {bad}")
    if "Key type nomount registered" not in text:
        raise SystemExit("missing NoMount key registration")
    print("Verified boot, LSM registration, TCP traffic and ten ZRAM codecs")


if __name__ == "__main__":
    boot(*map(Path, sys.argv[1:]))
