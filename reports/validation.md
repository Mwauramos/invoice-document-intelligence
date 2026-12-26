# Technical validation

| Outcome | Baseline | Selected layout |
| --- | ---: | ---: |
| Held-out exact match | 54/296 (18.2%) | 70/296 (23.6%) |
| Label-available micro F1 | 27.9% | 33.4% |
| Complete extractions | 0/82 | 0/82 |
| Flagged for review | 82/82 | 82/82 |
| Processing failures | 0/82 | 0/82 |
| Median case time | 3.18 s | 4.81 s |

The publisher archive checksums matched. All 813 images paired with annotations. A second parser agreed with the primary normalization on every available reference and found no disagreements. Both programs used the same publisher labels. No labels received human review.

The selection used 36 development cases. The configuration was frozen before evaluating all 82 eligible held-out cases. The selected method combines adaptive thresholding with deterministic spatial rules.

The Evaluation Platform adapter executed real OCR on eight held-out cases in an isolated store, matching 11/29 labelled fields. Required-total presence and correct labelled total each failed their strict gate at 4/8. Three labelled controls separately triggered the missing-total, incorrect-total and malformed-output gates.

All 24 regression tests passed in the non-root Linux container. All 24 also passed on native Windows using synthetic fixtures and the indexed Pillow wheel. The security-fixed Pillow build was verified in Docker Desktop. The native patched build was not validated. Indexed Python runtime pins had no known advisory findings. Pillow was separately built from the hash-pinned upstream fix. Native system libraries and the base operating system were outside that audit. GitHub Actions is configured for a later release.

[Held-out results](heldout.json) · [Development results](development.json) · [Reference check](reference-check.json) · [Platform integration](integration.json)

The live browser check exercised local fixture upload, queue processing, source-region selection, review and privacy-safe CSV export. The static replay was checked at 1,440 and 390 CSS pixels across all seven views. Its eight screenshots contain the synthetic fixture and aggregate real-document metrics only.
