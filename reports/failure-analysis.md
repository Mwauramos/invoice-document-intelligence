# Failure analysis

Missing predictions dominated. The selected layout run missed 173/296 labelled fields and predicted 53 incorrectly.

| Field | Correct | Wrong | Missing | Labelled |
| --- | ---: | ---: | ---: | ---: |
| Date | 30 | 14 | 34 | 78 |
| Reference | 7 | 26 | 45 | 78 |
| Total | 28 | 6 | 48 | 82 |
| Tax | 5 | 7 | 46 | 58 |

Total extraction rose from 18/82 to 28/82. Incorrect reference predictions increased from 19 to 26. Missing or degraded OCR anchors and ambiguity among nearby numbers are plausible causes. Individual failures were not human-adjudicated.

The selected method inferred 34 invoices (35/130 field matches), 12 receipts (15/48) and 36 unclassified documents (20/118). The source lacks document type ground truth, and configurations do not produce paired type cohorts. There are no line-item annotations.

Adaptive thresholding raised held-out p95 latency to 8.64 seconds. One development case failed under that configuration. The 654-document vendor or layout component stayed outside development and held-out evaluation. Results cannot establish performance on that dominant component.

[Complete counts and cohort denominators](heldout.json) · [Source profile](dataset-profile.json)
