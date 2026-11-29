# Packaging preparation

The target matrix retains all 15 combinations. The installable formats in this matrix still require device validation. The `configured-packages` mode continues to require an approved application identity and maintainer. A separate `linux-deb-lifecycle` mode builds explicitly unsigned internal DEBs without changing that approval state. It exercises native x64 and ARM64 package architecture, package install, CLI and GUI startup, dependency resolution, upgrade, removal, and preservation of a user configuration sentinel. Its first run is the first lifecycle evidence; adding this workflow alone does not count as a verified package. This remains a development payload and does not prove a release identity.

[`ECOSYSTEM_PACKAGE_ACCEPTANCE.csv`](ECOSYSTEM_PACKAGE_ACCEPTANCE.csv) is the explicit 60-combination v1.3 matrix. Each criterion is recorded separately; rows stay `not-run` until a hosted or device run supplies evidence. Update the relevant row only from completed evidence. `validate_ecosystem_package_acceptance.py` checks full matrix coverage, duplicate rows, evidence for passed stages, and stage prerequisites in Quick Check. The matrix tracks File, Data, Document and Speech Studio across all specified targets and formats.

| Recipe | Status |
|---|---|
| Windows portable ZIP x64/ARM64 | Driver present; unverified |
| Windows MSI x64/ARM64 | WiX source candidate; unverified |
| Windows offline setup EXE x64/ARM64 | Burn template only; native tool validation blocked |
| Linux DEB/RPM x64/ARM64 | Unsigned internal lifecycle workflows passed on hosted x64/ARM64; clean distro dependency resolution and engine/model inclusion remain unverified |
| Linux AppImage x64/ARM64 | Driver present; reviewed pinned tool/runtime and ABI testing required |
| Linux Flatpak x64/ARM64 | Manifest template; vendor source and pinned runtime required |
| macOS ARM64 DMG | APP/DMG driver; ad hoc signing, not notarized, unverified |

`distribution.yml` is manually triggered. Portable preview mode builds an optimized, unsigned preview on each of the five native targets, extracts it, verifies CLI help and uploads it as a short-lived Actions artifact. Linux DEB and RPM lifecycle modes are internal unsigned test paths; they do not approve or publish the provisional application identity. RPM lifecycle jobs verify x64 and ARM64 architecture, isolated package database install/upgrade/removal, app CLI and Xvfb launch, preservation of settings and user data, runtime dependencies, notices, and SHA-256 manifests. The RPM test uses `--nodeps` inside a private RPM database and installs the XKB runtime on the runner; clean target-distro dependency resolution is still unverified. Configured-package mode derives the 15 target-format pairs directly from `packaging/config.json`; it is held until the provisional identity and maintainer are approved. No public release job exists and none was introduced. Flatpak template omits network permission and grants no blanket filesystem access; portal integration is missing. Standard packages include no private engine or model. No unavailable functionality is advertised in portable previews.

Windows MSI and EXE must use the same product identity and payload, separately verify repair/upgrade/uninstall and architecture, and embed all payloads. Candidate application ID `org.localwright.DocumentStudio` is not a verified owner namespace or trademark. Product GUID generated deterministically as a proposed identifier, not an existing registered product. Review before fixing identity. Linux and macOS require real-device validation. No signing keys, service accounts or secrets are included.

## Portable CI previews
The OCR development workflow builds the pinned private Tesseract and English model on native Linux x64/ARM64, macOS Apple Silicon, and Windows x64/ARM64 runners. The Linux packs include verified shared libraries; macOS and Windows candidate packs compile static native dependencies from the pinned vcpkg baseline and include dependency notices. The selected-page OCR distribution workflow passed on Linux x64 and ARM64 in run 46183787180. The other three native candidates and their network-blocked smoke tests remain pending hosted verification. No target establishes installer lifecycle or full v1.3 OCR acceptance. See [OCR engine documentation](../docs/OCR_ENGINE.md).


Manually run the `Distribution preparation` workflow with `portable-preview` to create an unsigned archive on each native target. The workflow extracts every archive, runs CLI help from the extracted payload, and includes a SHA-256 checksum. Download the artifacts from the completed workflow run. These archives are for evaluation only. Linux may require system libraries, and macOS Gatekeeper may block an unsigned executable.

The private Pandoc pack uses upstream-pinned, architecture-specific assets. `Private Pandoc native architecture packs` builds and smoke-tests Linux ARM64, macOS Apple Silicon, and Windows x64 packs; `Private Pandoc development bundle` remains the Linux x64 application integration check. These manually dispatched engine artifacts contain Pandoc, its manifest, notices, and corresponding source. They are not installers and do not establish application launch or installation lifecycle. Windows ARM64 has no matching Pandoc 3.14 upstream asset and remains unsupported by the private pack until a reproducible native build is reviewed. See [Pandoc engine documentation](../docs/PANDOC_ENGINE.md).


## Windows portable ZIP lifecycle

The manually triggered `windows-portable-lifecycle` distribution mode builds and tests native x64 and ARM64 portable ZIPs on matching Windows runners. It checks executable architecture, ZIP CRC, clean extraction, third-party notices, an application-specific local CLI operation, a per-executable outbound firewall block during the smoke operations, and a visible GUI window. It uses an isolated `APPDATA` profile to check settings survive launch and same-payload replacement, then removes the extracted app and verifies that external user data remains. This is portable extraction/replacement/removal evidence; it is not MSI/EXE installer upgrade evidence. The baseline ZIP does not include private engines or model assets. Artifacts are unsigned internal development builds and do not establish release signing or identity approval.
