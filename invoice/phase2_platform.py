"""Publish Phase 2 actual local executions to a separate platform Store."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import uuid4
from zipfile import ZipFile

from .dataset import load
from .phase2_eval import INPUT,partitions,row_result
from .evaluation import ratio

RULES={"coverage":{"min":1},"field_accuracy":{"min":.85},"total_accuracy":{"min":.95},
       "document_complete":{"min":.60},"error_rate":{"max":.01}}


def main(platform,database):
    sys.path.insert(0,str(platform))
    from eval_platform.gates import inspect
    from eval_platform.metrics import aggregate
    from eval_platform.runner import summarize
    from eval_platform.store import Store
    from eval_platform.trace import Trace

    lock=json.loads(Path("reports/phase2-freeze.json").read_text())
    digest, manifest=load(INPUT)
    sample=partitions(manifest)["validation"][:6]
    assert digest==lock["manifest_sha256"] and sample
    bench_hash=sha256("\n".join(row["sha256"] for row in sample).encode()).hexdigest()
    current=Store(database)
    started=datetime.now(timezone.utc).isoformat()
    run_id=uuid4().hex[:14]
    cases=[]
    with ZipFile(INPUT/"1_Images.zip") as corpus:
        for i,row in enumerate(sample):
            trace=Trace()
            with trace.span("invoice.ocr_and_extraction") as span:
                data=row_result(row,corpus.read(row["member"]),lock["selected"])
                span["output_size"]=len(data["scores"])
            observed=[v for v in data["scores"].values() if v in {"correct","missing","wrong"}]
            total=data["scores"]["total"]
            cases.append(dict(id=f"case-{i+1:02}",category="invoice_header",status=data["status"],error=None,
                              scores={"field_accuracy":(observed.count("correct"),len(observed)),
                                      "total_accuracy":(int(total=="correct"),int(total in {"correct","missing","wrong"})),
                                      "document_complete":(int(bool(observed) and all(x=="correct" for x in observed)),int(bool(observed))),
                                      "error_rate":(int(data["status"]!="ok"),1)},
                              ms=data["ms"],tokens=0,cost=0.0,trace=trace.entries,
                              review={"field_outcomes":data["scores"],"validation":data["findings"],"stage_timings_ms":data["timings"]}))
    record=dict(id=run_id,kind="new",scenario="none",status="complete",started=started,
                completed=datetime.now(timezone.utc).isoformat(),application="invoice-processing",application_version="2.0",
                benchmark="cruz-castelli-phase2-validation",benchmark_version="v1",benchmark_sha256=bench_hash,
                expected=len(sample),evaluated=len(cases),task="invoice",model="local Tesseract Portuguese and English",
                config=lock["config"],metrics=aggregate(cases),execution=summarize(cases))
    record["gates"]=inspect("invoice",record["metrics"],len(sample),len(cases),"complete",rules=RULES)
    current.import_run(record,cases)
    assert len(current.rows(run_id))==len(sample)
    del record["id"]
    Path("reports/phase2-platform.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf8")
    print("Actual redacted platform run",len(cases),record["metrics"],flush=True)


if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))

