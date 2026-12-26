"""Local Portuguese field extraction with explicit, redacted identity evidence."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import hmac
import re

from .extract import amount, date_value, fold, headers, support, visual_rows

MONTHS = ("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro").split()
DATE_PT = re.compile(r"\b(\d{1,2})\s+(?:de\s+)?(" + "|".join(MONTHS) + r")\s+(?:de\s+)?(\d{4})\b")
NUMBER = re.compile(r"(?<![\d/])[-−]?(?:\d{1,3}(?:[., ]\d{3})+|\d{1,12})[,.]\d{2}(?![\d/%])")
TAX_ID = re.compile(r"(?<!\d)(?:PT\s*)?([1235689]\d{8})(?!\d)", re.I)
SELLER = re.compile(r"\b(?:nif fornecedor|nif vendedor|nif emitente|seller vat|vat supplier)\b")
BUYER = re.compile(r"\b(?:nif (?:do )?(?:cliente|adquirente|comprador)|buyer vat|vat customer|nif cliente)\b")
REFERENCE = re.compile(r"\b(?:fatura(?:[\s-]recibo)?|factura|invoice|recibo|ft|fr|fs|n[.º°]?\s*(?:doc|documento))\b")
REFERENCE_VALUE = re.compile(r"\b(?:[A-Z]{1,10}[ -]?)?[A-Z0-9._-]{1,24}/[A-Z0-9.-]{1,24}\b|\b\d{4,8}\b",re.I)
ANCHORS = {
    "total": (r"\b(?:grand total|amount due|a pagar|total geral|total do documento|total eur|valor total|total)\b",),
    "tax": (r"\b(?:total (?:de )?iva|iva total|valor (?:do )?iva|montante iva|total tax|imposto|iva)\b",),
    "subtotal": (r"\b(?:sub[\s-]*total|total iliquido|base tributavel|total sem iva)\b",),
}


def portuguese_date(text):
    match=DATE_PT.search(fold(text))
    if not match:
        return date_value(text)
    try:
        return date(int(match[3]),MONTHS.index(match[2])+1,int(match[1])).isoformat()
    except ValueError:
        return None


def valid_nif(value):
    if not re.fullmatch(r"[1235689]\d{8}",value):
        return False
    remainder=sum(int(value[i])*(9-i) for i in range(8))%11
    return int(value[-1])==(0 if remainder<2 else 11-remainder)


def identity_token(key,value):
    return hmac.new(key,value.encode("utf8"),sha256).hexdigest()[:16]


def identity_text(value):
    return " ".join(re.findall(r"[a-z0-9]+",fold(value)))


def candidates(lines):
    result=defaultdict(list)
    for i,line in enumerate(lines):
        text=fold(line.text)
        low=line.region.y
        for key,patterns in ANCHORS.items():
            match=re.search(patterns[0],text)
            if not match:
                continue
            if key=="total" and (re.search(r"\b(?:sem iva|iva|tax|desconto|troco|poupanca|subtotal|iliquido)\b",text)) and not re.search(r"a pagar|grand total|total eur",text):
                continue
            if key=="tax" and match.group()=="iva" and ("%" in text or re.search(r"inclu|isento|regime",text)):
                continue
            options=[(line,NUMBER.findall(text[match.end():]),0)]
            if i+1<len(lines):
                following=lines[i+1]
                if following.region.page==line.region.page and 0<following.region.y-low<.045:
                    tail=fold(following.text)
                    if re.fullmatch(r"[\d., €$-]+(?:eur)?\s*",tail):
                        options.append((following,NUMBER.findall(tail),-.4))
            for evidence,values,adjustment in options:
                if values and (value:=amount(values[-1])) is not None:
                    rank=len(match.group())*.11+low*.9+adjustment
                    if key=="tax" and "total" in match.group():
                        rank+=1
                    result[key].append((rank,value,evidence))
        parsed=portuguese_date(text)
        if parsed and not re.search(r"vencimento|due date|validade",text):
            result["date"].append((float(bool(re.search(r"\b(?:data|emissao|date)\b",text)))*2-low,parsed,line))
        if (anchor:=REFERENCE.search(text)) and low<.72:
            candidate=line.text[anchor.end():]
            if (match:=REFERENCE_VALUE.search(candidate)) and portuguese_date(match.group()) is None:
                value=match.group().strip()
                if not TAX_ID.fullmatch(value):
                    result["reference"].append((1.8*( "/" in value)-low,value,line))
    return result


def enhanced(lines, secret=None):
    rows=visual_rows(lines)
    fields=headers(rows,True)
    found=candidates(rows)
    for name, ranked in found.items():
        _,value,line=max(ranked,key=lambda x:x[0])
        fields[name]=support(value,line)
    for line in rows:
        text=fold(line.text)
        for field,pattern in (("supplier_name_token",r"^(?:emitente|fornecedor|vendedor|seller)\s*[:=-]\s*(.+)$"),
                              ("seller_address_token",r"^(?:morada|endereco|address)\s+(?:do\s+)?(?:emitente|fornecedor|vendedor)\s*[:=-]\s*(.+)$")):
            found=re.fullmatch(pattern,text)
            if secret and found and (clean:=identity_text(found[1])):
                fields[field]=support(identity_token(secret,clean),line)
        match=TAX_ID.search(line.text)
        if not match or not valid_nif(match[1]):
            continue
        if secret and SELLER.search(text):
            fields["vendor"]=support(identity_token(secret,match[1]),line)
        if secret and BUYER.search(text):
            fields["buyer_token"]=support(identity_token(secret,match[1]),line)
    currencies=set()
    for line in rows:
        text=fold(line.text)
        for currency,pattern in (("EUR",r"€|\beur\b"),("GBP",r"£|\bgbp\b"),("USD",r"\busd\b")):
            if re.search(pattern,text):
                currencies.add(currency)
    return fields,sorted(currencies)
