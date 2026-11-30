"""Portable OCR staging tests for static native packs."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from portable import (
    OCR_PACK_TARGETS,
    private_ocr_executable,
    required_network_tracer,
    stage_ocr,
    verify_extracted_ocr_pack,
)


def write(path: Path, contents: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    return hashlib.sha256(contents).hexdigest()


class PortableOcrStagingTests(unittest.TestCase):
    def create_pack(self, root: Path, target: str) -> Path:
        windows = "windows" in target
        pack = root / "source"
        engine = "tesseract.exe" if windows else "tesseract"
        engine_hash = write(pack / engine, b"native engine fixture")
        model_bytes = {
            language: (language + " model fixture").encode()
            for language in ("eng", "deu", "fra", "ita", "spa")
        }
        model_hashes = {
            language: write(pack / f"tessdata/{language}.traineddata", contents)
            for language, contents in model_bytes.items()
        }
        libraries_hash = write(
            pack / "libraries.json",
            b'{"schema_version": 1, "libraries": {}}\n',
        )
        license_hash = write(pack / "notices/Tessdata-fast-LICENSE", b"Apache-2.0\n")
        readme_hash = write(pack / "notices/Tessdata-fast-README.md", b"all data Apache-2.0\n")
        write(pack / "notices/Tesseract-LICENSE", b"Apache-2.0\n")
        write(pack / "notices/build-dependencies.txt", b"fixture\t1\n")
        (pack / "lib").mkdir()
        language_records = {
            language: {
                "name": language,
                "filename": f"{language}.traineddata",
                "bytes": len(contents),
                "sha256": model_hashes[language],
                "license": "Apache-2.0",
                "git_blob_sha1": "b" * 40,
            }
            for language, contents in model_bytes.items()
        }
        manifest_bytes = (json.dumps({
            "schema_version": 1,
            "source_repository": "https://github.com/tesseract-ocr/tessdata_fast",
            "data_commit": "a" * 40,
            "license": "Apache-2.0",
            "models": language_records,
        }) + "\n").encode()
        manifest_hash = write(pack / "language-models.json", manifest_bytes)
        provenance = {
            "schema_version": 1,
            "engine": {"binary_sha256": engine_hash},
            "model": {
                "sha256": model_hashes["eng"],
                "license_sha256": license_hash,
                "license_readme_sha256": readme_hash,
                "model_manifest_sha256": manifest_hash,
            },
            "private_library_manifest_sha256": libraries_hash,
        }
        write(
            pack / "model-provenance.json",
            (json.dumps(provenance) + "\n").encode(),
        )
        return pack

    def test_windows_static_pack_stages_exe_and_validates_hashes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = self.create_pack(root, "x86_64-pc-windows-msvc")
            bundle = root / "bundle"
            with patch("portable.check_binary") as check_binary:
                stage_ocr(pack, bundle, "x86_64-pc-windows-msvc")
            staged = bundle / "engines/tesseract"
            self.assertTrue((staged / "tesseract.exe").is_file())
            self.assertFalse((staged / "tesseract").exists())
            self.assertTrue((staged / "tessdata/eng.traineddata").is_file())
            self.assertTrue((staged / "tessdata/deu.traineddata").is_file())
            self.assertTrue((staged / "tessdata/fra.traineddata").is_file())
            self.assertTrue((staged / "tessdata/ita.traineddata").is_file())
            self.assertTrue((staged / "tessdata/spa.traineddata").is_file())
            check_binary.assert_called_once_with(pack / "tesseract.exe", "x86_64-pc-windows-msvc")

    def test_macos_static_pack_stages_native_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = self.create_pack(root, "aarch64-apple-darwin")
            bundle = root / "bundle"
            with patch("portable.check_binary"):
                stage_ocr(pack, bundle, "aarch64-apple-darwin")
            self.assertTrue((bundle / "engines/tesseract/tesseract").is_file())

    def test_windows_arm64_is_allowed_for_private_ocr_packaging(self):
        self.assertIn("aarch64-pc-windows-msvc", OCR_PACK_TARGETS)

    def test_private_ocr_path_is_derived_from_application_not_wrapper(self):
        with tempfile.TemporaryDirectory() as temporary:
            application = Path(temporary) / "extracted" / "document-studio.exe"
            executable = Path(temporary) / "extracted/engines/tesseract/tesseract.exe"
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"engine")
            self.assertEqual(
                private_ocr_executable(application, "x86_64-pc-windows-msvc"),
                executable,
            )

    def test_extracted_ocr_pack_checks_the_exact_app_relative_model_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "extracted" / "document-studio"
            pack = self.create_pack(Path(temporary), "x86_64-pc-windows-msvc")
            with patch("portable.check_binary"):
                stage_ocr(pack, root, "x86_64-pc-windows-msvc")
            application = root / "document-studio.exe"
            model, digest = verify_extracted_ocr_pack(
                application, "x86_64-pc-windows-msvc"
            )
            self.assertEqual(
                model,
                root / "engines/tesseract/tessdata/eng.traineddata",
            )
            self.assertEqual(digest, hashlib.sha256(b"eng model fixture").hexdigest())

            model.write_bytes(b"tampered extracted model")
            with self.assertRaisesRegex(SystemExit, "SHA-256 mismatch"):
                verify_extracted_ocr_pack(application, "x86_64-pc-windows-msvc")

    def test_network_tracer_is_used_only_when_required_by_target(self):
        with patch.dict("os.environ", {"DOCUMENT_OCR_REQUIRE_NETWORK_TRACE": "0"}), patch(
            "portable.shutil.which", return_value="strace"
        ) as which:
            self.assertIsNone(required_network_tracer())
            which.assert_not_called()

        with patch.dict("os.environ", {"DOCUMENT_OCR_REQUIRE_NETWORK_TRACE": "1"}), patch(
            "portable.shutil.which", return_value="/usr/bin/strace"
        ) as which:
            self.assertEqual(required_network_tracer(), "/usr/bin/strace")
            which.assert_called_once_with("strace")

    def test_required_network_tracer_fails_if_strace_is_unavailable(self):
        with patch.dict("os.environ", {"DOCUMENT_OCR_REQUIRE_NETWORK_TRACE": "1"}), patch(
            "portable.shutil.which", return_value=None
        ):
            with self.assertRaisesRegex(SystemExit, "strace is required"):
                required_network_tracer()

    def test_tampered_executable_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = self.create_pack(root, "x86_64-pc-windows-msvc")
            (pack / "tesseract.exe").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA-256 does not match"):
                stage_ocr(pack, root / "bundle", "x86_64-pc-windows-msvc")


if __name__ == "__main__":
    unittest.main()
