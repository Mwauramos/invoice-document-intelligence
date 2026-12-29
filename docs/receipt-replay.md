# Testing receipt extraction outside the invoice corpus

[Run data](../reports/receipt-replay.json) · [Candidate](../invoice/phase4.py) · [Benchmark](../invoice/receipt_benchmark.py)

Of 76 interpretable total labels, the Indonesian rupiah rule returned 18 values, 16 correct (21.1% of eligible totals). Of 32 interpretable tax labels it returned three values, two correct (6.25%). The earlier invoice ranking function on identical Tesseract rows emitted two interpretable totals and zero taxes, with no matches. Both paths use the same rupiah parser for scoring. Abstentions count as misses. A match requires integer equality. Absent, nested or ambiguous labels are excluded. No line items or vendor identities were evaluated.

The Indonesian receipt experiment **cannot validate Portuguese invoice performance**. No independently verified vendor split was available. Keep every document in review. Portuguese seller checksum and explicit IVA candidates are fixture-tested only. These helpers are isolated from the released workbench. Before adopting them, separately label seller and buyer roles across unseen suppliers, freeze vendor groups before tuning, then report tax, identity, total and document completeness by group without publishing identifiers.

## Reproduce

Source [NAVER CLOVA CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2), CC BY 4.0. Data adapted by resizing images, running English Tesseract 5.5.0 PSM 6 and aggregating matches. Only aggregate results are included. The first six records were reserved for the historical OCR study. Rows 6–19 were development, 20–99 were scored after freezing the rules, using zero-based file order. Ordering may correlate with layout. No independent review of annotations occurred.

Install the repository dependencies, PyArrow and Tesseract with English data. Download [the test partition](https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/test-00000-of-00001-9c204eb3f4e11791.parquet) to private storage. Use an empty, private cache outside the repository. The cache contains document text and must never be committed. Delete it after verification.

```sh
python -m invoice.receipt_benchmark /private/test.parquet /private/ocr --final
```

Source hashes at scoring time

- phase4.py — 1d988222801768ae50118d67b77769eccb6a75134f8974681dc41f3ca4315aac
- receipt_benchmark.py — b74541f63736d9859cfc782e57d2676b78baf5a7ef1be75cdda659c7ec57eeaf
