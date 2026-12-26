from invoice.ocr import Line,Word
from invoice.phase3 import rank, undo_warp
from invoice.schema import Region
from invoice.storage import Store
from invoice.schema import Correction
from test_processing import done

def line(text,x=.1,y=.1):
    return Line((Word(text,Region(page=1,x=x,y=y,w=.25,h=.025),95),))

def test_spatial_total_does_not_use_unanchored_value():
    label=line("Total a pagar",.1,.7)
    value=line("42,10",.55,.7)
    noise=line("999,00",.1,.35)
    fields,_=rank({"rapidocr":[label,value,noise]})
    assert fields["total"].value=="42.10"
    evidence=fields["total"].region
    assert evidence.page==value.region.page
    assert evidence.x<=value.region.x<evidence.x+evidence.w
    unrelated,_=rank({"rapidocr":[noise]})
    assert "total" not in unrelated

def test_reject_ambiguous_equal_totals():
    amounts=[line("Total EUR 10,00",.1,.52),line("Total EUR 20,00",.1,.55)]
    fields,_=rank({"rapidocr":amounts})
    assert "total" not in fields

def test_region_identity_without_transform():
    box=line("reference").region
    assert undo_warp(box,None) is box

def test_duplicate_summary_includes_both_documents_without_vendor_values(tmp_path):
    store=Store(tmp_path)
    first=done(store)
    second=done(store,"JPEG")
    for identifier in first,second:
        store.review(identifier,Correction(fields={"vendor":"a"*16},reason="verified_source",revision=0))
    rows=store.duplicate_summary()
    assert {row["id"] for row in rows}=={first,second}
    assert all(set(row)=={"id","state"} for row in rows)
