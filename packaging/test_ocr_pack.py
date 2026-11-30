"""Fast, host-independent checks for the private OCR pack target guard."""
import unittest
from unittest.mock import patch

from build_ocr_pack import load_language_model_pins, validate_native_target


class NativeOcrTargetTests(unittest.TestCase):
    def test_five_model_pins_have_exact_upstream_sizes_and_git_blobs(self):
        models = load_language_model_pins()["models"]
        self.assertEqual(set(models), {"eng", "deu", "fra", "ita", "spa"})
        self.assertEqual(models["ita"]["bytes"], 2701314)
        self.assertEqual(models["ita"]["git_blob_sha1"], "edbffbe0e51892b240630b5eeabededa7e7c9c4f")
        self.assertEqual(models["spa"]["bytes"], 2294433)
        self.assertEqual(models["spa"]["git_blob_sha1"], "72e901f13ca52cfe34cf239a368b9ed3c0ddaf26")
        self.assertEqual(models["ita"]["sha256"], "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827")
        self.assertEqual(models["spa"]["sha256"], "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464")

    @patch("build_ocr_pack.platform.system", return_value="Linux")
    def test_accepts_matching_native_linux_targets(self, _system):
        validate_native_target("x86_64-unknown-linux-gnu", "x86_64")
        validate_native_target("aarch64-unknown-linux-gnu", "aarch64")

    @patch("build_ocr_pack.platform.system", return_value="Linux")
    def test_rejects_wrong_architecture(self, _system):
        with self.assertRaisesRegex(RuntimeError, "matching native runner"):
            validate_native_target("aarch64-unknown-linux-gnu", "x86_64")

    @patch("build_ocr_pack.platform.system", return_value="Darwin")
    def test_rejects_non_linux_hosts(self, _system):
        with self.assertRaisesRegex(RuntimeError, "matching native runner"):
            validate_native_target("x86_64-unknown-linux-gnu", "x86_64")

    def test_accepts_only_native_static_pack_targets(self):
        validate_native_target("aarch64-apple-darwin", "arm64", "Darwin")
        validate_native_target("x86_64-pc-windows-msvc", "AMD64", "Windows")
        validate_native_target("aarch64-pc-windows-msvc", "arm64", "Windows")
        with self.assertRaisesRegex(RuntimeError, "matching native runner"):
            validate_native_target("x86_64-pc-windows-msvc", "arm64", "Windows")
        with self.assertRaisesRegex(RuntimeError, "matching native runner"):
            validate_native_target("aarch64-pc-windows-msvc", "AMD64", "Windows")


if __name__ == "__main__":
    unittest.main()
