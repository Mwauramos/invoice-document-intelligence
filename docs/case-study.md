# Invoice Document Intelligence & OCR Evaluation Platform

## From photographed documents to review evidence

Phone photos and scans can obscure monetary values, and even correctly recognized text can be associated with the wrong field. This local workbench measures those failures separately and lets reviewers inspect supporting regions, correct or reject values, and approve each extraction before export.

In the 14-document development comparison, expected-value OCR recovery rose from 17/48 with the Phase 1 layout to 44/48 with the selected RapidOCR configuration. The frozen Phase 3 method matched 54/109 labelled fields and 18/28 totals on 28 previously unscored documents, compared with 34/109 fields and 10/28 totals for the Phase 1 layout. All documents required review. The selected method matched 0/25 tax amounts and 0/22 valid vendor identities. The final sample came from one connected vendor and layout component.

## Implementation and benchmark boundaries

FastAPI and SQLite manage the local review workflow. PDFium, Tesseract and optional ONNX OCR recover text regions. Deterministic spatial ranking and arithmetic checks produce field candidates and validation findings. The Evaluation Platform adapter writes redacted outcomes and timings to a separate local store.

The real Portuguese corpus is the Cruz and Castelli dataset. A separate six-receipt CORD study compared normalized character error of 50.2% with Tesseract and 27.8% with RapidOCR. The static demo displays a labelled synthetic invoice and aggregate benchmark results.

[Architecture](architecture.md) · [Source provenance and licensing](release-scope.md) · [Phase 3 technical report](../reports/phase3-technical.md) · [Phase 2 assessment](../reports/phase2-validation.md) · [Phase 1 validation](../reports/validation.md)

![Evidence regions on a synthetic invoice](../visuals/inspector.png)

![Measured final comparison](../visuals/evaluation.png)
