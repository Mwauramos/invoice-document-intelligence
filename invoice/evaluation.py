"""Benchmark the real OCR/extraction pipeline without exporting invoice contents."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from subprocess import TimeoutExpired
from time import perf_counter
from zipfile import ZipFile

from .dataset import BENCHMARK,REFERENCE,load
from .extract import process
from .ingest import inspect
from .ocr import OCR
from .validate import findings

DEVELOPMENT_CONFIGS = [
    {"method":"baseline","profile":"gray","psm":6},
    {"method":"layout","profile":"gray","psm":6},
    {"method":"layout","profile":"contrast","psm":11},
    {"method":"layout","profile":"threshold","psm":6},
]


def normal(field,value):
    if field=="reference":
        return "".join(c for c in value.upper() if c.isalnum())
    if field in {"total","tax"}:
        return Decimal(value)
    return value


def score(reference, actual):
    fields={}
    for key in REFERENCE:
        expected = normal(key,reference[key]) if key in reference else None
        observed = normal(key,actual[key]) if key in actual else None
        if expected is None:
            fields[key]="unlabelled_predicted" if observed is not None else "unlabelled_empty"
        elif observed is None:
            fields[key]="missing"
        else:
            fields[key]="correct" if observed==expected else "wrong"
    return fields


def run_case(row,raw,config):
    started=perf_counter()
    try:
        if sha256(raw).hexdigest()!=row["sha256"]:
            raise ValueError("dataset_document_hash_mismatch")
        doc=inspect(raw)
        prediction=process(raw,doc,OCR(),**config)
        actual={k:v.value for k,v in prediction.fields.items()}
        status="ok"
        validation=findings(prediction)
        errors=dict(Counter(f.code for f in validation))
        confidence=[v.confidence for v in prediction.fields.values() if v.confidence is not None]
        kind=actual.get("document_type","unclassified")
        timing=prediction.timings
        engine_confidence=median(confidence) if confidence else None
    except (RuntimeError, OSError, ValueError, TimeoutExpired, InvalidOperation) as exc:
        actual={}
        status="timeout" if isinstance(exc,TimeoutExpired) else "error"
        errors={"processing_"+type(exc).__name__:1}
        kind="unclassified"
        timing={}
        engine_confidence=None
    return {"status":status,"type_ocr_inferred":kind,"quality":row["quality"],"group":row["layout_group"],
            "scores":score(row["reference"],actual),"findings":errors,"review":bool(errors),
            "ms":(perf_counter()-started)*1000,"timing":timing,"evidence_confidence":engine_confidence}


from decimal import InvalidOperation


def ratio(num,den):
    return {"numerator":num,"denominator":den,"value":num/den if den else None}


def summarize(rows,buckets=True):
    n=len(rows)
    metrics={}
    totals=Counter()
    for name in REFERENCE:
        items=Counter(row["scores"][name] for row in rows)
        totals.update(items)
        labelled=items["correct"]+items["wrong"]+items["missing"]
        predictions=items["correct"]+items["wrong"]
        correct=items["correct"]
        metrics[name]={"counts":dict(items),"exact":ratio(correct,labelled),
                       "precision_labelled":ratio(correct,predictions),"recall":ratio(correct,labelled),
                       "f1_labelled":ratio(2*correct,predictions+labelled)}
    expected=lambda row: [v for v in row["scores"].values() if v in {"correct","wrong","missing"}]
    case_eligible=[row for row in rows if expected(row)]
    correct,wrong,missing=(totals[k] for k in ("correct","wrong","missing"))
    latency=sorted(row["ms"] for row in rows)
    findings_counts=Counter()
    for row in rows:
        findings_counts.update(row["findings"])
    result={"documents":n,"field_metrics":metrics,"micro_exact":ratio(correct,correct+wrong+missing),
            "precision_labelled":ratio(correct,correct+wrong),"f1_labelled":ratio(2*correct,2*correct+2*wrong+missing),
            "complete":ratio(sum(all(result=="correct" for result in expected(row)) for row in case_eligible),len(case_eligible)),
            "review_required":ratio(sum(row["review"] for row in rows),n),
            "failed":ratio(sum(row["status"]!="ok" for row in rows),n),"findings":dict(findings_counts),
            "latency_ms":{"median":median(latency) if latency else None,
                          "p95":latency[max(0,(95*len(latency)+99)//100-1)] if latency else None},
            "field_evidence_confidence_median":median(confidence) if (confidence:=[row["evidence_confidence"] for row in rows if row["evidence_confidence"] is not None]) else None}
    if buckets:
        for axis in ("type_ocr_inferred","quality","group"):
            grouped=defaultdict(list)
            for row in rows:
                grouped[row[axis]].append(row)
            safe=[cohort for cohort in grouped.values() if len(cohort)>=5]
            # Private layout identifiers never enter the release report.
            if axis=="group":
                result["group_sizes_reported"]=sorted(map(len,safe),reverse=True)
                result["group_accuracy_by_size"]=[{"documents":len(cohort),"micro_exact":summarize(cohort,False)["micro_exact"]}
                                                  for cohort in sorted(safe,key=len,reverse=True)]
            else:
                result["by_"+axis]={key:summarize(cohort,False) for key,cohort in grouped.items() if len(cohort)>=5}
                result[axis+"_counts"]={key:len(cohort) for key,cohort in grouped.items()}
    return result


def run(root,rows,config,workers=3):
    with ZipFile(root/"1_Images.zip") as images, ThreadPoolExecutor(max_workers=workers) as pool:
        jobs=[pool.submit(run_case,row,images.read(row["member"]),config) for row in rows]
        return [job.result() for job in jobs]


def evaluate(root,partition,limit,output):
    digest,manifest=load(root)
    rows=[row for row in manifest if row["partition"]==partition and row["reference"] and not row["excluded_duplicate"]]
    rows.sort(key=lambda row:sha256(("eval-v1:"+row["id"]).encode()).hexdigest())
    if limit:
        rows=rows[:limit]
    if not rows:
        raise ValueError("empty_partition")
    lock=Path("reports/frozen-config.json")
    if partition=="development":
        configs=DEVELOPMENT_CONFIGS
    else:
        selected=json.loads(lock.read_text())
        if selected["manifest_sha256"]!=digest:
            raise ValueError("configuration_manifest_mismatch")
        configs=[DEVELOPMENT_CONFIGS[0],selected["selected"]]
    out=[]
    for config in configs:
        execution=run(root,rows,config)
        result=summarize(execution)
        out.append({"configuration":config,"results":result})
        print(partition,config,result["micro_exact"],flush=True)
    record={"benchmark":BENCHMARK,"manifest_sha256":digest,"partition":partition,"sample_limit":limit,
            "cases":len(rows),"mode":"actual_ocr_execution","runs":out}
    output.write_text(json.dumps(record,indent=2)+"\n",encoding="utf8")
    if partition=="development":
        preferred=max(out[1:],key=lambda run:run["results"]["f1_labelled"]["value"] or 0)
        lock.write_text(json.dumps({"manifest_sha256":digest,"selected":preferred["configuration"],
                                   "selection_metric":"development label-available micro F1","sample":len(rows)},indent=2)+"\n")
    return record


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("partition",choices=("development","heldout"))
    cli.add_argument("--limit",type=int)
    cli.add_argument("--root",type=Path,default=Path(".private"))
    args=cli.parse_args()
    evaluate(args.root,args.partition,args.limit,Path("reports")/(args.partition+".json"))
