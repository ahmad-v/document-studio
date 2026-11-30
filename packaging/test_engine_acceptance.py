"""Regression checks for precise private engine distribution claims."""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
MATRIX = ROOT / "docs/ENGINE_PACK_ACCEPTANCE.json"
REQUIRED_TARGETS = {
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
    "aarch64-apple-darwin",
    "x86_64-pc-windows-msvc",
    "aarch64-pc-windows-msvc",
}
PASS = "extracted_offline_smoke_passed"


class EngineAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = json.loads(MATRIX.read_text(encoding="utf-8"))

    def test_ocr_evidence_covers_all_native_targets_with_run_and_job_ids(self):
        targets = self.matrix["engines"]["tesseract"]["targets"]
        self.assertEqual(set(targets), REQUIRED_TARGETS)
        for target, evidence in targets.items():
            with self.subTest(target=target):
                self.assertEqual(evidence["status"], PASS)
                self.assertGreater(evidence["workflow_run"], 0)
                self.assertGreater(evidence["job"], 0)
                self.assertTrue(evidence["checks"])
                self.assertIn("selected-page searchable PDF OCR", evidence["checks"])

    def test_pandoc_claims_only_reviewed_native_assets(self):
        targets = self.matrix["engines"]["pandoc"]["targets"]
        self.assertEqual(set(targets), REQUIRED_TARGETS)
        for target in REQUIRED_TARGETS - {"aarch64-pc-windows-msvc"}:
            evidence = targets[target]
            with self.subTest(target=target):
                self.assertEqual(evidence["status"], PASS)
                self.assertGreater(evidence["workflow_run"], 0)
                self.assertGreater(evidence["job"], 0)
                self.assertIn("Markdown to HTML structural conversion with Unicode and metadata", evidence["checks"])
        unsupported = targets["aarch64-pc-windows-msvc"]
        self.assertEqual(unsupported["status"], "unsupported")
        self.assertIn("no reviewed native", unsupported["reason"])
        lifecycle = self.matrix["installation_lifecycle"]
        self.assertEqual(lifecycle["status"], "app_relative_development_overlay_install_and_post_install_use_verified")
        self.assertEqual(len(lifecycle["evidence"]), 1)
        install_evidence = lifecycle["evidence"][0]
        self.assertEqual(install_evidence["workflow_run"], 46367268681)
        self.assertEqual(
            set(install_evidence["targets"]),
            REQUIRED_TARGETS - {"aarch64-pc-windows-msvc"},
        )
        self.assertEqual(install_evidence["result"], "passed")
        self.assertIn("not OS-level denial", install_evidence["network_boundary"])
        self.assertIn("does not cover registry/file associations", install_evidence["limitations"][1])

    def test_capability_registry_matches_engine_target_matrix(self):
        registry = json.loads((ROOT / "docs/capabilities.json").read_text(encoding="utf-8"))
        routes = {route["operation"]: route for route in registry["development_routes"]}
        ocr_targets = sorted(self.matrix["engines"]["tesseract"]["targets"])
        pandoc_targets = sorted(
            target
            for target, evidence in self.matrix["engines"]["pandoc"]["targets"].items()
            if evidence["status"] == PASS
        )
        self.assertEqual(sorted(routes["ocr-png"]["targets"]), ocr_targets)
        self.assertEqual(sorted(routes["ocr-pdf"]["targets"]), ocr_targets)
        self.assertEqual(sorted(routes["convert-document"]["targets"]), pandoc_targets)
        self.assertIn("ENGINE_PACK_ACCEPTANCE.json", routes["convert-document"]["fixture_status"])


if __name__ == "__main__":
    unittest.main()
