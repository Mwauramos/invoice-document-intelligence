# Architecture

```mermaid
flowchart LR
    A[File inspection and SHA-256] --> B[Private blob store and SQLite queue]
    B --> C[PDF text or local Tesseract OCR]
    C --> D[Anchor or spatial extraction]
    D --> E[Decimal validation and source coordinates]
    E --> F[Original prediction and reviewer revisions]
    F --> G[Reviewed CSV and JSON]
    D --> H[Offline benchmark scoring and redacted platform traces]
    H --> I[Aggregate evaluation replay]
```

PDFium handles embedded-text and raster paths with a process-wide lock. Tesseract emits word boxes and per-word confidence. Image transformations are configurable. The original blob is retained for local comparison, and transformed regions map back to normalized source coordinates. The browser shows a masked page with evidence locations and extracted values. It does not serve the original document.

The queue claims one document at a time via an immediate SQLite transaction. Original extraction runs and reviewer revisions are relationally separate. The API uses optimistic revision checks to prevent overwriting concurrent review. Review history only records changed field names, reasons and timestamps. Private uploads and benchmark data have separate storage paths.

The RAG project informed the source-lock, PDFium and OCR patterns. The existing observability platform supplies the adapter contract, trace and case store, score aggregation and gate engine. The invoice integration writes a separate SQLite store.

## Phase 2 review and experiments
The local worker can run a frozen experimental OCR profile. Orientation- and deskew-corrected word coordinates are mapped back to the source before storage. Reviewer rejection records a revision and a fixed reason, and leaves the original prediction intact. Separate benchmark code writes only aggregate results and sends redacted runs to a dedicated Evaluation Platform store.

## Phase 3 OCR path

```mermaid
flowchart LR
    A[Private raster input] --> B[RapidOCR detector and region recognizer]
    A --> C[Optional perspective correction and Tesseract]
    B --> D[OCR boxes and spatial candidates]
    C --> D
    D --> E[Evidence ranking and abstention]
    E --> F[Amount checks and human review]
    D --> G[Redacted evaluation summary]
```

The selected OCR configuration is frozen on development results. The optional hybrid adds a second OCR pass and only rectifies a high-coverage, convex four-corner page match. Candidate evidence retains source-page boxes and diagnostic traces serialize only scores, status, timing and finding categories.
