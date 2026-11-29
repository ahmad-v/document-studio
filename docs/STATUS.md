# Status | 0.1.0-alpha.1

Alpha source is on GitHub. The initial Rust integration checks ran on Linux x86_64.

| Operation | Scope | Status |
|---|---|---|
| pdf-rotate | Rotate a selected page range clockwise relative to existing rotation | Linux fixture and CLI-tested |
| text-docx | UTF-8 plain text to DOCX | implemented-unverified |
| markdown-docx | Basic ATX headings and literal paragraphs to DOCX | Linux fixture-tested |
| ocr-png | Optional private Tesseract and English data | Linux x64 smoke-tested |
| ocr-png-pdf | One-page searchable PDF from a PNG with optional private OCR | Linux x86_64 CLI and independent reader smoke-tested |
| ocr-pdf | Searchable raster-page PDF copy, 1–20 pages per job, with optional JSON `{"pages":[2,4]}` selection preserving requested output order | Page-selection parser tests pass with OCR feature locally; actual selected-page OCR against the private pack and Linux x64/ARM64 bundle smoke are pending hosted verification |
| docx-text | UTF-8 WordprocessingML main-body plain text | Linux fixture and independent reader-tested |
| epub-inspect | Bounded EPUB package metadata/container/spine inspection through the native operation workspace | Source and fixtures added; hosted verification pending; not complete EPUB validation |
| epub-text | Ordered plain-text extraction from declared UTF-8 XHTML spine items | Source and fixtures added; hosted verification pending; layout and non-text content omitted |
| epub-markdown | Bounded EPUB package metadata and spine body text export to Markdown, with syntax escaping | Native operation and route fixture added; hosted verification pending; not layout-preserving conversion |
| markdown-epub | Bounded CommonMark Markdown to self-contained EPUB 3 structural conversion using pulldown-cmark | Native operation and package fixtures added; hosted verification pending; link/image resources omitted, raw HTML escaped, not layout-preserving |
| markdown-html | Bounded CommonMark Markdown to self-contained HTML with a restrictive local-resource CSP | Native operation-route fixtures added for headings, tables, Unicode, inline formatting, lists, link/image destination removal, raw-HTML escaping and no-overwrite; hosted verification pending; not layout-preserving |
| convert-document | Optional app-relative Pandoc 3.14 private engine for bounded structural TXT/Markdown/HTML/DOCX/ODT/EPUB/LaTeX conversion; PDF rendering is unsupported | Integration run 46177100014 exercised the Linux x64 app route offline, including Markdown/DOCX, HTML metadata and EPUB integrity fixtures. Check 46177099998 and all five native build jobs in run 46177100011 passed. The executable pack itself remains Linux x64 only; this is structural conversion, not layout-preserving Office or PDF rendering. |
| epub-reader | Native offline plain-text EPUB reader with chapter/spine navigation, bounded UTF-8 text pages, font-size controls, session recents, and background load/cancel | Implemented with source tests; hosted GUI and five-target verification pending; not a layout renderer |
| compare-text | UTF-8 line changes with optional plain-text report | Linux integration fixture-tested |
| citation-validate | Bounded CSL JSON bibliography validation | Linux route tests passed; hosted matrix pending |
| citation-convert | CSL JSON/RIS interchange and CSL JSON/RIS to BibTeX export | Linux round-trip and route tests passed; hosted matrix pending |
| pdf-info | PDF version, page count, file size and available title/author/subject/creator/producer metadata; optional JSON | Local metadata unit and PDF information fixture tests passed; default GUI library check passed; hosted matrix pending |
| pdf-preview | Bounded one-page raster PNG and native paginated viewer with page navigation, thumbnails, structural page tools, selected-page dimensions, metadata and text-layer search | Synthetic render fixture passed; two-page text-search, query-limit and cancellation tests added; exact GUI test is being verified locally; hosted integration and native matrix pending |
| pdf-text | PDF text-layer extraction | Linux fixture-tested |
| pdf-compare | Bounded comparison of page counts, selected metadata, page text, geometry and 224-edge rendered pixel previews; 32 MiB file, 100-page and 8 MiB text bounds | Synthetic equality/change and page-limit fixtures added; hosted Check/Integration/native verification pending; comparison is not full object, signature or archival validation |
| pdf-page-compare | Select two pages by 1-based page number, render with bounded Hayro, and create a side-by-side PNG plus pixel-only JSON summary | Operation-route fixtures cover identical and modified rendered pages, output PNG dimensions and no-overwrite; hosted Check/Integration pending; no text or metadata comparison |
| pdf-split | Experimental inclusive page-range extraction; native viewer saves the selected range to a new page-only PDF | Linux fixture-tested; native workflow source tests added, hosted GUI verification pending |
| pdf-reorder | Experimental page-only PDF reordering | Linux fixture-tested |
| pdf-delete-pages | Delete selected PDF pages while retaining remaining order | Linux fixture-tested |
| pdf-merge | Experimental page-only merge of the open document with a second PDF through the native viewer | Linux fixture-tested; native workflow source tests added, hosted GUI verification pending |

## Known gaps

Basic DOCX creation and body-text extraction; inline Markdown and layout omitted. EPUB has bounded metadata/spine inspection, plain-text extraction, structural Markdown export and a native chapter-based text reader, but no EPUB layout, CSS, image, navigation, DRM, or complete conformance support. Markdown to EPUB and offline HTML preserve supported CommonMark structure but omit link/image destinations and escape raw HTML; neither is layout-preserving conversion. Hayro 0.9.0 renders selected PDF pages to bounded PNG previews, supports side-by-side page raster comparison, and opens a native paginated viewer; unsupported PDF features may be omitted. Page comparison is renderer-specific and does not compare complete PDF structure. PDF parsing and decompression limits are incomplete, active content can survive structural edits, and these operations are not redaction or sanitization. Page-only merge/reorder/delete may drop page annotations, document-level metadata, bookmarks and forms, and may lose inherited or unusual structures. No standard OCR pack, Office fidelity, or legacy converters.

Private OCR uses Localwright's bounded runtime for ordinary UTF-8 engine invocations, including no-console process creation on Windows. Linux private-library loading and non-UTF-8 paths retain a narrow compatibility runner. Runtime adoption does not make the process an OS sandbox; offline pack, distribution and clean-host verification remain separate.

`check.yml` now runs the stable Linux x64 development gate on ordinary PRs and `main` pushes, with Cargo steps skipped only for docs-only changes. `integration.yml` is label/manual; it covers GUI/headless routes and optional OCR compilation. `native.yml` retains five native target checks behind a label/manual trigger. `distribution.yml` is manual: unsigned previews are available, and all 15 configured target-format pairs are held until identity/maintainer approval. `security.yml` is weekly/manual and produces advisory, SBOM, and license metadata inventory outputs. These workflows are not themselves successful target or installed-package evidence.

Hosted native matrices, device, package lifecycle, offline engine, and packaging verification remain open. See [verification evidence](VERIFICATION.md) and [dependency review](DEPENDENCIES.md).

A combined private-engine development edition is implemented for native Linux x64 and ARM64 runners. It assembles the pinned Tesseract/English-data and Pandoc 3.14 packs alongside the OCR-enabled application, then exercises both engines offline from a clean extraction. The x64 workflow run is currently building; ARM64 verification remains pending. Source-level packer tests pass. Neither target counts as installer lifecycle or release acceptance until the corresponding hosted bundle workflow succeeds.
