# Phase 3 sources and practical model choices

The host provides 12 logical CPUs, about 15.3 GiB system RAM and an integrated AMD Radeon adapter reporting 512 MiB dedicated memory. Docker reported 12 CPUs and a 7.4 GiB VM cap. There was about 61.3 GiB free on the workspace drive at inspection. No CUDA environment was available. The measured images ran on CPU, without API calls.

| Approach | Suitability and outcome |
| --- | --- |
| Tesseract with Portuguese and English | Retained for the original comparators and the optional second OCR pass. Its line segmentation and confidence supply anchored evidence. [Tesseract documentation](https://tesseract-ocr.github.io/tessdoc/Installation.html) |
| RapidOCR with ONNX Runtime | Executed the bundled PP-OCRv6 recognizer and PP-OCRv5 Latin mobile. The pretrained text detector yields regions for recognition. Local inference was measured and no weights were fine-tuned. [RapidOCR model list](https://rapidai.github.io/RapidOCRDocs/main/model_list/) |
| PaddleOCR native runtime | The CPython 3.14 CPU dependency had no matching distribution in the prior probe. The experiments instead use the ONNX path for PP-OCR-family weights. [PaddleOCR quick start](https://www.paddleocr.ai/v3.3.0/en/quick_start.html) |
| EasyOCR | Supports Portuguese and CPU inference. The additional PyTorch and torchvision stack and model files were outside this measured release. Its independent quality and CPU latency remain unmeasured. [EasyOCR project](https://github.com/JaidedAI/EasyOCR) |
| LayoutLMv3 base | English model card, about 100M parameters and a CC BY-NC-SA 4.0 model licence. Would still need OCR boxes and a validated Portuguese invoice field head. No training or inference. [LayoutLMv3 model card](https://huggingface.co/microsoft/layoutlmv3-base) |
| Donut | OCR-free encoder-decoder. Available CORD-oriented checkpoints target receipts and would need schema adaptation and hallucination/evidence checks. No inference. [Donut](https://huggingface.co/docs/transformers/model_doc/donut) |
| TrOCR base printed | About 300M parameters and line-crop recognition. The model would add a recognition experiment, while key-value association and Portuguese-corpus evaluation would remain separate. No inference. [TrOCR model card](https://huggingface.co/microsoft/trocr-base-printed) |
| Local vision-language models | A quantized small model can be CPU-feasible, but full-page latency, grounding and native memory remained unmeasured. It was not part of this benchmark or shipped runtime. [Qwen2.5-VL model card](https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct) |

## Additional datasets

- **Cruz and Castelli** is the open CC BY 4.0 Portuguese invoice and receipt benchmark. All 813 source records were audited. The publisher does not label document type or provide a complete transcript. Only its real-document results enter the main invoice and receipt comparison. [Zenodo](https://doi.org/10.5281/zenodo.6371710)
- **CORD v2** contains real Indonesian shop and restaurant receipts with OCR words and semantic annotations, published by NAVER CLOVA under CC BY 4.0. The separate six-document study uses the first six test rows and records normalized CER and WER against annotated words. Nothing from those documents is included in the release ZIP. [CORD](https://github.com/clovaai/cord) · [Dataset card](https://huggingface.co/datasets/naver-clova-ix/cord-v2)
- **SROIE** is the ICDAR 2019 scanned receipt task. Annotations include text and receipt entities, but mirrors vary in splits, duplicate handling and licence descriptions. No mirror was acquired or treated as Portuguese invoice evidence. [ICDAR challenge](https://rrc.cvc.uab.es/?ch=13)
- **FATURA** provides 10,000 invoice images over 50 templates. The authors describe synthetic generation with controlled layouts. It was excluded from real-world scoring. The paper's access statement does not establish redistribution rights for a particular download. [Dataset paper](https://arxiv.org/abs/2311.11856) · [Generation and limitations](https://www.sciencedirect.com/science/article/abs/pii/S0952197625004786)

The core release includes no model weights, torch stack, source scans or annotation records. The ONNX dependencies are installed only in the optional benchmark image. The model checkpoints used there were sourced from RapidOCR's wheel and catalogue. Their hashes are recorded in the technical report.

### Measured model fingerprints

| Checkpoint | SHA-256 |
| --- | --- |
| PP-OCRv6 small detector | `090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f` |
| PP-OCRv6 small recognizer | `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884` |
| PP-OCRv5 Latin mobile recognizer | `b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a` |
| Orientation classifier | `e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c` |

RapidOCR 3.10.1 and ONNX Runtime 1.32.0 ran the model paths. The RapidOCR framework license and checkpoint provenance are separate from permission to redistribute the weights. The workbench keeps those files out of its release package and installs the optional engine only for local use. [RapidOCR licence](https://github.com/RapidAI/RapidOCR/blob/main/LICENSE)
