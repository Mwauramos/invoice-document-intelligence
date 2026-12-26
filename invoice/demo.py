"""Build a static replay using a generated fixture and release-safe aggregate reports."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .api import WEB,released_reports
from .fixtures import sample_bytes
from .jobs import Worker
from .storage import Store


def build(destination):
    destination.mkdir(parents=True,exist_ok=True)
    assets=destination/"assets"
    assets.mkdir(exist_ok=True)
    for name in ("app.js","style.css"):
        copyfile(WEB/name,assets/name)
    with TemporaryDirectory() as temp:
        store=Store(Path(temp))
        raw=sample_bytes()
        (assets/'synthetic-invoice.png').write_bytes(raw)
        file=store.register(raw)
        Worker(store).run(file["id"])
        detail=store.detail(file["id"])
        if not detail["effective"]:
            raise RuntimeError("fixture_ocr_failed")
        docs=store.list()
        alias="fixture-2026-01"
        detail["id"]=alias
        detail["created"]=detail["updated"]="2026-02-25T00:00:00Z"
        docs[0]["id"]=alias
        docs[0]["created"]=docs[0]["updated"]=detail["created"]
        payload={"health":{"mode":"read_only","status":"ok","version":"1.0"},
                 "documents":{"documents":docs,"counts":store.counts()},
                 f"documents/{alias}":detail,"evaluation":{"reports":released_reports()}}
        for name in ("effective","original"):
            detail[name]=detail[name].model_dump(mode="json")
    (destination/"fixture.json").write_text(json.dumps(payload,indent=2,allow_nan=False)+"\n",encoding="utf8")
    index=(WEB/"index.html").read_text(encoding="utf8").replace('<meta charset="utf-8">',
            '<meta charset="utf-8">\n  <meta name="static-replay" content="true">')
    (destination/"index.html").write_text(index,encoding="utf8")
    print("Static demonstration: 1 synthetic OCR fixture and",len(payload["evaluation"]["reports"]),"aggregate reports.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    build(parser.parse_args().output)
