# Security, licensing and privacy

Run the analyst workbench on loopback with a single application worker. The container binds inside the container and the documented host port maps only to loopback. Host checks and cross-origin write restrictions are enabled. The public replay is static. It has no upload, execution, correction or private database route.

Intake limits read size, decoded pixels and pages. The API limits batches and declared request size. Raw uploads are keyed by their content hash. No client-supplied filename becomes a filesystem path. Tesseract runs with bounded subprocess time and a per-document observation budget. PDF and image libraries decode in process; the workbench is not a public untrusted-upload sandbox.

The OCR subprocess sees the original document only locally. Generic best-effort filters skip text containing common tax, bank, address and contact anchors. Arbitrary image regions and raw OCR text are not exposed over the API. Analysts should treat extracted and corrected values and their SQLite and blob volumes as private. Operator-managed ACLs or encryption at rest apply outside the application. CSV and JSON exports omit references, vendor tokens, descriptions and raw source regions. Amounts still remain private business records.

The pinned Pillow upstream source includes the fix for CVE-2026-137940. pip verifies the tarball SHA-256, and the Docker builder records the wheel digest. The audit covers Python packages. It does not establish advisory coverage of the Debian base image, Tesseract or native DLLs. [Upstream advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) · [Pinned fix](https://github.com/python-pillow/Pillow/commit/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08)

The dataset has an open license. Its privacy boundary still applies. Third-party packages retain their upstream licences. No separate license for project code has been granted.
