#!/usr/bin/env python3
"""Build and smoke-test an unsigned portable development bundle."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import uuid
import zipfile
from pathlib import Path

from dependency_notices import collect
from offline_engine_overlay import create_overlay, install_overlay
from ocr_quality import assess_case, load_cases
from package import CFG, R, TARGETS, check_binary, payload, validate_host

OCR_PACK_TARGETS = frozenset({
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
    "aarch64-apple-darwin",
    "x86_64-pc-windows-msvc",
    "aarch64-pc-windows-msvc",
})


def stage_ocr(source, bundle, target):
    """Stage a reviewed native OCR pack without including unrelated source files."""

    def digest(path, expected, limit):
        if not isinstance(expected, str) or len(expected) != 64:
            raise ValueError(f"OCR provenance has no valid SHA-256 for {path.name}")
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            raise ValueError(f"Invalid or oversized OCR provenance file: {path.name}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"OCR provenance SHA-256 does not match {path.name}")

    windows = "windows" in target
    executable_name = "tesseract.exe" if windows else "tesseract"
    languages = ("eng", "deu", "fra", "ita", "spa")
    model_files = {f"{language}.traineddata" for language in languages}
    required_files = (
        executable_name, "libraries.json", "model-provenance.json",
        "language-models.json", *(f"tessdata/{name}" for name in sorted(model_files)),
    )
    directories = {
        source: {
            executable_name, "libraries.json", "model-provenance.json",
            "language-models.json", "lib", "notices", "tessdata",
        },
        source / "tessdata": model_files,
    }
    for directory, names in directories.items():
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"Expected real OCR pack directory: {directory.name}")
        found = {entry.name for entry in directory.iterdir()}
        if found != names:
            raise ValueError(
                f"Unexpected or missing OCR pack files in {directory.name}: "
                f"missing={sorted(names - found)}, extra={sorted(found - names)}"
            )

    provenance_path = source / "model-provenance.json"
    if provenance_path.is_symlink() or provenance_path.stat().st_size > 64 * 1024:
        raise ValueError("Invalid or oversized OCR provenance record")
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    language_path = source / "language-models.json"
    if language_path.is_symlink() or not language_path.is_file() or language_path.stat().st_size > 64 * 1024:
        raise ValueError("Invalid or oversized OCR language manifest")
    language_manifest_bytes = language_path.read_bytes()
    if hashlib.sha256(language_manifest_bytes).hexdigest() != provenance.get("model", {}).get("model_manifest_sha256"):
        raise ValueError("OCR language manifest SHA-256 does not match provenance")
    language_manifest = json.loads(language_manifest_bytes)
    records = language_manifest.get("models")
    if (
        language_manifest.get("schema_version") != 1
        or language_manifest.get("source_repository") != "https://github.com/tesseract-ocr/tessdata_fast"
        or not isinstance(language_manifest.get("data_commit"), str)
        or len(language_manifest["data_commit"]) != 40
        or language_manifest.get("license") != "Apache-2.0"
        or not isinstance(records, dict)
        or set(records) != set(languages)
    ):
        raise ValueError("OCR pack must contain the reviewed English, German, French, Italian and Spanish models")
    for language in languages:
        record = records[language]
        if (
            record.get("filename") != f"{language}.traineddata"
            or record.get("license") != "Apache-2.0"
            or not isinstance(record.get("git_blob_sha1"), str)
            or len(record["git_blob_sha1"]) != 40
        ):
            raise ValueError(f"OCR model provenance is invalid for {language}")
    if provenance.get("schema_version") != 1:
        raise ValueError("Unsupported OCR provenance schema")
    checks = {
        executable_name: (provenance.get("engine", {}).get("binary_sha256"), 64 * 1024 * 1024),
        **{
            f"tessdata/{language}.traineddata": (
                records[language].get("sha256"),
                64 * 1024 * 1024,
            )
            for language in languages
        },
        "libraries.json": (provenance.get("private_library_manifest_sha256"), 64 * 1024),
        "notices/Tessdata-fast-LICENSE": (provenance.get("model", {}).get("license_sha256"), 64 * 1024),
        "notices/Tessdata-fast-README.md": (provenance.get("model", {}).get("license_readme_sha256"), 64 * 1024),
    }
    for relative, (expected, limit) in checks.items():
        digest(source / relative, expected, limit)

    files = list(required_files)
    for name in ("lib", "notices"):
        directory = source / name
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"Expected real OCR pack directory: {name}")
        entries = sorted(directory.iterdir())
        if (name == "lib" and "linux" not in target and len(entries) == 0):
            continue
        if not 1 <= len(entries) <= 128:
            raise ValueError(f"Invalid OCR pack entry count in {name}")
        files.extend(f"{name}/{entry.name}" for entry in entries)

    destination = bundle / "engines/tesseract"
    total = 0
    for relative in files:
        original = source / relative
        if original.is_symlink() or not original.is_file():
            raise ValueError(f"Expected regular OCR pack file: {relative}")
        size = original.stat().st_size
        total += size
        if size > 64 * 1024 * 1024 or total > 384 * 1024 * 1024:
            raise ValueError("OCR pack exceeds file or total size limit")
        if relative == executable_name or relative.startswith("lib/"):
            check_binary(original, target)
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, path)


def private_ocr_executable(application, target):
    """Return the app-relative engine path, independent of tracing wrappers."""
    executable = "tesseract.exe" if "windows" in target else "tesseract"
    return Path(application).parent / "engines" / "tesseract" / executable


def mac_network_denied_profile(executables):
    """Deny network access while allowing only the app's reviewed child engines."""
    paths = sorted({str(Path(path).resolve()).replace("\\", "\\\\").replace('"', '\\"') for path in executables})
    rules = ["(version 1)", "(allow default)", "(allow process-fork)"]
    rules.extend(f'(allow process-exec (literal "{path}"))' for path in paths)
    rules.append("(deny network*)")
    return "".join(rules)


def verify_extracted_ocr_pack(application, target):
    """Verify the model at the exact path the extracted application will use."""
    engine = private_ocr_executable(application, target)
    root = engine.parent
    tessdata = root / "tessdata"
    model = tessdata / "eng.traineddata"
    language_manifest_path = root / "language-models.json"
    provenance_path = root / "model-provenance.json"
    for path in (engine, root, tessdata, model, language_manifest_path, provenance_path):
        if path.is_symlink():
            raise SystemExit(f"Extracted OCR payload contains a symlink: {path}")
    if not engine.is_file() or not model.is_file() or not provenance_path.is_file():
        raise SystemExit(
            "Extracted OCR payload is incomplete: expected "
            f"engine={engine}, traineddata={model}"
        )
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    if provenance.get("schema_version") != 1:
        raise SystemExit("Unsupported extracted OCR model provenance schema")
    expected = provenance.get("model", {}).get("sha256")
    if not isinstance(expected, str) or len(expected) != 64:
        raise SystemExit("Extracted OCR model provenance has no SHA-256")
    engine_expected = provenance.get("engine", {}).get("binary_sha256")
    if not isinstance(engine_expected, str) or len(engine_expected) != 64:
        raise SystemExit("Extracted OCR engine provenance has no SHA-256")
    with engine.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != engine_expected:
            raise SystemExit("Extracted OCR engine SHA-256 mismatch")
    manifest_bytes = language_manifest_path.read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != provenance.get("model", {}).get("model_manifest_sha256"):
        raise SystemExit("Extracted OCR language manifest SHA-256 mismatch")
    manifest = json.loads(manifest_bytes)
    records = manifest.get("models")
    if manifest.get("schema_version") != 1 or not isinstance(records, dict) or set(records) != {"eng", "deu", "fra", "ita", "spa"}:
        raise SystemExit("Extracted OCR language manifest is incomplete")
    for language, record in records.items():
        model_path = tessdata / f"{language}.traineddata"
        if model_path.is_symlink() or not model_path.is_file():
            raise SystemExit(f"Extracted OCR model is missing: {language}")
        with model_path.open("rb") as source:
            actual_model = hashlib.file_digest(source, "sha256").hexdigest()
        if actual_model != record.get("sha256"):
            raise SystemExit(f"Extracted OCR model SHA-256 mismatch: {language}")
    with model.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if actual != expected:
        raise SystemExit(f"Extracted OCR model SHA-256 mismatch: {model}")
    return model, actual


def required_network_tracer():
    """Find strace only when the current target requires syscall tracing."""
    if os.environ.get("DOCUMENT_OCR_REQUIRE_NETWORK_TRACE") != "1":
        return None
    tracer = shutil.which("strace")
    if not tracer:
        raise SystemExit("strace is required for the offline OCR smoke check")
    return tracer


def smoke_ocr(command, directory, target, evaluate_quality=False):
    fixture = R / "tests/fixtures/ocr-english.png"
    tracer = required_network_tracer()

    smoke_environment = {"PATH": os.defpath, "LC_ALL": "C"}
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        if not system_root:
            raise SystemExit("Windows SystemRoot is required for the isolated OCR smoke process")
        smoke_environment.update(
            {
                "SystemRoot": system_root,
                "WINDIR": system_root,
                "TEMP": str(directory),
                "TMP": str(directory),
            }
        )

    def offline_cli(arguments, name):
        network_trace = directory / f"{name}-network.trace"
        arguments = [str(argument) for argument in arguments]
        if tracer:
            arguments = [
                tracer,
                "-f",
                "-qq",
                "-e",
                "trace=network",
                "-o",
                str(network_trace),
                *arguments,
            ]
        sandbox = os.environ.get("DOCUMENT_OCR_REQUIRE_MAC_SANDBOX") == "1"
        firewall = os.environ.get("DOCUMENT_OCR_REQUIRE_WINDOWS_FIREWALL") == "1"
        if sandbox:
            sandbox_exec = shutil.which("sandbox-exec")
            if not sandbox_exec:
                raise SystemExit("sandbox-exec is required to verify the macOS offline OCR route")
            engine_path = private_ocr_executable(command, target)
            arguments = [
                sandbox_exec,
                "-p",
                mac_network_denied_profile([command, engine_path]),
                *arguments,
            ]

        rule_names = []
        if firewall:
            if os.name != "nt":
                raise SystemExit("Windows Firewall OCR smoke must run on Windows")
            prefix = "LocalwrightOcr" + uuid.uuid4().hex
            # OCR CLI arguments end with settings; the executable is argv[0].
            app_path = Path(command).resolve()
            engine_path = private_ocr_executable(command, target)
            if not engine_path.is_file():
                raise SystemExit(
                    f"Packaged private Tesseract executable is missing: {engine_path}"
                )
            powershell = (
                "$ErrorActionPreference='Stop'; "
                f"New-NetFirewallRule -Name '{prefix}-app' -DisplayName '{prefix}-app' "
                f"-Direction Outbound -Action Block -Profile Any -Program '{str(app_path).replace(chr(39), chr(39)*2)}' | Out-Null; "
                f"New-NetFirewallRule -Name '{prefix}-engine' -DisplayName '{prefix}-engine' "
                f"-Direction Outbound -Action Block -Profile Any -Program '{str(engine_path.resolve()).replace(chr(39), chr(39)*2)}' | Out-Null"
            )
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", powershell], check=True, capture_output=True, text=True)
            rule_names = [prefix + "-app", prefix + "-engine"]
        try:
            result = subprocess.run(
                arguments,
                cwd=directory,
                env=smoke_environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
                timeout=90,
            )
        finally:
            if rule_names:
                cleanup = "; ".join(
                    f"Get-NetFirewallRule -Name '{name}' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"
                    for name in rule_names
                )
                subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cleanup],
                    check=True, capture_output=True, text=True,
                )
        if result.returncode:
            raise SystemExit(f"Packaged OCR command failed: {result.stderr.strip()}")
        if tracer:
            trace = network_trace.read_text(encoding="utf-8")
            if any(call in trace for call in ("socket(", "connect(", "sendto(", "sendmsg(")):
                raise SystemExit("Packaged OCR attempted a network syscall during its offline smoke test")
            network_trace.unlink()
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise SystemExit("Packaged OCR command returned invalid JSON") from error

    result = offline_cli([command, "--cli", "ocr-png", fixture], "ocr-png")
    if result["preview"].strip() != "LOCAL DOCUMENT OCR":
        raise SystemExit("Packaged OCR did not recognize the reference text")
    for language in ("deu", "fra", "ita", "spa"):
        selected = offline_cli(
            [command, "--cli", "ocr-png", fixture, "", json.dumps({"language": language})],
            f"ocr-language-{language}",
        )
        if not selected["preview"].strip():
            raise SystemExit(f"Packaged {language} OCR model returned no text for the smoke fixture")

    quality = []
    if evaluate_quality:
        reference_dir = R / "tests/fixtures/ocr-quality"
        for case in load_cases(reference_dir):
            observed = offline_cli(
                [
                    command,
                    "--cli",
                    "ocr-png",
                    case["path"],
                    "",
                    json.dumps({"language": case["language"]}),
                ],
                f"ocr-reference-{case['file']}",
            )["preview"]
            try:
                measured = assess_case(case, str(observed))
            except ValueError as error:
                raise SystemExit(str(error)) from error
            measured.update({
                "fixture": str(case["file"]),
                "language": str(case["language"]),
                "evaluation_role": str(case.get("evaluation_role", "regression_acceptance")),
                "fixture_sha256": case["sha256"],
                "reference_license": case["license"],
            })
            if "max_wer" in case:
                measured["maximum_accepted_wer"] = case["max_wer"]
                measured["maximum_accepted_cer"] = case["max_cer"]
            if "recorded_measurement" in case:
                measured["recorded_measurement"] = case["recorded_measurement"]
            quality.append(measured)

    source_pdf = R / "tests/fixtures/two-pages.pdf"
    selected_pdf = directory / "selected-page.pdf"
    created = offline_cli(
        [
            command,
            "--cli",
            "ocr-pdf",
            str(source_pdf),
            str(selected_pdf),
            '{"pages":[2]}',
        ],
        "ocr-selected-page",
    )
    if not selected_pdf.is_file() or "searchable PDF" not in created["preview"]:
        raise SystemExit("Packaged OCR did not create the selected-page searchable PDF")
    properties = offline_cli(
        [command, "--cli", "pdf-info", str(selected_pdf), "", ""],
        "ocr-selected-page-properties",
    )
    if json.loads(properties["preview"])["pages"] != 1:
        raise SystemExit("Selected-page OCR output does not contain exactly one page")
    extracted = offline_cli(
        [command, "--cli", "pdf-text", str(selected_pdf), "", ""],
        "ocr-selected-page-text",
    )["preview"]
    normalized_text = " ".join(extracted.casefold().split())
    if "page" not in normalized_text or "one" in normalized_text.split():
        raise SystemExit("Selected-page OCR output did not contain only the requested page text")

    # Exercise language selection through the searchable-PDF route as well as
    # the PNG route above.  The synthetic two-page fixture is intentionally an
    # English functional fixture: this verifies that each installed language
    # pack can drive selected-page PDF OCR and produce an extractable text
    # layer.  Recognition quality for each language is measured separately by
    # the hash-pinned reference fixtures below; this is not an accuracy claim.
    for language in ("eng", "deu", "fra", "ita", "spa"):
        language_pdf = directory / f"selected-page-{language}.pdf"
        created = offline_cli(
            [
                command,
                "--cli",
                "ocr-pdf",
                str(source_pdf),
                str(language_pdf),
                json.dumps({"pages": [2], "language": language}),
            ],
            f"ocr-selected-page-{language}",
        )
        if not language_pdf.is_file() or "searchable PDF" not in created["preview"]:
            raise SystemExit(
                f"Packaged {language} OCR did not create a selected-page searchable PDF"
            )
        properties = offline_cli(
            [command, "--cli", "pdf-info", str(language_pdf), "", ""],
            f"ocr-selected-page-{language}-properties",
        )
        if json.loads(properties["preview"])["pages"] != 1:
            raise SystemExit(
                f"Packaged {language} selected-page OCR output does not contain exactly one page"
            )
        extracted = offline_cli(
            [command, "--cli", "pdf-text", str(language_pdf), "", ""],
            f"ocr-selected-page-{language}-text",
        )["preview"]
        if not extracted.strip():
            raise SystemExit(
                f"Packaged {language} selected-page OCR output has no extractable text layer"
            )

    def file_sha256(path):
        with path.open("rb") as source:
            return hashlib.file_digest(source, "sha256").hexdigest()

    source_before = file_sha256(source_pdf)
    before = file_sha256(selected_pdf)
    retry = subprocess.run(
        [
            command,
            "--cli",
            "ocr-pdf",
            str(source_pdf),
            str(selected_pdf),
            '{"pages":[2]}',
        ],
        cwd=directory,
        env=smoke_environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    after = file_sha256(selected_pdf)
    if retry.returncode == 0 or before != after or source_before != file_sha256(source_pdf):
        raise SystemExit("Packaged OCR did not preserve the existing selected-page output")
    return quality


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=TARGETS, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ocr-pack", type=Path, help="reviewed matching Linux Tesseract pack directory")
    args = parser.parse_args()
    if args.ocr_pack and args.target not in OCR_PACK_TARGETS:
        parser.error("OCR portable previews require a target with a native private engine pack builder")

    validate_host(args.target)
    name = CFG["name"]
    windows = "windows" in args.target
    executable = name + (".exe" if windows else "")
    if args.binary.name != executable or not args.binary.is_file():
        parser.error(f"--binary must point to the built {executable}")
    check_binary(args.binary, args.target)

    edition = "preview-ocr" if args.ocr_pack else "preview"
    stem = f"{name}-{CFG['package_version']}-{args.target}-{edition}"
    with tempfile.TemporaryDirectory(prefix="studio-portable-") as directory:
        temp = Path(directory)
        bundle = temp / name
        payload(bundle, args.binary)
        if args.ocr_pack:
            try:
                stage_ocr(args.ocr_pack, bundle, args.target)
            except (OSError, ValueError) as error:
                parser.error(str(error))
        collect(R, bundle, args.target, args.binary, features=("ocr",) if args.ocr_pack else ())
        (bundle / "PAYLOAD_STATUS.txt").write_text(
            "Unsigned portable development build. Launch the application in this directory.\n"
            + ("Includes private Tesseract OCR and English, German, French, Italian and Spanish data. Platform libraries may be required.\n"
               if args.ocr_pack else
               "This bundle contains no private OCR engine. Platform libraries may be required.\n"),
            encoding="utf-8",
        )
        extracted = temp / "extracted preview"
        if windows:
            archive = temp / f"{stem}.zip"
            with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, strict_timestamps=False) as output:
                for path in sorted(bundle.rglob("*")):
                    if path.is_file():
                        output.write(path, path.relative_to(temp).as_posix())
            with zipfile.ZipFile(archive) as output:
                output.extractall(extracted)
        else:
            archive = temp / f"{stem}.tar.gz"
            with tarfile.open(archive, "x:gz") as output:
                output.add(bundle, arcname=name)
            with tarfile.open(archive) as output:
                output.extractall(extracted, filter="data")

        command = (extracted / name / executable).resolve()
        check_binary(command, args.target)
        result = subprocess.run(
            [command, "--cli", "--help"],
            cwd=extracted,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=30,
        )
        if "Usage: --cli OP INPUT OUTPUT PARAMETER" not in result.stdout:
            raise SystemExit("Packaged CLI help did not return the expected usage text")

        has_ocr = any(line.startswith("ocr-png:") for line in result.stdout.splitlines())
        if has_ocr != bool(args.ocr_pack):
            raise SystemExit("OCR-enabled binary and private OCR pack must be supplied together")
        if args.ocr_pack:
            model_path, model_digest = verify_extracted_ocr_pack(command, args.target)
            print(f"Verified extracted OCR traineddata: {model_path} (SHA-256 {model_digest})")
            smoke_ocr(command, extracted, args.target)

            # Exercise an independently installable OCR-only pack against the
            # same app payload after placing it in a fresh install directory.
            overlay = create_overlay(
                bundle,
                temp / f"document-studio-{args.target}-ocr-engines-only.zip",
                args.target,
                include_pandoc=False,
            )
            installed = temp / "installed application"
            installed.mkdir()
            installed_executable = installed / executable
            shutil.copy2(bundle / executable, installed_executable)
            shutil.copytree(bundle / "third-party", installed / "third-party")
            install_report = install_overlay(overlay, installed, args.target)
            verify_extracted_ocr_pack(installed_executable, args.target)
            installed_smoke_dir = temp / "installed engine smoke"
            installed_smoke_dir.mkdir()
            quality = smoke_ocr(
                installed_executable,
                installed_smoke_dir,
                args.target,
                evaluate_quality=True,
            )
            # The report describes the separately installed expansion pack.
            # `model_path` belongs to the extracted portable preview; reading
            # provenance there would not verify the app-relative overlay.
            installed_provenance = installed / "engines/tesseract/model-provenance.json"
            provenance = json.loads(installed_provenance.read_text(encoding="utf-8"))
        else:
            overlay = None
            install_report = None
            quality = []
            provenance = None

        with archive.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        args.output.mkdir(parents=True, exist_ok=False)
        shutil.copy2(archive, args.output / archive.name)
        sums = [f"{digest}  {archive.name}"]
        if overlay is not None:
            with overlay.open("rb") as source:
                overlay_digest = hashlib.file_digest(source, "sha256").hexdigest()
            shutil.copy2(overlay, args.output / overlay.name)
            sums.append(f"{overlay_digest}  {overlay.name}")
            (args.output / "ocr-quality-report.json").write_text(json.dumps({
                "schema_version": 1,
                "target": args.target,
                "engine": provenance.get("engine"),
                "model": provenance.get("model"),
                "overlay": {
                    "file": overlay.name,
                    "sha256": overlay_digest,
                    "compressed_bytes": overlay.stat().st_size,
                    **install_report,
                },
                "reference_dataset": "nine synthetic English, German, French, Italian and Spanish text images; includes one measured French baseline limitation and one post-diagnostic regression fixture",
                "reference_license": "CC0-1.0; DejaVu Sans rasterization provenance in fixture FONT-COPYRIGHT",
                "normalization": "Unicode NFC, case-fold, collapsed whitespace; punctuation retained",
                "measurements": quality,
                "scope": "small controlled synthetic regression set, not a general OCR accuracy estimate",
            }, indent=2) + "\n", encoding="utf-8")
        (args.output / "SHA256SUMS").write_text("".join(f"{line}\n" for line in sums), encoding="ascii")


if __name__ == "__main__":
    main()
