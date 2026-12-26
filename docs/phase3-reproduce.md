# Phase 3 reproducibility

Phase 3 uses the preserved Phase 1 manifest and Phase 2 exposure record. The files remain in the original project's private store. The release archive contains only aggregate reports and a synthetic invoice image for the public replay.

## Build and verify on a Windows host

```powershell
docker build --target checks -t zenik-invoice:phase3-checks .
docker run --rm --network none zenik-invoice:phase3-checks
docker build -f Dockerfile.ocr -t zenik-invoice:phase3-ocr .
```

The optional image includes RapidOCR and ONNX Runtime. It uses pretrained detector and recognizer weights without training. Use the matching hash-verified Latin mobile checkpoint from the [RapidOCR model catalog](https://rapidai.github.io/RapidOCRDocs/main/model_list/) for the Latin and hybrid experiments. The expected SHA-256 is `b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a`. Mount it read-only at `/home/reviewer/.local/lib/python3.14/site-packages/rapidocr/models/latin_PP-OCRv5_rec_mobile.onnx`. Mount your project at `/project` and the existing private Phase 1 corpus at `/corpus`, read-only. Use `-w /project --network none`.

Run `python -m invoice.phase3_audit`. For the benchmark, run `python -m invoice.phase3_eval development`, then `validation`, then `final`. The preserved freeze is part of the release. Avoid treating a subsequent change to extraction as an independent test on those same rows. For the platform integration, additionally mount the released Evaluation Platform checkout read-only and call `python -m invoice.phase3_platform /evaluation-platform .private/platform-phase3.sqlite3`.

For the distinct public receipt experiment, acquire six CORD v2 test rows using `python -m invoice.phase3_cord acquire .private/cord`, then run `python -m invoice.phase3_cord evaluate .private/cord` in the optional image with networking disabled. URLs and extracted OCR data remain private. The project records only aggregate error counts.

## Run the local workbench

The main image uses Tesseract by default. For the frozen Phase 3 raster workflow, run the optional image with `INVOICE_EXTRACTION=phase3` and start `python -m uvicorn invoice.api:create_app --factory --host 0.0.0.0 --port 8095 --no-access-log`. Publish the local host port only on loopback. PDFs continue through the existing text/PDF OCR route. Every export requires human approval. Use Docker for the security-fixed Pillow build. Native Windows fixture testing exercises the Tesseract path and does not establish Windows deployment validation of the ONNX optional environment.

The static demonstration can be served locally with `python -m http.server 8098 --bind 127.0.0.1 --directory demo`. It contains a clearly labelled synthetic invoice and measured real-document aggregates. It has no uploading, execution, or approval capability.

[Sources and licences](phase3-sources.md)
