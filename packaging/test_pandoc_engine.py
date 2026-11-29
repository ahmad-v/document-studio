"""Pinned private Pandoc pack creation and archive-safety checks."""
import hashlib
import importlib.util
import io
import json
import stat
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

MODULE_SPEC = importlib.util.spec_from_file_location(
    "pandoc_engine", Path(__file__).with_name("pandoc_engine.py")
)
PACKER = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(PACKER)


class PandocPackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.archive = self.root / "pandoc.tar.gz"
        self.source_archive = self.root / "pandoc-source.tar.gz"
        self.source_bytes = b"corresponding source archive fixture"
        self.source_archive.write_bytes(self.source_bytes)
        self.binary = b"private pandoc binary fixture"
        with tarfile.open(self.archive, "w:gz") as archive:
            member = tarfile.TarInfo(PACKER.MEMBER)
            member.mode = 0o755
            member.size = len(self.binary)
            archive.addfile(member, io.BytesIO(self.binary))

    def tearDown(self):
        self.temp.cleanup()

    def test_windows_arm64_is_not_advertised_without_a_reviewed_native_pack(self):
        # Do not accidentally stage the x86_64 release binary as an ARM64 pack.
        self.assertNotIn("aarch64-pc-windows-msvc", PACKER.TARGETS)

    def test_builds_hash_verified_application_relative_engine_pack(self):
        pack = PACKER.create_pack(
            self.archive,
            self.root / "pack",
            self.source_archive,
            archive_size=self.archive.stat().st_size,
            archive_sha256=PACKER.digest(self.archive),
            source_size=self.source_archive.stat().st_size,
            source_sha256=PACKER.digest(self.source_archive),
        )
        PACKER.verify_pack(
            pack,
            hashlib.sha256(self.binary).hexdigest(),
            PACKER.digest(self.source_archive),
        )
        executable = pack / "engines/pandoc/bin/pandoc"
        self.assertEqual(executable.read_bytes(), self.binary)
        self.assertTrue(executable.stat().st_mode & 0o111)
        manifest = json.loads((pack / "engines/manifest.json").read_text())
        self.assertIn("GPL-2.0-or-later", json.dumps(manifest))
        self.assertNotIn("provenance", manifest)
        provenance = json.loads(
            (pack / "engines/pandoc-provenance.json").read_text()
        )
        self.assertEqual(provenance["target"], PACKER.DEFAULT_TARGET)
        self.assertEqual(provenance["source_sha256"], PACKER.digest(self.source_archive))
        self.assertEqual(
            (pack / "third-party/Pandoc" / PACKER.SOURCE_ASSET).read_bytes(),
            self.source_bytes,
        )

    def test_rejects_source_hash_mismatch(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            PACKER.verify_archive(self.archive, self.archive.stat().st_size, "0" * 64)

    def test_rejects_symlink_instead_of_expected_regular_executable(self):
        destination = self.root / "binary"
        with tarfile.open(self.archive, "w:gz") as archive:
            member = tarfile.TarInfo(PACKER.MEMBER)
            member.type = tarfile.SYMTYPE
            member.linkname = "../../outside"
            archive.addfile(member)
        with self.assertRaisesRegex(ValueError, "regular file"):
            PACKER.extract_binary(self.archive, destination)
        self.assertFalse(destination.exists())

    def test_stages_a_hash_pinned_windows_zip_with_platform_executable_path(self):
        target = "x86_64-pc-windows-msvc"
        spec = PACKER.TARGETS[target]
        archive_path = self.root / "pandoc-windows.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(spec["member"], self.binary)
        pack = PACKER.create_pack(
            archive_path,
            self.root / "windows-pack",
            self.source_archive,
            archive_size=archive_path.stat().st_size,
            archive_sha256=PACKER.digest(archive_path),
            source_size=self.source_archive.stat().st_size,
            source_sha256=PACKER.digest(self.source_archive),
            target=target,
        )
        executable = pack / spec["executable"]
        self.assertEqual(executable.read_bytes(), self.binary)
        manifest = json.loads((pack / "engines/manifest.json").read_text())
        self.assertEqual(manifest["engines"][0]["executable"], spec["executable"])
        provenance = json.loads(
            (pack / "engines/pandoc-provenance.json").read_text()
        )
        self.assertEqual(provenance["target"], target)
        PACKER.verify_pack(pack, PACKER.digest(executable), PACKER.digest(self.source_archive), target)

    def test_stages_macos_zip_executable_with_native_execute_bits(self):
        target = "aarch64-apple-darwin"
        spec = PACKER.TARGETS[target]
        archive_path = self.root / "pandoc-macos.zip"
        # A common ZIP producer stores regular-file type but no execute bits.
        info = zipfile.ZipInfo(spec["member"])
        info.create_system = 3
        info.external_attr = (stat.S_IFREG | 0o600) << 16
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(info, self.binary)
        pack = PACKER.create_pack(
            archive_path,
            self.root / "macos-pack",
            self.source_archive,
            archive_size=archive_path.stat().st_size,
            archive_sha256=PACKER.digest(archive_path),
            source_size=self.source_archive.stat().st_size,
            source_sha256=PACKER.digest(self.source_archive),
            target=target,
        )
        executable = pack / spec["executable"]
        self.assertEqual(executable.read_bytes(), self.binary)
        self.assertEqual(stat.S_IMODE(executable.stat().st_mode), 0o755)
        PACKER.verify_pack(pack, PACKER.digest(executable), PACKER.digest(self.source_archive), target)

    def test_resource_limit_accepts_the_pinned_windows_executable_size(self):
        # Recorded from the exact SHA-pinned Pandoc 3.14 Windows x64 release
        # archive; this guard prevents an accidentally undersized unzip cap.
        self.assertGreaterEqual(PACKER.MAX_BINARY_BYTES, 240_978_696)

    def test_license_notice_hash_is_independent_of_checkout_newlines(self):
        canonical = b"Copyright line one\nCopyright line two\n"
        expected = hashlib.sha256(canonical).hexdigest()
        notice = self.root / "COPYING.md"
        notice.write_bytes(b"Copyright line one\r\nCopyright line two\r\n")
        self.assertEqual(PACKER.verified_notice_bytes(notice, expected), canonical)

    def test_rejects_zip_symlink_executable(self):
        target = "aarch64-apple-darwin"
        spec = PACKER.TARGETS[target]
        archive_path = self.root / "pandoc-mac.zip"
        info = zipfile.ZipInfo(spec["member"])
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr(info, b"../../outside")
        with self.assertRaisesRegex(ValueError, "regular file"):
            PACKER.extract_binary(archive_path, self.root / "unsafe", target)
        self.assertFalse((self.root / "unsafe").exists())


if __name__ == "__main__":
    unittest.main()
