"""Verify and stage pinned, native-architecture Pandoc 3.14 private engines."""
import argparse
import hashlib
import json
import os
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "3.14"
ASSET = f"pandoc-{VERSION}-linux-amd64.tar.gz"
MEMBER = f"pandoc-{VERSION}/bin/pandoc"
TARGETS = {
    "x86_64-unknown-linux-gnu": {
        "asset": f"pandoc-{VERSION}-linux-amd64.tar.gz",
        "size": 36_635_549,
        "sha256": "c5f4720cdefb3f7bdc5d07202ef579feef0d1370773c873804dd8fdaa8c4f1b8",
        "member": f"pandoc-{VERSION}/bin/pandoc",
        "executable": "engines/pandoc/bin/pandoc",
        "archive": "tar",
    },
    "aarch64-unknown-linux-gnu": {
        "asset": f"pandoc-{VERSION}-linux-arm64.tar.gz",
        "size": 39_208_196,
        "sha256": "c692f3d78a415741bbbac4cdbbbe26fa7edca1f43d2301b982fbf4009cc8cf7f",
        "member": f"pandoc-{VERSION}/bin/pandoc",
        "executable": "engines/pandoc/bin/pandoc",
        "archive": "tar",
    },
    "aarch64-apple-darwin": {
        "asset": f"pandoc-{VERSION}-arm64-macOS.zip",
        "size": 43_712_865,
        "sha256": "58d6593884fec9d4424b641b92503c316d9c36decb2891ff8d73ae74dd3b6304",
        "member": f"pandoc-{VERSION}-arm64/bin/pandoc",
        "executable": "engines/pandoc/bin/pandoc",
        "archive": "zip",
    },
    "x86_64-pc-windows-msvc": {
        "asset": f"pandoc-{VERSION}-windows-x86_64.zip",
        "size": 43_614_099,
        "sha256": "0144b96e8c7b023fd382ec5ef5bdc475e873f1019d6fa72502492df2c9a94a3b",
        "member": f"pandoc-{VERSION}/pandoc.exe",
        "executable": "engines/pandoc/bin/pandoc.exe",
        "archive": "zip",
    },
}
DEFAULT_TARGET = "x86_64-unknown-linux-gnu"
ARCHIVE_SIZE = TARGETS[DEFAULT_TARGET]["size"]
ARCHIVE_SHA256 = TARGETS[DEFAULT_TARGET]["sha256"]
SOURCE_ASSET = f"pandoc-{VERSION}.tar.gz"
SOURCE_SIZE = 7_562_354
SOURCE_SHA256 = "94804ddd05c67e9ad91740e7c010ba4ed4da96fada0f0b66d668e90cdd8aea38"
COPYING_SHA256 = "3ebfbf9235b049d384cdba5a66a1a3434bb544391e720b76faa8e1b3ee61a4e5"
COPYRIGHT_SHA256 = "842e33ef01625e93f85bebb8bac83aa570186b7aa77a09971257cc29f8f60740"
# Pandoc 3.14 Windows x64's verified upstream executable is 240,978,696
# bytes; compressed release ZIP is only about 42 MiB. Keep the extracted bound
# high enough for the pinned native executable while still limiting unpacking.
MAX_BINARY_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def verified_notice_bytes(path, expected_sha256):
    """Verify pinned UTF-8 text notices independent of checkout line endings."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("Pandoc redistribution notice must be a regular file")
    normalized = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if hashlib.sha256(normalized).hexdigest() != expected_sha256:
        raise ValueError(f"Pandoc redistribution notice failed verification: {path.name}")
    return normalized


def provenance(target=DEFAULT_TARGET, source_sha256=SOURCE_SHA256):
    spec = TARGETS[target]
    return {
        "schema_version": 1,
        "upstream_release": f"https://github.com/jgm/pandoc/releases/tag/{VERSION}",
        "asset": spec["asset"],
        "asset_sha256": spec["sha256"],
        "source_archive": f"https://hackage.haskell.org/package/pandoc-{VERSION}/{SOURCE_ASSET}",
        "source_sha256": source_sha256,
        "target": target,
    }


def descriptor(binary_sha256, target=DEFAULT_TARGET):
    executable = TARGETS[target]["executable"]
    return {
        "schema_version": 1,
        "engines": [
            {
                "id": "document-pandoc",
                "version": VERSION,
                "executable": executable,
                "sha256": binary_sha256,
                "license": "GPL-2.0-or-later",
                "capabilities": [
                    {
                        "format": "TXT, Markdown, HTML, DOCX, ODT, EPUB, LaTeX",
                        "direction": "structural conversion",
                        "operation": "bounded offline conversion",
                        "engine": f"Pandoc {VERSION}",
                        "limitations": "Requires the app-relative private pack; not layout-preserving and does not render PDF.",
                        "fixture": "Document Studio structural conversion fixtures",
                    }
                ],
                "timeout_ms": 90_000,
                "max_stdin_bytes": 33_554_432,
                "max_stdout_bytes": 67_108_864,
                "max_stderr_bytes": 1_048_576,
                "environment_allowlist": [],
                "health_check_args": ["--version"],
            }
        ],
    }


def verify_archive(path, size=ARCHIVE_SIZE, sha256=ARCHIVE_SHA256):
    if not path.is_file() or path.stat().st_size != size:
        raise ValueError("Pandoc release asset size differs from the pinned release")
    if digest(path) != sha256:
        raise ValueError("Pandoc release asset SHA-256 differs from the pinned release")


def verify_source(path, size=SOURCE_SIZE, sha256=SOURCE_SHA256):
    if not path.is_file() or path.stat().st_size != size:
        raise ValueError("Pandoc corresponding source archive size differs from the pinned release")
    if digest(path) != sha256:
        raise ValueError("Pandoc corresponding source archive SHA-256 differs from the pinned release")


def extract_binary(archive_path, destination, target=DEFAULT_TARGET):
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        spec = TARGETS[target]

        def copy_bounded(source, declared_size):
            written = 0
            with source, destination.open("xb") as output:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    written += len(chunk)
                    if written > declared_size or written > MAX_BINARY_BYTES:
                        raise ValueError("Pandoc executable exceeded its declared size")
                    output.write(chunk)
            if written != declared_size:
                raise ValueError("Pandoc executable was truncated in its source archive")

        if spec["archive"] == "tar":
            with tarfile.open(archive_path, "r:gz") as archive:
                matches = [member for member in archive.getmembers() if member.name == spec["member"]]
                if len(matches) != 1:
                    raise ValueError("Pandoc archive must contain exactly one pinned executable")
                member = matches[0]
                if not member.isfile() or member.size == 0 or member.size > MAX_BINARY_BYTES:
                    raise ValueError("Pandoc archive executable is not a bounded regular file")
                source = archive.extractfile(member)
                if source is None:
                    raise ValueError("Pandoc executable could not be read from its archive")
                copy_bounded(source, member.size)
            os.chmod(destination, 0o755)
        else:
            with zipfile.ZipFile(archive_path) as archive:
                matches = [member for member in archive.infolist() if member.filename == spec["member"]]
                if len(matches) != 1:
                    raise ValueError("Pandoc archive must contain exactly one pinned executable")
                member = matches[0]
                mode = member.external_attr >> 16
                file_type = stat.S_IFMT(mode)
                if file_type not in (0, stat.S_IFREG) or member.file_size == 0 or member.file_size > MAX_BINARY_BYTES:
                    raise ValueError("Pandoc archive executable is not a bounded regular file")
                copy_bounded(archive.open(member), member.file_size)
            # Pandoc's pinned macOS ZIP does not consistently preserve the
            # executable bit in external_attr. The release asset and the
            # exact member path have already passed SHA-256 and archive-type
            # verification, so restore the required native executable mode
            # when staging it on Unix. Windows does not use POSIX mode bits.
            if os.name == "posix" and target == "aarch64-apple-darwin":
                os.chmod(destination, 0o755)
    except Exception:
        destination.unlink(missing_ok=True)
        raise

def verify_pack(pack, engine_sha256=None, source_sha256=SOURCE_SHA256, target=DEFAULT_TARGET):
    engines = pack / "engines"
    executable = pack / TARGETS[target]["executable"]
    manifest_path = engines / "manifest.json"
    if engines.is_symlink() or not engines.is_dir():
        raise ValueError("Pandoc pack is missing its regular engines directory")
    actual_entries = {
        path.relative_to(pack).as_posix()
        for path in pack.rglob("*")
        if path.is_file() or path.is_symlink()
    }
    expected_entries = {
        "engines/manifest.json",
        "engines/pandoc-provenance.json",
        TARGETS[target]["executable"],
        "third-party/Pandoc/COPYING.md",
        "third-party/Pandoc/COPYRIGHT",
        f"third-party/Pandoc/{SOURCE_ASSET}",
    }
    if actual_entries != expected_entries:
        raise ValueError("Pandoc pack contains missing or unexpected files")
    if executable.is_symlink() or not executable.is_file():
        raise ValueError("Pandoc pack executable must be a regular file")
    actual_hash = digest(executable)
    if engine_sha256 is not None and actual_hash != engine_sha256:
        raise ValueError("Pandoc executable hash does not match the pack descriptor")
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Pandoc engine manifest must be a regular file")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest != descriptor(actual_hash, target):
        raise ValueError("Pandoc engine descriptor is invalid")
    provenance_path = engines / "pandoc-provenance.json"
    if provenance_path.is_symlink() or not provenance_path.is_file():
        raise ValueError("Pandoc provenance record must be a regular file")
    if json.loads(provenance_path.read_text(encoding="utf-8")) != provenance(target, source_sha256):
        raise ValueError("Pandoc provenance record is invalid")
    for name, expected in (("COPYING.md", COPYING_SHA256), ("COPYRIGHT", COPYRIGHT_SHA256)):
        notice = pack / "third-party" / "Pandoc" / name
        if notice.is_symlink() or not notice.is_file() or digest(notice) != expected:
            raise ValueError(f"Pandoc redistribution notice failed verification: {name}")
    source = pack / "third-party" / "Pandoc" / SOURCE_ASSET
    if source.is_symlink() or not source.is_file() or digest(source) != source_sha256:
        raise ValueError("Pandoc corresponding source archive failed verification")


def create_pack(
    archive,
    destination,
    source_archive,
    archive_size=ARCHIVE_SIZE,
    archive_sha256=ARCHIVE_SHA256,
    source_size=SOURCE_SIZE,
    source_sha256=SOURCE_SHA256,
    target=DEFAULT_TARGET,
):
    verify_archive(archive, archive_size, archive_sha256)
    verify_source(source_archive, source_size, source_sha256)
    destination.mkdir(parents=True, exist_ok=False)
    try:
        executable = destination / TARGETS[target]["executable"]
        extract_binary(archive, executable, target)
        executable_hash = digest(executable)
        (destination / "engines" / "manifest.json").write_text(
            json.dumps(descriptor(executable_hash, target), indent=2) + "\n", encoding="utf-8"
        )
        (destination / "engines" / "pandoc-provenance.json").write_text(
            json.dumps(provenance(target, source_sha256), indent=2) + "\n", encoding="utf-8"
        )
        notice_dir = destination / "third-party" / "Pandoc"
        notice_dir.mkdir(parents=True)
        for name in ("COPYING.md", "COPYRIGHT"):
            source = ROOT / "packaging" / "pandoc" / name
            expected = COPYING_SHA256 if name == "COPYING.md" else COPYRIGHT_SHA256
            (notice_dir / name).write_bytes(verified_notice_bytes(source, expected))
        shutil.copyfile(source_archive, notice_dir / SOURCE_ASSET)
        verify_pack(destination, executable_hash, source_sha256, target)
        return destination
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help=f"official {ASSET} release asset")
    parser.add_argument("destination", type=Path, help="new output directory")
    parser.add_argument("source_archive", type=Path, help=f"corresponding Hackage {SOURCE_ASSET}")
    parser.add_argument("--target", choices=sorted(TARGETS), default=DEFAULT_TARGET)
    args = parser.parse_args()
    try:
        spec = TARGETS[args.target]
        create_pack(args.archive, args.destination, args.source_archive,
                    archive_size=spec["size"], archive_sha256=spec["sha256"], target=args.target)
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))
    print(args.destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
