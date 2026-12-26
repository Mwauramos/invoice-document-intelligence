# Phase 3 technical report

**Release classification C — Invoice Document Intelligence and OCR Evaluation Platform.**
The evaluated extractor improves evidence recovery, but the benchmark does not support unattended invoice processing. Human sign-off remains mandatory for export.

## Whole-corpus audit and evaluation boundaries

Verified both original archives, all 813 JPEG byte hashes, source pairings and recorded dimensions. 808 images are 3000×4000 pixels and five are 2448×3264. The manifest has 806 ordinary-contrast and seven low-contrast images using the prior histogram proxy. The source describes the corpus as Portuguese invoices and receipts and does not supply document-level language or type labels.
Seller references form 262 raw-reference clusters. The largest contains 62 rows. There are no exact duplicates and the original perceptual method identified 2,210 near-image pairs, which were grouped conservatively with seller references. A hash match is an intake duplicate. Perceptual similarity identifies possible template matches.
The primary label contract is ISO date, alphanumeric document reference, exact decimal total and exact tax amount. The latter is a currency amount, not a tax rate. The annotation consistency check and eight Phase 1 reports are untouched. Unavailable labels are excluded field by field. No labels were visually adjudicated.

The corpus was previously scanned for data preparation. Phase 1 ran 36 development and 82 test documents. Phase 2 used old development cases and 24 previously unscored training documents. Phase 3 used 14 historical-test groups for development and ten different historical-test groups for validation, then evaluated 28 unscored documents from the original training component. It excluded the Phase 2 final sample and checked zero group overlap across Phase 3 splits. The 28 documents represent one connected component. No interval assuming independent vendors, nor an estimate of general invoice population accuracy, is defensible from that sample.

## Development OCR and selection

| Configuration | Expected-value OCR recovery | Correct extracted values | Median total wall time |
| --- | ---: | ---: | ---: |
| phase1_baseline | 11/48 (22.9%) | 6/48 (12.5%) | 1.07 s |
| latin | 40/48 (83.3%) | 19/48 (39.6%) | 2.44 s |
| bundled | 44/48 (91.7%) | 23/48 (47.9%) | 2.60 s |
| hybrid | 42/48 (87.5%) | 20/48 (41.7%) | 5.06 s |

The development winner was bundled RapidOCR with the PP-OCRv6 detector and small recognizer, backed by ONNX Runtime. A Latin mobile recognizer and a second OCR pass were measured separately. The hybrid applied adaptive thresholding and median noise filtering on all 14 cases. It rotated one page, deskewed nine and did not apply perspective correction because no contour passed the geometry gate. This is a measured comparison of combined pipelines. It does not isolate the contribution of each image transform. The pretrained models detected and recognized text regions. Field selection remained deterministic and no model was trained.

On the ten group-disjoint validation documents the Phase 1 layout matched 7/37 (18.9%). The frozen RapidOCR entrant matched 16/37 (43.2%).

## Independent reserved-sample comparison

| Configuration | Fields | Total | Tax | Date | Reference | Complete | Review | Failures | Median / p95 wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| phase1_baseline | 24/109 (22.0%) | 8/28 | 0/25 | 10/28 | 6/28 | 0/28 | 28/28 | 0/28 | 1.47 / 2.85 s |
| phase1_layout | 34/109 (31.2%) | 10/28 | 0/25 | 18/28 | 6/28 | 0/28 | 28/28 | 0/28 | 4.70 / 8.93 s |
| adaptive_deskew | 30/109 (27.5%) | 11/28 | 2/25 | 11/28 | 6/28 | 0/28 | 28/28 | 0/28 | 2.79 / 4.28 s |
| bundled | 54/109 (49.5%) | 18/28 | 0/25 | 28/28 | 8/28 | 0/28 | 28/28 | 0/28 | 3.07 / 4.01 s |

The Phase 1 layout wall time includes its separate diagnostic OCR pass. Compare the OCR stage medians in the machine-readable report for a closer processing comparison. Peak RSS is cumulative for the Python process and excludes child-process peaks. The selected run recorded a process high-water mark of 840 MiB. This includes runtime and ONNX session overhead.

| Selected-method field | Labelled precision | Recall / exact match | F1 | Expected-value recovery |
| --- | ---: | ---: | ---: | ---: |
| date | 28/28 (100.0%) | 28/28 (100.0%) | 56/56 (100.0%) | 28/28 (100.0%) |
| reference | 8/14 (57.1%) | 8/28 (28.6%) | 16/42 (38.1%) | 26/28 (92.9%) |
| total | 18/20 (90.0%) | 18/28 (64.3%) | 36/48 (75.0%) | 27/28 (96.4%) |
| tax | 0/12 (0.0%) | 0/25 (0.0%) | 0/37 (0.0%) | 24/25 (96.0%) |

The selected method recovered 105/109 (96.3%) expected values in OCR and matched 54/109 (49.5%) after candidate selection. Vendor ID scoring used checksum-valid seller annotations. It matched 0/22. Tokens and OCR text never enter the released data.
The share passing preliminary review checks was 0/28 (0.0%). The hypothetical incorrect automatic acceptance rate has no denominator. The actual workflow requires human approval. All 28 documents needed review. The accuracy targets were missed, and 0/28 processing failures is too small a sample to establish a failure rate below 1%.
Quality breakdowns are attached in the machine-readable report where cohorts have at least five cases. Layout and vendor effects cannot be separated credibly inside the single connected final component.

## Separate CORD receipt experiment

| Engine | Normalized CER | Normalized WER |
| --- | ---: | ---: |
| tesseract_eng | 249/496 (50.2%) | 92/147 (62.6%) |
| rapidocr_latin | 138/496 (27.8%) | 53/147 (36.1%) |

The six real Indonesian receipts were scored against annotated words in the published reading order. This does not measure Portuguese invoice extraction or validated real line items. CER/WER on the Portuguese corpus is unavailable because it does not have full transcriptions.

## Platform and release checks

The six-case Evaluation Platform execution matched 12/23 (52.2%) fields and recovered 20/23 (87.0%) OCR values. Its completeness, field accuracy and total gates failed. The isolated store contains result categories and stage timings, without raw strings.
The 31-test core suite passed in Docker and in native Windows synthetic-fixture tests. The patched Pillow build is verified in Docker. Core and optional ONNX Python advisory checks found no known findings in their audited pins. Those checks do not cover native operating system libraries. Hosted CI has not run.
The nine views were checked at 1440px and 390px. The live synthetic fixture workflow passed upload, extraction, evidence selection, rejection, re-review, CSV and JSON export. The static replay displays the synthetic invoice with its evidence boxes and measured aggregates. It has no upload or execution path.

## Release recommendation

Approve only an experimental, read-only portfolio benchmark when ready. Retain manual reconciliation and approval. Single-component evaluation, sparse vendor matches, no human annotation review, and the uncovered operating-system and native Windows ONNX surfaces limit the claim. Keep real inputs and models outside the release archive.

[Development](phase3-development.json) · [Legacy OCR recovery](phase3-legacy-ocr.json) · [Validation](phase3-validation.json) · [Reserved sample](phase3-final.json) · [Source audit](phase3-audit.json) · [CORD](phase3-cord.json) · [Platform run](phase3-platform.json)
