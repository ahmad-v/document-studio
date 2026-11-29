"""Guard the canonical v1.3 package acceptance matrix against omissions."""

import csv
import tempfile
import unittest
from pathlib import Path

from validate_ecosystem_package_acceptance import REQUIRED_COLUMNS, validate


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
        self.assertEqual(validate(path), [])

    def test_rejects_missing_and_duplicate_combinations(self):
        rows = read_rows()
        malformed = rows[:-1] + [rows[0]]
        self.assertTrue(validate_rows(malformed))

    def test_rejects_claimed_launch_without_install_and_evidence(self):
        rows = read_rows()
        rows[0]["install_or_extract"] = "not-run"
        rows[0]["application_launch"] = "passed (GUI executed)"
        rows[0]["evidence"] = ""
        errors = validate_rows(rows)
        self.assertTrue(any("application_launch" in error for error in errors))
        self.assertTrue(any("evidence reference" in error for error in errors))


def read_rows():
    path = Path(__file__).with_name("ECOSYSTEM_PACKAGE_ACCEPTANCE.csv")
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def validate_rows(rows):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "matrix.csv"
        with path.open("w", newline="", encoding="utf-8") as destination:
            writer = csv.DictWriter(destination, fieldnames=REQUIRED_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return validate(path)


if __name__ == "__main__":
    unittest.main()
