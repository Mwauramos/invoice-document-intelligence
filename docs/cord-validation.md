# Receipt totals and taxes on 94 Indonesian receipts

I tested whether associating a printed caption with an amount at the same height improves extraction. On the same 94 documents, switching from Tesseract with text rules to RapidOCR with spatial pairing increased correct totals from **28 to 67 of 92**. Correct taxes rose from **5 to 26 of 42**. Changing the reader and rules together prevents attributing the improvement to either component alone.

| Method | Correct totals | Totals emitted | Correct tax | Tax emitted |
|---|---:|---:|---:|---:|
| Tesseract with invoice layout | 1/92 | 1 | 0/42 | 0 |
| Tesseract with rupiah rules | 28/92 | 37 | 5/42 | 6 |
| RapidOCR with aligned candidates | 67/92 | 69 | 26/42 | 27 |

The spatial reader missed 25 totals and 16 tax values, including two incorrect totals and one incorrect tax prediction. An unresolved label counts as a miss when the reference is scorable. Counts of emitted predictions only cover these eligible labels. Multiple competing amounts trigger abstention. The rule ignores amounts under 100 rupiah, favours grand totals and may fail on rotated or tightly spaced text. Every output still requires review.

## Scope and reproduction

[CORD v2 by NAVER CLOVA](https://huggingface.co/datasets/naver-clova-ix/cord-v2), CC BY 4.0. I used zero-based rows 6–99 of the [validation partition](https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/validation-00000-of-00001-cc3c5779fe22e8ca.parquet), matching the earlier six-row exclusion convention. The pairing rules were developed with 14 rows of the separate test partition. The earlier [80-document study](receipt-replay.md) is unchanged. The benchmark uses integer equality for parseable total_price and tax_price fields. Missing and ambiguous labels are excluded. This is a convenience sample with no independent human or vendor-split verification. No inference about Portuguese invoices, line items or production performance follows.

Run the [optional reader](../invoice/receipt_reader.py) with Python 3.12 and the repository's base dependencies in an isolated research environment. Additional packages used were PyArrow, rapidocr-onnxruntime 1.4.4, ONNX Runtime 1.32.0 and Tesseract 5.5.0 with English data. The research reader uses its bundled PP-OCRv4 models. It is separate from the demo and its dependency audit. Supply the downloaded validation parquet and a new empty private directory outside the repository. Cached OCR boxes contain private text. Delete the cache after use.

```sh
python -m invoice.receipt_reader /private/validation.parquet /private/new-run
```

[Aggregate evidence and source checksum](../reports/cord-validation.json). Images were resized and OCR output was processed locally. Only counts and checksums are published.
