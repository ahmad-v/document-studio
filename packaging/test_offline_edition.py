import json
import os
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch
import zipfile

from offline_edition import (
    build,
    copy_pack_files,
    extract_bundle_zip,
    installed_lifecycle_evidence,
    run_offline,
    verify_pandoc_in_bundle,
    write_bundle_zip,
)
from offline_matrix import matrix_for_event
from pandoc_engine import TARGETS, descriptor, digest, provenance
from package import CFG
from portable import private_ocr_executable


class OfflineEditionTests(unittest.TestCase):
    def test_installed_lifecycle_evidence_requires_post_install_operations(self):
        install = {
            "target": "x86_64-unknown-linux-gnu",
            "components": ["tesseract", "pandoc"],
            "installed_files": 47,
            "installed_bytes": 194699853,
            "result": "installed without overwriting application files",
        }
        smoke = {
            "pandoc_conversion_passed": True,
            "ocr_passed": True,
            "network_check_passed": True,
        }

        evidence = installed_lifecycle_evidence(install["target"], install, smoke)

        self.assertEqual(evidence["status"], "passed")
        self.assertEqual(evidence["installed_files"], 47)
        self.assertIn("strace", evidence["network_check"])
        self.assertIn("detection, not OS-level network denial", evidence["network_check"])
        self.assertIn("not a conventional OS installer", evidence["limitations"])
        self.assertIn("Windows ARM64", evidence["limitations"][-1])
        for target, marker in (
            ("aarch64-apple-darwin", "sandbox-exec denies"),
            ("x86_64-pc-windows-msvc", "Firewall blocks outbound"),
        ):
            selected = dict(install, target=target)
            platform_evidence = installed_lifecycle_evidence(target, selected, smoke)
            with self.subTest(target=target):
                self.assertIn(marker, platform_evidence["network_check"])
        for missing in ("pandoc_conversion_passed", "ocr_passed", "network_check_passed"):
            failed_smoke = dict(smoke)
            failed_smoke[missing] = False
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "pass"):
                installed_lifecycle_evidence(install["target"], install, failed_smoke)

    def test_installed_lifecycle_does_not_claim_windows_arm64_pandoc(self):
        with self.assertRaisesRegex(ValueError, "No combined installed-edition"):
            installed_lifecycle_evidence(
                "aarch64-pc-windows-msvc",
                {"target": "aarch64-pc-windows-msvc", "components": ["tesseract", "pandoc"]},
                {"pandoc_conversion_passed": True, "ocr_passed": True, "network_check_passed": True},
            )

    def test_bundle_zip_normalizes_pre_1980_file_timestamps(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "document-studio"
            bundle.mkdir()
            payload = bundle / "payload.bin"
            payload.write_bytes(b"offline payload")
            os.utime(payload, (0, 0))
            archive = root / "bundle.zip"

            write_bundle_zip(bundle, archive)

            with zipfile.ZipFile(archive) as result:
                self.assertIsNone(result.testzip())
                info = result.getinfo("document-studio/payload.bin")
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(result.read(info), b"offline payload")

    @unittest.skipUnless(os.name == "posix", "Unix executable modes are POSIX-specific")
    def test_extracted_bundle_restores_executable_modes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "document-studio"
            bundle.mkdir()
            binary = bundle / "engines" / "tesseract" / "tesseract"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"synthetic executable")
            binary.chmod(0o755)
            archive = root / "edition.zip"
            write_bundle_zip(bundle, archive)
            extracted = root / "extracted"
            extracted.mkdir()

            extract_bundle_zip(archive, extracted)

            restored = extracted / "document-studio" / "engines" / "tesseract" / "tesseract"
            self.assertEqual(restored.stat().st_mode & 0o777, 0o755)
            self.assertTrue(os.access(restored, os.X_OK))

    def test_private_engine_workflow_selects_native_pandoc_asset(self):
        workflow = (Path(__file__).parents[1] / ".github/workflows/offline-edition.yml").read_text(encoding="utf-8")
        self.assertIn("x86_64-unknown-linux-gnu) pandoc_asset=pandoc-3.14-linux-amd64.tar.gz", workflow)
        self.assertIn("aarch64-unknown-linux-gnu) pandoc_asset=pandoc-3.14-linux-arm64.tar.gz", workflow)
        self.assertIn('"https://github.com/jgm/pandoc/releases/download/3.14/$pandoc_asset"', workflow)

    def test_only_native_pandoc_targets_with_ocr_packaged_smokes_are_advertised(self):
        from offline_edition import SUPPORTED_TARGETS

        self.assertEqual(SUPPORTED_TARGETS, {
            "x86_64-unknown-linux-gnu",
            "aarch64-unknown-linux-gnu",
            "aarch64-apple-darwin",
            "x86_64-pc-windows-msvc",
        })
        self.assertNotIn("aarch64-pc-windows-msvc", SUPPORTED_TARGETS)

    def test_native_pandoc_asset_selection_excludes_windows_arm64(self):
        workflow = (Path(__file__).parents[1] / ".github/workflows/offline-edition.yml").read_text(encoding="utf-8")
        self.assertIn("aarch64-apple-darwin) pandoc_asset=pandoc-3.14-arm64-macOS.zip", workflow)
        self.assertIn("x86_64-pc-windows-msvc) pandoc_asset=pandoc-3.14-windows-x86_64.zip", workflow)
        self.assertNotIn("aarch64-pc-windows-msvc) pandoc_asset=", workflow)
        self.assertIn("DOCUMENT_OCR_REQUIRE_WINDOWS_FIREWALL", workflow)
        self.assertIn("DOCUMENT_OCR_REQUIRE_MAC_SANDBOX", workflow)

    def test_workflow_selects_focus_targets_before_expanding_native_matrix(self):
        workflow = (Path(__file__).parents[1] / ".github/workflows/offline-edition.yml").read_text(encoding="utf-8")
        plan = workflow.split("  plan:", maxsplit=1)[1].split("  native-edition:", maxsplit=1)[0]
        self.assertIn("matrix: ${{ steps.select.outputs.matrix }}", workflow)
        self.assertIn("${{ fromJSON(needs.plan.outputs.matrix) }}", workflow)
        self.assertIn("packaging/offline_matrix.py", workflow)
        self.assertLess(plan.index("actions/checkout@"), plan.index("packaging/offline_matrix.py"))
        self.assertNotIn("inputs.target == matrix.target", workflow)

    def test_focused_dispatch_matrix_contains_only_the_requested_native_target(self):
        matrix = matrix_for_event("workflow_dispatch", "aarch64-apple-darwin")
        self.assertEqual([entry["target"] for entry in matrix["include"]], ["aarch64-apple-darwin"])
        self.assertEqual(matrix["include"][0]["runner"], "macos-15")

    def test_dispatch_all_and_labeled_pull_request_include_supported_targets(self):
        supported = [
            "x86_64-unknown-linux-gnu",
            "aarch64-unknown-linux-gnu",
            "aarch64-apple-darwin",
            "x86_64-pc-windows-msvc",
        ]
        self.assertEqual([entry["target"] for entry in matrix_for_event("workflow_dispatch", "all")["include"]], supported)
        self.assertEqual([entry["target"] for entry in matrix_for_event("pull_request", "all")["include"]], supported)
        with self.assertRaisesRegex(ValueError, "Unsupported focused target"):
            matrix_for_event("workflow_dispatch", "aarch64-pc-windows-msvc")

    def test_windows_offline_firewall_rules_are_per_executable_and_removed(self):
        source = (Path(__file__).parents[1] / "packaging/offline_edition.py").read_text(encoding="utf-8")
        self.assertIn("$programs[$i]", source)
        self.assertIn("-Profile Domain,Private,Public", source)
        self.assertIn("Remove-NetFirewallRule -Name", source)

    def test_windows_firewall_rules_block_all_three_payload_executables_and_are_removed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "bundle"
            app = bundle / (CFG["name"] + ".exe")
            pandoc = bundle / TARGETS["x86_64-pc-windows-msvc"]["executable"]
            tesseract = private_ocr_executable(app, "x86_64-pc-windows-msvc")
            for path in (app, pandoc, tesseract):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test")
            success = CompletedProcess([], 0, "", "")
            with patch("offline_edition.subprocess.run", return_value=success) as run:
                result = run_offline([app, "--version"], root, root / "trace", bundle,
                                     "x86_64-pc-windows-msvc")
            self.assertEqual(result.returncode, 0)
            self.assertEqual(run.call_count, 3)
            add_script = run.call_args_list[0].args[0][-1]
            execute_args = run.call_args_list[1].args[0]
            remove_script = run.call_args_list[2].args[0][-1]
            self.assertIn("-Direction Outbound -Action Block", add_script)
            self.assertIn("-Profile Domain,Private,Public", add_script)
            self.assertIn("$programs[$i]", add_script)
            self.assertEqual(execute_args, [app, "--version"])
            self.assertIn("Remove-NetFirewallRule -Name", remove_script)

    def test_windows_firewall_cleanup_runs_if_rule_creation_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "bundle"
            app = bundle / (CFG["name"] + ".exe")
            pandoc = bundle / TARGETS["x86_64-pc-windows-msvc"]["executable"]
            tesseract = private_ocr_executable(app, "x86_64-pc-windows-msvc")
            for path in (app, pandoc, tesseract):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test")
            failure = RuntimeError("rule creation failed")
            with patch("offline_edition.subprocess.run", side_effect=[failure, CompletedProcess([], 0, "", "")]) as run:
                with self.assertRaisesRegex(RuntimeError, "rule creation failed"):
                    run_offline([app, "--version"], root, root / "trace", bundle,
                                "x86_64-pc-windows-msvc")
            self.assertEqual(run.call_count, 2)
            self.assertIn("Remove-NetFirewallRule -Name", run.call_args_list[1].args[0][-1])

    def test_windows_firewall_cleanup_runs_when_payload_times_out(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "bundle"
            app = bundle / (CFG["name"] + ".exe")
            pandoc = bundle / TARGETS["x86_64-pc-windows-msvc"]["executable"]
            tesseract = private_ocr_executable(app, "x86_64-pc-windows-msvc")
            for path in (app, pandoc, tesseract):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test")
            timeout = TimeoutExpired([str(app)], 1)
            with patch("offline_edition.subprocess.run", side_effect=[CompletedProcess([], 0, "", ""), timeout, CompletedProcess([], 0, "", "")]) as run:
                with self.assertRaises(TimeoutExpired):
                    run_offline([app, "--version"], root, root / "trace", bundle,
                                "x86_64-pc-windows-msvc")
            self.assertEqual(run.call_count, 3)
            self.assertIn("Remove-NetFirewallRule -Name", run.call_args_list[2].args[0][-1])

    def test_macos_offline_profile_allows_private_engine_child_but_denies_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            success = CompletedProcess([], 0, "", "")
            with patch("offline_edition.shutil.which", return_value="/usr/bin/sandbox-exec"), \
                    patch("offline_edition.subprocess.run", return_value=success) as run:
                result = run_offline([root / "document-studio", "--help"], root,
                                     root / "trace", root / "bundle", "aarch64-apple-darwin")
            self.assertEqual(result.returncode, 0)
            invocation = run.call_args.args[0]
            profile = invocation[2]
            self.assertIn("(allow process-fork)", profile)
            self.assertIn('(allow process-exec (literal "', profile)
            self.assertIn("(deny network*)", profile)
            portable = (Path(__file__).parents[1] / "packaging/portable.py").read_text(encoding="utf-8")
            self.assertIn("(allow process-fork)", portable)
            self.assertIn("(allow process-exec (literal", portable)
            self.assertIn("(deny network*)", portable)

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

    def test_bundled_pandoc_manifest_must_match_the_native_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / "engines/pandoc/bin/pandoc"
            executable.parent.mkdir(parents=True)
            header = bytearray(64)
            header[:6] = b"\x7fELF\x02\x01"
            header[18:20] = (62).to_bytes(2, "little")
            executable.write_bytes(header)
            notices = root / "third-party/Pandoc"
            notices.mkdir(parents=True)
            (notices / "COPYING.md").write_text("license", encoding="utf-8")
            (notices / "COPYRIGHT").write_text("copyright", encoding="utf-8")
            (notices / "pandoc-3.14.tar.gz").write_bytes(b"source")
            manifest = root / "engines/manifest.json"
            manifest.write_text(
                json.dumps(descriptor(digest(executable), "x86_64-unknown-linux-gnu")),
                encoding="utf-8",
            )
            (root / "engines/pandoc-provenance.json").write_text(
                json.dumps(provenance("x86_64-unknown-linux-gnu")), encoding="utf-8"
            )

            verify_pandoc_in_bundle(root, "x86_64-unknown-linux-gnu")
            with self.assertRaisesRegex(ValueError, "provenance"):
                verify_pandoc_in_bundle(root, "aarch64-unknown-linux-gnu")


if __name__ == "__main__":
    unittest.main()
