"""Execute invoice cases against a separate Evaluation Platform store."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from uuid import uuid4
from zipfile import ZipFile

from .dataset import BENCHMARK,load
from .evaluation import score
from .extract import process
from .ingest import inspect
from .ocr import OCR
from .schema import Evidence,Prediction
from .validate import findings


class InvoiceAdapter:
    """Implements the platform's prepare/execute protocol using only local documents."""
    def __init__(self,root):
        self.root=root

    def prepare(self,context,trace):
        with trace.span("benchmark.lock"):
            self.digest,rows=load(self.root)
            self.rows={row["id"]:row for row in rows if not row["excluded_duplicate"]}
            self.engine=OCR()

    def execute(self,context,example,trace):
        from eval_platform.contracts import Output
        row=self.rows[example.inputs["local_id"]]
        with trace.span("ingestion") as span:
            with ZipFile(self.root/"1_Images.zip") as images:
                raw=images.read(row["member"])
            if sha256(raw).hexdigest()!=row["sha256"]:
                raise ValueError("source_digest_mismatch")
            doc=inspect(raw)
            span["input_size"]=len(raw)
        with trace.span("ocr_and_extraction") as span:
            prediction=process(raw,doc,self.engine,**context.config)
            span["output_size"]=len(prediction.fields)
        with trace.span("validation"):
            warnings=findings(prediction)
        return Output(status="ok",fields={k:v.value for k,v in prediction.fields.items()},
                      events=[{"stage":k,"ms":v} for k,v in prediction.timings.items()],
                      warnings=[finding.code for finding in warnings],tokens=0,cost=0.0)


RULES={"coverage":{"min":1},"schema_validity":{"min":1},"error_rate":{"max":0},
       "required_total_present":{"min":1},"total_correct_when_labelled":{"min":1}}


def run(root,platform,out,limit):
    sys.path.insert(0,str(platform.resolve()))
    from eval_platform.contracts import Context,Example
    from eval_platform.gates import inspect as inspect_gates
    from eval_platform.metrics import aggregate
    from eval_platform.runner import summarize,utc
    from eval_platform.store import Store
    from eval_platform.trace import Trace

    frozen=json.loads(Path("reports/frozen-config.json").read_text())
    adapter=InvoiceAdapter(root)
    context=Context("invoice-processing","1.0",frozen["selected"])
    prep=Trace()
    adapter.prepare(context,prep)
    if frozen["manifest_sha256"]!=adapter.digest:
        raise ValueError("benchmark_digest_mismatch")
    candidates=sorted((row for row in adapter.rows.values() if row["partition"]=="heldout" and row["reference"]),
                      key=lambda row:sha256(("integration:"+row["id"]).encode()).hexdigest())[:limit]
    store=Store(out)
    store.register("application","invoice-processing",{"task":"invoice","version":context.version})
    store.register("benchmark",BENCHMARK,{"sha256":adapter.digest,"partition":"heldout","version":"v1"})

    def record(mode,scenario,examples):
        now=utc()
        run_id=uuid4().hex[:14]
        rows=[]
        for i,example in enumerate(examples):
            trace=Trace()
            started=perf_counter()
            error=None
            stage=[]
            status="ok"
            validation=[]
            try:
                if mode=="new":
                    output=adapter.execute(context,example,trace)
                    values=output.fields
                    stage=output.events
                    validation=output.warnings
                else:
                    with trace.span("fault_injection"):
                        values={"total":"12.30"}
                        if scenario=="missing_total":
                            values={}
                        if scenario=="incorrect_total":
                            values={"total":"92.30"}
                        if scenario=="malformed_output":
                            values={"total":["invalid"]}
                schema_valid=all(isinstance(v,str) for v in values.values())
                observed=score(example.expected["fields"],values) if schema_valid else score(example.expected["fields"],{})
            except Exception as exc:
                error=type(exc).__name__
                status="error"
                schema_valid=False
                values={}
                observed=score(example.expected["fields"],{})
            target=[label for label in observed.values() if label in {"correct","wrong","missing"}]
            scores={"field_accuracy":(target.count("correct"),len(target)),
                    "document_complete":(int(bool(target) and all(x=="correct" for x in target)),int(bool(target))),
                    "schema_validity":(int(schema_valid),1),"error_rate":(int(status=="error"),1),
                    "required_total_present":(int("total" in values and schema_valid),1),
                    "total_correct_when_labelled":(int(observed["total"]=="correct"),int("total" in example.expected["fields"]))}
            rows.append({"id":f"sample-{i+1:04}","category":"structured_invoice","status":status,"error":error,"scores":scores,
                         "ms":(perf_counter()-started)*1000,"tokens":0,"cost":0.0,"trace":trace.entries,
                         "review":{"field_outcomes":observed,"finding_codes":validation,"stage_timings":stage}})
        metrics=aggregate(rows)
        timing=summarize(rows)
        record=dict(id=run_id,application=context.application,application_version=context.version,kind=mode,scenario=scenario,
                    status="complete",started=now,completed=utc(),benchmark=BENCHMARK,benchmark_version="v1",
                    benchmark_sha256=adapter.digest,expected=len(examples),evaluated=len(rows),task="invoice",
                    model="local Tesseract and deterministic layout",config=context.config,metrics=metrics,
                    preparation=prep.entries if mode=="new" else [],execution=timing,baseline=None)
        record["gates"]=inspect_gates("invoice",metrics,len(examples),len(rows),"complete",rules=RULES)
        store.import_run(record,rows)
        assert len(store.rows(run_id))==len(rows)
        return record

    actual=[Example(id=f"private-{index}",inputs={"local_id":row["id"]},expected={"fields":row["reference"]},
                    category="invoice",partition="heldout",answerable=True,provenance=BENCHMARK)
            for index,row in enumerate(candidates)]
    control=Example(id="fixture",inputs={},expected={"fields":{"total":"12.30"}},category="fault_fixture",
                    partition="fixture",answerable=True,provenance="controlled synthetic test")
    real=record("new","none",actual)
    controls=[]
    for scenario,target in (("missing_total","required_total_present"),("incorrect_total","total_correct_when_labelled"),
                            ("malformed_output","schema_validity")):
        simulated=record("fault_injection",scenario,[control])
        failed=[item["metric"] for item in simulated["gates"] if not item["passed"]]
        if target not in failed:
            raise AssertionError("expected_gate_did_not_fail")
        controls.append({"scenario":scenario,"mode":"controlled_fault_injection","failed_gates":failed})
    evidence={"benchmark":BENCHMARK,"manifest_sha256":adapter.digest,"mode":"actual_ocr_execution","cases":len(actual),
              "metrics":real["metrics"],"execution":real["execution"],"gates":real["gates"],"controls":controls}
    Path("reports/integration.json").write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf8")
    print(json.dumps({"cases":len(actual),"controls":len(controls),"stored_runs":len(store.list())}))
    return evidence


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--platform",required=True,type=Path)
    parser.add_argument("--root",type=Path,default=Path(".private"))
    parser.add_argument("--store",type=Path,default=Path(".private/platform.sqlite3"))
    parser.add_argument("--limit",type=int,default=8)
    args=parser.parse_args()
    run(args.root,args.platform,args.store,args.limit)
