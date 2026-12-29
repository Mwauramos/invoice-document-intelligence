from invoice.receipt_reader import paired


def test_alignment_and_conflict():
    total=['Total',.97,.15,.7,.16,.04]
    amount=['Rp 55.000',.91,.7,.71,.2,.045]
    adjacent=['65,000',.91,.7,.82,.2,.045]
    tax=['PB1 (10%)',.86,.1,.61,.15,.04]
    value=['5.000',.95,.69,.61,.18,.04]
    assert paired([amount,adjacent,total,tax,value]) == {'total':55000,'tax':5000}
    assert paired([amount,total,['52.000',.9,.75,.7,.15,.03]]) == {}


def test_percentage_and_subtotal_are_not_amounts():
    assert paired([['TAX 10%',.85,.15,.3,.2,.04],['Subtotal 10000',.9,.1,.5,.7,.05]]) == {}


def test_no_confident_amount():
    assert paired([['Grand Total',.91,.1,.9,.3,.03],['75,000',.2,.7,.9,.2,.03]]) == {}
