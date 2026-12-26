"""Evidence-ranked invoice extraction with optional local pretrained OCR."""
from collections import defaultdict
from io import BytesIO
from time import perf_counter
import re

from PIL import Image, ImageOps

from .extract import amount, fold, items_from_rows, visual_rows
from .ocr import Line, OCR, Word, make_region, undo_transform
from .phase2_extract import NUMBER, REFERENCE, REFERENCE_VALUE, portuguese_date, enhanced
from .phase2_ocr import raster
from .schema import Prediction

LABELS={
    "total":r"\b(?:total\s+(?:a\s+pagar|geral|do\s+documento|eur|com\s+iva)|valor\s+(?:a\s+pagar|total)|a\s+pagar|grand\s+total|amount\s+due|total)\b",
    "tax":r"\b(?:total\s+(?:do\s+)?iva|iva\s+total|valor\s+(?:do\s+)?iva|montante\s+(?:de\s+)?iva|total\s+tax|imposto|iva|vat)\b",
    "subtotal":r"\b(?:sub\s*total|total\s+(?:sem\s+iva|iliquido)|base\s+tributavel)\b",
}
NOT_TOTAL = re.compile(r"sem iva|sem imposto|subtotal|iliquido|troco|poupanca|descont|total iva|total do iva|iva total|total tax|total imposto|total mercadoria")


def rectify(image):
    """Warp a strong four-corner page contour and keep the inverse coordinate map."""
    import cv2
    import numpy as np
    src=np.asarray(image)
    h,w=src.shape[:2]
    gray=cv2.cvtColor(src,cv2.COLOR_RGB2GRAY)
    border=cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),45,140)
    contours,_=cv2.findContours(border,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:8]:
        coverage=cv2.contourArea(contour)/(w*h)
        if not .52<coverage<.94:
            continue
        poly=cv2.approxPolyDP(contour,.025*cv2.arcLength(contour,True),True).reshape(-1,2)
        if poly.shape!=(4,2) or not cv2.isContourConvex(poly):
            continue
        sums=poly.sum(1)
        diffs=np.diff(poly,axis=1)[:,0]
        tl,tr,br,bl=poly[sums.argmin()],poly[diffs.argmin()],poly[sums.argmax()],poly[diffs.argmax()]
        corners=np.asarray([tl,tr,br,bl],dtype="float32")
        if len({tuple(c) for c in corners})!=4:
            continue
        ww=int(max(np.linalg.norm(tr-tl),np.linalg.norm(br-bl)))
        hh=int(max(np.linalg.norm(bl-tl),np.linalg.norm(br-tr)))
        if min(ww,hh)<128 or max(ww,hh)>1.2*max(w,h):
            continue
        dest=np.array([[0,0],[ww-1,0],[ww-1,hh-1],[0,hh-1]],dtype="float32")
        matrix=cv2.getPerspectiveTransform(corners,dest)
        corrected=cv2.warpPerspective(src,matrix,(ww,hh))
        return Image.fromarray(corrected),(np.linalg.inv(matrix),(ww,hh),(w,h))
    return image,None


def undo_warp(box,mapping):
    if mapping is None:
        return box
    import cv2
    import numpy as np
    mat,(w,h),(sw,sh)=mapping
    pts=np.array([[[x*w,y*h] for x in (box.x,box.x+box.w) for y in (box.y,box.y+box.h)]],dtype="float32")
    coords=cv2.perspectiveTransform(pts,mat)[0]
    return make_region(box.page,*coords.min(axis=0),*coords.max(axis=0),sw,sh)


def transformer(name):
    from rapidocr import LangRec,ModelType,OCRVersion,RapidOCR
    params={"EngineConfig.onnxruntime.intra_op_num_threads":2,"EngineConfig.onnxruntime.inter_op_num_threads":1}
    if name=="latin":
        params.update({"Rec.lang_type":LangRec.LATIN,"Rec.ocr_version":OCRVersion.PPOCRV5,
                       "Rec.model_type":ModelType.MOBILE})
    return RapidOCR(params=params)


def onnx_lines(image,engine,page):
    import numpy as np
    result=engine(np.asarray(image)[:,:,::-1].copy())
    if result.boxes is None:
        return []
    return [Line((Word(text,make_region(page,*box.min(axis=0),*box.max(axis=0),*image.size),
                            max(0,min(100,float(confidence)*100))),))
            for text,box,confidence in zip(result.txts,result.boxes,result.scores,strict=True) if text.strip()]


def remap(lines, transform):
    return [Line(tuple(Word(w.text,transform(w.region),w.confidence) for w in row.words)) for row in lines]


def header_candidates(lines):
    """Associate value evidence with nearby label boxes without storing OCR strings."""
    result=defaultdict(list)
    for row in lines:
        text=fold(row.text)
        region=row.region
        confidence=sum(w.confidence or 0 for w in row.words)/len(row.words)
        for key,label in LABELS.items():
            match=re.search(label,text)
            if not match or (key=="total" and NOT_TOTAL.search(text)):
                continue
            if key=="tax" and match.group() in {"iva","vat"} and ("% " in text or "%" in text or "inclu" in text):
                continue
            possibilities=[(row,NUMBER.findall(text[match.end():]),.7)]
            if not possibilities[0][1]:
                for other in lines:
                    box=other.region
                    if box.page!=region.page or other is row:
                        continue
                    same_line=abs(box.y-region.y)<max(.009,region.h*.8) and box.x>=region.x
                    near_below=0 < box.y-region.y <= max(.035,region.h*2.1)
                    compact=fold(other.text).strip()
                    if (same_line or near_below) and re.fullmatch(r"(?:eur)?[\s€\d.,−-]+(?:eur)?",compact):
                        possibilities.append((other,NUMBER.findall(compact),.43 if same_line else .1))
            for evidence,nums,position in possibilities:
                if nums and (parsed:=amount(nums[-1])) is not None:
                    score=position+min(2,len(match.group())*.10)+confidence/100+region.y*.45
                    result[key].append((score,str(parsed),evidence))
        if (parsed:=portuguese_date(text)) and not re.search(r"vencimento|due date|validade",text):
            rank=(1.1 if re.search(r"data|emissao|date",text) else .3)+(1-region.y)*.4+confidence/100
            result["date"].append((rank,parsed,row))
        if (anchor:=REFERENCE.search(text)) and region.y<.68:
            for value in REFERENCE_VALUE.findall(row.text[anchor.end():]):
                if portuguese_date(value) is None and not re.fullmatch(r"\d{9}",value):
                    result["reference"].append((.45+(1 if "/" in value else 0)+(1-region.y)*.5+confidence/100,value,row))
    return result


def rank(sources,secret=None):
    from .extract import support
    primary=next(iter(sources.values()),[])
    fields,currencies=enhanced(primary,secret)
    candidates=defaultdict(dict)
    for name,lines in sources.items():
        scored=header_candidates(lines)
        if name!="tesseract":
            spatial=header_candidates(visual_rows(lines))
            for key,rows in spatial.items():
                scored[key].extend(rows)
        for key,rows in scored.items():
            for score,value,region in rows:
                normalized=value if key!="reference" else re.sub(r"[^A-Z0-9]","",value.upper())
                existing=candidates[key].setdefault(normalized,{})
                if name not in existing or score>existing[name][0]:
                    existing[name]=(score,value,region)
    for key in ("date","reference","tax","subtotal","total"):
        fields.pop(key,None)
        values=[]
        for matches in candidates[key].values():
            score,value,region=max(matches.values(),key=lambda item:item[0])
            if key=="total" and "subtotal" in fields and "tax" in fields:
                subtotal=amount(fields["subtotal"].value)
                tax=amount(fields["tax"].value)
                grand=amount(value)
                if None not in (subtotal,tax,grand) and abs(subtotal+tax-grand)<=.01:
                    score+=.4
            values.append((score+.48*(len(matches)-1),value,region))
        values.sort(key=lambda item:item[0],reverse=True)
        if values and values[0][0]>=1.15 and (len(values)==1 or values[0][0]-values[1][0]>=.12):
            _,value,region=values[0]
            fields[key]=support(value,region)
    return fields,currencies


def infer(raw,doc,variant,engine=None,secret=None):
    started=perf_counter()
    sources={"rapidocr":[]}
    if variant=="hybrid":
        sources["tesseract"]=[]
    mode=[]
    with Image.open(BytesIO(raw)) as doc_image:
        for index in range(doc.pages):
            doc_image.seek(index)
            page=index+1
            image=doc_image.convert("RGB")
            image.thumbnail((2450,2450))
            if variant=="hybrid":
                image,mapping=rectify(image)
                if mapping:
                    mode.append("perspective_corrected")
            else:
                mapping=None
            lines=onnx_lines(image,engine,page)
            sources["rapidocr"].extend(remap(lines,lambda box:undo_warp(box,mapping)))
            if variant=="hybrid":
                other,steps,transform=raster(image,"adaptive",2400,OCR(),True,True,6,page=page)
                mode.extend(steps)
                sources["tesseract"].extend(remap(other,lambda box:undo_warp(undo_transform(box,*transform),mapping)))
    ocr_ms=(perf_counter()-started)*1000
    started=perf_counter()
    fields,currencies=rank(sources,secret)
    items=items_from_rows(visual_rows(sources.get("tesseract") or sources["rapidocr"]))
    pred=Prediction(fields=fields,items=items,pages=doc.pages,modes=sorted(set(mode)),observed_currencies=currencies,
                    timings={"ocr_ms":ocr_ms,"extract_ms":(perf_counter()-started)*1000})
    return pred,[line for lines in sources.values() for line in lines]
