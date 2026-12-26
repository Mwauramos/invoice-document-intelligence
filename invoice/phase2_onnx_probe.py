"""Optional isolated ONNX OCR feasibility study on three prior development cases."""
import sys
from io import BytesIO
import json
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import numpy as np
from PIL import Image
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

from .dataset import load
from .evaluation import score
from .ocr import Line, Word, make_region
from .phase2_eval import INPUT, partitions, row_result
from .phase2_extract import enhanced


def main():
    bundled="--bundled" in sys.argv
    engine=RapidOCR() if bundled else RapidOCR(params={"Rec.lang_type":LangRec.LATIN,"Rec.ocr_version":OCRVersion.PPOCRV5,"Rec.model_type":ModelType.MOBILE})
    _,manifest=load(INPUT)
    sample=partitions(manifest)["development"][:3]
    traces=[]
    with ZipFile(INPUT/"1_Images.zip") as corpus:
        for row in sample:
            raw=corpus.read(row["member"])
            control=row_result(row,raw,"phase1_baseline")
            started=perf_counter()
            status="ok"
            lines=[]
            try:
                with Image.open(BytesIO(raw)) as image:
                    image=image.convert("RGB")
                    image.thumbnail((2400,2400))
                    w,h=image.size
                    result=engine(np.asarray(image))
                if result.boxes is not None:
                    for box,text,value in zip(result.boxes,result.txts,result.scores,strict=True):
                        x,y=box.min(axis=0)
                        right,bottom=box.max(axis=0)
                        bounds=make_region(1,x,y,right,bottom,w,h)
                        lines.append(Line((Word(text,bounds,100*float(value)),)))
                fields,_=enhanced(lines)
            except (RuntimeError,ValueError,OSError):
                status="error"
                fields={}
            expected=row["reference"]
            traces.append({"status":status,"onnx":score(expected,{k:v.value for k,v in fields.items()}),
                           "baseline":control["scores"],"onnx_ms":(perf_counter()-started)*1000,
                           "baseline_ms":control["ms"],"regions":len(lines)})
    def counts(mode):
        outcomes=[v for item in traces for v in item[mode].values() if v in {"correct","missing","wrong"}]
        return {"correct":outcomes.count("correct"),"labelled":len(outcomes)}
    report={"cases":len(sample),"partition":"prior development","mode":"offline_exploratory_post_freeze",
            "backend":"RapidOCR / ONNX Runtime / bundled PP-OCRv6" if bundled else "RapidOCR / ONNX Runtime / PP-OCRv5 Latin","rapidocr":counts("onnx"),
            "tesseract_baseline":counts("baseline"),"ocr_regions":sum(x["regions"] for x in traces),
            "failures":sum(x["status"]!="ok" for x in traces),
            "latency_ms":{m:sorted(x[m] for x in traces)[1] for m in ("onnx_ms","baseline_ms")}}
    Path("reports/phase2-onnx-bundled.json" if bundled else "reports/phase2-onnx.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(report)


if __name__=="__main__":
    main()

