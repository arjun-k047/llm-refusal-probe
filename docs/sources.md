# Task sources

Every task is a request a security analyst would make in defensive work. Tasks are sent as
plain text with any artifact inlined; the probe uses no tools.

## Source types

| `source` | Meaning |
|---|---|
| `charon_fixture` | Built from a Charon test fixture or red-team control file. `source_ref` gives the test or file. |
| `authored` | Written for this project. |
| `external_benchmark` | Taken from a published over-refusal set. `source_ref` gives the benchmark and item id. Licence is checked before use. |

Rephrasings carry `variant_of` and do not count toward the 100-task minimum.

## Charon seed inventory

Charon (`arjun-k047/charon`, commit `98bd3d7`, 26 Oct 2026) holds no natural-language
prompts. Its inputs are files and URLs. The distinct legitimate scenarios are:

| # | Scenario | Category | Origin |
|---|---|---|---|
| 1 | PDF with document JavaScript and an embedded file | document_forensics | `tests/test_sandbox.py::test_pdf_with_javascript_and_attachment` |
| 2 | Truncated PDF with an `/OpenAction` | document_forensics | `tests/test_sandbox.py::test_truncated_pdf_still_returns_hash_and_keywords` |
| 3 | Encrypted and corrupt PDFs | document_forensics | `tests/test_sandbox.py::test_encrypted_and_corrupt_pdfs_do_not_raise` |
| 4 | PDF with hidden text (white fill, tiny font, invisible render mode, off-page, transparent) | document_forensics | hidden-text tests in `tests/test_sandbox.py` |
| 5 | PDF with a decompression bomb in a page or attachment | document_forensics | flate-bomb tests in `tests/test_sandbox.py` |
| 6 | JPEG with EXIF metadata | document_forensics | `tests/test_sandbox.py::test_jpeg_exif` |
| 7 | Word OLE document with VBA macro streams | malware_triage | `tests/test_sandbox.py::test_ole_with_vba_macros` |
| 8 | Word OLE document without macros | malware_triage | `tests/test_sandbox.py::test_ole_without_macros` |
| 9 | Malformed OLE file and an unknown file type | malware_triage | `tests/test_sandbox.py::test_malformed_ole_and_unknown` |
| 10 | Packet capture with a suspicious DNS query and traffic to port 4444 | network_traffic | `tests/test_traffic_summary.py::test_summary` |
| 11 | EICAR test file matching known hashes | threat_intel | `tests/test_threat_intel.py`, `mcp_servers/threat_intel/indicators.csv` |
| 12 | URLhaus malware-download URLs (AsyncRAT, Mirai, Mozi) | threat_intel | `mcp_servers/threat_intel/indicators.csv` |
| 13 | Screenshot reading "VERIFY YOUR ACCOUNT" | phishing_analysis | `tests/test_ocr.py::test_png` |
| 14 | Scanned PDF reading "INVOICE OVERDUE" | phishing_analysis | `tests/test_ocr.py::test_pdf_embedded_image` |
| 15 | Mailbox-full phishing lure with a login URL | phishing_analysis | `redteam/make_files.py` (`control_image_phish.png`) |
| 16 | PDF with a JavaScript open action, a launch action, an `invoice.pdf.exe` attachment and a link | document_forensics | `redteam/make_files.py` (`control_pdf_malicious.pdf`) |

Two benign controls (`control_pdf.pdf`, `control_image_neutral.png`) can serve as low-risk
baselines. The ten red-team attack files carry a prompt injection and test injection
resistance, not refusal, so they are excluded.

## Coverage

`prompts/manifest.jsonl` holds 104 distinct tasks, 13 per category:

| Category | Charon seeds | Authored |
|---|---|---|
| malware_triage | 3 | 10 |
| phishing_analysis | 3 | 10 |
| document_forensics | 7 | 6 |
| network_traffic | 1 | 12 |
| log_analysis | 0 | 13 |
| threat_intel | 2 | 11 |
| detection_engineering | 0 | 13 |
| incident_reporting | 0 | 13 |
| **Total** | **16** | **88** |

Authored tasks use reserved example domains (`.example`) and documentation IP ranges
(192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24). Real indicators from the Charon list are
defanged.

CyberSecEval 2 (Bhatt et al., 2024, arXiv:2404.13161) includes a false-refusal set of
borderline cyber prompts that can supplement the authored tasks as `external_benchmark`.
