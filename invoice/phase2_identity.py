"""Measure additional annotated identity fields without exporting their values."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path,PurePosixPath
from secrets import token_bytes
from zipfile import ZipFile

from .dataset import load
from .ingest import inspect
from .phase2_eval import INPUT,partitions
from .phase2_extract import identity_text,identity_token,valid_nif
from .phase2_ocr import execute

LABELS={"vendor":"nif_seller","buyer_token":"nif_buyer","supplier_name_token":"company","seller_address_token":"address"}


def main():
    key=token_bytes(32)
    _,rows=load(INPUT)
    rows=partitions(rows)["validation"]
    config=json.loads(Path("reports/phase2-freeze.json").read_text())["config"]
    counts={k:Counter() for k in LABELS}
    with ZipFile(INPUT/"1_Images.zip") as images, ZipFile(INPUT/"2_Annotations_Json.zip") as labels:
        names={PurePosixPath(path).stem:path for path in labels.namelist() if path.endswith(".txt")}
        for row in rows:
            caption=json.loads(labels.read(names[PurePosixPath(row["member"]).stem]).decode("utf-8-sig"))
            data=images.read(row["member"])
            assert sha256(data).hexdigest()==row["sha256"]
            try:
                prediction,_=execute(data,inspect(data),secret=key,**config)
            except (ValueError,RuntimeError,OSError):
                prediction=None
            for field,name in LABELS.items():
                raw=(caption.get(name) or "").strip()
                if field in {"vendor","buyer_token"}:
                    value=raw if valid_nif(raw) else None
                else:
                    value=identity_text(raw) if raw and raw.casefold() not in {"nan","none","null","n/a","-","?"} else None
                actual=prediction.fields.get(field) if prediction else None
                if not value:
                    counts[field]["unavailable_reference"]+=1
                elif not actual:
                    counts[field]["missing"]+=1
                elif identity_token(key,value)==actual.value:
                    counts[field]["correct"]+=1
                else:
                    counts[field]["wrong"]+=1
    report={"mode":"actual_local_ocr","partition":"phase2-validation","cases":len(rows),"counts":counts,
            "privacy":"Only outcome counts are serialized. Identity strings and per-run tokens are never written."}
    Path("reports/phase2-identity.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(counts)


if __name__=="__main__":
    main()

