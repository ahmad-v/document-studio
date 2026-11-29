import tempfile
import unittest
from pathlib import Path

from offline_edition import build, copy_pack_files


class OfflineEditionTests(unittest.TestCase):
    def test_non_linux_target_is_not_advertised_as_combined_offline_edition(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, "Linux targets only"):
                build(root / "app.exe", root / "pandoc", root / "ocr", root / "out", "x86_64-pc-windows-msvc")

    def test_private_pandoc_files_merge_under_existing_engines_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "pandoc-pack"
            bundle = root / "application"
            (source / "engines/pandoc/bin").mkdir(parents=True)
            (source / "engines/pandoc/bin/pandoc").write_bytes(b"pandoc")
            (source / "engines/manifest.json").write_text("{}", encoding="utf-8")
            (source / "third-party/Pandoc").mkdir(parents=True)
            (source / "third-party/Pandoc/COPYING.md").write_text("license", encoding="utf-8")
            (bundle / "engines/tesseract/tessdata").mkdir(parents=True)
            (bundle / "engines/tesseract/tessdata/eng.traineddata").write_bytes(b"model")

            copy_pack_files(source, bundle)

            self.assertEqual((bundle / "engines/tesseract/tessdata/eng.traineddata").read_bytes(), b"model")
            self.assertEqual((bundle / "engines/pandoc/bin/pandoc").read_bytes(), b"pandoc")
            self.assertEqual((bundle / "engines/manifest.json").read_text(encoding="utf-8"), "{}")

    def test_private_engine_pack_collision_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "pandoc-pack"
            bundle = root / "application"
            source.mkdir()
            bundle.mkdir()
            (source / "manifest.json").write_text("pandoc", encoding="utf-8")
            (bundle / "manifest.json").write_text("existing", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "collide"):
                copy_pack_files(source, bundle)
            self.assertEqual((bundle / "manifest.json").read_text(encoding="utf-8"), "existing")

    def test_symlink_in_private_pack_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "pandoc-pack"
            bundle = root / "application"
            source.mkdir()
            bundle.mkdir()
            target = root / "outside"
            target.write_text("external", encoding="utf-8")
            (source / "escape").symlink_to(target)

            with self.assertRaisesRegex(ValueError, "symlinks"):
                copy_pack_files(source, bundle)


if __name__ == "__main__":
    unittest.main()
