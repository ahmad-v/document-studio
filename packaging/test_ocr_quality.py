import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ocr_quality import assess_case, edit_distance, load_cases, normalize, score


class OcrQualityTests(unittest.TestCase):
    def test_normalization_is_nfc_casefolded_and_whitespace_stable(self):
        self.assertEqual(normalize("Cafe\u0301  TEXT\n"), "café text")

    def test_edit_distance_and_rates_use_independent_reference(self):
        self.assertEqual(edit_distance(list("kitten"), list("sitting")), 3)
        measured = score("Invoice 2048", "Invoice 2084")
        self.assertEqual(measured["word_errors"], 1)
        self.assertEqual(measured["character_errors"], 2)
        self.assertGreater(measured["wer"], 0)
        self.assertGreater(measured["cer"], 0)

    def test_checked_in_synthetic_fixture_manifest_is_cc0_and_hash_pinned(self):
        root = Path(__file__).parents[1] / "tests/fixtures/ocr-quality"
        cases = load_cases(root)
        self.assertEqual(len(cases), 9)
        self.assertEqual(
            {case["language"] for case in cases},
            {"eng", "deu", "fra", "ita", "spa"},
        )
        regression_cases = [case for case in cases if case.get("evaluation_role") != "measured_baseline"]
        self.assertTrue(all(case["max_wer"] == 0.0 and case["max_cer"] == 0.0 for case in regression_cases))
        for language, filename in (("ita", "reference-08-it.png"), ("spa", "reference-09-es.png")):
            case = next(case for case in cases if case["file"] == filename)
            self.assertEqual(case["language"], language)
            self.assertIs(case["independent_accuracy_evidence"], False)
            self.assertEqual(case["evaluation_role"], "synthetic_regression")
            local = case["local_smoke_observation"]
            self.assertEqual(local["wer"], 0.0)
            self.assertEqual(local["cer"], 0.0)
            self.assertIn("not independent accuracy evidence", local["scope"])

    def test_rejects_unbundled_fixture_language(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = Path(__file__).parents[1] / "tests/fixtures/ocr-quality"
            shutil.copytree(source, root / "source")
            fixture_root = root / "source"
            manifest_path = fixture_root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["cases"][0]["language"] = "por"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unavailable language"):
                load_cases(fixture_root)

    def test_original_curly_apostrophe_case_retains_measured_baseline_scores(self):
        root = Path(__file__).parents[1] / "tests/fixtures/ocr-quality"
        cases = load_cases(root)
        french = next(case for case in cases if case.get("evaluation_role") == "measured_baseline")
        self.assertEqual(french["reference"], "Le français paraît déjà l’été.")
        self.assertEqual(french["sha256"], "f06957e48b5616d5336701e61f73b513cc4771163c0589b2c1798f1b67388f9d")
        measured = assess_case(french, "Le français paraît déjà l'été.")
        self.assertEqual(measured["word_errors"], 1)
        self.assertEqual(measured["character_errors"], 1)
        self.assertAlmostEqual(measured["wer"], 0.2)
        self.assertAlmostEqual(measured["cer"], 1 / 30)
        self.assertEqual(measured["quality_interpretation"], "reproduced measured limitation; not accuracy acceptance")

    def test_baseline_output_change_requires_explicit_reevaluation(self):
        root = Path(__file__).parents[1] / "tests/fixtures/ocr-quality"
        baseline = next(case for case in load_cases(root) if case.get("evaluation_role") == "measured_baseline")
        with self.assertRaisesRegex(ValueError, "re-evaluate it explicitly"):
            assess_case(baseline, "Le français paraît déjà l’été.")

    def test_post_diagnostic_fixture_is_separate_and_not_independent_evidence(self):
        root = Path(__file__).parents[1] / "tests/fixtures/ocr-quality"
        case = next(case for case in load_cases(root) if case.get("evaluation_role") == "post_diagnostic_regression")
        self.assertEqual(case["file"], "reference-07-fr-post-diagnostic.png")
        self.assertIs(case["independent_accuracy_evidence"], False)
        measured = assess_case(case, "Le français paraît déjà l'été.")
        self.assertEqual(measured["wer"], 0.0)
        self.assertEqual(measured["cer"], 0.0)
        self.assertIn("not independent quality evidence", measured["quality_interpretation"])

    def test_rejects_fixture_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "sample.png").write_bytes(b"not the recorded image")
            notice = root / "FONT-COPYRIGHT"
            notice.write_text("fixture font notice", encoding="utf-8")
            (root / "manifest.json").write_text(json.dumps({
                "schema_version": 1,
                "license": "CC0-1.0",
                "typeface": {
                    "license": "Bitstream Vera License; see FONT-COPYRIGHT",
                    "font_file_distributed": False,
                    "notice_sha256": hashlib.sha256(notice.read_bytes()).hexdigest(),
                },
                "cases": [{
                    "file": "sample.png",
                    "reference": "known text",
                    "license": "Synthetic pixel image and reference text dedicated to CC0-1.0; DejaVu Sans output, see fixture FONT-COPYRIGHT.",
                    "sha256": "0" * 64,
                }],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                load_cases(root)

    def test_font_notice_hash_is_stable_across_windows_line_endings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ocr-quality"
            source = Path(__file__).parents[1] / "tests/fixtures/ocr-quality"
            shutil.copytree(source, root)
            notice = root / "FONT-COPYRIGHT"
            notice.write_bytes(notice.read_bytes().replace(b"\n", b"\r\n"))
            self.assertEqual(len(load_cases(root)), 9)


if __name__ == "__main__":
    unittest.main()
