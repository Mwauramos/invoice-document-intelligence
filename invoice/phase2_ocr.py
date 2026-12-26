from io import BytesIO
from subprocess import TimeoutExpired
import re

from PIL import Image, ImageFilter, ImageOps

from .extract import items_from_rows, visual_rows
from .ocr import OCR, find_skew, parse_tsv, read_document, undo_transform
from .phase2_extract import enhanced
from .schema import Prediction
from time import perf_counter


def raster(image, profile, target, engine, orient, deskew, psm, page=1):
    original=image.convert("L")
    scale=min(1.5,target/max(original.size))
    prepared=original.resize(tuple(max(1,round(d*scale)) for d in original.size),Image.Resampling.LANCZOS)
    transformations=["grayscale","resolution_normalization"]
    rotation=0
    angle=0
    if orient:
        try:
            info=engine.invoke(prepared,0,"osd",language="osd")
            rot=re.search(r"Rotate:\s*(\d+)",info)
            confidence=re.search(r"Orientation confidence:\s*([\d.]+)",info)
            if rot and confidence and float(confidence[1])>=3 and int(rot[1]) in {90,180,270}:
                rotation=int(rot[1])
                prepared=prepared.rotate(-rotation,expand=True,fillcolor=255)
                transformations.append(f"orientation_{rotation}")
        except (RuntimeError,TimeoutError,TimeoutExpired):
            transformations.append("orientation_unavailable")
    if deskew:
        angle=find_skew(prepared)
        if angle:
            prepared=prepared.rotate(angle,resample=Image.Resampling.BICUBIC,fillcolor=255)
            transformations.append(f"deskew_{angle:+d}")
    if profile in {"contrast","adaptive"}:
        prepared=ImageOps.autocontrast(prepared,cutoff=.5)
        transformations.append("autocontrast")
    if profile=="adaptive":
        prepared=prepared.filter(ImageFilter.MedianFilter(3))
        backdrop=prepared.filter(ImageFilter.BoxBlur(23))
        contrast=bytes(0 if x<y-12 else 255 for x,y in zip(prepared.tobytes(),backdrop.tobytes(),strict=True))
        prepared=Image.frombytes("L",prepared.size,contrast)
        transformations+=["median_denoise","adaptive_threshold"]
    lines=parse_tsv(engine.invoke(prepared,psm,"tsv"),page,*prepared.size)
    return lines,transformations,(prepared.size,rotation,angle)


def execute(raw, doc, *, profile="contrast", target=2400, orient=True, deskew=False, psm=6, secret=None, engine=None):
    engine=engine or OCR()
    start=perf_counter()
    mappings={}
    if doc.format=="pdf":
        lines,pages,modes,_=read_document(raw,"pdf",engine,"contrast",psm,orient,deskew)
    else:
        modes=[]
        lines=[]
        with Image.open(BytesIO(raw)) as src:
            pages=getattr(src,"n_frames",1)
            for i in range(pages):
                src.seek(i)
                found,steps,transform=raster(src,profile,target,engine,orient,deskew,psm,i+1)
                mappings[i+1]=transform
                modes+=steps
                lines+=found
    ocr_ms=(perf_counter()-start)*1000
    start=perf_counter()
    fields,currencies=enhanced(lines,secret)
    boxes=items_from_rows(visual_rows(lines))
    def region(box):
        return undo_transform(box,*mappings[box.page]) if box.page in mappings else box
    for hit in fields.values():
        if hit.region:
            hit.region=region(hit.region)
    for item in boxes:
        item.regions={key:region(box) for key,box in item.regions.items()}
    extraction_ms=(perf_counter()-start)*1000
    pred=Prediction(fields=fields,items=boxes,pages=pages,modes=sorted(set(modes)),observed_currencies=currencies,
                    timings={"ocr_ms":ocr_ms,"extract_ms":extraction_ms})
    return pred,lines
