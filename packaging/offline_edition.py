#!/usr/bin/env python3
"""Assemble and verify a Linux development edition with private OCR and Pandoc."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from dependency_notices import collect
from package import CFG, R, check_binary, payload, validate_host
from pandoc_engine import TARGETS as PANDOC_TARGETS, descriptor as pandoc_descriptor
from pandoc_engine import digest as sha256_file, provenance as pandoc_provenance
from pandoc_engine import verify_pack as verify_pandoc_pack
from portable import stage_ocr, verify_extracted_ocr_pack, smoke_ocr

SUPPORTED_TARGETS = frozenset({
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
})


def copy_pack_files(source: Path, bundle: Path) -> None:
    """Copy only regular files from a previously verified Pandoc pack."""
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if path.is_symlink():
            raise ValueError(f"Private engine pack must not contain symlinks: {relative}")
        destination = bundle / relative
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif path.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise ValueError(f"Private engine packs collide at {relative}")
            shutil.copy2(path, destination)
        else:
            raise ValueError(f"Private engine pack contains a special file: {relative}")


def verify_pandoc_in_bundle(bundle: Path, target: str) -> None:
    descriptor_path = bundle / "engines/manifest.json"
    executable = bundle / PANDOC_TARGETS[target]["executable"]
    provenance_path = bundle / "engines/pandoc-provenance.json"
    if descriptor_path.is_symlink() or executable.is_symlink() or provenance_path.is_symlink():
        raise ValueError("Offline Pandoc bundle paths must not be symlinks")
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    actual = sha256_file(executable)
    if descriptor != pandoc_descriptor(actual, target):
        raise ValueError("Bundled Pandoc executable does not match its verified descriptor")
    if not provenance_path.is_file() or json.loads(provenance_path.read_text(encoding="utf-8")) != pandoc_provenance(target):
        raise ValueError("Bundled Pandoc provenance does not match the native target")
    check_binary(executable, target)
    if not (bundle / "third-party/Pandoc/COPYING.md").is_file() or not (
        bundle / "third-party/Pandoc/pandoc-3.14.tar.gz"
    ).is_file():
        raise ValueError("Bundled Pandoc notices and corresponding source are required")


def run_offline(command, root: Path, trace: Path, timeout: int = 90) -> subprocess.CompletedProcess:
    tracer = shutil.which("strace")
    if not tracer:
        raise RuntimeError("strace is required to establish offline engine execution")
    result = subprocess.run(
        [tracer, "-f", "-qq", "-e", "trace=network", "-o", str(trace), *map(str, command)],
        cwd=root,
        env={"PATH": os.defpath, "LC_ALL": "C"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Offline engine command failed: {result.stderr.strip()}")
    calls = trace.read_text(encoding="utf-8")
    if any(call in calls for call in ("socket(", "connect(", "sendto(", "sendmsg(")):
        raise RuntimeError("Offline development bundle attempted a network syscall")
    return result


def smoke_bundle(bundle: Path, target: str) -> None:
    app = bundle / CFG["name"]
    check_binary(app, target)
    help_result = subprocess.run(
        [str(app), "--cli", "--help"], capture_output=True, text=True,
        encoding="utf-8", check=True, timeout=30,
    )
    if "convert-document:" not in help_result.stdout or "ocr-png:" not in help_result.stdout:
        raise RuntimeError("Offline edition must expose both conversion and OCR operations")
    verify_extracted_ocr_pack(app, target)
    verify_pandoc_in_bundle(bundle, target)

    with tempfile.TemporaryDirectory(prefix="document-offline-smoke-") as temp:
        scratch = Path(temp)
        source = scratch / "report.md"
        output = scratch / "report.html"
        source.write_text("# Offline edition\n\nUnicode: café and μ.\n", encoding="utf-8")
        before = source.read_bytes()
        run_offline(
            [app, "--cli", "convert-document", source, output,
             json.dumps({"title": "Offline edition", "language": "en-US"})],
            scratch, scratch / "conversion.trace",
        )
        rendered = output.read_text(encoding="utf-8")
        if "Offline edition" not in rendered or "café" not in rendered or "μ" not in rendered:
            raise RuntimeError("Private Pandoc conversion output did not preserve fixture structure")
        if source.read_bytes() != before:
            raise RuntimeError("Conversion modified the original source document")
        digest = sha256_file(output)
        retry = subprocess.run(
            [str(app), "--cli", "convert-document", str(source), str(output), ""],
            cwd=scratch, env={"PATH": os.defpath, "LC_ALL": "C"}, capture_output=True,
            text=True, encoding="utf-8", timeout=30, check=False,
        )
        if retry.returncode == 0 or sha256_file(output) != digest:
            raise RuntimeError("Conversion must refuse overwrite and preserve existing output")
    # Keep OCR-generated reports outside the payload so the second, extracted
    # smoke exercises a pristine archive and the bundle contains no test data.
    with tempfile.TemporaryDirectory(prefix="document-offline-ocr-smoke-") as temporary:
        smoke_ocr(app, Path(temporary), target)


def build(binary: Path, pandoc_pack: Path, ocr_pack: Path, output: Path, target: str) -> Path:
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"Combined offline edition currently supports native Linux targets only: {target}")
    if target not in PANDOC_TARGETS:
        raise ValueError(f"No reviewed native Pandoc pack is available for {target}")
    validate_host(target)
    if output.exists():
        raise ValueError("Output directory must not already exist")
    name = CFG["name"]
    if binary.name != name or not binary.is_file():
        raise ValueError(f"Expected the built application binary named {name}")
    check_binary(binary, target)
    verify_pandoc_pack(pandoc_pack, target=target)

    with tempfile.TemporaryDirectory(prefix="document-offline-edition-") as temporary:
        root = Path(temporary)
        bundle = root / name
        payload(bundle, binary)
        stage_ocr(ocr_pack, bundle, target)
        collect(R, bundle, target, binary, features=("ocr",))
        copy_pack_files(pandoc_pack, bundle)
        (bundle / "PAYLOAD_STATUS.txt").write_text(
            "Unsigned internal offline development edition. Includes pinned private Tesseract English OCR and Pandoc 3.14 engine packs with notices and provenance. Not an installer or release package.\n",
            encoding="utf-8",
        )
        (bundle / "OFFLINE_EDITION.txt").write_text(
            "Unsigned internal development edition. Includes the verified private Tesseract English OCR pack and Pandoc 3.14 structural conversion engine.\n"
            "OCR is experimental and English-only. Pandoc conversion is structural, not layout-preserving; it does not render PDF.\n",
            encoding="utf-8",
        )
        smoke_bundle(bundle, target)
        archive = root / f"document-studio-{target}-offline-engines-unsigned.tar.gz"
        with tarfile.open(archive, "x:gz") as output_tar:
            output_tar.add(bundle, arcname=name, recursive=True)
        extracted = root / "extracted"
        extracted.mkdir()
        with tarfile.open(archive, "r:gz") as input_tar:
            input_tar.extractall(extracted, filter="data")
        smoke_bundle(extracted / name, target)
        output.mkdir(parents=True, exist_ok=False)
        final_archive = output / archive.name
        shutil.copy2(archive, final_archive)
        digest = sha256_file(final_archive)
        (output / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        (output / "bundle-report.json").write_text(json.dumps({
            "schema_version": 1,
            "target": target,
            "edition": "unsigned-offline-engines-development",
            "pandoc_version": "3.14",
            "ocr_engine": "Tesseract; English traineddata",
            "archive_sha256": digest,
            "archive_bytes": final_archive.stat().st_size,
            "offline_smokes": ["private Pandoc structural Markdown-to-HTML", "private Tesseract English OCR", "extracted archive repeat"],
            "limitations": ["unsigned internal package", "not a system installer", "English-only experimental OCR", "Pandoc is structural and does not render PDF", "host GUI dependencies may be required"],
        }, indent=2) + "\n", encoding="utf-8")
        return final_archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=sorted(SUPPORTED_TARGETS), required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--pandoc-pack", type=Path, required=True)
    parser.add_argument("--ocr-pack", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.binary, args.pandoc_pack, args.ocr_pack, args.output_dir, args.target)
    except (OSError, ValueError, RuntimeError, tarfile.TarError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
