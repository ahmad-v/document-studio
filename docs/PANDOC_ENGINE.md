# Private Pandoc conversion engine

Document Studio uses a versioned Localwright engine manifest to discover and verify the Pandoc executable beside the application. The conversion route is structural: it supports the formats reported by Pandoc (including Markdown, HTML, DOCX, ODT, EPUB, LaTeX, and plain text), but does not claim layout-preserving Office conversion or PDF rendering. PDF preview/rendering remains a separate native route.

## Pinned native assets

Pandoc 3.14 upstream release assets are pinned by exact size and SHA-256 in `packaging/pandoc_engine.py`. The packager extracts only the expected regular executable, caps its size, and writes a platform-correct executable path into the private engine manifest. Each pack also carries the checked-in Pandoc license/copyright notices and exact corresponding Hackage source archive, which the packager verifies against its own pin.

| Target | Upstream asset | Availability | Pack verification |
|---|---|---|---|
| Linux x64 | `pandoc-3.14-linux-amd64.tar.gz` | Asset pinned | Combined OCR/Pandoc offline edition passed on native Linux x64 in run 46293270038 |
| Linux ARM64 | `pandoc-3.14-linux-arm64.tar.gz` | Asset pinned | Combined OCR/Pandoc offline edition passed on native Linux ARM64 in run 46293270038 |
| macOS Apple Silicon | `pandoc-3.14-arm64-macOS.zip` | Asset pinned | Extracted combined offline-edition conversion smoke passed in run 46302629528, job 141470833596 |
| Windows x64 | `pandoc-3.14-windows-x86_64.zip` | Asset pinned | Combined OCR/Pandoc offline edition passed in run 46297045233 (application source head 7ce9810d6007b448838e4b266a29b301bc1cc91a) |
| Windows ARM64 | No upstream 3.14 release asset | Not bundled or advertised as a verified pack | Requires a reviewed reproducible native build or compatible upstream asset |

The upstream GitHub release metadata for tag `3.14` was checked on 2026-11-30. It lists `pandoc-3.14-windows-x86_64.msi` and `pandoc-3.14-windows-x86_64.zip`, but no Windows ARM64 executable or package. No native Windows ARM64 Pandoc build has been completed or verified. The x64 asset is not relabeled, run under emulation, or counted as ARM64 support. Closing this target requires either a maintained upstream native ARM64 asset or a reproducible native ARM64 build with matching source, notices, and native-runner conversion evidence.

The native workflow creates unsigned, short-lived development artifacts. Run 46367268681 passed the combined edition on Linux x64, Linux ARM64, macOS Apple Silicon, and Windows x64; it installs the engine overlay into an existing app directory and executes app-relative conversion and OCR after installation. The Linux jobs trace network syscalls and fail if calls are observed, which detects use but does not deny networking at the OS level. macOS applies a network-denying sandbox and Windows applies outbound Firewall rules. Exact job evidence and limitations are recorded in [ENGINE_PACK_ACCEPTANCE.json](ENGINE_PACK_ACCEPTANCE.json). This verifies an unsigned app-relative development pack only, not a conventional system installer, privilege escalation, file associations, upgrades, rollback, or uninstall.

The upstream executable and its source are distributed separately from Document Studio. The pack preserves upstream notices and source for the pinned release. Before public redistribution, review the exact upstream release's GPL obligations for the chosen distribution format, include the complete corresponding source and any required build/configuration material, and keep the application license distinct from the separately bundled engine's license. These development artifacts are not public releases.

## Manual pack build

On the matching native target, download that target's official release archive and the pinned source archive, then run:

```sh
python3 packaging/pandoc_engine.py pandoc-release-asset archive-output pandoc-3.14.tar.gz --target TARGET_TRIPLE
```

For Linux x64 the target triple is `x86_64-unknown-linux-gnu`; available triples are defined by `TARGETS` in the packager. Do not cross-label an asset for a different architecture. The packer's hash and archive-layout tests run with:

```sh
python3 packaging/test_pandoc_engine.py -v
```
