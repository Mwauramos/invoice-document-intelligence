from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import RLock

import pypdfium2 as pdfium
from PIL import Image

MAX_BYTES = 24 * 1024 * 1024
MAX_PIXELS = 24_000_000
MAX_PAGES = 30
PDF_LOCK = RLock()
FORMAT = {"PNG": "png", "JPEG": "jpg", "TIFF": "tiff"}


class IntakeError(ValueError):
    pass


@dataclass(frozen=True)
class Document:
    digest: str
    format: str
    pages: int
    width: int
    height: int

    @property
    def id(self):
        return self.digest[:24]


def inspect(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise IntakeError("file_size_limit")
    try:
        if raw.startswith(b"%PDF-"):
            with PDF_LOCK, pdfium.PdfDocument(raw) as pdf:
                pages = len(pdf)
                if not 1 <= pages <= MAX_PAGES:
                    raise IntakeError("page_limit")
                for page in pdf:
                    with closing(page):
                        w, h = page.get_size()
                        if not (0 < w < 14_400 and 0 < h < 14_400):
                            raise IntakeError("page_dimensions")
                with closing(pdf[0]) as page:
                    width, height = map(round, page.get_size())
            kind = "pdf"
        else:
            with Image.open(BytesIO(raw)) as image:
                kind = FORMAT.get(image.format)
                if kind is None:
                    raise IntakeError("unsupported_format")
                pages = getattr(image, "n_frames", 1)
                if not 1 <= pages <= MAX_PAGES:
                    raise IntakeError("page_limit")
                width, height = image.size
                pixels = 0
                for index in range(pages):
                    image.seek(index)
                    pixels += image.width * image.height
                    if pixels > MAX_PIXELS * 2 or image.width * image.height > MAX_PIXELS:
                        raise IntakeError("pixel_limit")
                    image.load()
    except IntakeError:
        raise
    except (ValueError, OSError, TypeError, EOFError, pdfium.PdfiumError, Image.DecompressionBombError):
        raise IntakeError("malformed_document") from None
    return Document(sha256(raw).hexdigest(), kind, pages, width, height)


def store_blob(directory: Path, document, raw):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{document.digest}.{document.format}"
    try:
        with target.open("xb") as file:
            file.write(raw)
    except FileExistsError:
        if sha256(target.read_bytes()).hexdigest() != document.digest:
            raise IntakeError("stored_digest_mismatch")
    return target
