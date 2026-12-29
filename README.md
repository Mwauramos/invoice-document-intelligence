# Invoice Document Intelligence & OCR Evaluation Platform

**[Try interactive demo · sample invoice](https://mwauramos.github.io/invoice-document-intelligence/)** · [Case study](https://mwauramos.github.io/zenik-ai/projects/invoice-document-intelligence/)

A local research workbench for evaluating OCR on photographed invoices and receipts, comparing extracted values with supporting document regions, and recording human review. The interactive demo uses a clearly labelled synthetic fixture and aggregate results from real documents.

## Measured results

| Final comparison on 28 previously unscored real documents | Correct fields | Correct totals |
| --- | ---: | ---: |
| Phase 1 baseline | 24/109 | 8/28 |
| Phase 1 layout | 34/109 | 10/28 |
| Phase 2 candidate | 30/109 | 11/28 |
| Phase 3 frozen RapidOCR configuration | 54/109 | 18/28 |

On the same 14 development documents, expected-value OCR recovery rose from **17/48** with the Phase 1 layout to **44/48** with the selected configuration. On the reserved sample, OCR recovered **105/109** expected values before field selection. The extractor matched **54/109** fields, **0/25** tax amounts and **0/22** valid vendor identities. All **28/28** documents required review and **0/28** were fully correct. The final sample represents one connected vendor and layout component.

The independent six-receipt CORD study compared normalized character error rates of **50.2%** for Tesseract and **27.8%** for RapidOCR. These are Indonesian receipt OCR results. [Phase 3 technical report](reports/phase3-technical.md) · [Development evidence](reports/phase3-development.json) · [Final sample](reports/phase3-final.json)

## Review and reproduction

The local workflow verifies file types and hashes, extracts words and document boxes, ranks supported candidates, and raises validation findings. It retains original predictions, correction history and reviewer decisions. Every local export requires human approval. The static demo has no upload, execution, or approval service.

```powershell
docker build --target checks -t zenik-invoice:phase3-checks .
docker run --rm --network none zenik-invoice:phase3-checks
python -m http.server 8098 --bind 127.0.0.1 --directory demo
```

Open `http://127.0.0.1:8098/` for the local static demo. See the [reproduction guide](docs/phase3-reproduce.md) for the optional OCR image, benchmark locks, and private mounts. [Architecture](docs/architecture.md) · [API](docs/api.md) · [Privacy and security](docs/security.md)

## Dataset attribution and audit evidence

Francisco Cruz and Mauro Castelli's *Dataset of invoices and receipts including annotation of relevant fields* is the Portuguese benchmark. Its 813 photographs and source annotations are licensed CC BY 4.0. The release includes normalized aggregate results and generic fixtures. CORD v2, from NAVER CLOVA and the CORD authors, provides the separate annotated Indonesian receipt sample under CC BY 4.0. [Zenodo source](https://doi.org/10.5281/zenodo.6371710) · [CORD source](https://github.com/clovaai/cord) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Sources and redistribution](docs/release-scope.md)

[Phase 1 evidence](reports/validation.md) · [Phase 2 evidence](reports/phase2-validation.md) · [Phase 3 evidence](reports/phase3-technical.md) · [Evaluation Platform run](reports/phase3-platform.json) · [Case study](docs/case-study.md)

![Actual evaluation dashboard screenshot](visuals/evaluation.png)

[Extraction workspace](visuals/inspector.png) · [Human review queue](visuals/review.png) · [Mobile workspace](visuals/inspector-mobile.png)

## Additional receipt experiment

[80 Indonesian receipts](docs/receipt-replay.md) yielded 16/76 correct totals and 2/32 correct tax values using an experimental rupiah parser. Portuguese vendor generalisation remains unverified. Human review remains mandatory.

[Follow-up on a separate 94-receipt partition](docs/cord-validation.md) compared two readers. Spatial pairing with RapidOCR matched 67/92 totals and 26/42 tax values. These are Indonesian receipt results only.

[Merchant comparison](docs/merchant-check.md) on 60 SROIE receipts with distinct company labels found 34 correct totals among 57 scorable references. Stricter selection reduced wrong outputs from nine to three while leaving more blanks.
