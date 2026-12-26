"""Phase 3 preregistered local OCR benchmark. Only aggregates leave the case loop."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path,PurePosixPath
from secrets import token_bytes
from statistics import median
import sys
from time import perf_counter
from zipfile import ZipFile
import resource

from .dataset import load
from .evaluation import normal,ratio,score,summarize
from .extract import amount
from .ingest import inspect
from .phase2_eval import partitions,row_result
from .phase2_extract import NUMBER,portuguese_date,valid_nif,identity_token
from .phase3 import infer,transformer
from .validate import findings

INPUT=Path("/corpus")
OUT=Path("reports")
MODES=("latin","bundled","hybrid")
LEGACY=("phase1_baseline","phase1_layout","adaptive_deskew")


def order(seed,rows):
    return sorted(rows,key=lambda r:sha256((seed+":"+r["id"]).encode()).hexdigest())


def split(rows):
    old=partitions(rows)
    candidates=order("phase3-development-v1",old["prior_test"])
    chosen=[]
    groups=set()
    for item in candidates:
        if item["layout_group"] not in groups:
            chosen.append(item)
            groups.add(item["layout_group"])
    dev=chosen[:14]
    validation=order("phase3-validation-v1",[item for item in candidates if item["layout_group"] not in {r["layout_group"] for r in dev}])[:10]
    exposed={r["id"] for r in old["final"]}
    reserve=[r for r in rows if r["partition"]=="train" and not r["excluded_duplicate"] and r["reference"] and r["id"] not in exposed]
    return {"development":dev,"validation":validation,"final":order("phase3-final-v1",reserve)[:28]}


def lock(rows):
    return sha256("\n".join(row["sha256"] for row in rows).encode()).hexdigest()


def coverage(lines,expected):
    dates={v for line in lines if (v:=portuguese_date(line.text))}
    amounts={v for line in lines for val in NUMBER.findall(line.text) if (v:=amount(val)) is not None}
    references=[normal("reference",line.text) for line in lines]
    result={}
    for field,label in expected.items():
        value=normal(field,label)
        result[field]=(value in dates if field=="date" else any(value in v for v in references) if field=="reference" else value in amounts)
    return result


def run_case(row,raw,variant,engine,key,vendor):
    start=perf_counter()
    recovered={}
    actual={}
    stages={}
    transforms=[]
    warnings={}
    vendor_outcome="no_reference"
    status="ok"
    try:
        if sha256(raw).hexdigest()!=row["sha256"]:
            raise ValueError("corpus_digest_mismatch")
        doc=inspect(raw)
        pred,lines=infer(raw,doc,variant,engine,key)
        stages=pred.timings
        transforms=pred.modes
        actual={field:evidence.value for field,evidence in pred.fields.items()}
        note=findings(pred)
        warnings=dict(Counter(f"{item.code}:{item.field}" for item in note))
        recovered=coverage(lines,row["reference"])
        if vendor and valid_nif(vendor):
            vendor_outcome=("correct" if actual.get("vendor")==identity_token(key,vendor)
                            else "wrong" if actual.get("vendor") else "missing")
    except Exception as exc:
        status="error"
        warnings={"processing_"+type(exc).__name__:1}
        recovered={field:False for field in row["reference"]}
        vendor_outcome="missing" if vendor and valid_nif(vendor) else "no_reference"
    return dict(scores=score(row["reference"],actual),status=status,findings=warnings,review=bool(warnings),
                ms=(perf_counter()-start)*1000,type_ocr_inferred=actual.get("document_type","unclassified"),
                quality=row["quality"],group=row["layout_group"],evidence_confidence=None,
                recovered=recovered,stages=stages,vendor_outcome=vendor_outcome,transforms=transforms)


def run(rows,variant):
    cases=[]
    rss_before=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    key=token_bytes(32)
    with ZipFile(INPUT/"1_Images.zip") as images,ZipFile(INPUT/"2_Annotations_Json.zip") as labels:
        annotation={PurePosixPath(path).stem:path for path in labels.namelist() if path.endswith(".txt")}
        if variant in MODES:
            engine=transformer("bundled" if variant=="bundled" else "latin")
            for row in rows:
                vendor=json.loads(labels.read(annotation[PurePosixPath(row["member"]).stem]).decode("utf-8-sig")).get("nif_seller")
                cases.append(run_case(row,images.read(row["member"]),variant,engine,key,vendor))
        else:
            with ThreadPoolExecutor(max_workers=1) as pool:
                cases=list(pool.map(lambda row:row_result(row,images.read(row["member"]),variant),rows))
    result=summarize(cases)
    recovered=[item for row in cases for item in row.get("recovered",{}).values()]
    reachable=[row for row in cases if not row["review"] and row["status"]=="ok"]
    result.update(ocr_recovery=ratio(sum(recovered),len(recovered)),
                  ocr_recovery_by_field={key:ratio(sum(row.get("recovered",{}).get(key,False) for row in cases),
                                                  sum(key in row.get("recovered",{}) for row in cases)) for key in ("date","reference","total","tax")},
                  vendor_outcomes=dict(Counter(row.get("vendor_outcome","not_scored") for row in cases)),
                  eligible_before_human_approval=ratio(len(reachable),len(cases)),
                  incorrect_if_auto_accepted=ratio(sum(any(x in {"wrong","missing"} for x in row["scores"].values()) for row in reachable),len(reachable)),
                  memory_process_highwater_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  memory_highwater_before_kib=rss_before,
                  transforms=dict(Counter(x for row in cases for x in row.get("transforms",[]))),
                  stage_median_ms={k:median(v) for k in ("ocr_ms","extract_ms")
                                   if (v:=[row.get("stages",row.get("timings",{}))[k] for row in cases if k in row.get("stages",row.get("timings",{}))])})
    return result,cases


def main(stage):
    source,rows=load(INPUT)
    samples=split(rows)
    freeze=OUT/"phase3-freeze.json"
    if stage=="development":
        variants=["phase1_baseline",*MODES]
    else:
        selector=json.loads(freeze.read_text())
        assert source==selector["manifest"] and selector["final_sample_sha256"]==lock(samples["final"])
        assert selector["entry_point_sha256"]==sha256(Path("invoice/phase3.py").read_bytes()).hexdigest()
        variants=["phase1_layout",selector["selected"]] if stage=="validation" else [*LEGACY,selector["selected"]]
    output={"mode":"actual_local_execution","stage":stage,"source_manifest_sha256":source,"sample_sha256":lock(samples[stage]),
            "documents":len(samples[stage]),"layout_groups":len({r["layout_group"] for r in samples[stage]}),"results":{}}
    for variant in variants:
        result,_=run(samples[stage],variant)
        output["results"][variant]=result
        print(stage,variant,result["micro_exact"],result["ocr_recovery"],result["failed"],flush=True)
    (OUT/f"phase3-{stage}.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf8")
    if stage=="development":
        winner=max(MODES,key=lambda v:(output["results"][v]["micro_exact"]["value"],output["results"][v]["ocr_recovery"]["value"]))
        freeze.write_text(json.dumps({"manifest":source,"final_sample_sha256":lock(samples["final"]),"selected":winner,
                       "entry_point_sha256":sha256(Path("invoice/phase3.py").read_bytes()).hexdigest(),
                       "selection":"highest normalized field match on development; OCR recovery breaks ties",
                       "sample_policy":"14 distinct historical-test layout groups for development; 10 documents from other historical-test groups for validation; 28 unscored train documents excluding the 24 Phase 2 final examples"},indent=2)+"\n")


if __name__=="__main__":
    main(sys.argv[1])

