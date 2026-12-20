"""Package only the Kyroo runtime, with stable ordering, permissions and timestamps."""
from hashlib import sha256
from pathlib import Path
import stat
import struct
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
MODULE = ROOT / "module"
NAME = "KYRO-13T-v2.0.0-alpha.11"
FILES = """module.prop customize.sh boot-completed.sh uninstall.sh kyroo.sh
lib/config.sh lib/control.sh lib/memory.sh lib/monitor.sh lib/perf.sh lib/sample.sh lib/generate.sh lib/options.sh lib/render.sh
bin/kyroo-metrics webroot/index.html webroot/style.css webroot/app.js""".split()


def validate_elf(binary):
    if binary[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", binary, 18)[0] != 183:
        raise ValueError("Expected an ELF64 AArch64 executable")
    offset, = struct.unpack_from("<Q", binary, 32)
    step, count = struct.unpack_from("<HH", binary, 54)
    if not count or step < 56 or offset + step * count > len(binary):
        raise ValueError("Invalid program headers")
    if any(struct.unpack_from("<I", binary, offset + step * idx)[0] == 3 for idx in range(count)):
        raise ValueError("Dynamic interpreter detected")


def package():
    out = ROOT / "release"
    out.mkdir(exist_ok=True)
    dest = out / (NAME + ".zip")
    sources = {}
    for name in FILES:
        source = MODULE / name
        if not source.is_file() or source.is_symlink() or source.resolve() != source:
            raise ValueError(f"Invalid runtime entry {name}")
        data = source.read_bytes()
        if not data or (name.endswith((".prop", ".sh")) and b"\r" in data):
            raise ValueError(f"Invalid file contents {name}")
        sources[name] = data
    validate_elf(sources["bin/kyroo-metrics"])
    if not sources["module.prop"].startswith(b"id=kyroo_13t\n"):
        raise ValueError("Unexpected module id")
    with ZipFile(dest, "w") as z:
        for name, data in sources.items():
            entry = ZipInfo(name, (2026, 12, 18, 0, 0, 0))
            entry.create_system = 3
            mode = 0o750 if name.endswith(".sh") or name.startswith("bin/") else 0o644
            entry.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(dest) as z:
        if z.testzip() or z.namelist() != FILES or any(z.read(n) != sources[n] for n in FILES):
            raise ValueError("ZIP verification failed")
    digest = sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".zip.sha256").write_text(f"{digest}  {dest.name}\n")
    print(dest, dest.stat().st_size, "bytes", digest)


if __name__ == "__main__":
    package()
