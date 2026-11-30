import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from offline_engine_overlay import create_overlay, install_overlay
from package import CFG


TARGET = "x86_64-unknown-linux-gnu"


def elf_fixture() -> bytes:
    header = bytearray(64)
    header[:6] = b"\x7fELF\x02\x01"
    header[18:20] = (62).to_bytes(2, "little")
    return bytes(header)


class OfflineEngineOverlayTests(unittest.TestCase):
    def test_archive_member_budgets_are_checked_before_crc_reads(self):
        from types import SimpleNamespace
        from offline_engine_overlay import MAX_PACK_BYTES, _validate_pack_entries

        with self.assertRaisesRegex(ValueError, "expanded-size"):
            _validate_pack_entries([SimpleNamespace(file_size=MAX_PACK_BYTES + 1)])
        with self.assertRaisesRegex(ValueError, "too many files"):
            _validate_pack_entries([SimpleNamespace(file_size=0)] * 20_001)
        self.assertEqual(_validate_pack_entries([SimpleNamespace(file_size=3)]), 3)

    def make_bundle(self, root: Path) -> Path:
        bundle = root / "bundle"
        (bundle / "engines/pandoc/bin").mkdir(parents=True)
        (bundle / "engines/tesseract/tessdata").mkdir(parents=True)
        (bundle / "third-party/Pandoc").mkdir(parents=True)
        (bundle / CFG["name"]).write_bytes(b"native app")
        (bundle / "engines/manifest.json").write_text('{"engines":[]}\n', encoding="utf-8")
        (bundle / "engines/pandoc/bin/pandoc").write_bytes(b"pandoc")
        (bundle / "engines/tesseract/tessdata/eng.traineddata").write_bytes(b"model")
        (bundle / "engines/tesseract/model-provenance.json").write_text("{}\n", encoding="utf-8")
        (bundle / "third-party/Pandoc/COPYING.md").write_text("GPL notice", encoding="utf-8")
        return bundle

    def test_overlay_installs_into_matching_application_and_preserves_existing_notices(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = self.make_bundle(root)
            overlay = create_overlay(bundle, root / "engines.zip", TARGET)
            app_dir = root / "installed"
            app_dir.mkdir()
            (app_dir / CFG["name"]).write_bytes(elf_fixture())
            (app_dir / "third-party").mkdir()
            existing = app_dir / "third-party/existing.txt"
            existing.write_text("retain", encoding="utf-8")

            report = install_overlay(overlay, app_dir, TARGET)

            self.assertEqual(report["result"], "installed without overwriting application files")
            self.assertEqual((app_dir / "engines/tesseract/tessdata/eng.traineddata").read_bytes(), b"model")
            self.assertEqual(existing.read_text(encoding="utf-8"), "retain")
            self.assertTrue((app_dir / "third-party/Pandoc/COPYING.md").is_file())

    def test_overlay_contains_only_engine_assets_and_pandoc_corresponding_source_not_app_binary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = self.make_bundle(root)
            overlay = create_overlay(bundle, root / "engines.zip", TARGET)
            with zipfile.ZipFile(overlay) as archive:
                names = set(archive.namelist())
            self.assertNotIn(CFG["name"], names)
            self.assertIn("engines/pandoc/bin/pandoc", names)
            self.assertIn("third-party/Pandoc/COPYING.md", names)
            self.assertIn("OFFLINE_ENGINE_PACK.json", names)

    def test_ocr_only_overlay_installs_without_pandoc_and_keeps_only_tesseract(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = self.make_bundle(root)
            overlay = create_overlay(bundle, root / "ocr-only.zip", TARGET, include_pandoc=False)
            with zipfile.ZipFile(overlay) as archive:
                names = set(archive.namelist())
            self.assertIn("engines/tesseract/tessdata/eng.traineddata", names)
            self.assertNotIn("engines/pandoc/bin/pandoc", names)
            self.assertFalse(any(name.startswith("third-party/Pandoc/") for name in names))

            app_dir = root / "installed"
            app_dir.mkdir()
            (app_dir / CFG["name"]).write_bytes(elf_fixture())
            (app_dir / "third-party").mkdir()
            report = install_overlay(overlay, app_dir, TARGET)
            self.assertEqual(report["components"], ["tesseract"])
            self.assertTrue((app_dir / "engines/tesseract/tessdata/eng.traineddata").is_file())
            self.assertFalse((app_dir / "third-party/Pandoc").exists())

    def test_refuses_wrong_architecture_and_does_not_install_any_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            overlay = create_overlay(self.make_bundle(root), root / "engines.zip", TARGET)
            app_dir = root / "installed"
            app_dir.mkdir()
            (app_dir / CFG["name"]).write_bytes(elf_fixture())
            (app_dir / "third-party").mkdir()

            with self.assertRaisesRegex(ValueError, "architecture"):
                install_overlay(overlay, app_dir, "aarch64-unknown-linux-gnu")
            self.assertFalse((app_dir / "engines").exists())

    def test_refuses_to_replace_an_existing_engine_install(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            overlay = create_overlay(self.make_bundle(root), root / "engines.zip", TARGET)
            app_dir = root / "installed"
            app_dir.mkdir()
            (app_dir / CFG["name"]).write_bytes(elf_fixture())
            (app_dir / "third-party").mkdir()
            (app_dir / "engines").mkdir()
            sentinel = app_dir / "engines/keep.txt"
            sentinel.write_text("keep", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "overwrite"):
                install_overlay(overlay, app_dir, TARGET)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")

    def test_rejects_modified_overlay_payload(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            overlay = create_overlay(self.make_bundle(root), root / "engines.zip", TARGET)
            tampered = root / "tampered.zip"
            with zipfile.ZipFile(overlay) as source, zipfile.ZipFile(tampered, "w") as output:
                for name in source.namelist():
                    data = source.read(name)
                    if name == "engines/pandoc/bin/pandoc":
                        data += b"tampered"
                    output.writestr(name, data)
            app_dir = root / "installed"
            app_dir.mkdir()
            (app_dir / CFG["name"]).write_bytes(elf_fixture())
            (app_dir / "third-party").mkdir()

            with self.assertRaisesRegex(ValueError, "size/hash metadata|hash/size mismatch"):
                install_overlay(tampered, app_dir, TARGET)
            self.assertFalse((app_dir / "engines").exists())

    def test_rejects_traversal_members_before_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            app_dir = root / "installed"
            app_dir.mkdir()
            (app_dir / CFG["name"]).write_bytes(elf_fixture())
            (app_dir / "third-party").mkdir()
            malicious = root / "bad.zip"
            manifest = {
                "schema_version": 1,
                "application": CFG["name"],
                "target": TARGET,
                "files": {"../escape": {"sha256": hashlib.sha256(b"x").hexdigest(), "bytes": 1}},
            }
            with zipfile.ZipFile(malicious, "w") as archive:
                archive.writestr("OFFLINE_ENGINE_PACK.json", json.dumps(manifest))
                archive.writestr("../escape", b"x")

            with self.assertRaisesRegex(ValueError, "unsafe path"):
                install_overlay(malicious, app_dir, TARGET)
            self.assertFalse((root / "escape").exists())


if __name__ == "__main__":
    unittest.main()
