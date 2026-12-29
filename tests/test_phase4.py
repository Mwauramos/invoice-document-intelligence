from invoice.phase4 import idr_fields, pt_candidates, rupiah
from invoice.ocr import Word, Region, Line


def rows(*texts):
    region = Region(page=1,x=.1,y=.1,w=.5,h=.04)
    return [Line((Word(t,region,91),)) for t in texts]


def test_seller_only():
    line = rows("NIF do fornecedor 123 456 789")
    vendor = pt_candidates(line,b"fixture")["vendor"]
    assert "123456789" not in vendor.value and vendor.region == line[0].region
    assert not pt_candidates(line,None)
    assert not pt_candidates(rows("NIF cliente 123456789","NIPC emitente 123456788"),b"fixture")


def test_tax():
    assert pt_candidates(rows("IVA 23% 5,75 €"),None)["tax"].value == "5.75"
    for text in ("com IVA 50,00", "IVA 23%", "IVA 10,00 9,00"):
        assert not pt_candidates(rows(text),None)
    assert not pt_candidates(rows("IVA 2,00","IVA 3,00"),None)


def test_idr():
    assert rupiah("Rp. 22.000,00") == 22000
    assert rupiah("22,50") is None
    assert idr_fields(rows("SUB TOTAL 12,000","PPN 10% 1.200","TOTAL 13 , 200","CASH 20,000")) == {"total":13200,"tax":1200}
    assert not idr_fields(rows("Total 5,000","TOTAL 6,000"))
    assert not idr_fields(rows("Total -12,000","Tax 10%"))
