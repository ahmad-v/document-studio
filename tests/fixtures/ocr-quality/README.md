# Synthetic OCR reference fixtures

These four English PNGs are synthetic text images created locally for OCR regression checks. Their pixel files and reference strings are dedicated to the public domain under CC0 1.0. They contain no photographs, people, documents, or third-party text.

The glyphs were rendered using DejaVu Sans from Debian's `fonts-dejavu-core` package (font software is not distributed in this fixture directory). Its copyright and Bitstream Vera license are included in `FONT-COPYRIGHT` for provenance. The images are output artwork; the font license permits their use and distribution.

`manifest.json` records each exact reference, per-image SHA-256, and strict zero-error regression thresholds. The workflow normalizes Unicode to NFC, folds case, collapses whitespace, retains punctuation, and reports per-image WER and CER. This small, clean synthetic set is a regression check only and is not representative evidence of general OCR accuracy.
