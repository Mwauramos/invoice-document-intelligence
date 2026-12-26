from contextlib import closing
import csv
from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO, StringIO
from math import cos, radians, sin
import os
from pathlib import Path
import re
import subprocess
from time import perf_counter

import pypdfium2 as pdfium
from PIL import Image, ImageFilter, ImageOps

from .ingest import PDF_LOCK
from .schema import Region


@dataclass(frozen=True)
class Word:
    text: str
    region: Region
    confidence: float | None


@dataclass(frozen=True)
class Line:
    words: tuple[Word, ...]

    @property
    def text(self):
        return " ".join(word.text for word in self.words)

    @property
    def region(self):
        regions = [word.region for word in self.words]
        x, y = min(r.x for r in regions), min(r.y for r in regions)
        return Region(page=regions[0].page, x=x, y=y,
                      w=min(1, max(r.x+r.w for r in regions)-x),
                      h=min(1, max(r.y+r.h for r in regions)-y))


def make_region(page, left, top, right, bottom, width, height):
    clamp = lambda value: min(max(value, 0), 1)
    x, y = clamp(left/width), clamp(top/height)
    return Region(page=page, x=x, y=y, w=max(0, clamp(right/width)-x), h=max(0, clamp(bottom/height)-y))


def parse_tsv(raw, page, width, height):
    buckets = defaultdict(list)
    for row in csv.DictReader(StringIO(raw), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row["level"] != "5" or not text:
            continue
        left, top, w, h = (int(row[name]) for name in ("left","top","width","height"))
        conf = float(row["conf"])
        key = tuple(row[name] for name in ("block_num","par_num","line_num"))
        buckets[key].append(Word(text, make_region(page,left,top,left+w,top+h,width,height),
                                 conf if 0 <= conf <= 100 else None))
    return [Line(tuple(words)) for words in buckets.values()]


def prepare(image, profile):
    image = ImageOps.grayscale(image)
    modes = ["grayscale"]
    scale = min(1.6, 1800 / max(image.size))
    if abs(scale-1) > .15:
        image = image.resize(tuple(max(1, round(d*scale)) for d in image.size), Image.Resampling.LANCZOS)
        modes.append("resolution_normalization")
    if profile in {"contrast", "threshold"}:
        image = ImageOps.autocontrast(image, cutoff=1)
        modes.append("autocontrast")
    if profile == "threshold":
        image = image.filter(ImageFilter.MedianFilter(3))
        background = image.filter(ImageFilter.BoxBlur(17))
        pixels = bytes(0 if pixel < max(45, local-12) else 255
                       for pixel,local in zip(image.tobytes(),background.tobytes(),strict=True))
        image = Image.frombytes("L", image.size, pixels)
        modes.extend(("median_denoise","adaptive_threshold"))
    return image, modes


class OCR:
    def __init__(self, language="por+eng", timeout=25):
        self.command = os.getenv("INVOICE_TESSERACT","tesseract")
        self.language = language
        self.timeout = timeout

    def invoke(self, image, psm, output, *, language=None):
        buffer = BytesIO()
        image.save(buffer,format="PNG")
        env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
        result = subprocess.run([self.command,"stdin","stdout","-l",language or self.language,
                                 "--psm",str(psm),output],input=buffer.getvalue(),capture_output=True,
                                timeout=self.timeout,env=env,check=False)
        if result.returncode:
            raise RuntimeError("ocr_engine_error")
        return result.stdout.decode("utf8",errors="replace")

    def read(self, image, page, profile, psm, orient=False, deskew=False):
        image, modes = prepare(image,profile)
        rotation = 0
        angle = 0
        if orient:
            try:
                orientation = self.invoke(image,0,"osd",language="osd")
                rotation = int(re.search(r"Rotate:\s*(0|90|180|270)",orientation)[1])
                if rotation:
                    image = image.rotate(-rotation,expand=True,fillcolor=255)
                    modes.append(f"orientation_{rotation}")
            except (RuntimeError, subprocess.TimeoutExpired, TypeError):
                modes.append("orientation_unavailable")
        if deskew:
            angle = find_skew(image)
            if angle:
                image = image.rotate(angle,resample=Image.Resampling.BICUBIC,fillcolor=255)
                modes.append(f"deskew_{angle:+d}")
        lines = parse_tsv(self.invoke(image,psm,"tsv"),page,*image.size)
        if rotation or angle:
            lines = [Line(tuple(Word(word.text, undo_transform(word.region,image.size,rotation,angle),word.confidence)
                                for word in line.words)) for line in lines]
        return lines,modes


def find_skew(image):
    reduced=image.copy()
    reduced.thumbnail((240,240))
    def contrast(angle):
        rotated=reduced.rotate(angle,fillcolor=255)
        width,height=rotated.size
        trimmed=rotated.crop((width//8,height//8,width-width//8,height-height//8))
        values=trimmed.resize((1,trimmed.height)).tobytes()
        baseline=sum(values)/len(values)
        return sum((value-baseline)**2 for value in values)
    best=max(range(-6,7,2),key=contrast)
    return best if contrast(best)>contrast(0)*1.08 else 0


def undo_transform(region, size, rotation, angle):
    width,height=size
    rad=radians(angle)
    def inverse(x,y):
        dx,dy=(x-.5)*width,(y-.5)*height
        x=.5+(cos(rad)*dx-sin(rad)*dy)/width
        y=.5+(sin(rad)*dx+cos(rad)*dy)/height
        return {90:(y,1-x),180:(1-x,1-y),270:(1-y,x)}.get(rotation,(x,y))
    corners=[inverse(x,y) for x in (region.x,region.x+region.w) for y in (region.y,region.y+region.h)]
    xx,yy=zip(*corners)
    return make_region(region.page,min(xx),min(yy),max(xx),max(yy),1,1)


def embedded(page, index):
    with closing(page.get_textpage()) as text:
        content = text.get_text_range()
        if len(re.findall(r"\w",content)) < 30:
            return []
        width,height = page.get_size()
        groups = defaultdict(list)
        for word in re.finditer(r"\S+",content):
            try:
                a = text.get_charbox(word.start())
                b = text.get_charbox(word.end()-1)
            except pdfium.PdfiumError:
                return []
            x,y,right,bottom = min(a[0],b[0]),height-max(a[3],b[3]),max(a[2],b[2]),height-min(a[1],b[1])
            region = make_region(index,x,y,right,bottom,width,height)
            groups[round(region.y*120)].append(Word(word.group(),region,None))
        if sum(len(words) for words in groups.values()) < 6:
            return []
        return [Line(tuple(sorted(groups[key],key=lambda word:word.region.x))) for key in sorted(groups)]


def read_document(raw, kind, engine, profile="contrast", psm=6, orient=False, deskew=False):
    all_lines, modes = [], []
    started = perf_counter()
    def check_budget():
        if perf_counter()-started>90:
            raise subprocess.TimeoutExpired("document_ocr",90)
    if kind == "pdf":
        with PDF_LOCK, pdfium.PdfDocument(raw) as pdf:
            count = len(pdf)
            for i, page in enumerate(pdf,1):
                check_budget()
                with closing(page):
                    lines = embedded(page,i)
                    if lines:
                        modes.append("pdf_embedded")
                    else:
                        w,h = page.get_size()
                        with closing(page.render(scale=min(2.2,1800/max(w,h)))) as bitmap:
                            lines,steps = engine.read(bitmap.to_pil().convert("RGB"),i,profile,psm,orient,deskew)
                        modes.extend(["pdf_ocr",*steps])
                    all_lines.extend(lines)
    else:
        with Image.open(BytesIO(raw)) as image:
            count = getattr(image,"n_frames",1)
            for i in range(count):
                check_budget()
                image.seek(i)
                lines, steps = engine.read(image.convert("RGB"),i+1,profile,psm,orient,deskew)
                all_lines.extend(lines)
                modes.extend(steps)
    return all_lines,count,sorted(set(modes)),(perf_counter()-started)*1000
