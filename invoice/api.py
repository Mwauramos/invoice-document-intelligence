from contextlib import asynccontextmanager
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
from typing import Annotated,Literal
from urllib.parse import urlsplit

from fastapi import FastAPI,File,HTTPException,Query,UploadFile
from fastapi.responses import FileResponse,JSONResponse,Response
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .ingest import IntakeError,MAX_BYTES
from .jobs import Worker
from .schema import Correction,Model
from .storage import Conflict,Store

ROOT=Path(__file__).resolve().parents[1]
WEB=Path(__file__).resolve().parent/"web"
MAX_BATCH=12
MAX_REQUEST=2*MAX_BYTES+65536
EXPORT_FIELDS={"document_type","date","currency","subtotal","tax","discount","shipping","total"}


class Registration(Model):
    id: str
    duplicate: bool


class Batch(Model):
    ids: list[str] = Field(min_length=1,max_length=MAX_BATCH)
    retry: bool = False


class RequestBoundary:
    def __init__(self,app):
        self.app=app

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope["method"] not in {"POST","PUT","PATCH","DELETE"}:
            await self.app(scope,receive,send)
            return
        headers=dict(scope["headers"])
        origin=headers.get(b"origin")
        if origin and urlsplit(origin.decode("latin1")).netloc.lower().encode()!=headers.get(b"host",b"").lower():
            await JSONResponse({"detail":"cross_origin_write_denied"},403)(scope,receive,send)
            return
        length=headers.get(b"content-length",b"0")
        if not length.isdigit() or int(length)>MAX_REQUEST:
            await JSONResponse({"detail":"request_size_limit"},413)(scope,receive,send)
            return
        # Require a bounded Content-Length when streaming a multipart upload.
        path=scope["path"]
        if not int(length) and (path.endswith("/upload") or path.endswith("/register")):
            await JSONResponse({"detail":"content_length_required"},411)(scope,receive,send)
            return
        await self.app(scope,receive,send)


def released_reports():
    result=[]
    for filename in ("development.json","heldout.json","integration.json","dataset-profile.json","phase2-development.json","phase2-validation.json","phase2-final.json","phase2-platform.json","phase3-development.json","phase3-validation.json","phase3-final.json","phase3-cord.json","phase3-platform.json"):
        source=ROOT/"reports"/filename
        if source.is_file():
            result.append({"report":filename,"data":json.loads(source.read_text(encoding="utf8"))})
    return result


def export_payload(detail):
    data=detail["effective"]
    return {"document":detail["id"],"status":detail["state"],"revision":detail["revision"],
            "fields":{key:value.value for key,value in data.fields.items() if key in EXPORT_FIELDS},
            "items":[item.model_dump(mode="json",exclude={"description","regions"}) for item in data.items]}


def create_app(root=None,*,worker_enabled=True):
    replay=os.getenv("INVOICE_REPLAY","0")=="1"
    store=None if replay else Store(Path(root or os.getenv("INVOICE_DATA",".private/app")))
    worker=Worker(store) if store else None

    @asynccontextmanager
    async def lifespan(_):
        if worker and worker_enabled:
            worker.start()
        yield
        if worker and worker_enabled:
            worker.close()

    app=FastAPI(title="Invoice Document Intelligence & OCR Evaluation Platform",version="1.0",lifespan=lifespan,
                docs_url=None if replay else "/docs",openapi_url=None if replay else "/openapi.json")

    hosts=os.getenv("INVOICE_ALLOWED_HOSTS","localhost,127.0.0.1").split(",")
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=hosts)
    app.add_middleware(RequestBoundary)

    def active():
        if store is None:
            raise HTTPException(403,"read_only_replay")
        return store

    for exception,status in ((KeyError,404),(IntakeError,422),(Conflict,409),(ValueError,422)):
        def make_handler(code):
            async def handle(_request,exc):
                message="document_not_found" if isinstance(exc,KeyError) else str(exc)
                return JSONResponse({"detail":message},code)
            return handle
        app.add_exception_handler(exception,make_handler(status))

    @app.get("/",include_in_schema=False)
    def dashboard():
        return FileResponse(WEB/"index.html",headers={"Cache-Control":"no-store"})

    @app.get("/assets/{name}",include_in_schema=False)
    def assets(name:Literal["app.js","style.css"]):
        return FileResponse(WEB/name)

    @app.get("/api/health")
    def health():
        return {"status":"ok","mode":"read_only" if replay else "local","version":"1.0"}

    @app.get("/api/documents")
    def documents(limit:Annotated[int,Query(ge=1,le=500)]=100):
        return {"documents":store.list(limit) if store else [],"counts":store.counts() if store else {},"duplicates":store.duplicate_summary() if store else []}

    @app.post("/api/documents/register",response_model=Registration)
    async def register(file:UploadFile=File(...)):
        target=active()
        raw=await file.read(MAX_BYTES+1)
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(target.register,raw)

    @app.post("/api/documents/upload",response_model=list[Registration])
    async def upload(files:list[UploadFile]=File(...)):
        target=active()
        if not 1<=len(files)<=MAX_BATCH:
            raise HTTPException(422,"batch_size_limit")
        from starlette.concurrency import run_in_threadpool
        raw=[await file.read(MAX_BYTES+1) for file in files]
        # Validate the complete batch before registering valid entries.
        from .ingest import inspect
        for item in raw:
            await run_in_threadpool(inspect,item)
        result=[await run_in_threadpool(target.register,item) for item in raw]
        worker.signal.set()
        return result

    @app.post("/api/documents/process")
    def batch(batch:Batch):
        target=active()
        queued={}
        for identifier in dict.fromkeys(batch.ids):
            queued[identifier]=target.queue(identifier,batch.retry)
        worker.signal.set()
        return {"queued":queued}

    @app.get("/api/documents/{identifier}")
    def document(identifier:str):
        return active().detail(identifier)

    @app.get("/api/documents/{identifier}/validation")
    def validation(identifier:str):
        item=active().detail(identifier)
        return {"state":item["state"],"findings":item["findings"]}

    @app.post("/api/documents/{identifier}/review")
    def correct(identifier:str,correction:Correction):
        return {"revision":active().review(identifier,correction)}

    @app.get("/api/documents/{identifier}/export")
    def export(identifier:str,format:Literal["json","csv"]="json"):
        detail=active().detail(identifier)
        if detail["state"]!="reviewed_for_export":
            raise HTTPException(409,"extraction_review_required")
        data=export_payload(detail)
        extension=format
        if format=="json":
            body=json.dumps(data,indent=2)
            media="application/json"
        else:
            buffer=StringIO()
            writer=csv.writer(buffer)
            writer.writerow(("section","position","field","value"))
            writer.writerows(("header","",key,value) for key,value in sorted(data["fields"].items()))
            for i,item in enumerate(data["items"],1):
                writer.writerows(("line_item",i,key,value) for key,value in item.items() if value is not None)
            body="\ufeff"+buffer.getvalue()
            media="text/csv"
        return Response(body,media_type=media,headers={"Content-Disposition":f'attachment; filename="reviewed-{identifier}.{extension}"',
                                               "Cache-Control":"no-store"})

    @app.get("/api/evaluation")
    def evaluate():
        return {"reports":released_reports()+(store.evaluations() if store else [])}

    return app
