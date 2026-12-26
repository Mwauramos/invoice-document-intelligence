"""Run frozen local OCR and record redacted evidence in the Evaluation Platform."""
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from .dataset import load
from .phase3_eval import INPUT,lock,run,split

RULES={"coverage":{"min":1},"field_accuracy":{"min":.85},"total_accuracy":{"min":.95},
       "document_complete":{"min":.60},"error_rate":{"max":.01}}


def evaluate(platform,path):
    sys.path.insert(0,str(platform))
    from eval_platform.gates import inspect
    from eval_platform.metrics import aggregate
    from eval_platform.runner import summarize
    from eval_platform.store import Store
    from eval_platform.trace import Trace

    digest,manifest=load(INPUT)
    selection=json.loads(Path("reports/phase3-freeze.json").read_text())
    assert digest==selection["manifest"]
    docs=split(manifest)["validation"][:6]
    begin=datetime.now(timezone.utc).isoformat()
    execution=Trace()
    with execution.span("invoice.ocr_and_extraction_batch") as span:
        summary,rows=run(docs,selection["selected"])
        span["output_size"]=len(rows)
    cases=[]
    for i,row in enumerate(rows):
        labelled=[v for v in row["scores"].values() if v in {"correct","wrong","missing"}]
        total=row["scores"]["total"]
        good=total=="correct"
        covered=row["recovered"]
        scores=dict(field_accuracy=(labelled.count("correct"),len(labelled)),
                    total_accuracy=(int(good),int(total in {"correct","wrong","missing"})),
                    ocr_recovery=(sum(covered.values()),len(covered)),
                    document_complete=(int(bool(labelled) and set(labelled)=={"correct"}),int(bool(labelled))),
                    error_rate=(int(row["status"]!="ok"),1))
        cases.append(dict(id=f"sample-{i+1:02}",category="invoice_or_receipt",status=row["status"],
                          error=None if row["status"]=="ok" else "OcrOrExtractionError",scores=scores,
                          ms=row["ms"],trace=[],tokens=0,cost=0,
                          review={"field_outcomes":row["scores"],"validation":row["findings"],
                                  "stage_timings_ms":row["stages"],"ocr_recovery":covered}))
    stamp=datetime.now(timezone.utc).isoformat()
    record=dict(id=uuid4().hex[:14],application="invoice-processing",application_version="3.0",
                benchmark="cruz-castelli-phase3-validation-subset",benchmark_version="v1",benchmark_sha256=lock(docs),
                kind="new",scenario="none",started=begin,completed=stamp,status="complete",
                expected=len(docs),evaluated=len(cases),task="invoice",model="local pretrained OCR and deterministic ranking",
                config={"variant":selection["selected"]},metrics=aggregate(cases),execution=summarize(cases),
                preparation=execution.entries)
    record["gates"]=inspect("invoice",record["metrics"],len(docs),len(cases),"complete",rules=RULES)
    store=Store(path)
    store.import_run(record,cases)
    assert len(store.rows(record["id"]))==len(docs)
    public={key:value for key,value in record.items() if key not in {"id","preparation","started","completed"}}
    public["median_stage_ms"]=summary["stage_median_ms"]
    Path("reports/phase3-platform.json").write_text(json.dumps(public,indent=2)+"\n",encoding="utf8")
    print(public["metrics"])


if __name__=="__main__":
    evaluate(Path(sys.argv[1]),Path(sys.argv[2]))

