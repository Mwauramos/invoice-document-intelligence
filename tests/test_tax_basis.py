from invoice.schema import Evidence,Prediction,Region
from invoice.ocr import undo_transform
from invoice.validate import findings
import pytest


def test_pricing_basis_requires_explicit_reviewer_confirmation():
    base={"subtotal":"100.00","tax":"23.00","total":"100.00","currency":"EUR","date":"2026-02-25","reference":"F23/42"}
    pred=Prediction(pages=1,fields={key:Evidence(value=value) for key,value in base.items()})
    assert [(note.code,note.severity) for note in findings(pred)]==[("header_reconciliation","unresolved")]
    pred.tax_basis="exclusive"
    assert [(note.code,note.severity) for note in findings(pred)]==[("header_reconciliation","inconsistent")]
    pred.tax_basis="inclusive"
    assert not findings(pred)


def test_orientation_source_coordinate_mapping():
    region=Region(page=2,x=.1,y=.4,w=.2,h=.3)
    source=undo_transform(region,(200,400),90,0)
    assert source.page==2
    assert (source.x,source.y,source.w,source.h)==pytest.approx((.4,.7,.3,.2))
