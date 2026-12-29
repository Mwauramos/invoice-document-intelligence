from invoice.merchant_check import group, selection, money, predict


def token(text,x,y):
    return dict(text=text,box=[[x,y],[x+40,y],[x+40,y+15],[x,y+15]])


def test_amounts():
    assert money('RM 2,019.10') == 201910
    assert money('19.8') is None
    assert money('-1.25') is None


def test_separate_merchant_labels():
    def row(s):
        return [dict(text=s,label='company')]
    rows=[row('Store One')]*6+[row('STORE-ONE'),row('Store 2'),row('Store 2'),row('Store 3')]
    assert group(rows[0]) == group(rows[6])
    assert selection(rows)=={7,9}


def test_rounding_and_ambiguity():
    rows=[token('Total',0,12), token('1.99',75,11),token('Total rounded',0,40),token('2.00',75,41)]
    assert predict(rows,True)==199
    assert predict(rows)==200
    assert predict(rows+[token('3.00',135,41)]) is None
    assert predict([token('TOTAL GST',0,10),token('1.00',80,10)]) is None
