#!/usr/bin/env python3
"""Build a pinned, app-private Tesseract pack on a native runner.

This script prepares an unsigned development asset bundle. It does not modify
the host, install the engine globally, or run during application execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath


TESSERACT_COMMIT = "64eab6c457b2337dd690746a5fde5c222b40d5f8"
TESSERACT_ARCHIVE_SHA256 = "a2845cf9a8cd6d673c0893a37ebb8cac1b883f84d8a1bcd801e8bbf88a4b8004"
TESSDATA_COMMIT = "923915d4ced2a7235221788285785a29c4a42d4a"
TESSDATA_SHA256 = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
TESSDATA_LICENSE_COMMIT = "27cfc71a8874cce2483679eea010e391bb38c2ae"
TESSDATA_LICENSE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
OCR_LANGUAGE_MANIFEST = Path(__file__).with_name("ocr-language-models.json")
MAX_DOWNLOAD = 32 * 1024 * 1024
CORE_LIBRARIES = (
    "libc.so", "libm.so", "libpthread.so", "libdl.so", "librt.so",
    "libresolv.so", "ld-linux", "linux-vdso",
)
NATIVE_TARGETS = {
    "x86_64-unknown-linux-gnu": {"system": "Linux", "machines": {"x86_64", "amd64"}, "triplet": None},
    "aarch64-unknown-linux-gnu": {"system": "Linux", "machines": {"aarch64", "arm64"}, "triplet": None},
    "aarch64-apple-darwin": {"system": "Darwin", "machines": {"arm64", "aarch64"}, "triplet": "arm64-osx"},
    "x86_64-pc-windows-msvc": {"system": "Windows", "machines": {"amd64", "x86_64"}, "triplet": "x64-windows-static"},
    "aarch64-pc-windows-msvc": {"system": "Windows", "machines": {"arm64", "aarch64"}, "triplet": "arm64-windows-static"},
}
VCPKG_COMMIT = "ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0"


def validate_native_target(
    target: str, machine: str | None = None, system: str | None = None
) -> None:
    """Reject targets without a reviewed native builder or a matching runner."""
    expected = NATIVE_TARGETS.get(target)
    actual = (machine or platform.machine()).lower()
    host_system = system or platform.system()
    if expected is None or host_system != expected["system"] or actual not in expected["machines"]:
        raise RuntimeError(
            f"OCR pack target {target} must be built on a matching native runner; "
            f"host is {host_system} {actual}"
        )


def build_static_native(source: Path, prefix: Path, build: Path, vcpkg_root: Path, target: str) -> dict:
    """Build a self-contained native CLI with vcpkg-pinned static dependencies."""
    triplet = NATIVE_TARGETS[target]["triplet"]
    if not vcpkg_root.is_dir() or not (vcpkg_root / "scripts/buildsystems/vcpkg.cmake").is_file():
        raise RuntimeError("A bootstrapped, pinned vcpkg checkout is required for this native pack")
    vcpkg_exe = vcpkg_root / ("vcpkg.exe" if os.name == "nt" else "vcpkg")
    if not vcpkg_exe.is_file():
        raise RuntimeError(f"The pinned vcpkg bootstrap did not create its executable: {vcpkg_exe}")
    checkout = run(["git", "-C", str(vcpkg_root), "rev-parse", "HEAD"])
    if checkout != VCPKG_COMMIT:
        raise RuntimeError(f"vcpkg checkout {checkout} differs from the pinned baseline {VCPKG_COMMIT}")
    run([str(vcpkg_exe), "install", f"leptonica:{triplet}"])
    installed = vcpkg_root / "installed" / triplet
    run([
        "cmake", "-S", str(source), "-B", str(build),
        "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_INSTALL_PREFIX={prefix}",
        f"-DCMAKE_TOOLCHAIN_FILE={vcpkg_root / 'scripts/buildsystems/vcpkg.cmake'}",
        f"-DVCPKG_TARGET_TRIPLET={triplet}", "-DVCPKG_APPLOCAL_DEPS=OFF",
        "-DBUILD_SHARED_LIBS=OFF", "-DBUILD_TRAINING_TOOLS=OFF", "-DOPENMP_BUILD=OFF",
        "-DSW_BUILD=OFF", "-DHAVE_LIBARCHIVE=OFF", "-DHAVE_LIBCURL=OFF",
        "-DDISABLED_LEGACY_ENGINE=ON", "-DGRAPHICS_DISABLED=ON",
        "-DMARCH_NATIVE_OPT=OFF", "-DBUILD_TESTING=OFF",
        *( ["-DCMAKE_OSX_ARCHITECTURES=arm64"] if target == "aarch64-apple-darwin" else [] ),
        *( ["-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded", "-DCMAKE_POLICY_DEFAULT_CMP0091=NEW"] if "windows" in target else [] ),
    ])
    run(["cmake", "--build", str(build), "--config", "Release", "--parallel", "2"])
    run(["cmake", "--install", str(build), "--config", "Release"])

    listed = run([str(vcpkg_exe), "list"])
    dependencies = {}
    notices = {}
    for line in listed.splitlines():
        item = line.strip().split()
        if not item or ":" not in item[0]:
            continue
        package_spec, actual_triplet = item[0].split(":", 1)
        # `vcpkg list` includes activated features like `libwebp[libwebpmux]:arm64-osx`;
        # the installed license notice is package-level.
        name = package_spec.split("[", 1)[0]
        if actual_triplet != triplet:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.+-]{1,80}", name):
            raise RuntimeError(f"Pinned vcpkg returned an invalid package name: {name!r}")
        version = item[1] if len(item) > 1 else "unknown"
        license_file = installed / "share" / name / "copyright"
        if license_file.is_symlink() or not license_file.is_file() or not 0 < license_file.stat().st_size <= 2 * 1024 * 1024:
            raise RuntimeError(f"Pinned vcpkg dependency {name} has no packaged copyright notice")
        dependencies[name] = version
        notices[name] = license_file
    if "leptonica" not in dependencies:
        raise RuntimeError("The pinned native Leptonica dependency was not installed")
    return {"triplet": triplet, "dependencies": dependencies, "notices": notices}


def download(url: str, destination: Path, expected_sha256: str, limit: int) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "Document-Studio-OCR-build/1"})
    digest = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(request, timeout=45) as response, destination.open("xb") as output:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                raise RuntimeError(f"Download exceeded its bound: {url}")
            digest.update(chunk)
            output.write(chunk)
    if digest.hexdigest() != expected_sha256:
        raise RuntimeError(f"SHA-256 mismatch for {url}")


def download_git_blob(
    url: str, destination: Path, expected_sha1: str, expected_size: int, limit: int
) -> str:
    """Download a file pinned by its immutable Git commit/tree blob and return SHA-256."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha1) or not 0 < expected_size <= limit:
        raise RuntimeError("Invalid upstream Git blob pin")
    request = urllib.request.Request(url, headers={"User-Agent": "Document-Studio-OCR-build/1"})
    git_digest = hashlib.sha1(f"blob {expected_size}\0".encode("ascii"))
    sha256 = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(request, timeout=45) as response, destination.open("xb") as output:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > expected_size or size > limit:
                raise RuntimeError(f"Pinned model exceeded its recorded size: {url}")
            git_digest.update(chunk)
            sha256.update(chunk)
            output.write(chunk)
    if size != expected_size or git_digest.hexdigest() != expected_sha1:
        raise RuntimeError(f"Git blob SHA-1 or size mismatch for {url}")
    return sha256.hexdigest()


def run(args: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    completed = subprocess.run(args, cwd=cwd, env=env, check=True, text=True, capture_output=True)
    return completed.stdout.strip()


def owner_package(path: Path) -> str:
    result = subprocess.run(
        ["dpkg-query", "-S", str(path)], check=False, capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(f"No installed Debian package owns runtime library {path}")
    return result.stdout.splitlines()[0].split(": ", 1)[0].split(":", 1)[0]


def load_language_model_pins() -> dict:
    manifest = json.loads(OCR_LANGUAGE_MANIFEST.read_text(encoding="utf-8"))
    if (
        manifest.get("schema_version") != 1
        or manifest.get("source_repository") != "https://github.com/tesseract-ocr/tessdata_fast"
        or manifest.get("data_commit") != TESSDATA_COMMIT
        or manifest.get("license") != "Apache-2.0"
        or manifest.get("license_commit") != TESSDATA_LICENSE_COMMIT
        or manifest.get("license_sha256") != TESSDATA_LICENSE_SHA256
        or manifest.get("license_scope")
        != "The pinned tessdata_fast README states all data in the repository are licensed under Apache-2.0; LICENSE grants reproduction and distribution in section 2."
        or set(manifest.get("models", {})) != {"eng", "deu", "fra", "ita", "spa"}
    ):
        raise RuntimeError("Unsupported or incomplete official OCR language-model provenance")
    if manifest.get("license_readme_sha256") != "5196105c05ef1eb4b690878ab01629f8638e4eb96202787cde345ec5bb1031a5":
        raise RuntimeError("Pinned tessdata_fast redistribution README hash changed")
    for language, model in manifest["models"].items():
        if (
            not re.fullmatch(r"[a-z]{3}", language)
            or model.get("filename") != f"{language}.traineddata"
            or not isinstance(model.get("name"), str)
            or not isinstance(model.get("bytes"), int)
            or not re.fullmatch(r"[0-9a-f]{40}", model.get("git_blob_sha1", ""))
            or not re.fullmatch(r"[0-9a-f]{64}", model.get("sha256", ""))
        ):
            raise RuntimeError(f"Invalid pinned tessdata_fast record for {language}")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=sorted(NATIVE_TARGETS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--vcpkg-root", type=Path, help="bootstrapped vcpkg checkout at the recorded baseline")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output directory must not already exist")
    try:
        validate_native_target(args.target)
    except RuntimeError as error:
        parser.error(str(error))

    language_manifest = load_language_model_pins()

    with tempfile.TemporaryDirectory(prefix="document-ocr-build-") as temp_name:
        temp = Path(temp_name)
        archive = temp / "tesseract-source.tar.gz"
        models_dir = temp / "models"
        models_dir.mkdir()
        model_license = temp / "tessdata-LICENSE"
        model_readme = temp / "tessdata-README.md"
        download(
            f"https://github.com/tesseract-ocr/tesseract/archive/{TESSERACT_COMMIT}.tar.gz",
            archive,
            TESSERACT_ARCHIVE_SHA256,
            8 * 1024 * 1024,
        )
        model_hashes = {}
        for language, record in language_manifest["models"].items():
            model_path = models_dir / record["filename"]
            model_hashes[language] = download_git_blob(
                f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{TESSDATA_COMMIT}/{record['filename']}",
                model_path,
                record["git_blob_sha1"],
                record["bytes"],
                8 * 1024 * 1024,
            )
            if model_hashes[language] != record["sha256"]:
                raise RuntimeError(f"SHA-256 mismatch for pinned {language} language data")
        if model_hashes["eng"] != TESSDATA_SHA256:
            raise RuntimeError("English tessdata SHA-256 differs from the established pin")
        download(
            f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{TESSDATA_LICENSE_COMMIT}/LICENSE",
            model_license,
            TESSDATA_LICENSE_SHA256,
            64 * 1024,
        )
        download(
            f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{TESSDATA_LICENSE_COMMIT}/README.md",
            model_readme,
            language_manifest["license_readme_sha256"],
            64 * 1024,
        )

        source_root = temp / "source"
        source_root.mkdir()
        with tarfile.open(archive, "r:gz") as bundle:
            members = bundle.getmembers()
            expected_root = f"tesseract-{TESSERACT_COMMIT}"
            if not members or any(
                not PurePosixPath(member.name).parts
                or PurePosixPath(member.name).parts[0] != expected_root
                or ".." in PurePosixPath(member.name).parts
                or member.issym() or member.islnk() or member.isdev()
                for member in members
            ):
                raise RuntimeError("Unexpected or unsafe Tesseract source archive layout")
            bundle.extractall(source_root, filter="data")
        source = source_root / f"tesseract-{TESSERACT_COMMIT}"
        if (source / "VERSION").read_text(encoding="utf-8").strip() != "5.5.0":
            raise RuntimeError("Pinned Tesseract source version did not match 5.5.0")

        prefix = temp / "install"
        build = temp / "build"
        triplet = NATIVE_TARGETS[args.target]["triplet"]
        static_dependencies = None
        if triplet is not None:
            if args.vcpkg_root is None:
                parser.error("--vcpkg-root is required for Windows and macOS native OCR packs")
            static_dependencies = build_static_native(
                source, prefix, build, args.vcpkg_root, args.target
            )
        else:
            run([
                "cmake", "-S", str(source), "-B", str(build),
                "-DCMAKE_BUILD_TYPE=Release",
                f"-DCMAKE_INSTALL_PREFIX={prefix}",
                "-DBUILD_TRAINING_TOOLS=OFF", "-DOPENMP_BUILD=OFF",
                "-DSW_BUILD=OFF", "-DHAVE_LIBARCHIVE=OFF", "-DHAVE_LIBCURL=OFF",
                "-DDISABLED_LEGACY_ENGINE=ON", "-DGRAPHICS_DISABLED=ON",
                "-DMARCH_NATIVE_OPT=OFF", "-DBUILD_TESTING=OFF",
            ])
            run(["cmake", "--build", str(build), "--parallel", "2"])
            run(["cmake", "--install", str(build)])

        windows = "windows" in args.target
        executable = prefix / "bin" / ("tesseract.exe" if windows else "tesseract")
        if executable.is_symlink() or not executable.is_file():
            raise RuntimeError("Expected one installed Tesseract executable")
        pack = args.output
        lib_dir = pack / "lib"
        notice_dir = pack / "notices"
        tessdata_dir = pack / "tessdata"
        lib_dir.mkdir(parents=True)
        notice_dir.mkdir()
        tessdata_dir.mkdir()
        packed_executable = pack / ("tesseract.exe" if windows else "tesseract")
        shutil.copy2(executable, packed_executable)
        for record in language_manifest["models"].values():
            shutil.copy2(models_dir / record["filename"], tessdata_dir / record["filename"])
        shutil.copy2(source / "LICENSE", notice_dir / "Tesseract-LICENSE")
        shutil.copy2(model_license, notice_dir / "Tessdata-fast-LICENSE")
        shutil.copy2(model_readme, notice_dir / "Tessdata-fast-README.md")
        packed_models = {
            language: {
                "name": record["name"],
                "filename": record["filename"],
                "bytes": record["bytes"],
                "git_blob_sha1": record["git_blob_sha1"],
                "sha256": model_hashes[language],
                "license": language_manifest["license"],
                "source": f"{language_manifest['source_repository']}/blob/{TESSDATA_COMMIT}/{record['filename']}",
            }
            for language, record in language_manifest["models"].items()
        }
        (pack / "language-models.json").write_text(
            json.dumps({
                "schema_version": 1,
                "source_repository": language_manifest["source_repository"],
                "data_commit": TESSDATA_COMMIT,
                "license": language_manifest["license"],
                "license_commit": TESSDATA_LICENSE_COMMIT,
                "license_sha256": TESSDATA_LICENSE_SHA256,
                "license_readme_sha256": language_manifest["license_readme_sha256"],
                "license_scope": language_manifest["license_scope"],
                "models": packed_models,
            }, indent=2) + "\n",
            encoding="utf-8",
        )

        runtime_paths: dict[str, Path] = {}
        package_versions: dict[str, str] = {}
        if triplet is None:
            runtime_env = os.environ.copy()
            runtime_env["LD_LIBRARY_PATH"] = str(prefix / "lib")
            dependency_text = run(["ldd", str(executable)], env=runtime_env)
            for line in dependency_text.splitlines():
                before, separator, after = line.strip().partition(" => ")
                if not separator:
                    continue
                resolved = after.split(" (", 1)[0]
                if not resolved.startswith("/"):
                    raise RuntimeError(f"Unresolved Tesseract runtime dependency: {line}")
                if any(Path(resolved).name.startswith(prefix_name) for prefix_name in CORE_LIBRARIES):
                    continue
                runtime_paths[before] = Path(resolved)
            if not runtime_paths:
                raise RuntimeError("No private runtime libraries were discovered")
            for soname, path in sorted(runtime_paths.items()):
                resolved_path = path.resolve(strict=True)
                if resolved_path.is_relative_to(prefix):
                    shutil.copy2(resolved_path, lib_dir / soname)
                    continue
                package = owner_package(resolved_path)
                version = run(["dpkg-query", "-W", "-f=${Version}", package])
                package_versions[package] = version
                shutil.copy2(resolved_path, lib_dir / soname)
                copyright_file = Path("/usr/share/doc") / package / "copyright"
                if not copyright_file.is_file():
                    raise RuntimeError(f"Missing redistribution notice for dependency {package}")
                shutil.copy2(copyright_file, notice_dir / f"{package}-copyright")
        else:
            package_versions = static_dependencies["dependencies"]
            for package, license_file in sorted(static_dependencies["notices"].items()):
                shutil.copy2(license_file, notice_dir / f"vcpkg-{package}-copyright")
            (pack / "libraries.json").write_text(
                json.dumps({"schema_version": 1, "libraries": {}}, indent=2) + "\n",
                encoding="utf-8",
            )

        (notice_dir / "build-dependencies.txt").write_text(
            "\n".join(f"{name}\t{version}" for name, version in sorted(package_versions.items())) + "\n",
            encoding="utf-8",
        )
        # Embed every private-library digest and the executable/model digests
        # into the application at compile time via the artifact pins file.
        executable_sha = hashlib.sha256(packed_executable.read_bytes()).hexdigest()
        model_sha = model_hashes["eng"]
        env_lines = [
            f"DOCUMENT_OCR_TESSERACT_SHA256={executable_sha}",
            f"DOCUMENT_OCR_ENGLISH_SHA256={model_sha}",
            f"DOCUMENT_OCR_GERMAN_SHA256={model_hashes['deu']}",
            f"DOCUMENT_OCR_FRENCH_SHA256={model_hashes['fra']}",
            f"DOCUMENT_OCR_ITALIAN_SHA256={model_hashes['ita']}",
            f"DOCUMENT_OCR_SPANISH_SHA256={model_hashes['spa']}",
        ]
        if triplet is None:
            subprocess.run([
                "python3", str(Path(__file__).with_name("ocr_library_manifest.py")), str(pack)
            ], check=True, capture_output=True, text=True)
        libraries_manifest = pack / "libraries.json"
        libraries_sha = hashlib.sha256(libraries_manifest.read_bytes()).hexdigest()
        env_lines.append("DOCUMENT_OCR_LIBRARIES_SHA256=" + libraries_sha)
        pack.with_name("ocr-build-pins.env").write_text(
            "\n".join(env_lines) + "\n", encoding="ascii"
        )
        if static_dependencies:
            cache = (build / "CMakeCache.txt").read_text(encoding="utf-8", errors="replace")
            compiler_details = {}
            for key in ("CMAKE_CXX_COMPILER", "CMAKE_CXX_COMPILER_ID", "CMAKE_CXX_COMPILER_VERSION", "CMAKE_MSVC_RUNTIME_LIBRARY"):
                for line in cache.splitlines():
                    if line.startswith(key + ":"):
                        compiler_details[key] = line.split("=", 1)[-1]
                        break
            if "windows" in args.target and compiler_details.get("CMAKE_MSVC_RUNTIME_LIBRARY") != "MultiThreaded":
                raise RuntimeError("Windows OCR engine did not select the static MSVC runtime")
        else:
            compiler_details = {"compiler": run(["c++", "--version"]).splitlines()[0]}
        provenance = {
            "schema_version": 1,
            "target": args.target,
            "engine": {
                "name": "Tesseract OCR", "version": "5.5.0", "commit": TESSERACT_COMMIT,
                "archive_sha256": TESSERACT_ARCHIVE_SHA256, "binary_sha256": executable_sha,
                "license": "Apache-2.0",
                "source": f"https://github.com/tesseract-ocr/tesseract/tree/{TESSERACT_COMMIT}",
            },
            "model": {
                "name": "English tessdata_fast", "commit": TESSDATA_COMMIT,
                "sha256": model_sha, "license": "Apache-2.0",
                "source": f"https://github.com/tesseract-ocr/tessdata_fast/blob/{TESSDATA_COMMIT}/eng.traineddata",
                "license_source_commit": TESSDATA_LICENSE_COMMIT,
                "license_sha256": TESSDATA_LICENSE_SHA256,
                "additional_models": packed_models,
                "model_manifest_sha256": hashlib.sha256((pack / "language-models.json").read_bytes()).hexdigest(),
                "license_readme_sha256": language_manifest["license_readme_sha256"],
                "license_scope": language_manifest["license_scope"],
            },
            "private_library_manifest_sha256": libraries_sha,
            "build_dependencies": package_versions,
            "dependency_build": (
                {"system": "vcpkg static triplet", "triplet": static_dependencies["triplet"],
                 "baseline_commit": VCPKG_COMMIT}
                if static_dependencies else {"system": "native distro shared libraries"}
            ),
            "build_tools": {
                "cmake": run(["cmake", "--version"]).splitlines()[0],
                **compiler_details,
            },
            "runtime_limitations": (["glibc and the ELF loader remain host-provided"]
                                    if triplet is None else ["The native OS runtime remains host-provided"]),
        }
        (pack / "model-provenance.json").write_text(
            json.dumps(provenance, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
