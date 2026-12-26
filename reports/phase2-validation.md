# Phase 2 technical assessment

## Results on the previously unscored 24-document sample

| Measure | Phase 1 baseline | Phase 1 layout | Phase 2 adaptive deskew |
| --- | ---: | ---: | ---: |
| Label-normalized exact match | 24/94 (25.5%) | 28/94 (29.8%) | 28/94 (29.8%) |
| Direct canonical-string equality | 24/94 | 28/94 | 28/94 |
| Date exact match / labelled | 14/24 | 13/24 | 12/24 |
| Reference exact match / labelled | 3/24 | 2/24 | 2/24 |
| Total exact match / labelled | 6/24 | 9/24 | 8/24 |
| Tax exact match / labelled | 1/22 | 4/22 | 6/22 |
| Complete document | 0/24 | 0/24 | 0/24 |
| Review flag | 24/24 | 24/24 | 24/24 |
| Processing failure | 0/24 | 0/24 | 0/24 |
| Median OCR stage | 1.90 s | 5.05 s | 5.11 s |

Recall is correct over labelled opportunities. Precision is correct over predictions with an available label. For the Phase 2 method, precision was 12/17 dates, 2/15 references, 8/13 totals and 6/9 taxes. No document qualified for automatic acceptance, so the incorrect auto-acceptance rate has no denominator. Final wall time for the existing layout also contains a diagnostic OCR pass and is not a fair product speed comparison. The matched OCR stage timings above are comparable at four workers and one OCR thread per worker. This run did not measure peak memory or establish the failure rate at production scale.

The preferred Phase 2 candidate scored 8/47 on development, against 10/47 for the original layout and 5/47 for the Phase 2 contrast variant. Additional validation on 12 different documents favoured the existing layout, 12/43 versus 6/43. The development and validation samples share one layout group. The final sample comes from one separate, previously unscored vendor/layout component. The Phase 2 candidate is opt-in. All extraction-quality targets were missed. The observed zero failures in 24 cases does not establish a failure rate below 1%.

## What failed

An OCR diagnostic on 12 historical test documents found 21 mismatched field cases where the normalized reference was not found in OCR tokens, 10 where it was found but no suitable prediction was made, and four where a wrong candidate was selected despite a matching value in OCR tokens. These are pipeline indicators. They cannot distinguish OCR error from an unreadable image or incorrect source annotation, and the middle group combines parsing and localization. An independent Phase 1 parser agreed with all available publisher-derived labels. This is a check on normalization and mapping, with no human annotation review.

On all 82 Phase 1 held-out documents the workbench raised at least one review finding. The aggregate held-out report recorded 160 missing-required-field findings and 34 totals with missing subtotal or tax evidence. The benchmark labels omit currency and subtotal and cannot establish their accuracy. In the Phase 2 validation identity study the extractor recovered zero of 5 valid supplier IDs, zero of 7 buyer IDs, zero of 11 supplier names and zero of 11 supplier addresses. The privacy policy requires explicit role anchors and leaves unsupported fields blank.

## Operational verification

The platform adapter ran OCR on six validation examples and stored redacted traces in a separate SQLite store. It matched 3/23 labelled fields and 0/6 totals. The field accuracy, total and completeness gates failed. No private inputs or outputs are serialized in the report.

The Docker and native Windows fixture suites each passed 27 tests. The Windows fixture run used the existing indexed Pillow environment, while the security-fixed build was verified in Docker. Indexed runtime packages had no known advisory results, and the Pillow build has a hash-pinned upstream fix. Native system dependencies are outside the audit. No public deployment or hosted CI run was performed.

[Development](phase2-development.json) · [Validation](phase2-validation.json) · [Final](phase2-final.json) · [Diagnostics](phase2-diagnostic.json) · [Identity coverage](phase2-identity.json) · [Platform gates](phase2-platform.json)

The clean ZIP was expanded into a separate directory and rebuilt with Docker. All 27 tests passed in the resulting image with networking disabled. The opt-in Phase 2 path passed the fixture test for PNG and scanned-PDF OCR fallback. The 12-CPU Docker VM had approximately 7.4 GiB RAM available. No inference API or GPU was used for the measured Tesseract runs.

The reviewed dashboard was checked at 1,440 and 390 CSS pixels, including navigation, the comparison page and masked source evidence. The Phase 1 archive checksum and all eight original reports were reverified.  

## Optional OCR feasibility results

After freezing the Tesseract configurations, I ran two RapidOCR configurations with ONNX Runtime on the same three prior development cases. Both the PP-OCRv5 Latin recognizer and the bundled PP-OCRv6 recognizer matched 4/11 labelled fields. The Tesseract baseline matched 1/11 on those documents. Both optional runs completed without processing errors, with median case times of approximately seven seconds. These comparisons combine OCR and extraction rules and the sample has three documents. No alternate model was promoted or used on the reserved final sample.

[Latin probe](phase2-onnx.json) · [Bundled probe](phase2-onnx-bundled.json)
