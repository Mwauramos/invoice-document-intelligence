"""Measure legacy OCR expected-value coverage on the same Phase 3 development set."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from subprocess import TimeoutExpired
from zipfile import ZipFile

from .dataset import load
from .evaluation import ratio
from .ocr import OCR,read_document
from .phase3_eval import INPUT,coverage,split,lock


def main():
    _,manifest=load(INPUT)
    rows=split(manifest)["development"]
    output={"sample":lock(rows),"cases":len(rows),"scope":"Expected normalized value recoverable in OCR alone, before extraction.",
            "mode":"actual_local_execution","results":{}}
    for name,profile in [("phase1_baseline","gray"),("phase1_layout","threshold")]:
        with ZipFile(INPUT/"1_Images.zip") as corpus,ThreadPoolExecutor(max_workers=3) as pool:
            def probe(row):
                raw=corpus.read(row["member"])
                try:
                    lines=read_document(raw,"jpg",OCR(),profile,6)[0]
                    return coverage(lines,row["reference"])
                except (RuntimeError,TimeoutError,TimeoutExpired,OSError):
                    return {key:False for key in row["reference"]}
            evidence=list(pool.map(probe,rows))
        fields={}
        for field in ("date","total","tax","reference"):
            fields[field]=ratio(sum(x.get(field,False) for x in evidence),sum(field in x for x in evidence))
        observations=[v for row in evidence for v in row.values()]
        output["results"][name]={"overall":ratio(sum(observations),len(observations)),"fields":fields}
    Path("reports/phase3-legacy-ocr.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf8")
    print(json.dumps(output["results"]))


if __name__=="__main__":
    main()

