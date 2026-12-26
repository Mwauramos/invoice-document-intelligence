"""Small, separate CORD receipt OCR feasibility study. Never exports text or images."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import urlopen

from PIL import Image

from .ocr import OCR,read_document
from .phase3 import onnx_lines,transformer

API="https://datasets-server.huggingface.co/rows?dataset=naver-clova-ix%2Fcord-v2&config=default&split=test&offset=0&length=6"


def fetch(url,limit):
    with urlopen(url,timeout=25) as source:
        if urlsplit(source.geturl()).scheme!="https":
            raise ValueError("unexpected_transport")
        data=source.read(limit+1)
        if len(data)>limit:
            raise ValueError("asset_size")
        return data


def acquire(root):
    root.mkdir(exist_ok=True,parents=True)
    rows=json.loads(fetch(API,3_000_000))["rows"]
    assert len(rows)==6
    index=[]
    for item in rows:
        entry=item["row"]
        asset=entry["image"]["src"]
        domain=urlsplit(asset).hostname
        if not domain or not (domain=="huggingface.co" or domain.endswith((".huggingface.co",".hf.co"))):
            raise ValueError("asset_host")
        data=fetch(asset,10_000_000)
        name=f"receipt-{item['row_idx']}.img"
        (root/name).write_bytes(data)
        index.append({"file":name,"sha256":sha256(data).hexdigest(),"labels":json.loads(entry["ground_truth"])})
    (root/"index.json").write_text(json.dumps(index),encoding="utf8")


def distance(a,b):
    prior=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        current=[i]
        for j,y in enumerate(b,1):
            current.append(min(current[-1]+1,prior[j]+1,prior[j-1]+int(x!=y)))
        prior=current
    return prior[-1]


def tokens(value):
    return re.findall(r"\w+",value.casefold())


def collect(root):
    model=transformer("latin")
    output={}
    for spec in ("tesseract_eng","rapidocr_latin"):
        chars=words=cd=wd=0
        times=[]
        for entry in json.loads((root/"index.json").read_bytes()):
            raw=(root/entry["file"]).read_bytes()
            assert sha256(raw).hexdigest()==entry["sha256"]
            expected=[tok for line in entry["labels"]["valid_line"] for word in line["words"] for tok in tokens(word["text"])]
            started=perf_counter()
            if spec=="tesseract_eng":
                lines=read_document(raw,"jpg",OCR(language="eng"),"contrast",6)[0]
            else:
                with Image.open(BytesIO(raw)) as image:
                    image=image.convert("RGB")
                    image.thumbnail((2450,2450))
                    lines=onnx_lines(image,model,1)
            times.append((perf_counter()-started)*1000)
            lines.sort(key=lambda row:(round(row.region.y*90),row.region.x))
            observed=[tok for row in lines for tok in tokens(row.text)]
            words+=len(expected)
            chars+=len("".join(expected))
            wd+=distance(expected,observed)
            cd+=distance("".join(expected),"".join(observed))
        output[spec]={"word_edits":wd,"reference_words":words,"normalized_wer":wd/words,
                      "char_edits":cd,"reference_chars":chars,"normalized_cer":cd/chars,"median_ms":sorted(times)[len(times)//2]}
    Path("reports/phase3-cord.json").write_text(json.dumps({"source":"NAVER CLOVA CORD v2 test, CC BY 4.0","cases":6,
      "sampling":"dataset viewer test rows 0 to 5","scope":"Indonesian receipt OCR; lowercase alphanumeric tokens; reference reading order; not Portuguese invoice extraction",
      "results":output},indent=2)+"\n",encoding="utf8")
    print(output)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("task",choices=("acquire","evaluate"))
    cli.add_argument("root",type=Path)
    args=cli.parse_args()
    (acquire if args.task=="acquire" else collect)(args.root)

