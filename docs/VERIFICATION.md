# Verification evidence

The integration run used Rust 1.88.0 on Linux x86_64 with Localwright pinned to the revision in `Cargo.lock`. Formatting, locked all-target checking, default and headless tests, strict Clippy, and CLI help passed.

The DOCX and PDF tests passed. Python-docx independently read the generated paragraphs and heading markup. pypdf independently confirmed the page count, order, and content after CLI split and merge.

The earlier Check workflow defined five platform jobs. The current workflow architecture keeps a stable Linux x64 quick check, with five-target verification moved to the manual/`platform-validation` native workflow. Device tests and installer verification remain open.

On 2026-11-27, the locked headless suite passed 10 tests and strict Clippy passed on Linux x86_64 with Rust 1.88.0. The page-delete fixture reloaded the output PDF, confirmed the remaining page text and checked refusal to delete every page, duplicate selections and invalid page numbers. The capability registry JSON and whitespace checks passed.

The new Hayro 0.9.0 route was tested under Rust 1.95.0 on a generated two-page PDF. It rendered page 1 as 200×300 RGBA with a black center pixel (FNV-1a64 `f02a254f4e23a225`) and page 2 as 200×300 RGBA with a white center pixel. Page selection and rejection of page 0 and page 3 passed. The separate Iced preview window, native multi-platform behavior, hostile input limits and package integration remain unverified.

## Private OCR and Pandoc edition evidence

The extracted unsigned combined engine edition passed per-target offline smoke on Linux x64 and Linux ARM64 in jobs 141441519830 and 141441519806 of run 46293270038, Windows x64 in job 141453385272 of run 46297045233, and Apple Silicon in job 141470833596 of run 46302629528. The first two Linux jobs passed even though the overall run later failed on other target jobs; evidence is recorded per job, not by overall run conclusion. The edition verifies app-relative engine hashes, a reference OCR image, selected-page searchable-PDF OCR, offline execution, Pandoc Markdown-to-HTML output with Unicode and metadata, and source/no-overwrite behavior. macOS uses a network-denying sandbox; Windows uses outbound firewall rules; Linux uses network syscall tracing.

The standalone extracted Windows ARM64 private OCR pack passed in job 141491130953 of run 46309087669. That targeted run checked the native runner, Tesseract/model pack hashes, extracted OCR PNG recognition, selected-page searchable PDF, network denial and output preservation. Its head `713998bf04663f8778221459ee70981e3003b941` differed from then-current main `3f83237` only in documentation and a Pandoc packager test; OCR implementation and smoke workflow were unchanged. This verifies OCR on five native targets but does not create a combined Pandoc edition for Windows ARM64.

The exact per-engine/target evidence and unsupported state are machine-readable in [ENGINE_PACK_ACCEPTANCE.json](ENGINE_PACK_ACCEPTANCE.json). Engine-pack smoke does not verify standard installer inclusion, signed installation, upgrade/uninstall behavior, or user-data preservation. Earlier cross-target OCR pack evidence covered English. Linux x64 offline-edition workflow 46429938316 built, extracted and exercised the hash-pinned English, German and French tessdata_fast assets with native language selection and searchable PDF output. Its report preserves the French curly-apostrophe baseline at WER 0.20/CER 0.0333 as a measured punctuation error. This is not broad multilingual OCR accuracy evidence. The Italian and Spanish model pins and synthetic regressions are new source changes without hosted pack execution evidence yet. Pandoc remains structural conversion rather than PDF rendering or Office layout preservation.
