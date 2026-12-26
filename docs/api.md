# API and review

FastAPI exposes the local OpenAPI schema at `/docs`. Uploads are multipart. Send a bounded Content-Length and keep the service on loopback.

| Route | Behaviour |
| --- | --- |
| GET /api/health | Mode and version |
| GET /api/documents | Status counts and recent local documents |
| POST /api/documents/register | One file, content-based identity |
| POST /api/documents/upload | Batch validation and registration |
| POST /api/documents/process | Queue matching IDs and optionally retry failed cases |
| GET /api/documents/{id} | Original and effective extraction, bounding regions, and review history |
| GET /api/documents/{id}/validation | Machine-readable findings |
| POST /api/documents/{id}/review | Typed field and line-item corrections with expected revision |
| GET /api/documents/{id}/export | Reviewed JSON or Excel-compatible CSV |
| GET /api/evaluation | Approved aggregate benchmark reports |

A reviewer selects a fixed correction reason. Use the current revision for every write. A stale revision receives HTTP 409. API corrections use ISO dates and ungrouped Decimal strings. Missing or inconsistent required values prevent the reviewed-for-export transition. Unresolved arithmetic stays visible because real documents can differ in tax basis and rounding. Review is about document extraction.
