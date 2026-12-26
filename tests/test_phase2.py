from invoice.phase2_extract import portuguese_date,valid_nif,identity_token,enhanced
from invoice.ocr import Line,Word
from invoice.schema import Region,Correction
from invoice.storage import Store
from test_processing import done

def test_portuguese_month_date_and_invalid_date():
    assert portuguese_date("25 de fevereiro de 2026")=="2026-02-25"
    assert portuguese_date("31 de fevereiro de 2026") is None

def test_identity_is_role_scoped_and_hashed():
    # Synthetic identifier used only to exercise the national checksum.
    first="200000004"
    assert valid_nif(first)
    assert not valid_nif("200000005")
    key=b"test-key"
    line=Line((Word("NIF vendedor "+first,Region(page=1,x=.2,y=.2,w=.3,h=.04),90),))
    fields,_=enhanced([line],key)
    assert fields["vendor"].value==identity_token(key,first)
    assert first not in str(fields)
    assert "buyer_token" not in fields

def test_rejected_extraction_has_audit_revision(tmp_path):
    store=Store(tmp_path)
    doc=done(store)
    assert store.review(doc,Correction(reject=True,reason="incorrect_field",revision=0))==1
    rejected=store.detail(doc)
    assert rejected["state"]=="review_rejected"
    assert rejected["audit"][-1]["decision"]=="rejected"
    assert rejected["original"]==rejected["effective"]
