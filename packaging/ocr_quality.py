"""Small, transparent OCR reference scorer for the synthetic CC0 fixture set."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path


def normalize(text: str) -> str:
    """NFC, case-fold and collapse whitespace; punctuation is deliberately retained."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def edit_distance(reference: list[str], observed: list[str]) -> int:
    """Levenshtein distance with O(min(n,m)) memory."""
    if len(reference) < len(observed):
        reference, observed = observed, reference
    previous = list(range(len(observed) + 1))
    for i, expected in enumerate(reference, 1):
        current = [i]
        for j, actual in enumerate(observed, 1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (expected != actual),
            ))
        previous = current
    return previous[-1]


def score(reference: str, observed: str) -> dict[str, object]:
    expected = normalize(reference)
    actual = normalize(observed)
    ref_words = expected.split()
    out_words = actual.split()
    word_errors = edit_distance(ref_words, out_words)
    char_errors = edit_distance(list(expected), list(actual))
    return {
        "reference_words": len(ref_words),
        "reference_characters": len(expected),
        "word_errors": word_errors,
        "character_errors": char_errors,
        "wer": word_errors / len(ref_words) if ref_words else 0.0,
        "cer": char_errors / len(expected) if expected else 0.0,
        "normalized_reference": expected,
        "normalized_output": actual,
    }


def load_cases(root: Path) -> list[dict[str, object]]:
    """Load only hash-pinned, relative-path synthetic reference fixtures."""
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("license") != "CC0-1.0":
        raise ValueError("Unsupported OCR reference fixture manifest or license")
    typeface = manifest.get("typeface")
    if (not isinstance(typeface, dict) or typeface.get("license") != "Bitstream Vera License; see FONT-COPYRIGHT"
            or typeface.get("font_file_distributed") is not False
            or not (root / "FONT-COPYRIGHT").is_file()):
        raise ValueError("OCR fixture typeface provenance and notice are incomplete")
    # Windows checkouts may normalize this text notice to CRLF. Hash its
    # canonical LF representation so the license evidence is checkout-safe.
    notice_bytes = (root / "FONT-COPYRIGHT").read_bytes().replace(b"\r\n", b"\n")
    notice_digest = hashlib.sha256(notice_bytes).hexdigest()
    if notice_digest != typeface.get("notice_sha256"):
        raise ValueError("OCR fixture typeface notice hash mismatch")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("OCR reference fixture manifest contains no cases")
    result = []
    for case in cases:
        if not isinstance(case, dict) or not str(case.get("license", "")).startswith(
            "Synthetic pixel image and reference text dedicated to CC0-1.0;"
        ):
            raise ValueError("OCR reference case is missing its synthetic fixture rights record")
        name = case.get("file")
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError("OCR reference fixture path must be a filename within the fixture directory")
        image = root / name
        if image.is_symlink() or not image.is_file():
            raise ValueError(f"OCR reference fixture is missing or unsafe: {name}")
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        if digest != case.get("sha256"):
            raise ValueError(f"OCR reference fixture hash mismatch: {name}")
        language = case.get("language")
        if language not in {"eng", "deu", "fra"}:
            raise ValueError(f"OCR fixture has an unavailable language: {name}")
        result.append({**case, "path": image})
    return result
