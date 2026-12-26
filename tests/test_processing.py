from decimal import Decimal
from io import BytesIO
from pathlib import Path
import os
import shutil

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
import pytest

from invoice.api import create_app
from invoice.evaluation import score,summarize
from invoice.extract import amount,date_value,headers
from invoice.fixtures import sample_bytes,sample_image
from invoice.ingest import IntakeError,inspect
from invoice.jobs import Worker
from invoice.ocr import Line,Word,parse_tsv,read_document
from invoice.schema import Correction,Evidence,Item,Prediction,Region
from invoice.storage import Conflict,Store
from invoice.validate import findings

SAMPLE_PREDICTION=Prediction(pages=1,fields={
    key:Evidence(value=value) for key,value in {
        "date":"2026-02-25","reference":"FT 2026/42","currency":"EUR","subtotal":"25.00","tax":"5.75","total":"30.75"
    }.items()},
    items=[Item(description="Desk tray",quantity=2,unit_price=10,total=20),
           Item(description="Lid",quantity=1,unit_price=5,total=5)])


@pytest.mark.parametrize("fmt,expected",[("PNG","png"),("JPEG","jpg"),("TIFF","tiff")])
def test_formats(fmt,expected):
    doc=inspect(sample_bytes(fmt))
    assert doc.format==expected and doc.pages==1 and doc.width==1024


def test_invalid_and_multipage_limits():
    with pytest.raises(IntakeError):
        inspect(b"not an invoice")
    image=Image.new("RGB",(24,32),"white")
    output=BytesIO()
    image.save(output,"TIFF",save_all=True,append_images=[image.copy()])
    assert inspect(output.getvalue()).pages==2
    output=BytesIO()
    image.save(output,"TIFF",save_all=True,append_images=[image.copy() for _ in range(30)])
    with pytest.raises(IntakeError,match="page_limit"):
        inspect(output.getvalue())


def test_duplicate_is_idempotent(tmp_path):
    store=Store(tmp_path)
    first=store.register(sample_bytes())
    second=store.register(sample_bytes())
    assert first["id"]==second["id"]
    assert not first["duplicate"] and second["duplicate"]
    assert len(list((tmp_path/"files").iterdir()))==1
    assert store.counts()=={"awaiting_processing":1}


def test_ocr_word_bounds():
    tsv=("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
         "5\t1\t1\t1\t1\t1\t10\t20\t30\t10\t92\tTotal\n"
         "5\t1\t1\t1\t1\t2\t48\t20\t22\t10\t81\t22,11\n")
    lines=parse_tsv(tsv,2,100,100)
    assert lines[0].text=="Total 22,11"
    assert lines[0].region.page==2
    assert lines[0].words[0].region.w==pytest.approx(.3)
    assert lines[0].words[1].confidence==81
    assert headers(lines,True)["total"].value=="22.11"


@pytest.mark.parametrize("raw,expected",[("€ 1.234,50","1234.50"),("1,234.50 USD","1234.50"),
                                        ("(12,10)","-12.10"),("12,05","12.05"),("0","0"),("−0,25","-0.25")])
def test_decimal(raw,expected):
    assert amount(raw)==Decimal(expected)


def test_ambiguous_and_dates():
    assert amount("1.234") is None
    assert date_value("emitido em 29/02/2024")=="2024-02-29"
    assert date_value("29/02/2025") is None
    assert date_value("2025-11-01")=="2025-11-01"


def test_missing_and_private_anchors():
    row=Line((Word("Cliente NIF 000000000",Region(page=1,x=.1,y=.1,w=.5,h=.03),90),))
    output=headers([row],True)
    assert not output
    checks=findings(Prediction(pages=1))
    assert len(checks)==4 and all(check.severity=="missing" for check in checks)


def test_model_and_validation():
    assert findings(SAMPLE_PREDICTION)==[]
    with pytest.raises(ValidationError):
        Item(quantity="NaN")
    adjusted=SAMPLE_PREDICTION.model_copy(deep=True)
    adjusted.fields["discount"]=Evidence(value="2.00")
    adjusted.fields["shipping"]=Evidence(value="1.00")
    adjusted.fields["total"]=Evidence(value="29.75")
    assert findings(adjusted)==[]
    adjusted.fields["total"]=Evidence(value="40.234")
    assert {(result.code,result.severity) for result in findings(adjusted)}=={
        ("decimal_precision","warning"),("header_reconciliation","unresolved")}
    adjusted.items[0].total=Decimal("19.99")
    assert "line_reconciliation" not in {item.code for item in findings(adjusted)}
    adjusted.items[0].total=Decimal("18.00")
    assert "line_reconciliation" in {item.code for item in findings(adjusted)}


def done(store,kind="PNG"):
    doc=store.register(sample_bytes(kind))["id"]
    run,_=store.claim(doc)
    store.complete(doc,run,SAMPLE_PREDICTION)
    return doc


def test_review_audit_and_foreign_keys(tmp_path):
    store=Store(tmp_path)
    identifier=done(store)
    with store.db() as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall()==[]
    first=store.review(identifier,Correction(fields={"total":"31.75"},reason="incorrect_field",revision=0))
    detail=store.detail(identifier)
    assert first==1
    assert detail["original"].fields["total"].value=="30.75"
    assert detail["effective"].fields["total"].value=="31.75"
    assert detail["audit"][0]["fields"]==["total"]
    assert "31.75" not in str(detail["audit"])
    with pytest.raises(Conflict,match="stale_revision"):
        store.review(identifier,Correction(reason="verified_source",revision=0))


def test_vendor_scoped_duplicate_reference(tmp_path):
    store=Store(tmp_path)
    first=done(store)
    second=done(store,"JPEG")
    for identifier,vendor in ((first,"a"*16),(second,"b"*16)):
        store.review(identifier,Correction(fields={"vendor":vendor},revision=0,reason="verified_source"))
    assert not any(f["code"]=="reference_duplicate" for f in store.detail(second)["findings"])
    store.review(second,Correction(fields={"vendor":"a"*16},revision=1,reason="verified_source"))
    assert any(f["code"]=="reference_duplicate" for f in store.detail(second)["findings"])


def test_api_export_and_cross_origin(tmp_path):
    app=create_app(tmp_path,worker_enabled=False)
    store=Store(tmp_path)
    identifier=done(store)
    through=f"/api/documents/{identifier}"
    auth={"base_url":"http://localhost"}
    with TestClient(app,**auth) as client:
        assert client.get("/api/health").json()["mode"]=="local"
        assert client.post("/api/documents/upload",files={"files":("bad.exe",b"no")}).status_code==422
        assert client.get(through+"/export").status_code==409
        update={"reason":"verified_source","revision":0,"finalize":True}
        assert client.post(through+"/review",json=update,headers={"origin":"https://foreign.example"}).status_code==403
        assert client.post(through+"/review",json=update).status_code==200
        response=client.get(through+"/export").json()
        assert response["fields"]["total"]=="30.75"
        assert "reference" not in response["fields"]
        assert "description" not in response["items"][0]
        assert client.get(through+"/export?format=csv").content.startswith(b"\xef\xbb\xbf")


def test_read_only_replay(tmp_path,monkeypatch):
    monkeypatch.setenv("INVOICE_REPLAY","1")
    with TestClient(create_app(tmp_path/"no-store"),base_url="http://localhost") as client:
        assert client.get("/api/health").json()["mode"]=="read_only"
        assert client.post("/api/documents/upload",files={"files":("test.png",sample_bytes())}).status_code==403
        assert not (tmp_path/"no-store").exists()


def test_metrics_explicit_unlabelled_predictions():
    result=score({"total":"2.0","date":"2024-12-01"},{"total":"2.00","tax":"2"})
    assert result=={"date":"missing","reference":"unlabelled_empty","total":"correct","tax":"unlabelled_predicted"}
    row={"scores":result,"status":"ok","findings":{},"review":True,"ms":110,"evidence_confidence":None}
    record=summarize([row],False)
    assert record["micro_exact"]["value"]==.5 and record["complete"]["value"]==0
    assert record["field_metrics"]["tax"]["exact"]["value"] is None


def pdf_text():
    body=b"BT /F1 18 Tf 40 500 Td (Invoice date 2026-02-25) Tj 0 -36 Td (Total EUR 30.75) Tj ET"
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             f"<< /Length {len(body)} >>\nstream\n".encode()+body+b"\nendstream",
             b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    result=bytearray(b"%PDF-1.4\n")
    offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(result))
        result.extend(f"{i} 0 obj\n".encode()+obj+b"\nendobj\n")
    mark=len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        result.extend(f"{offset:010} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{mark}\n%%EOF\n".encode())
    return bytes(result)


def test_embedded_pdf():
    raw=pdf_text()
    assert inspect(raw).format=="pdf"
    lines,count,modes,_=read_document(raw,"pdf",None)
    assert count==1 and modes==["pdf_embedded"]
    assert headers(lines,True)["total"].value=="30.75"


def engine_available():
    override=os.getenv("INVOICE_TESSERACT")
    return bool((override and Path(override).is_file()) or shutil.which("tesseract"))


@pytest.mark.skipif(not engine_available(),reason="Tesseract binary is unavailable")
def test_end_to_end_ocr_and_pdf_fallback(tmp_path):
    store=Store(tmp_path)
    png=sample_bytes()
    pdf=BytesIO()
    sample_image().save(pdf,"PDF")
    for raw,tag in [(png,"grayscale"),(pdf.getvalue(),"pdf_ocr")]:
        doc=store.register(raw)
        assert Worker(store).run(doc["id"])
        detail=store.detail(doc["id"])
        assert detail["effective"] is not None,detail["error"]
        assert detail["effective"].fields["total"].value=="30.75"
        assert detail["effective"].fields["total"].region.page==1
        assert tag in detail["effective"].modes
