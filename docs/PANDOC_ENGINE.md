# Private Pandoc conversion engine

Document Studio uses a versioned Localwright engine manifest to discover and verify the Pandoc executable beside the application. The conversion route is structural: it supports the formats reported by Pandoc (including Markdown, HTML, DOCX, ODT, EPUB, LaTeX, and plain text), but does not claim layout-preserving Office conversion or PDF rendering. PDF preview/rendering remains a separate native route.

## Pinned native assets

Pandoc 3.14 upstream release assets are pinned by exact size and SHA-256 in `packaging/pandoc_engine.py`. The packager extracts only the expected regular executable, caps its size, and writes a platform-correct executable path into the private engine manifest. Each pack also carries the checked-in Pandoc license/copyright notices and exact corresponding Hackage source archive, which the packager verifies against its own pin.

| Target | Upstream asset | Availability | Pack verification |
|---|---|---|---|
| Linux x64 | `pandoc-3.14-linux-amd64.tar.gz` | Asset pinned | Combined OCR/Pandoc offline edition passed on native Linux x64 in run 46293270038 |
| Linux ARM64 | `pandoc-3.14-linux-arm64.tar.gz` | Asset pinned | Combined OCR/Pandoc offline edition passed on native Linux ARM64 in run 46293270038 |
| macOS Apple Silicon | `pandoc-3.14-arm64-macOS.zip` | Asset pinned | Combined OCR/Pandoc offline edition passed on native Apple Silicon in run 46302629528; the tested source tree `61a926e2…` is identical to current `main` |
| Windows x64 | `pandoc-3.14-windows-x86_64.zip` | Asset pinned | Combined OCR/Pandoc offline edition passed in run 46297045233 (application source head 7ce9810d6007b448838e4b266a29b301bc1cc91a) |
| Windows ARM64 | No upstream 3.14 release asset | Unsupported and not bundled | No supported, reproducible native source-build toolchain is available; see assessment below |

The native workflows are manually dispatched and create unsigned, short-lived development artifacts. A workflow definition or successful archive staging test alone is not evidence that a target passed: record the corresponding run and job result before marking that target verified. The cross-architecture workflow runs Pandoc itself on its native runner, converts a representative Markdown document with Unicode, lists, a table, and a link, then verifies engine hash, manifest, notices, and corresponding source in the pack.

The upstream executable and its source are distributed separately from Document Studio. The pack preserves upstream notices and source for the pinned release. Before public redistribution, review the exact upstream release's GPL obligations for the chosen distribution format, include the complete corresponding source and any required build/configuration material, and keep the application license distinct from the separately bundled engine's license. These development artifacts are not public releases.

## Windows ARM64 assessment

The Pandoc 3.14 release API was checked on 2026-11-29. It publishes a Windows x86_64 ZIP/MSI but no Windows ARM64 executable or installer. The upstream build instructions use Stack/GHC. GHC 9.14.1's official downloads provide an x86_64 Windows compiler, but no native AArch64 Windows-host compiler. GHC issue [#25974](https://gitlab.haskell.org/ghc/ghc/-/work_items/25974) remains open for bootstrapping a native ARM64 Windows compiler; its description explicitly makes that a distinct next step after cross-target support.

GHC did merge LLVM-enabled ARM64 Windows cross-target support (issue [#24603](https://gitlab.haskell.org/ghc/ghc/-/work_items/24603)), so a Linux-hosted cross-build is a possible research direction. It is not yet a reviewed Pandoc build route: there is no pinned ready-to-use cross-GHC/toolchain distribution in this repository, no successful cross-build of Pandoc's Haskell dependency graph, and no native ARM64 Windows conversion fixture for such an output. Template Haskell and target build tools require execution support during cross-builds, which has not been established for this dependency graph. Accordingly the packager and capability matrix continue to omit `aarch64-pc-windows-msvc`. Do not substitute the x86_64 executable or run it under emulation; advertise Windows ARM64 Pandoc only after a reproducible native-output build, notices/source review, and conversion smoke pass on a native ARM64 Windows runner.

## Manual pack build

On the matching native target, download that target's official release archive and the pinned source archive, then run:

```sh
python3 packaging/pandoc_engine.py pandoc-release-asset archive-output pandoc-3.14.tar.gz --target TARGET_TRIPLE
```

For Linux x64 the target triple is `x86_64-unknown-linux-gnu`; available triples are defined by `TARGETS` in the packager. Do not cross-label an asset for a different architecture. The packer's hash and archive-layout tests run with:

```sh
python3 packaging/test_pandoc_engine.py -v
```
