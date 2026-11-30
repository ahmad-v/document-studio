# Experimental private OCR engine

The optional `ocr` feature adds English PNG-to-text and searchable-PDF routes. It uses Tesseract from a fixed directory next to the executable and verifies the pinned executable and language model before execution. Document Studio pins Localwright revision `684c98339d2c9a6d68609039c03d531fdc47f9b7`. macOS and Linux packs without private shared libraries run through its `EngineRuntime`, which rechecks the executable digest and applies bounded output, a controlled environment, a timeout, and process-group cancellation. The OCR adapter retains a narrow direct-supervisor compatibility path for Linux packs that require the verified private `LD_LIBRARY_PATH` and for Windows, where `CREATE_NO_WINDOW` preserves the existing no-console launch behavior. A non-UTF-8 path also takes the compatibility path because the current Localwright API accepts UTF-8 argument strings. These fallback paths retain the OCR adapter's timeout and output limits but do not provide the runtime's process-group cancellation. All routes stage input privately and use fixed arguments. PNG input is limited to 16 MiB and 16 million pixels; captured text is capped at 4 MiB. Output uses the Document Studio no-overwrite writer. These controls are process hygiene, not an operating-system sandbox.

## Building an engine-enabled candidate

Use audited, target-matching engine and language assets. Pin the expected SHA-256 of the executable in `DOCUMENT_OCR_TESSERACT_SHA256` and the English data file in `DOCUMENT_OCR_ENGLISH_SHA256` when building with `cargo build --locked --features ocr`. Use a review-controlled source for these digests. Stage the assets beside the application:

```text
document-studio
engines/tesseract/tesseract
engines/tesseract/tessdata/eng.traineddata
```

On Windows the executable is `tesseract.exe`. The application checks both assets before running OCR. The installed pack directory must be protected from modification by other users. Checksums establish integrity against the build-time pins. They do not sandbox the image parser or establish trust in its platform libraries.

Choose **Experimental PNG OCR** in the workbench. For CLI use `document-studio --cli ocr-png sample.png output.txt`. Omit the output for a preview. Review recognized text against the image.

## Linux smoke evidence

The Linux x86_64 smoke staged Debian's Tesseract 5.5.0 executable and English data next to the app. Both assets matched the build-time digests. A synthetic PNG returned the expected text with socket creation blocked. The test also refused an existing output and a modified English data file.

The smoke used host-provided Tesseract and Leptonica shared libraries as build/test fixtures. A distributable private pack still requires the complete native library set, license notices, a manifest and clean-device tests. The standard builds omit the optional OCR feature.

## Linux private libraries

For a reviewed Linux pack, place the private shared libraries under `engines/tesseract/lib/`. Every library must be a regular file, including each name required by the loader. Run `python3 packaging/ocr_library_manifest.py engines/tesseract` to create a new manifest and obtain its SHA-256. Add that reviewed digest to the two existing build pins as `DOCUMENT_OCR_LIBRARIES_SHA256`.

The app checks the pinned manifest and its exact library listing and limits before setting a child-only search path. Keep the installed files in a trusted directory. The source-built candidate below includes a matching library set and Debian package notices. Clean-target and in-app validation of this exact pack remain pending.

### Source-built Linux x86_64 candidate

Tesseract 5.5.0 was built from upstream commit `64eab6c457b2337dd690746a5fde5c222b40d5f8` against Debian Leptonica 1.84.1-4. The build disabled curl, archive support, training tools, the legacy recognizer, graphics, and OpenMP. The pack includes the shared libraries other than the host glibc and ELF loader. It records the Debian package versions and copyright notices alongside the upstream Tesseract license.

On Debian 13.7 with glibc 2.41, the staged engine recognized `LOCAL DOCUMENT OCR` from a synthetic PNG. The process ran with a cleared environment, an explicit private library path, and socket creation blocked. System call tracing observed no socket or connect calls. Dependency resolution confirmed that the remaining shared libraries loaded from the pack.

| Build pin | Candidate SHA-256 |
| --- | --- |
| `DOCUMENT_OCR_TESSERACT_SHA256` | `daee7207c0e56228102d5db02287d0f95f5a2bdd034d199a2b4ccf1f9a055ccd` |
| `DOCUMENT_OCR_ENGLISH_SHA256` | `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2` |
| `DOCUMENT_OCR_LIBRARIES_SHA256` | `74aec2b6c155dc6de784f7bcb761fc6d6badd76eea036eff2d1fd8e952fc367e` |

The Linux x86_64 Document Studio CLI was built with `ocr` and all three candidate pins. From a fresh application staging directory it recognized the synthetic PNG through the source-built pack and wrote the expected text to a new output. The traced app and child made no socket or connect calls while socket creation was blocked. This validates the app-relative route on the build host. Clean-device and installer evidence remain open.

The same pack supports `document-studio --cli ocr-png-pdf sample.png searchable.pdf`. The PDF route uses the built-in PDF renderer and checks that the generated output is a one-page unencrypted PDF before publishing it. Poppler extracted the expected text, reported one page, and extracted image pixels matching the source PNG in the Linux fixture. A second write refused an existing output. The run was traced with socket creation blocked and made no socket or connect calls.

### Building a portable OCR preview

After building a default GUI-enabled binary with `--features ocr`, pass the reviewed Linux engine directory to the preview packager:

```sh
python3 packaging/portable.py --target x86_64-unknown-linux-gnu \
  --binary target/debug/document-studio --ocr-pack /path/to/engines/tesseract \
  --output dist/preview-ocr
```

The source pack must contain `tesseract`, `libraries.json`, `lib/`, `tessdata/eng.traineddata`, and a flat `notices/` directory. The packager checks architecture and bounds, collects the OCR-enabled dependency notices, and runs the included English reference fixture against the unpacked application. The application verifies the staged executable, data, and libraries against its build pins before engine execution. This route creates an unsigned development archive. Standard installer lifecycle remains separate and unverified.

The Linux x64 preview passed archive checksum verification and text recognition from its extracted payload. Searchable PDF generation also passed from that payload, with Poppler confirming the expected English text. The native Tesseract license was present. Staging rejected a symlinked pack and an ELF architecture mismatch. The selected-page smoke OCRs page 2 of a two-page PDF, verifies one-page output and text isolation, and confirms a second write cannot overwrite the result. This selected-page offline pack workflow passed on Linux x64 and Linux ARM64 in run 46183787180.

The private preview workflow builds Tesseract natively on Linux x64/ARM64, macOS Apple Silicon, Windows x64, and Windows ARM64 with pinned source and English data. Each runner captures architecture-specific library and binary hashes, builds the matching application target, then extracts and runs OCR fixtures with network activity checked by target-specific controls. Exact target-level results are recorded in the acceptance matrix; this standalone pack workflow does not establish conventional OS installer lifecycle acceptance.

## Native architecture pack candidates

The expanded `Private OCR portable preview` workflow now also builds native candidates for macOS Apple Silicon, Windows x64, and Windows ARM64. These targets use Tesseract source commit `64eab6c457b2337dd690746a5fde5c222b40d5f8`, the same SHA-256-pinned English model, and vcpkg baseline commit `ef7dbf94b9198bc58f45951adcf1f041fcbc5ea0` to build Leptonica and its dependencies as static libraries. The packer copies each vcpkg dependency's copyright notice, records the triplet/baseline/dependency versions in provenance, and builds Tesseract statically so no Homebrew/vcpkg DLL or dylib is expected at application runtime. The native smoke executes the extracted app and Tesseract with outbound networking blocked by macOS sandbox policy or Windows Firewall; Linux uses `strace` network syscall tracing.

The extracted combined OCR/Pandoc edition passed English OCR and structural conversion on Linux x64/ARM64, macOS Apple Silicon, and Windows x64 in run 46367268681 (jobs and installed file counts are in the [engine pack acceptance matrix](ENGINE_PACK_ACCEPTANCE.json)). Those native jobs also installed the app-relative engine overlay beside an existing app binary, then resolved and executed OCR after installation. Run 46367268725 separately passed the extracted OCR smoke on Windows ARM64, job 141675755619. Windows ARM64 Pandoc remains unsupported, so no combined edition is advertised there. The OCR pack contains English `tessdata_fast` only; these unsigned development packs do not establish additional-language accuracy or conventional OS installer lifecycle.

The combined edition jobs verified an app-relative development expansion lifecycle: overlay validation and installation into a fresh application directory, post-install Pandoc conversion and OCR, and preservation of an existing application notice. Linux used syscall tracing and failed on observed network calls; this detects network use but is not an OS network sandbox. macOS used `sandbox-exec`, and Windows used outbound Firewall rules for the app and private engines. This does not verify a privileged/system install, registry or file associations, signed installers, upgrades, rollback, or uninstall. See [ENGINE_PACK_ACCEPTANCE.json](ENGINE_PACK_ACCEPTANCE.json) for exact workflow and job evidence.

Earlier Windows runs failed traineddata discovery, and one Windows x64 matrix job was skipped despite a job-level `success`; neither is counted as a pass. The packager now asserts that the extracted app-relative `engines/tesseract/tessdata/eng.traineddata` exists and matches its provenance hash before OCR. The adapter separately passes the `tessdata` directory and its parent using Tesseract's documented conventions. The later focused Windows ARM64 run `46309087669` passed the actual extracted OCR smoke, including selected-page OCR. The combined Windows x64 and Apple Silicon pack smokes passed in runs `46297045233` and `46302629528`. Prior failures remain documented as debugging history, not current status.

The runtime API accepts structured argument strings. If the image, model, or temporary paths are not UTF-8, the adapter falls back to the direct supervisor. Its descriptor environment policy reserves `LD_LIBRARY_PATH`, so Linux private-library packs also use that route. On the ordinary UTF-8 path, Windows uses Localwright's runtime and its hidden-console option; only non-UTF-8 paths fall back to the direct supervisor. Per Tesseract's [command-line documentation](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html#simplest-invocation-to-ocr-an-image), `TESSDATA_PREFIX` is the parent directory containing `tessdata`, while `--tessdata-dir` receives the `tessdata` directory itself. Both routes derive these paths from the hash-verified model under the app-relative engine pack. The application does not search `PATH` for OCR engines or model data. Windows canonical executable paths may use the `\\?\` verbatim-path prefix; model paths passed to Tesseract are normalized to regular drive or UNC paths for its native file-I/O path, while application-side integrity checks continue to use the canonical path. The runtime's private working directory is separate from the OCR input staging directory; Tesseract receives an absolute image path. Neither execution route provides OS sandboxing.

App-relative pack lookup remains in the OCR adapter because the existing OCR pack does not include Localwright's `engines/manifest.json`. On the runtime route, the adapter passes the absolute executable to `EngineRuntime::resolve_trusted_path` after checking the app-relative path and pack hashes. Unit tests exercise the runtime with a hash-pinned fixture executable, assert that the environment prefix names the engine root and the CLI argument names its `tessdata` child, and check output-limit enforcement. A path-normalization regression covers Windows drive and UNC paths with the verbatim prefix. The later Windows ARM64 extracted standalone OCR pack passed in run 46309087669. Pandoc remains unsupported on Windows ARM64; that is an engine-asset limitation, not an OCR-pack failure.
