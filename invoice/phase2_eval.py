"""Phase 2 paired comparison. Keeps trace text and references in memory."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import sys
from time import perf_counter
from zipfile import ZipFile

from .dataset import load
from .evaluation import normal, ratio, score, summarize
from .extract import amount, process
from .ingest import inspect
from .ocr import OCR, read_document
from .phase2_extract import NUMBER, portuguese_date
from .phase2_ocr import execute
from .validate import findings

CONFIGS={
    "phase1_baseline":{"legacy":"baseline","profile":"gray","psm":6},
    "phase1_layout":{"legacy":"layout","profile":"threshold","psm":6},
    "contrast_layout":{"profile":"contrast","target":2400,"orient":True,"deskew":False,"psm":6},
    "adaptive_deskew":{"profile":"adaptive","target":2400,"orient":True,"deskew":True,"psm":6},
}
REPORT=Path("reports")
INPUT=Path("/corpus")


def partitions(rows):
    eligible=[r for r in rows if r["reference"] and not r["excluded_duplicate"]]
    old_development=sorted((r for r in eligible if r["partition"]=="development"),
                           key=lambda r:sha256(("eval-v1:"+r["id"]).encode()).hexdigest())
    untouched=sorted((r for r in eligible if r["partition"]=="train"),
                      key=lambda r:sha256(("phase2-final-v1:"+r["id"]).encode()).hexdigest())
    return {"development":old_development[:12],"validation":old_development[36:48],
            "final":untouched[:24],"prior_test":[r for r in eligible if r["partition"]=="heldout"]}


def row_result(row,raw,name):
    config=CONFIGS[name]
    started=perf_counter()
    actual={}
    tokens=[]
    status="ok"
    flags={}
    categories=Counter()
    timings={}
    steps=[]
    try:
        if sha256(raw).hexdigest()!=row["sha256"]:
            raise ValueError("image_digest_mismatch")
        doc=inspect(raw)
        if legacy:=config.get("legacy"):
            pred=process(raw,doc,OCR(),method=legacy,profile=config["profile"],psm=config["psm"])
            if name=="phase1_layout":
                tokens=read_document(raw,doc.format,OCR(),config["profile"],config["psm"])[0]
        else:
            pred,tokens=execute(raw,doc,**config)
        actual={k:v.value for k,v in pred.fields.items()}
        notes=findings(pred)
        flags=dict(Counter(note.code+":"+note.field for note in notes))
        timings=pred.timings
        steps=pred.modes
    except Exception as exc:
        status="error"
        flags={"processing_"+type(exc).__name__:1}
    normalized=score(row["reference"],actual)
    text=[line.text for line in tokens]
    if name!="phase1_baseline":
        amounts={x for line in text for value in NUMBER.findall(line) if (x:=amount(value)) is not None}
        dates={value for line in text if (value:=portuguese_date(line))}
        folded=[normal("reference",line) for line in text]
        for key,state in normalized.items():
            if state not in {"wrong","missing"}:
                continue
            expected=normal(key,row["reference"][key])
            if key=="date":
                present=expected in dates
            elif key=="reference":
                present=any(expected in line for line in folded)
            else:
                present=expected in amounts
            category="candidate_missing_or_localization" if present and state=="missing" else (
                     "candidate_ranking" if present else "reference_value_not_recovered_by_ocr_or_unreadable")
            categories[f"{key}:{category}"]+=1
    return dict(scores=normalized,raw_equal={k:actual.get(k)==v for k,v in row["reference"].items()},
                status=status,findings=flags,type_ocr_inferred=actual.get("document_type","unclassified"),
                quality=row["quality"],group=row["layout_group"],review=bool(flags),
                evidence_confidence=None,ms=(perf_counter()-started)*1000,timings=timings,steps=steps,diagnostic=categories)


def run(rows,name):
    with ZipFile(INPUT/"1_Images.zip") as archive,ThreadPoolExecutor(max_workers=4) as workers:
        jobs=[workers.submit(row_result,r,archive.read(r["member"]),name) for r in rows]
        results=[job.result() for job in jobs]
    summary=summarize(results)
    unordered=Counter()
    for item in results:
        unordered.update(item["diagnostic"])
    raw=[ok for row in results for ok in row["raw_equal"].values()]
    accepted=[r for r in results if r["status"]=="ok" and not r["review"]]
    summary.update(diagnostic=dict(unordered),canonical_string_exact=ratio(sum(raw),len(raw)),
                   auto_accept=ratio(len(accepted),len(results)),
                   incorrect_auto_accept=ratio(sum(any(s in {"missing","wrong"} for s in r["scores"].values()) for r in accepted),len(accepted)),
                   transforms=dict(Counter(step for result in results for step in result["steps"])),
                   stage_median_ms={key:sorted(values)[len(values)//2] for key in ("ocr_ms","extract_ms")
                                    if (values:=[result["timings"][key] for result in results if key in result["timings"]])},
                   throughput_latency_note="Wall time includes diagnostic OCR for phase1_layout; stage timings exclude it")
    return summary


def freeze_digest(rows):
    return sha256("\n".join(x["sha256"] for x in rows).encode()).hexdigest()


def main(stage):
    lock,manifest=load(INPUT)
    split=partitions(manifest)
    freeze=REPORT/"phase2-freeze.json"
    if stage=="development":
        names=list(CONFIGS)
    elif stage=="prior_test":
        names=["phase1_layout"]
    else:
        selection=json.loads(freeze.read_text())
        assert selection["manifest_sha256"]==lock and selection["final_sample_sha256"]==freeze_digest(split["final"])
        names=["phase1_baseline","phase1_layout",selection["selected"]] if stage=="final" else ["phase1_layout",selection["selected"]]
    results={}
    for name in names:
        results[name]=run(split[stage],name)
        print(stage,name,results[name]["micro_exact"],flush=True)
    record={"stage":stage,"mode":"actual_local_ocr","cases":len(split[stage]),"source_manifest_sha256":lock,
            "sample_sha256":freeze_digest(split[stage]),"results":results,
            "resource":{"python":platform.python_version(),"platform":platform.system(),"workers":4,"ocr_threads_per_worker":1}}
    (REPORT/f"phase2-{stage}.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf8")
    if stage=="development":
        best=max(("contrast_layout","adaptive_deskew"),key=lambda name:results[name]["micro_exact"]["value"])
        freeze.write_text(json.dumps({"manifest_sha256":lock,"final_sample_sha256":freeze_digest(split["final"]),
                                      "selected":best,"config":CONFIGS[best],"selection":"best normalized exact on development only",
                                      "untouched_final_pool_partition":"phase1 train","sample_policy":"24 earliest seeded SHA-256 ranks, no image quality exclusions"},
                                      indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main(sys.argv[1])
