"""Independent parsing check against the publisher annotations without OCR."""
from collections import Counter
from datetime import datetime
from decimal import Decimal,InvalidOperation
import json
from pathlib import Path,PurePosixPath
import re
from zipfile import ZipFile

from .dataset import REFERENCE,load,verify


def independent_date(value):
    for pattern in ("%Y-%m-%d","%d-%m-%Y","%d-%m-%y"):
        match=re.search(r"(?<!\d)(?:\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2}|\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4})(?!\d)",value)
        if match:
            try:
                return datetime.strptime(re.sub(r"[/\.]","-",match.group()),pattern).date().isoformat()
            except ValueError:
                continue
    return None


def independent_money(value):
    cleaned=re.sub(r"(?i)EUR|USD|GBP|[€£$\s]","",value.strip()).replace("−","-")
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned="-"+cleaned[1:-1]
    for pattern in (r"-?\d{1,12}",r"-?[0-9]{1,12}[.,][0-9]{1,2}",r"-?\d{1,3}(?:\.\d{3})+,\d{2}",r"-?\d{1,3}(?:,\d{3})+\.\d{2}"):
        if re.fullmatch(pattern,cleaned):
            if "." in cleaned and "," in cleaned:
                grouping="." if cleaned.rfind(",")>cleaned.rfind(".") else ","
                cleaned=cleaned.replace(grouping,"")
            try:
                return Decimal(cleaned.replace(",","."))
            except InvalidOperation:
                return None
    return None


def check(root):
    verify(root)
    _,rows=load(root)
    observed={key:Counter() for key in REFERENCE}
    index={PurePosixPath(row["member"]).stem:row for row in rows}
    with ZipFile(root/"2_Annotations_Json.zip") as corpus:
        for name in corpus.namelist():
            if not name.endswith(".txt"):
                continue
            annotations=json.loads(corpus.read(name).decode("utf-8-sig"))
            key=PurePosixPath(name).stem
            expected=index[key]["reference"]
            for field,origin in REFERENCE.items():
                raw=(annotations.get(origin) or "").strip()
                if field=="date":
                    second=independent_date(raw)
                elif field in {"total","tax"}:
                    second=independent_money(raw)
                else:
                    second=None if raw.casefold() in {"","nan","null","none","n/a","-","?"} else raw
                first=expected.get(field)
                if first is not None and field in {"total","tax"}:
                    first=Decimal(first)
                state="agreement" if first==second and first is not None else "both_unavailable" if first==second else "parser_disagreement"
                observed[field][state]+=1
    return {"mode":"independent_programmatic_reference_check","human_review":False,"records":len(rows),
            "field_counts":{field:dict(outcomes) for field,outcomes in observed.items()}}


if __name__=="__main__":
    report=check(Path(".private"))
    Path("reports/reference-check.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(json.dumps(report))
