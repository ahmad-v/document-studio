#!/usr/bin/env python3
"""Assemble and verify a native development edition with private OCR and Pandoc."""
import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from dependency_notices import collect
from package import CFG, R, check_binary, payload, validate_host
from offline_engine_overlay import create_overlay, install_overlay
from pandoc_engine import TARGETS as PANDOC_TARGETS, descriptor as pandoc_descriptor
from pandoc_engine import digest as sha256_file, provenance as pandoc_provenance
from pandoc_engine import verify_pack as verify_pandoc_pack
from portable import (
    mac_network_denied_profile,
    private_ocr_executable,
    stage_ocr,
    verify_extracted_ocr_pack,
    smoke_ocr,
)

SUPPORTED_TARGETS = frozenset({
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
    "aarch64-apple-darwin",
    "x86_64-pc-windows-msvc",
})

NETWORK_CHECKS = {
    "x86_64-unknown-linux-gnu": "Linux strace follows the app and child processes and fails if socket/connect/sendto/sendmsg calls are observed; this is detection, not OS-level network denial",
    "aarch64-unknown-linux-gnu": "Linux strace follows the app and child processes and fails if socket/connect/sendto/sendmsg calls are observed; this is detection, not OS-level network denial",
    "aarch64-apple-darwin": "macOS sandbox-exec denies network access to the app and private engines",
    "x86_64-pc-windows-msvc": "Windows Firewall blocks outbound access for the app and private engines in Domain, Private, and Public profiles",
}


def installed_lifecycle_evidence(target: str, install_report: dict[str, object], smoke_report: dict[str, object]) -> dict[str, object]:
    """Validate and describe the app-relative overlay install and real post-install use."""
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"No combined installed-edition acceptance exists for target: {target}")
    if install_report.get("target") != target or install_report.get("components") != ["tesseract", "pandoc"]:
        raise ValueError("Installed app-relative overlay does not match the combined native target")
    if install_report.get("result") != "installed without overwriting application files":
        raise ValueError("App-relative engine overlay installation did not complete")
    if not smoke_report.get("pandoc_conversion_passed") or not smoke_report.get("ocr_passed"):
        raise ValueError("Post-install conversion and OCR must both pass")
    if not smoke_report.get("network_check_passed"):
        raise ValueError("Post-install operations must pass the target network check")
    return {
        "status": "passed",
        "scope": "unsigned development expansion pack installed beside an existing native application",
        "target": target,
        "components": ["tesseract", "pandoc"],
        "installed_files": install_report["installed_files"],
        "installed_bytes": install_report["installed_bytes"],
        "network_check": NETWORK_CHECKS[target],
        "post_install_operations": [
            "app-relative Pandoc Markdown-to-HTML conversion with Unicode and metadata",
            "app-relative Tesseract OCR and selected-page searchable PDF OCR",
        ],
        "existing_application_payload_preservation": "passed",
        "limitations": [
            "not a conventional OS installer",
            "does not test privileged/system installation, registry or file associations, upgrades, rollback, or uninstall",
            "Windows ARM64 has standalone OCR coverage only; native Pandoc is unsupported",
        ],
    }


def write_bundle_zip(bundle: Path, archive: Path) -> None:
    """Write a reproducible ZIP that remains valid for pre-1980 source mtimes."""
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as output_zip:
        for path in sorted(bundle.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"Offline bundle must not contain symlinks: {path.relative_to(bundle)}")
            if not path.is_file():
                continue
            info = zipfile.ZipInfo(path.relative_to(bundle.parent).as_posix(), (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | (path.stat().st_mode & 0o777)) << 16
            with path.open("rb") as source, output_zip.open(info, "w") as destination:
                shutil.copyfileobj(source, destination, length=1024 * 1024)


def extract_bundle_zip(archive: Path, destination: Path) -> None:
    """Safely extract our bundle and restore its recorded Unix executable modes."""
    root = destination.resolve()
    total = 0
    with zipfile.ZipFile(archive) as source:
        for info in source.infolist():
            member = Path(*Path(info.filename).parts)
            if Path(info.filename).is_absolute() or "\\" in info.filename or ".." in member.parts:
                raise ValueError("Offline ZIP contains an unsafe member path")
            mode = info.external_attr >> 16
            kind = stat.S_IFMT(mode)
            is_directory = info.is_dir() or info.filename.endswith("/")
            if kind not in (0, stat.S_IFDIR if is_directory else stat.S_IFREG):
                raise ValueError("Offline ZIP contains a link or special file")
            total = total + info.file_size
            if total > 2 * 1024 * 1024 * 1024:
                raise ValueError("Offline ZIP expanded size exceeds the development limit")
            target = root.joinpath(*member.parts)
            if not target.resolve().is_relative_to(root):
                raise ValueError("Offline ZIP member escaped its extraction root")
            if is_directory:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            copied = 0
            with source.open(info) as input_file, target.open("xb") as output_file:
                for chunk in iter(lambda: input_file.read(1024 * 1024), b""):
                    copied += len(chunk)
                    if copied > info.file_size:
                        raise ValueError("Offline ZIP member exceeded its declared size")
                    output_file.write(chunk)
            if copied != info.file_size:
                raise ValueError("Offline ZIP member was truncated")
            if os.name == "posix" and info.create_system == 3 and kind == stat.S_IFREG:
                os.chmod(target, mode & 0o777)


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


def run_offline(command, root: Path, trace: Path, bundle: Path, target: str, timeout: int = 90) -> subprocess.CompletedProcess:
    """Execute conversion with network syscalls traced or target app/engines blocked."""
    if "linux" in target:
        tracer = shutil.which("strace")
        if not tracer:
            raise RuntimeError("strace is required to establish offline engine execution")
        result = subprocess.run(
            [tracer, "-f", "-qq", "-e", "trace=network", "-o", str(trace), *map(str, command)],
            cwd=root, env={"PATH": os.defpath, "LC_ALL": "C"}, capture_output=True,
            text=True, encoding="utf-8", timeout=timeout, check=False,
        )
        calls = trace.read_text(encoding="utf-8")
        if any(call in calls for call in ("socket(", "connect(", "sendto(", "sendmsg(")):
            raise RuntimeError("Offline development bundle attempted a network syscall")
    elif "apple" in target:
        sandbox = shutil.which("sandbox-exec")
        if not sandbox:
            raise RuntimeError("sandbox-exec is required for the macOS network-denied smoke")
        pandoc = bundle / PANDOC_TARGETS[target]["executable"]
        tesseract = private_ocr_executable(command[0], target)
        result = subprocess.run(
            [sandbox, "-p", mac_network_denied_profile([command[0], pandoc, tesseract]), *map(str, command)],
            cwd=root, env={"PATH": os.defpath, "LC_ALL": "C"}, capture_output=True,
            text=True, encoding="utf-8", timeout=timeout, check=False,
        )
    elif "windows" in target:
        app = bundle / (CFG["name"] + ".exe")
        pandoc = bundle / PANDOC_TARGETS[target]["executable"]
        tesseract = private_ocr_executable(app, target)
        executables = [app, pandoc, tesseract]
        if any(not path.is_file() for path in executables):
            raise RuntimeError("Network-denial smoke could not locate every bundled executable")
        prefix = "LocalwrightOfflineEdition" + os.urandom(12).hex()
        env = os.environ.copy()
        env["LW_OFFLINE_EDITION_RULE_PREFIX"] = prefix
        env["LW_OFFLINE_EDITION_PROGRAMS"] = json.dumps([str(path.resolve()) for path in executables])
        add_rules = (
            "$ErrorActionPreference='Stop'; "
            "$programs=ConvertFrom-Json $env:LW_OFFLINE_EDITION_PROGRAMS; "
            "for($i=0; $i -lt $programs.Count; $i++){ "
            "New-NetFirewallRule -Name ($env:LW_OFFLINE_EDITION_RULE_PREFIX + '-' + $i) "
            "-DisplayName ($env:LW_OFFLINE_EDITION_RULE_PREFIX + '-' + $i) "
            "-Direction Outbound -Action Block -Profile Domain,Private,Public "
            "-Program $programs[$i] | Out-Null }"
        )
        remove_rules = (
            "$ErrorActionPreference='Continue'; "
            "for($i=0; $i -lt 3; $i++){ "
            "Remove-NetFirewallRule -Name ($env:LW_OFFLINE_EDITION_RULE_PREFIX + '-' + $i) "
            "-ErrorAction SilentlyContinue }"
        )
        try:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", add_rules],
                           env=env, check=True, capture_output=True, text=True)
            result = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True,
                                    encoding="utf-8", timeout=timeout, check=False)
        finally:
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", remove_rules],
                           env=env, check=True, capture_output=True, text=True)
    else:
        raise RuntimeError(f"No offline network control is implemented for target {target}")
    if result.returncode:
        raise RuntimeError(f"Offline engine command failed: {result.stderr.strip()}")
    return result


def smoke_bundle(bundle: Path, target: str, evaluate_ocr_quality: bool = False) -> dict[str, object]:
    executable_name = CFG["name"] + (".exe" if "windows" in target else "")
    app = bundle / executable_name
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
            scratch, scratch / "conversion.trace", bundle, target,
        )
        rendered = output.read_text(encoding="utf-8")
        if "Offline edition" not in rendered or "café" not in rendered or "μ" not in rendered:
            raise RuntimeError("Private Pandoc conversion output did not preserve fixture structure")
        if source.read_bytes() != before:
            raise RuntimeError("Conversion modified the original source document")
        digest = sha256_file(output)
        retry = subprocess.run(
            [str(app), "--cli", "convert-document", str(source), str(output), ""],
            cwd=scratch, env=os.environ.copy(), capture_output=True,
            text=True, encoding="utf-8", timeout=30, check=False,
        )
        if retry.returncode == 0 or sha256_file(output) != digest:
            raise RuntimeError("Conversion must refuse overwrite and preserve existing output")
    # Keep OCR-generated reports outside the payload so the second, extracted
    # smoke exercises a pristine archive and the bundle contains no test data.
    with tempfile.TemporaryDirectory(prefix="document-offline-ocr-smoke-") as temporary:
        quality = smoke_ocr(app, Path(temporary), target, evaluate_quality=evaluate_ocr_quality)
    return {
        "ocr_reference_measurements": quality,
        "pandoc_conversion_passed": True,
        "ocr_passed": True,
        "network_check_passed": True,
        "network_check": NETWORK_CHECKS[target],
    }


def build(binary: Path, pandoc_pack: Path, ocr_pack: Path, output: Path, target: str) -> Path:
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"No combined offline edition workflow is implemented for target: {target}")
    if target not in PANDOC_TARGETS:
        raise ValueError(f"No reviewed native Pandoc pack is available for {target}")
    validate_host(target)
    if output.exists():
        raise ValueError("Output directory must not already exist")
    name = CFG["name"]
    executable_name = name + (".exe" if "windows" in target else "")
    if binary.name != executable_name or not binary.is_file():
        raise ValueError(f"Expected the built application binary named {executable_name}")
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
            "Unsigned internal offline development edition. Includes pinned private Tesseract English, German, French, Italian and Spanish OCR and Pandoc 3.14 engine packs with notices and provenance. Not an installer or release package.\n",
            encoding="utf-8",
        )
        (bundle / "OFFLINE_EDITION.txt").write_text(
            "Unsigned internal development edition. Includes the verified private Tesseract English, German, French, Italian and Spanish OCR pack and Pandoc 3.14 structural conversion engine.\n"
            "OCR is experimental and its accuracy is not broadly validated. Pandoc conversion is structural, not layout-preserving; it does not render PDF.\n",
            encoding="utf-8",
        )
        try:
            smoke_bundle(bundle, target)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            raise RuntimeError(f"Original staged offline bundle smoke failed: {error}") from error
        extracted = root / "extracted"
        extracted.mkdir()
        if "windows" in target or "apple" in target:
            archive = root / f"document-studio-{target}-offline-engines-unsigned.zip"
            write_bundle_zip(bundle, archive)
            with zipfile.ZipFile(archive) as input_zip:
                bad = input_zip.testzip()
                if bad:
                    raise ValueError(f"Offline edition ZIP failed CRC check: {bad}")
            extract_bundle_zip(archive, extracted)
        else:
            archive = root / f"document-studio-{target}-offline-engines-unsigned.tar.gz"
            with tarfile.open(archive, "x:gz") as output_tar:
                output_tar.add(bundle, arcname=name, recursive=True)
            with tarfile.open(archive, "r:gz") as input_tar:
                input_tar.extractall(extracted, filter="data")
        try:
            smoke_bundle(extracted / name, target)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            raise RuntimeError(f"Extracted offline archive smoke failed: {error}") from error

        # Verify the independently installable engine pack against an app-only
        # payload, matching how it is applied to an installed baseline app.
        overlay = create_overlay(bundle, root / f"document-studio-{target}-engines-only.zip", target)
        installed = root / "installed-app"
        installed.mkdir()
        shutil.copy2(binary, installed / executable_name)
        (installed / "third-party").mkdir()
        baseline_notice = installed / "third-party/BASELINE_NOTICE.txt"
        baseline_notice.write_text("preserve pre-existing notices\n", encoding="utf-8")
        install_report = install_overlay(overlay, installed, target)
        if baseline_notice.read_text(encoding="utf-8") != "preserve pre-existing notices\n":
            raise RuntimeError("Offline engine installation modified existing application notices")
        try:
            installed_smoke = smoke_bundle(installed, target, evaluate_ocr_quality=True)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            raise RuntimeError(f"Installed offline engine overlay smoke failed: {error}") from error
        lifecycle = installed_lifecycle_evidence(target, install_report, installed_smoke)

        output.mkdir(parents=True, exist_ok=False)
        final_archive = output / archive.name
        shutil.copy2(archive, final_archive)
        digest = sha256_file(final_archive)
        final_overlay = output / overlay.name
        shutil.copy2(overlay, final_overlay)
        overlay_digest = sha256_file(final_overlay)
        (output / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        with (output / "SHA256SUMS").open("a", encoding="ascii") as sums:
            sums.write(f"{overlay_digest}  {final_overlay.name}\n")
        (output / "bundle-report.json").write_text(json.dumps({
            "schema_version": 1,
            "target": target,
            "edition": "unsigned-offline-engines-development",
            "pandoc_version": "3.14",
            "ocr_engine": "Tesseract; English, German, French, Italian and Spanish tessdata_fast models",
            "archive_sha256": digest,
            "archive_bytes": final_archive.stat().st_size,
            "engine_overlay": {
                "file": final_overlay.name,
                "sha256": overlay_digest,
                "compressed_bytes": final_overlay.stat().st_size,
                **install_report,
                "application_operation": "Pandoc structural conversion and OCR completed from the installed engine overlay",
                "baseline_notice_preservation": "passed",
            },
            "installed_app_lifecycle": lifecycle,
            "ocr_quality_reference": {
                **installed_smoke,
                "dataset": "nine synthetic, hash-pinned English, German, French, Italian and Spanish text images; includes one measured French baseline limitation and one post-diagnostic regression fixture",
                "dataset_license": "CC0-1.0",
                "normalization": "Unicode NFC, case-fold, collapsed whitespace; punctuation retained",
                "scope": "controlled synthetic regression fixtures; not a broad OCR accuracy estimate",
            },
            "uncompressed_bundle_bytes": sum(path.stat().st_size for path in bundle.rglob("*") if path.is_file()),
            "offline_smokes": ["private Pandoc structural Markdown-to-HTML", "private Tesseract English OCR", "extracted archive repeat", "install app-relative engine-only overlay into existing app payload and execute conversion plus OCR under target network check"],
            "limitations": ["unsigned internal package", "engine overlay is a development expansion pack, not an OS installer", "overlay lifecycle is tested in an isolated application directory, not a privileged system install", "multilingual OCR accuracy is not broadly validated", "Pandoc is structural and does not render PDF", "host GUI dependencies may be required"],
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
