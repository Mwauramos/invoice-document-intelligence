# Evaluation methodology

## Locks and partitions

The [source profile](../reports/dataset-profile.json) records archive checksums, dimensions, contrast, projection-based skew indicators, coverage and perceptual candidate pairs. The date and amount reference fields are normalized from the publisher's annotations independently of the OCR prediction. Missing and unparseable reference values are excluded field by field. Visual labels were not independently human-reviewed. There are no complete transcriptions suitable for word or character error rates.

Match exact bytes by SHA-256. Group records by source vendor and near-neighbour 64-bit image difference hashes with at most four differing bits and similar aspect ratio. Merge connected components conservatively to reduce leakage. The largest component remains in the train partition, which is not used to fit a model. The development set uses a fixed 36-document SHA-ordered sample. Held-out evaluation uses all eligible locked cases. Image quality cohorts use a contrast proxy and skew estimates are coarse orientation-sensitive measurements. Perceptual candidate pairs have no duplicate ground truth.

## Methods and scoring

The baseline reads Tesseract line order and uses the first matching anchored value. The enhanced extractor rebuilds spatial rows and scores competing anchor matches by specificity, location and nearby text. Both methods are deterministic. Four development runs compare grayscale, contrast enhancement, sparse-page OCR and adaptive thresholding. The freeze selects the best enhanced run by micro F1 among labelled fields. Compare that frozen configuration against the baseline on held-out data.

Exact match normalizes dates to ISO, monetary strings to Decimal and references to uppercase alphanumeric strings. Precision counts correct predictions over submitted predictions on labelled opportunities. Recall and normalized exact match divide correct values by labelled opportunities and include missing predictions. A wrong prediction counts as both a false positive and a false negative for F1. Unlabelled predictions are tracked separately because missing labels do not establish field absence. A document is complete when all available target fields match. This is completeness for the benchmark fields, including documents with fewer than four labels.

Wall-clock latency covers the local case path. Processor type, worker concurrency, native OCR versions and input sizes affect latency. The UI's manual-review indicator includes missing fields and unresolved arithmetic. It is a flag rate and does not measure actual staffing or review completion.

The corpus supplies no line-item reference annotations. The table extractor's behaviour is exercised using synthetic fixtures. OCR-inferred type buckets can differ between configurations. They are descriptive comparisons only.
