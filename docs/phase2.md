# Phase 2 engineering and evaluation

Phase 1 history and its 57-file review candidate are preserved. This isolated branch adds preprocessing experiments, Portuguese field candidates, private identity tokens, reviewer rejection, currency and confidence review flags, and an aggregate comparison view.

## Data and study design

The [publisher record](https://doi.org/10.5281/zenodo.6371710) is the same 813-image Cruz and Castelli corpus under CC BY 4.0. Both source archives and the existing annotation lock were reused read-only. The annotated document association is based on the common archive-member stem. The frozen Phase 1 profile found no exact duplicates and 2,210 perceptual candidate pairs. Related vendor and near-image patterns were grouped into 126 components. Perceptual candidates are not verified duplicate labels.

Use 12 cases from the prior development set for selection, a further 12 that the first phase did not OCR for validation, and a predeclared SHA-ranked sample of 24 from the previously unscored Phase 1 training pool for final evaluation. The final pool was inspected for image characteristics and labels when building the Phase 1 manifest, but had no earlier case-level extraction scores. No final outcome influenced configuration selection. The samples come from one corpus. No manifest group crosses the original partition boundaries. The Phase 2 development and validation samples share one layout group, and neither shares a group with the final sample. All 24 final documents belong to one large component, so the results are specific to that component. The historical 82-case split is for diagnostics only.

The four unchanged primary fields are date, reference, total and tax. The supplementary analysis covers available annotated supplier name, seller address, and supplier and buyer tax identities. Those values are compared in memory and represented only as opaque keyed tokens in the local application. No raw identity strings enter reports. Names or addresses without explicit labels stay blank. No labels were visually adjudicated. The dataset has no full transcription or item-level labels, so it cannot support document CER, WER or real line-item scoring.

## Experimental OCR

The locally measured approaches use Tesseract with Portuguese and English, including high-resolution grayscale/contrast, orientation detection and an adaptive threshold plus deskew. Bounding boxes are mapped back to the source page. In addition to the Tesseract engine score, ranking uses label specificity, supported spatial neighbours and context. The initial confidence cutoff is an operational review flag and has no calibration claim.

PaddleOCR's CPU package did not resolve for the project's CPython 3.14 runtime. LayoutLMv3 would require a validated task head for the Portuguese invoice schema and a licensing review. Donut would require schema-specific evaluation and verification of values produced without OCR evidence. There was no model training. See [PaddleOCR](https://www.paddleocr.ai/v3.3.0/en/quick_start.html), [LayoutLMv3 model card](https://huggingface.co/microsoft/layoutlmv3-base) and [Donut documentation](https://huggingface.co/docs/transformers/model_doc/donut).

## Local workflow

The default extractor remains the Phase 1 layout method. Set INVOICE_EXTRACTION=phase2 to exercise the frozen experimental extractor. The local UI adds an explicit rejection disposition, with a revision and reason. Only manually reviewed-for-export cases can be exported. A result that passes the automatic checks is still subject to human approval.

The private store uses keyed identity tokens for scoped duplicate reference checks. Raw source documents remain in the private blob store. The browser exposes masked source coordinates and extracted values. The prepared demo uses a synthetic fixture and aggregate reports with networking limited to its static assets.

[Phase 2 assessment](../reports/phase2-validation.md)

### Optional ONNX comparison

The isolated image used RapidOCR 3.10.1 and ONNX Runtime 1.32.0. Build the probe from the tested checks image, install these optional dependencies, cache the published Latin mobile model, then mount the project and private corpus read-only for input with a separate writable reports location. The optional probe is `python -m invoice.phase2_onnx_probe` with `--bundled` for the packaged v6 recognizer. Both modes are a three-document feasibility check on prior development data performed after the Tesseract configuration was frozen. They do not estimate main benchmark or Portuguese recognition accuracy. Real inference runs without networking.

The externally supplied Latin model must match SHA-256 `b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a`, pinned by the RapidOCR model catalog. No model weights, optional packages or private invoice data are distributed. [RapidOCR model catalog](https://rapidai.github.io/RapidOCRDocs/main/model_list/)
