from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from threading import RLock

from .ingest import inspect, store_blob
from .schema import Evidence,Finding,Prediction
from .validate import findings,safe_review_value


class Conflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA="""
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, format TEXT NOT NULL, pages INTEGER NOT NULL,
    width INTEGER NOT NULL, height INTEGER NOT NULL, state TEXT NOT NULL, created TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0, active_run INTEGER, updated TEXT NOT NULL,
    FOREIGN KEY(active_run) REFERENCES extraction_runs(id)
);
CREATE TABLE IF NOT EXISTS extraction_runs (
    id INTEGER PRIMARY KEY, document TEXT NOT NULL REFERENCES documents(id), started TEXT NOT NULL,
    finished TEXT, status TEXT NOT NULL, error TEXT, metadata TEXT
);
CREATE TABLE IF NOT EXISTS header_fields (
    run INTEGER REFERENCES extraction_runs(id) ON DELETE CASCADE, field TEXT NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(run,field)
);
CREATE TABLE IF NOT EXISTS line_items (
    run INTEGER REFERENCES extraction_runs(id) ON DELETE CASCADE, position INTEGER NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(run,position)
);
CREATE TABLE IF NOT EXISTS validation_findings (
    run INTEGER REFERENCES extraction_runs(id) ON DELETE CASCADE, revision INTEGER NOT NULL, position INTEGER NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(run,revision,position)
);
CREATE TABLE IF NOT EXISTS corrections (
    document TEXT REFERENCES documents(id), revision INTEGER NOT NULL, run INTEGER REFERENCES extraction_runs(id),
    payload TEXT NOT NULL, PRIMARY KEY(document,revision)
);
CREATE TABLE IF NOT EXISTS review_events (
    document TEXT REFERENCES documents(id), revision INTEGER NOT NULL, time TEXT NOT NULL,
    reason TEXT NOT NULL, fields TEXT NOT NULL, final INTEGER NOT NULL, PRIMARY KEY(document,revision)
);
CREATE TABLE IF NOT EXISTS duplicate_references (
    document TEXT PRIMARY KEY REFERENCES documents(id), vendor TEXT NOT NULL, reference TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reference_scope ON duplicate_references(vendor,reference);
CREATE TABLE IF NOT EXISTS evaluation_results (
    id TEXT PRIMARY KEY, payload TEXT NOT NULL, created TEXT NOT NULL
);
"""


class Store:
    def __init__(self,root:Path):
        self.root=root
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.path=root/"invoices.sqlite3"
        self.intake_lock=RLock()
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def db(self):
        connection=sqlite3.connect(self.path,timeout=10)
        connection.row_factory=sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def register(self,raw):
        document=inspect(raw)
        with self.intake_lock, self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT id FROM documents WHERE digest=?",(document.digest,)).fetchone()
            if row:
                return {"id":row["id"],"duplicate":True}
            store_blob(self.root/"files",document,raw)
            timestamp=now()
            db.execute("""INSERT INTO documents(id,digest,format,pages,width,height,state,created,updated)
                       VALUES(?,?,?,?,?,?,'awaiting_processing',?,?)""",
                       (document.id,document.digest,document.format,document.pages,document.width,document.height,timestamp,timestamp))
        return {"id":document.id,"duplicate":False}

    def queue(self,identifier,retry=False):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            doc=self._get(db,identifier)
            if retry and doc["state"]=="processing_failed":
                db.execute("UPDATE documents SET state='awaiting_processing',updated=? WHERE id=?",(now(),identifier))
                return True
            return doc["state"]=="awaiting_processing"

    def recover(self):
        with self.db() as db:
            db.execute("""UPDATE extraction_runs SET status='failed',error='interrupted',finished=?
                          WHERE status='processing'""",(now(),))
            db.execute("""UPDATE documents SET state='awaiting_processing',updated=?
                          WHERE state='processing'""",(now(),))

    def pending(self):
        with self.db() as db:
            return [row[0] for row in db.execute("SELECT id FROM documents WHERE state='awaiting_processing' ORDER BY created,id")]

    def list(self,limit=100):
        with self.db() as db:
            return [dict(row) for row in db.execute("""SELECT id,format,pages,state,revision,created,updated
                         FROM documents ORDER BY created DESC,id LIMIT ?""",(limit,))]

    def duplicate_summary(self):
        with self.db() as db:
            rows=db.execute("""SELECT d.id, d.state FROM documents d JOIN duplicate_references a ON d.id=a.document
                         WHERE EXISTS(SELECT 1 FROM duplicate_references b WHERE a.vendor=b.vendor
                         AND a.reference=b.reference AND a.document<>b.document) ORDER BY d.id""")
            return [dict(row) for row in rows]

    def counts(self):
        with self.db() as db:
            return dict(db.execute("SELECT state,COUNT(*) FROM documents GROUP BY state"))

    @staticmethod
    def _get(db,identifier):
        row=db.execute("SELECT * FROM documents WHERE id=?",(identifier,)).fetchone()
        if not row:
            raise KeyError(identifier)
        return row

    def claim(self,identifier):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=self._get(db,identifier)
            if row["state"]!="awaiting_processing":
                return None
            created=db.execute("INSERT INTO extraction_runs(document,started,status) VALUES(?,?,'processing')",(identifier,now()))
            db.execute("UPDATE documents SET state='processing',active_run=?,updated=? WHERE id=?",
                       (created.lastrowid,now(),identifier))
            return created.lastrowid,dict(row)

    def _findings(self,db,document,run,revision,prediction):
        ref=prediction.fields.get("reference")
        vendor=prediction.fields.get("vendor")
        db.execute("DELETE FROM duplicate_references WHERE document=?",(document,))
        repeated=False
        if ref and vendor:
            normalized="".join(c for c in ref.value.upper() if c.isalnum())
            repeated=db.execute("SELECT 1 FROM duplicate_references WHERE vendor=? AND reference=? AND document<>?",
                                (vendor.value,normalized,document)).fetchone() is not None
            db.execute("INSERT INTO duplicate_references VALUES (?,?,?)",(document,vendor.value,normalized))
        results=findings(prediction,repeated_reference=repeated)
        if len(prediction.observed_currencies)>1:
            results.append(Finding(code="multiple_currencies",severity="unresolved",field="currency",
                                   message="Multiple currency markers found. Confirm the invoice currency."))
        for key in ("date","total","reference"):
            hit=prediction.fields.get(key)
            if hit and hit.confidence is not None and hit.confidence<65:
                results.append(Finding(code="low_ocr_confidence",severity="warning",field=key,
                                       message="Review the field against its source evidence."))
        db.executemany("INSERT INTO validation_findings VALUES(?,?,?,?)",
                       [(run,revision,i,result.model_dump_json()) for i,result in enumerate(results)])
        return results

    def complete(self,identifier,run,prediction):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            doc=self._get(db,identifier)
            if doc["active_run"]!=run or doc["state"]!="processing":
                raise Conflict("processing_state_changed")
            db.executemany("INSERT INTO header_fields VALUES(?,?,?)",
                           [(run,key,value.model_dump_json()) for key,value in prediction.fields.items()])
            db.executemany("INSERT INTO line_items VALUES(?,?,?)",
                           [(run,i,item.model_dump_json()) for i,item in enumerate(prediction.items)])
            metadata=prediction.model_dump(exclude={"fields","items"},mode="json")
            results=self._findings(db,identifier,run,doc["revision"],prediction)
            db.execute("UPDATE extraction_runs SET finished=?,status='complete',metadata=? WHERE id=?",(now(),json.dumps(metadata),run))
            db.execute("UPDATE documents SET state=?,updated=? WHERE id=?",
                       ("review_required" if results else "extraction_complete",now(),identifier))

    def fail(self,identifier,run,code):
        with self.db() as db:
            db.execute("UPDATE extraction_runs SET finished=?,status='failed',error=? WHERE id=?",(now(),code,run))
            db.execute("""UPDATE documents SET state='processing_failed',updated=?
                          WHERE id=? AND active_run=?""",(now(),identifier,run))

    def _predictions(self,db,doc):
        run=doc["active_run"]
        record=db.execute("SELECT * FROM extraction_runs WHERE id=?",(run,)).fetchone()
        if record is None or record["status"]!="complete":
            return None,None
        original=Prediction.model_validate({
            **json.loads(record["metadata"]),
            "fields":{row[0]:json.loads(row[1]) for row in db.execute("SELECT field,payload FROM header_fields WHERE run=?",(run,))},
            "items":[json.loads(row[0]) for row in db.execute("SELECT payload FROM line_items WHERE run=? ORDER BY position",(run,))],
        })
        corrected=db.execute("SELECT payload FROM corrections WHERE document=? AND revision=? AND run=?",
                             (doc["id"],doc["revision"],run)).fetchone()
        return original,Prediction.model_validate_json(corrected[0]) if corrected else original.model_copy(deep=True)

    def detail(self,identifier):
        with self.db() as db:
            doc=self._get(db,identifier)
            original,effective=self._predictions(db,doc)
            audit=[dict(row) for row in db.execute(
                "SELECT revision,time,reason,fields,final FROM review_events WHERE document=? ORDER BY revision",(identifier,))]
            for row in audit:
                row["fields"]=json.loads(row["fields"])
                row["decision"]="rejected" if "review_rejected" in row["fields"] else "approved" if row["final"] else "corrected"
            notes=[json.loads(row[0]) for row in db.execute(
                "SELECT payload FROM validation_findings WHERE run=? AND revision=? ORDER BY position",(doc["active_run"],doc["revision"]))]
            result={key:doc[key] for key in ("id","format","pages","width","height","state","revision","created","updated")}
            failure=db.execute("SELECT error FROM extraction_runs WHERE id=?",(doc["active_run"],)).fetchone()
            result.update(original=original,effective=effective,findings=notes,audit=audit,error=failure[0] if failure else None)
            return result

    def review(self,identifier,correction):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            doc=self._get(db,identifier)
            if correction.revision!=doc["revision"]:
                raise Conflict("stale_revision")
            original,current=self._predictions(db,doc)
            if current is None:
                raise Conflict("extraction_not_available")
            changes=[]
            for key,value in correction.fields.items():
                previous=current.fields.get(key)
                parsed=safe_review_value(key,value) if value is not None and value.strip() else None
                if (previous.value if previous else None)==parsed:
                    continue
                changes.append(key)
                if parsed is None:
                    current.fields.pop(key,None)
                else:
                    current.fields[key]=Evidence(value=parsed,region=previous.region if previous else None)
            if correction.items is not None and correction.items!=current.items:
                if any(region.page>doc["pages"] for item in correction.items for region in item.regions.values()):
                    raise ValueError("invalid_source_page")
                if any(item.description and ("@" in item.description or "iban" in item.description.casefold()) for item in correction.items):
                    raise ValueError("private_line_item_value")
                current.items=correction.items
                changes.append("line_items")
            if correction.tax_basis is not None:
                basis=correction.tax_basis if correction.tax_basis!="unknown" else None
                if basis!=current.tax_basis:
                    current.tax_basis=basis
                    changes.append("tax_basis")
            if correction.reject and correction.finalize:
                raise Conflict("ambiguous_review_decision")
            if correction.reject:
                changes.append("review_rejected")
            if not changes and (not correction.finalize or doc["state"]=="reviewed_for_export"):
                return doc["revision"]
            revision=doc["revision"]+1
            results=self._findings(db,identifier,doc["active_run"],revision,current)
            if correction.finalize and any(result.severity in {"missing","inconsistent"} for result in results):
                raise Conflict("resolve_required_fields_before_export")
            db.execute("INSERT INTO corrections VALUES(?,?,?,?)",(identifier,revision,doc["active_run"],current.model_dump_json()))
            db.execute("INSERT INTO review_events VALUES(?,?,?,?,?,?)",(identifier,revision,now(),correction.reason,json.dumps(changes),int(correction.finalize)))
            db.execute("UPDATE documents SET state=?,revision=?,updated=? WHERE id=?",
                       ("review_rejected" if correction.reject else "reviewed_for_export" if correction.finalize else "extraction_corrected",revision,now(),identifier))
            return revision

    def add_evaluation(self,identifier,payload):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO evaluation_results VALUES (?,?,?)",(identifier,json.dumps(payload),now()))

    def evaluations(self):
        with self.db() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM evaluation_results ORDER BY created DESC")]
