# Reproduction

## Docker Desktop

Build `docker build --target runtime -t zenik-invoice:runtime .`. Build the test image with `docker build --target checks -t zenik-invoice:checks .` and execute `docker run --rm --network none zenik-invoice:checks`. The runtime uses Tesseract with Portuguese, English and orientation language data. The container uses a non-root account. The default local API port is 8095.

## Windows prerequisites for a native installation

Use CPython 3.14, Tesseract with Portuguese and English data, and an MSVC toolchain with JPEG, zlib and TIFF development headers. The Pillow pin uses a security-fixed source build. Install with `python -m pip install -r requirements-dev.txt`. Set `INVOICE_TESSERACT` to the full engine path and `TESSDATA_PREFIX` to the language directory if Tesseract cannot find them. Run `python -m uvicorn invoice.api:create_app --factory --host 127.0.0.1 --port 8095 --no-access-log`.

## Benchmark

Use the reviewed Docker image on the Windows host. Keep the private source archives in the ignored `.private` folder. From this project directory run:

```powershell
$project = (Get-Location).Path
$mount = "type=bind,source=$project,target=/project"
docker run --rm --mount $mount -w /project zenik-invoice:runtime python -m invoice.dataset acquire
docker run --rm --network none --mount $mount -w /project zenik-invoice:runtime python -m invoice.dataset profile
docker run --rm --network none --mount $mount -w /project zenik-invoice:runtime python -m invoice.evaluation development --limit 36
docker run --rm --network none --mount $mount -w /project zenik-invoice:runtime python -m invoice.evaluation heldout
```

Run the development command to reproduce the frozen selection. It writes the configuration and manifest digest. The held-out command requires that freeze and compares the fixed baseline to the selected configuration. Do not feed held-out scores back into selection. The train partition is grouped and left unused because both extractors are deterministic. Real benchmark data is never required by CI.

## Observability Platform

Check out [AI Evaluation & Observability Platform](https://github.com/Mwauramos/ai-evaluation-observability-platform) alongside this project. Mount that checkout read-only at `/eval-platform` and this project at `/project`. Run `python -m invoice.integration --platform /eval-platform --limit 8` in the invoice container. The command drives real OCR and stores platform-native run records and redacted cases in `.private/platform.sqlite3`. It also writes the aggregate integration report and checks three controlled fault scenarios. The existing checkout and running deployment require no modification. Use the platform's API with `EVAL_DB` pointed to the isolated file for structured run and trace retrieval.

## Phase 2 reproduction

Create the local image from this branch. On Windows PowerShell, point the corpus mount to the private Phase 1 archive and manifest directory. A mounted source checkout of the Evaluation Platform is needed only for its integration run.

```powershell
$project = (Get-Location).Path
$corpus = (Resolve-Path .private).Path
docker build --target checks -t zenik-invoice:phase2-checks .
docker run --rm --network none --mount "type=bind,source=$project,target=/project" --mount "type=bind,source=$corpus,target=/corpus,readonly" -w /project zenik-invoice:phase2-checks sh -c 'python -m invoice.phase2_eval development && python -m invoice.phase2_eval validation && python -m invoice.phase2_eval final'
```

The benchmark container uses local files and no network. Run selection once and preserve the resulting freeze. The final sample hash is checked before OCR. See the [Phase 2 methodology](phase2.md) for partition and sampling details.
