"""Build a deterministic, source-complete KYRO Alpha 11 archive.

Run with Python 3 from either the development checkout or an extracted source ZIP:
    python3 source_archive.py
The resulting source archive is written to release/ beside the source tree.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path, PurePosixPath
import runpy
import stat
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
ARCHIVE_NAME = "KYRO-13T-v2.0.0-alpha.11-source"
ARCHIVE_ROOT = ARCHIVE_NAME + "/"
TIMESTAMP = (2026, 12, 18, 0, 0, 0)
MANIFEST = "SOURCE-MANIFEST.sha256"

# Exact source allowlist. No recursive traversal is used, so old releases,
# vendor checkouts, editor state, secrets, and build caches cannot leak in.
FILES = (
    ("README-SOURCE.md", "README.md"),
    ("ALPHA11.md", "ALPHA11.md"),
    ("ARSITEKTUR-KYRO.md", "ARSITEKTUR-KYRO.md"),
    ("ALPHA9.md", "ALPHA9.md"),
    ("BUILD-ALPHA9.md", "BUILD-ALPHA9.md"),
    ("REA-PERFMTK-17.3.md", "REA-PERFMTK-17.3.md"),
    ("REA-PERFMTK-17.3.json", "REA-PERFMTK-17.3.json"),
    ("BUILD-ALPHA11.md", "BUILD-ALPHA11.md"),
    (".gitignore", ".gitignore"),
    ("package.py", "package.py"),
    ("source_archive.py", "source_archive.py"),
    ("metrics/README.md", "metrics/README.md"),
    ("metrics/.gitignore", "metrics/.gitignore"),
    ("metrics/Cargo.toml", "metrics/Cargo.toml"),
    ("metrics/Cargo.lock", "metrics/Cargo.lock"),
    ("metrics/build.sh", "metrics/build.sh"),
    ("metrics/src/main.rs", "metrics/src/main.rs"),
    ("ui/app.ts", "ui/app.ts"),
    ("ui/tsconfig.json", "ui/tsconfig.json"),
    ("tests/backup8.py", "tests/backup8.py"),
    ("tests/generate8.py", "tests/generate8.py"),
    ("tests/integration.py", "tests/integration.py"),
    ("tests/memory_test.sh", "tests/memory_test.sh"),
    ("tests/options8.py", "tests/options8.py"),
    ("tests/perf-engine.sh", "tests/perf-engine.sh"),
    ("tests/render8.py", "tests/render8.py"),
    ("tests/heat10.py", "tests/heat10.py"),
    ("tests/thermal9.py", "tests/thermal9.py"),
    ("tests/web.cjs", "tests/web.cjs"),
)


def runtime_files() -> tuple[str, ...]:
    package = runpy.run_path(str(ROOT / "package.py"))
    names = package.get("FILES")
    if not isinstance(names, list) or not names or len(names) != len(set(names)):
        raise ValueError("package.py must expose a unique runtime FILES allowlist")
    return tuple(f"module/{name}" for name in names)


def source_entries() -> dict[str, bytes]:
    entries: dict[str, bytes] = {}
    for relative in runtime_files():
        entries[relative] = read_source(relative)
    for source, archived in FILES:
        if archived == "README.md":
            source = "README-SOURCE.md" if (ROOT / "README-SOURCE.md").is_file() else "README.md"
        if archived in entries or archived == MANIFEST:
            raise ValueError(f"Duplicate archive path: {archived}")
        entries[archived] = read_source(source)
    return entries


def read_source(relative: str) -> bytes:
    path = PurePosixPath(relative)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"Unsafe source path: {relative}")
    source = ROOT.joinpath(*path.parts)
    if source.is_symlink() or not source.is_file() or source.resolve() != source:
        raise ValueError(f"Missing or unsafe source file: {relative}")
    data = source.read_bytes()
    if not data:
        raise ValueError(f"Empty source file: {relative}")
    return data


def entry_mode(name: str) -> int:
    if name.startswith("module/bin/") or name.endswith(".sh"):
        return 0o755
    return 0o644


def write_deterministic_zip(path: Path, entries: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as archive:
        ordered = dict(entries)
        manifest_rows = [
            f"{sha256(data).hexdigest()}  {name}\n"
            for name, data in sorted(entries.items())
        ]
        ordered[MANIFEST] = "".join(manifest_rows).encode("ascii")
        ordered = dict(sorted(ordered.items()))
        for relative, data in ordered.items():
            name = ARCHIVE_ROOT + relative
            info = ZipInfo(name, TIMESTAMP)
            info.create_system = 3
            info.compress_type = ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | entry_mode(relative)) << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def verify_archive(path: Path, entries: dict[str, bytes]) -> None:
    with ZipFile(path) as archive:
        expected = [ARCHIVE_ROOT + name for name in sorted((*entries.keys(), MANIFEST))]
        if archive.testzip() is not None or archive.namelist() != expected:
            raise ValueError("Source archive structure or CRC check failed")
        for name, data in entries.items():
            if archive.read(ARCHIVE_ROOT + name) != data:
                raise ValueError(f"Source archive content mismatch: {name}")
        manifest = archive.read(ARCHIVE_ROOT + MANIFEST).decode("ascii")
        expected_manifest = "".join(
            f"{sha256(data).hexdigest()}  {name}\n"
            for name, data in sorted(entries.items())
        )
        if manifest != expected_manifest:
            raise ValueError("Internal SHA-256 manifest mismatch")
        if any("/target/" in item or "/__pycache__/" in item for item in expected):
            raise ValueError("Build cache was included in the source archive")


def verify_runtime_if_present(entries: dict[str, bytes]) -> None:
    """When built in the checkout, compare packaged runtime bytes to its ZIP."""
    package = runpy.run_path(str(ROOT / "package.py"))
    runtime_zip = ROOT / "release" / (package["NAME"] + ".zip")
    if not runtime_zip.is_file():
        return
    with ZipFile(runtime_zip) as archive:
        if archive.testzip() is not None:
            raise ValueError("Existing KernelSU runtime ZIP failed CRC verification")
        expected = tuple(package["FILES"])
        if archive.namelist() != list(expected):
            raise ValueError("Existing KernelSU runtime ZIP has an unexpected file list")
        for relative in expected:
            source_name = f"module/{relative}"
            if entries[source_name] != archive.read(relative):
                raise ValueError(f"Source does not match Alpha 11 runtime ZIP: {relative}")


def main() -> None:
    entries = source_entries()
    verify_runtime_if_present(entries)
    output = ROOT / "release" / f"{ARCHIVE_NAME}.zip"
    write_deterministic_zip(output, entries)
    verify_archive(output, entries)
    digest = sha256(output.read_bytes()).hexdigest()
    checksum = output.with_suffix(".zip.sha256")
    checksum.write_text(f"{digest}  {output.name}\n", encoding="ascii")
    print(f"{output} {output.stat().st_size} bytes {digest}")
    print(f"{checksum}")
    print(f"{len(entries)} source files plus {MANIFEST}")


if __name__ == "__main__":
    main()
