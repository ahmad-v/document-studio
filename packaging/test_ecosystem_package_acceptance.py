"""Guard the canonical v1.3 package acceptance matrix against omissions."""
import csv
import unittest
from pathlib import Path


class EcosystemAcceptanceMatrixTests(unittest.TestCase):
    def test_matrix_covers_each_required_combination_once(self):
        path = Path(__file__).with_name("ECOSYSTEM_PACKAGE_ACCEPTANCE.csv")
        with path.open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))

        expected = set()
        studios = {"file-studio", "data-studio", "document-studio", "speech-studio"}
        formats = {
            "windows-x64": {"exe", "msi", "portable-zip"},
            "windows-arm64": {"exe", "msi", "portable-zip"},
            "linux-x64": {"deb", "rpm", "appimage", "flatpak"},
            "linux-arm64": {"deb", "rpm", "appimage", "flatpak"},
            "macos-arm64": {"dmg"},
        }
        for studio in studios:
            for target, target_formats in formats.items():
                expected.update((studio, target, fmt) for fmt in target_formats)

        actual = [(row["studio"], row["target"], row["format"]) for row in rows]
        self.assertEqual(len(actual), 60)
        self.assertEqual(len(set(actual)), 60)
        self.assertEqual(set(actual), expected)

    def test_each_row_has_separate_lifecycle_evidence_fields(self):
        path = Path(__file__).with_name("ECOSYSTEM_PACKAGE_ACCEPTANCE.csv")
        with path.open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        self.assertTrue(rows)
        required = {
            "package_build",
            "architecture",
            "install_or_extract",
            "application_launch",
            "native_dependencies",
            "private_engines",
            "model_assets",
            "offline_operation",
            "settings_persistence",
            "desktop_integration",
            "upgrade",
            "uninstall",
            "user_data_preservation",
            "third_party_notices",
            "integrity",
            "compressed_bytes",
            "installed_bytes",
            "evidence",
            "limitations",
        }
        self.assertTrue(required.issubset(rows[0]))
        for row in rows:
            self.assertTrue(all(row[column] for column in required))


if __name__ == "__main__":
    unittest.main()
