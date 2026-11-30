#!/usr/bin/env python3
"""Build and install a hash-checked OCR-only or combined engine overlay.

This is a development expansion-pack installer, not a privileged OS installer.
It never replaces an existing engine tree or bundled Pandoc notices and requires
an existing native Document Studio executable in the target application directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from package import CFG, TARGETS, check_binary

SCHEMA_VERSION = 1
MAX_PACK_BYTES = 2 * 1024 * 1024 * 1024
MAX_PACK_FILES = 20_000


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _safe_files(source: Path):
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Offline overlay source contains a symlink: {path.relative_to(source)}")
        if path.is_file():
            yield path


def create_overlay(bundle: Path, destination: Path, target: str, *, include_pandoc: bool = True) -> Path:
    """Create a deterministic OCR-only or combined engine ZIP from a verified bundle."""
    if destination.exists():
        raise ValueError("Overlay destination must not already exist")
    app_name = CFG["name"] + (".exe" if "windows" in target else "")
    if not (bundle / app_name).is_file():
        raise ValueError("Overlay source must contain the matching native application")
    engine_root = bundle / "engines"
    if engine_root.is_symlink() or not engine_root.is_dir():
        raise ValueError("Overlay source is missing the private engine directory")
    if include_pandoc and not (engine_root / "manifest.json").is_file():
        raise ValueError("Combined overlay source is missing the Pandoc engine manifest")
    if not include_pandoc and not (engine_root / "tesseract/model-provenance.json").is_file():
        raise ValueError("OCR-only overlay source is missing its Tesseract provenance")
    pandoc_notice = bundle / "third-party/Pandoc"
    if include_pandoc and (pandoc_notice.is_symlink() or not pandoc_notice.is_dir()):
        raise ValueError("Overlay source is missing Pandoc redistribution notices/source")

    files: dict[str, dict[str, object]] = {}
    selected = [engine_root, pandoc_notice] if include_pandoc else [engine_root / "tesseract"]
    if not include_pandoc and (selected[0].is_symlink() or not selected[0].is_dir()):
        raise ValueError("OCR-only overlay source is missing its regular Tesseract directory")
    for root in selected:
        for path in _safe_files(root):
            relative = path.relative_to(bundle).as_posix()
            files[relative] = {"sha256": sha256(path), "bytes": path.stat().st_size}
    if not files:
        raise ValueError("Offline engine overlay is empty")
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "application": CFG["name"],
        "target": target,
        "components": ["tesseract", "pandoc"] if include_pandoc else ["tesseract"],
        "install_root": "application executable directory",
        "files": files,
        "limitations": [
            "Unsigned internal expansion pack; not a system installer.",
            "Install only into the matching native application directory.",
        "Experimental English, German, French, Italian and Spanish OCR; Pandoc conversion is structural." if include_pandoc else "Experimental English, German, French, Italian and Spanish OCR.",
        ],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for relative in sorted(files):
            path = bundle / PurePosixPath(relative)
            info = zipfile.ZipInfo(relative, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | (path.stat().st_mode & 0o777)) << 16
            with path.open("rb") as source, archive.open(info, "w") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
        payload = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8") + b"\n"
        info = zipfile.ZipInfo("OFFLINE_ENGINE_PACK.json", (1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        with archive.open(info, "w") as output:
            output.write(payload)
    return destination


def _validate_member(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (path.is_absolute() or not path.parts or ".." in path.parts
            or "\\" in name or path.as_posix() != name or any(":" in part for part in path.parts)):
        raise ValueError("Offline engine pack contains an unsafe path")
    if name == "OFFLINE_ENGINE_PACK.json":
        return path
    if not (name.startswith("engines/") or name.startswith("third-party/Pandoc/")):
        raise ValueError("Offline engine pack contains a path outside the allowed overlay")
    return path


def _validate_pack_entries(infos: list[zipfile.ZipInfo]) -> int:
    if len(infos) > MAX_PACK_FILES:
        raise ValueError("Offline engine pack contains too many files")
    expanded = 0
    for info in infos:
        size = info.file_size
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise ValueError("Offline engine pack contains an invalid member size")
        expanded += size
        if expanded > MAX_PACK_BYTES:
            raise ValueError("Offline engine pack exceeds the expanded-size limit")
    return expanded


def install_overlay(archive_path: Path, app_dir: Path, target: str) -> dict[str, object]:
    """Install a pack without overwriting existing payload or writing outside app_dir."""
    if target not in TARGETS:
        raise ValueError("Unsupported native application target")
    if archive_path.is_symlink() or not archive_path.is_file():
        raise ValueError("Offline engine pack must be a regular file")
    if archive_path.stat().st_size > MAX_PACK_BYTES:
        raise ValueError("Offline engine pack exceeds the compressed-size limit")
    app_dir = app_dir.resolve(strict=True)
    app_name = CFG["name"] + (".exe" if "windows" in target else "")
    app = app_dir / app_name
    if app.is_symlink() or not app.is_file():
        raise ValueError("Target must be an existing application directory with a regular native executable")
    try:
        check_binary(app, target)
    except SystemExit as error:
        raise ValueError(f"Installed executable architecture does not match target: {error}") from error
    if (app_dir / "engines").exists() or (app_dir / "engines").is_symlink():
        raise ValueError("Refusing to overwrite an existing private engine directory")
    pandoc_destination = app_dir / "third-party/Pandoc"
    third_party = app_dir / "third-party"
    if third_party.is_symlink() or not third_party.is_dir():
        raise ValueError("Target application must already have a regular third-party notices directory")

    with zipfile.ZipFile(archive_path) as pack:
        infos = pack.infolist()
        _validate_pack_entries(infos)
        if pack.testzip() is not None:
            raise ValueError("Offline engine pack ZIP integrity check failed")
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("Offline engine pack contains duplicate paths")
        for info in infos:
            _validate_member(info.filename)
            mode = info.external_attr >> 16
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                raise ValueError("Offline engine pack contains a link or special file")
        if "OFFLINE_ENGINE_PACK.json" not in names:
            raise ValueError("Offline engine pack manifest is missing")
        raw_manifest = pack.read("OFFLINE_ENGINE_PACK.json")
        if len(raw_manifest) > 1024 * 1024:
            raise ValueError("Offline engine pack manifest exceeds its limit")
        manifest = json.loads(raw_manifest)
        if not isinstance(manifest, dict):
            raise ValueError("Offline engine pack manifest must be an object")
        if manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("application") != CFG["name"]:
            raise ValueError("Offline engine pack application or schema does not match")
        if manifest.get("target") != target:
            raise ValueError("Offline engine pack architecture does not match the target application")
        components = manifest.get("components")
        if components not in (["tesseract"], ["tesseract", "pandoc"]):
            raise ValueError("Offline engine pack has unsupported component list")
        if (pandoc_destination.exists() or pandoc_destination.is_symlink()) and "pandoc" in components:
            raise ValueError("Refusing to overwrite existing Pandoc notices or source")
        records = manifest.get("files")
        if not isinstance(records, dict) or set(names) != set(records) | {"OFFLINE_ENGINE_PACK.json"}:
            raise ValueError("Offline engine pack file list does not match its manifest")
        members = {info.filename: info for info in infos}
        for name, record in records.items():
            _validate_member(name)
            if not isinstance(record, dict):
                raise ValueError(f"Offline engine pack has an invalid file record: {name}")
            expected_size = record.get("bytes")
            expected_hash = record.get("sha256")
            if (not isinstance(expected_size, int) or isinstance(expected_size, bool)
                    or expected_size != members[name].file_size or not isinstance(expected_hash, str)
                    or len(expected_hash) != 64 or any(char not in "0123456789abcdef" for char in expected_hash)):
                raise ValueError(f"Offline engine pack has invalid size/hash metadata: {name}")
            digest = hashlib.sha256()
            measured = 0
            with pack.open(name) as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    measured += len(chunk)
                    digest.update(chunk)
            if measured != expected_size or digest.hexdigest() != expected_hash:
                raise ValueError(f"Offline engine pack hash/size mismatch: {name}")

        with tempfile.TemporaryDirectory(prefix="document-engine-install-", dir=app_dir) as temporary:
            stage = Path(temporary)
            for name in records:
                target_path = stage.joinpath(*_validate_member(name).parts)
                target_path.parent.mkdir(parents=True, exist_ok=True)
                with pack.open(name) as source, target_path.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                mode = members[name].external_attr >> 16
                if os.name == "posix":
                    target_path.chmod(mode & 0o777)
            staged_engines = stage / "engines"
            staged_pandoc = stage / "third-party/Pandoc"
            if not staged_engines.is_dir():
                raise ValueError("Offline engine pack is missing its private engine directory")
            if "tesseract" not in components or not (staged_engines / "tesseract/model-provenance.json").is_file():
                raise ValueError("Offline engine pack is missing Tesseract provenance")
            if "pandoc" in components and not staged_pandoc.is_dir():
                raise ValueError("Combined engine pack is missing Pandoc source notices")
            os.replace(staged_engines, app_dir / "engines")
            if "pandoc" in components:
                try:
                    os.replace(staged_pandoc, pandoc_destination)
                except Exception:
                    shutil.rmtree(app_dir / "engines", ignore_errors=True)
                    raise
    return {
        "application": str(app),
        "target": target,
        "installed_files": len(records),
        "components": components,
        "installed_bytes": sum(int(item["bytes"]) for item in records.values()),
        "result": "installed without overwriting application files",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    install = sub.add_parser("install")
    install.add_argument("--pack", type=Path, required=True)
    install.add_argument("--app-dir", type=Path, required=True)
    install.add_argument("--target", required=True)
    args = parser.parse_args()
    if args.command == "install":
        try:
            print(json.dumps(install_overlay(args.pack, args.app_dir, args.target), indent=2))
        except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
