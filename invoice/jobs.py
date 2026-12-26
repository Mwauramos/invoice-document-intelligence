from hashlib import sha256
import os
from secrets import token_bytes
import json
from pathlib import Path
from subprocess import TimeoutExpired
from threading import Event, Thread

from .extract import process
from .ingest import Document
from .ocr import OCR
from .phase2_ocr import execute


class Worker:
    def __init__(self,store,engine=None):
        self.store=store
        self.engine=engine or OCR()
        self.signal=Event()
        self.stop=Event()
        self.thread=Thread(target=self.loop,daemon=True)
        self.config={"method":"layout","profile":"contrast","psm":11}
        lock=Path(__file__).resolve().parents[1]/"reports/frozen-config.json"
        selected=lock.with_name("phase2-freeze.json")
        self.phase2=None
        self.phase3=None
        self.pretrained=None
        advanced=lock.with_name("phase3-freeze.json")
        if os.getenv("INVOICE_EXTRACTION")=="phase3" and advanced.is_file():
            self.phase3=json.loads(advanced.read_text(encoding="utf8"))["selected"]
        if os.getenv("INVOICE_EXTRACTION","phase1")=="phase2" and selected.is_file():
            self.phase2=json.loads(selected.read_text(encoding="utf8"))["config"]
        if lock.is_file():
            self.config=json.loads(lock.read_text(encoding="utf8"))["selected"]

    def vendor_secret(self):
        path=self.store.root/"identity.key"
        try:
            with path.open("xb") as handle:
                handle.write(token_bytes(32))
        except FileExistsError:
            pass
        secret=path.read_bytes()
        if len(secret)!=32:
            raise ValueError("invalid_identity_key")
        return secret

    def start(self):
        self.store.recover()
        self.thread.start()

    def close(self):
        self.stop.set()
        self.signal.set()
        self.thread.join(timeout=2)

    def run(self,identifier):
        claimed=self.store.claim(identifier)
        if not claimed:
            return False
        run,row=claimed
        try:
            doc=Document(row["digest"],row["format"],row["pages"],row["width"],row["height"])
            path=self.store.root/"files"/f"{doc.digest}.{doc.format}"
            raw=path.read_bytes()
            if sha256(raw).hexdigest()!=doc.digest:
                raise ValueError("source_digest_mismatch")
            if self.phase3 and doc.format!="pdf":
                from .phase3 import infer,transformer
                if self.pretrained is None:
                    self.pretrained=transformer("bundled" if self.phase3=="bundled" else "latin")
                prediction,_=infer(raw,doc,self.phase3,self.pretrained,self.vendor_secret())
            elif self.phase2:
                prediction,_=execute(raw,doc,engine=self.engine,secret=self.vendor_secret(),**self.phase2)
            else:
                prediction=process(raw,doc,self.engine,**self.config)
            self.store.complete(identifier,run,prediction)
        except TimeoutExpired:
            self.store.fail(identifier,run,"ocr_timeout")
        except Exception as exc:
            self.store.fail(identifier,run,type(exc).__name__)
        return True

    def loop(self):
        while not self.stop.is_set():
            self.signal.clear()
            for key in self.store.pending():
                if self.stop.is_set():
                    return
                self.run(key)
            self.signal.wait(1)
