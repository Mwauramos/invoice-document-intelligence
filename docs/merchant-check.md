# Receipt totals across merchant labels

A stricter selection rule cut incorrect outputs from nine to three on 57 scorable receipts. Both methods recovered 34 correct totals. Twenty receipts were left blank by the stricter method, up from 14. Human review remains necessary.

| Reader and rule | Correct / scorable | Returned | Incorrect | Blank |
|---|---:|---:|---:|---:|
| RapidOCR, first candidate | 34/57 | 43 | 9 | 14 |
| RapidOCR, prioritised labels | 34/57 | 37 | 3 | 20 |
| Supplied text and boxes, prioritised labels | 37/57 | 40 | 3 | 17 |

The last row is a diagnostic. The algorithm received text and coordinates without entity labels. It did not process images in that row. Reference text can contain errors. Aggregate differences cannot tell us which specific errors were caused by OCR.

## Sample and limits

I used the [SROIE document understanding mirror](https://huggingface.co/datasets/arvindrajan92/sroie_document_understanding/tree/3e9c4eb6eb75d1a72396ab005bcd0abdcf319060/data), training partition, 652 records. I inspected the initial six records for layout conventions and excluded their company labels. The script joins each record's annotated company fields and removes punctuation, spaces and non-ASCII characters after uppercasing. It ranks nonempty distinct labels by SHA-256 and selects the first record for each of the first 60 labels. Three records lacked exactly one parseable total. The reference parser requires two decimal places, with optional RM prefix and thousands commas.

This measures performance across 60 distinct name strings. Variants of the same merchant may remain, and similar names can collapse together. One document per label cannot establish within-merchant consistency. There was no human adjudication. This is a transfer experiment on receipts, separate from both the Indonesian CORD study and the Portuguese invoice benchmark. No claim is made about independently identified invoice suppliers.

## Reproduce

Use a private, empty cache outside the repository and the research dependencies in [CORD validation](cord-validation.md). The script validates the source hash in [aggregate results](../reports/merchant-check.json), downsizes the longest dimension to at most 1600 pixels with a 1200-pixel width limit and runs RapidOCR. Keep all source files and intermediate text private. Delete the cache once the run is complete.

```sh
python -m invoice.merchant_check /private/train.parquet /private/merchant-cache
```

The [selection and scoring code](../invoice/merchant_check.py) favours grand, rounded, inclusive and due totals over generic captions and declines conflicting amounts at the best priority. Both methods use the same OCR output and candidate filters. Only counts and the source file checksum are released.
