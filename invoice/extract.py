from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from statistics import mean
import re
from time import perf_counter
import unicodedata

from .ocr import Line, read_document
from .schema import Evidence, Item, Prediction

AMOUNT = re.compile(r"(?<![\w/])[-−]?(?:\d{1,3}(?:[ .,\u00a0]\d{3})+|\d{1,12})[,.]\d{2}(?![\d%/])")
WHEN = re.compile(r"(?<!\d)(?:\d{4}[-/\.]\d{1,2}[-/\.]\d{1,2}|\d{1,2}[-/\.]\d{1,2}[-/\.]\d{2,4})(?!\d)")
SENSITIVE = re.compile(r"\b(?:nif|nipc|vat id|iban|swift|bic|contribuinte|telefone|telemovel|email|morada|address|cliente|buyer)\b|@")
ANCHORS = {
    "total": r"\b(?:valor\s+total|total\s+(?:geral|a pagar|do documento|eur|liquido)|amount due|grand total|total)\b",
    "tax": r"\b(?:total\s+iva|valor\s+(?:do\s+)?iva|iva\s+total|tax amount|total tax|imposto|iva|vat)\b",
    "subtotal": r"\b(?:sub[\s-]*total|base tributavel|total iliquido|total sem iva|valor liquido|net total)\b",
    "discount": r"\b(?:total\s+descontos?|descontos?|discounts?)\b",
    "shipping": r"\b(?:portes|frete|shipping|entrega)\b",
}
REFERENCE_ANCHOR = re.compile(r"\b(?:fatura(?:[\s-]recibo)?|factura(?:[\s-]recibo)?|recibo|invoice|receipt|doc(?:umento)?|ft|fr|fs|rc)\b")
REFERENCE = re.compile(r"(?i)(?<!\w)(?:[A-Z]{1,6}[ \-]?)?[A-Z0-9._-]{1,26}[/\-][A-Z0-9._/-]{1,27}\b|\b\d{3,12}\b")
TABLE = {
    "description": r"\b(?:descri[cç][aã]o|designa[cç][aã]o|produto|artigo|description|item)\b",
    "quantity": r"\b(?:qtd|quant|quantidade|qty)\b",
    "unit_price": r"\b(?:pre[cç]o(?:\s+unit[aá]rio)?|p\.?\s*unit|unit price)\b",
    "tax_rate": r"\b(?:iva|vat|tax)\b",
    "discount": r"\b(?:desc\.?|desconto|discount)\b",
    "total": r"\b(?:total|valor|amount)\b",
}


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFD",text.casefold()) if not unicodedata.combining(c))


def amount(text):
    text = re.sub(r"(?i)\b(?:EUR|USD|GBP)\b|[€$£\s\u00a0]", "", text).replace("−","-")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = "-" + text[1:-1]
    if not re.fullmatch(r"-?\d[\d,.]{0,22}",text):
        return None
    if "," in text or "." in text:
        i = max(text.rfind(","),text.rfind("."))
        if len(text)-i-1 == 3 and text.count(",")+text.count(".")==1:
            return None
        front,tail = text[:i],text[i+1:]
        if not tail or len(tail)>4:
            return None
        other = "," if text[i]=="." else "."
        if text[i] in front or (other in front and not re.fullmatch(r"-?\d{1,3}(?:"+re.escape(other)+r"\d{3})+",front)):
            return None
        text = front.replace(other,"")+"."+tail
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def date_value(text):
    match = WHEN.search(text)
    if not match:
        return None
    raw = re.split(r"[-/.]",match.group())
    a,b,c = map(int,raw)
    y,m,d = (a,b,c) if len(raw[0])==4 else (c+2000 if c<100 else c,b,a)
    try:
        return date(y,m,d).isoformat()
    except ValueError:
        return None


def support(value,line):
    confidences = [word.confidence for word in line.words if word.confidence is not None]
    return Evidence(value=str(value),region=line.region,confidence=mean(confidences) if confidences else None)


def visual_rows(lines):
    rows = []
    for line in sorted(lines,key=lambda row:(row.region.page,row.region.y)):
        r = line.region
        if rows:
            last = rows[-1][-1].region
            tolerance = max(.003,min(r.h,last.h)*.55)
            if r.page==last.page and abs(r.y-last.y)<tolerance:
                rows[-1].append(line)
                continue
        rows.append([line])
    return [Line(tuple(sorted((word for part in row for word in part.words),key=lambda w:w.region.x))) for row in rows]


def classify(lines):
    for line in lines:
        text = fold(line.text)
        if re.search(r"\b(?:recibo|receipt|tal[aã]o)\b", text):
            return "receipt",line
        if re.search(r"\b(?:fatura|factura|invoice)\b",text):
            return "invoice",line
    return None,None


def candidates(lines,key,enhanced):
    matches = []
    for index,line in enumerate(lines):
        raw = fold(line.text)
        anchor = re.search(ANCHORS[key],raw)
        if not anchor:
            continue
        if key=="total" and re.search(r"\b(?:iva|vat|imposto|desconto|troco|poupanca|subtotal|iliquido|sem iva)\b",raw):
            if not re.search(r"\btotal (?:eur|a pagar|geral|do documento)\b",raw):
                continue
        if key=="tax" and "%" in raw and not re.search(r"\b(?:total|valor)\b",raw):
            continue
        numbers = AMOUNT.findall(raw[anchor.end():])
        evidence = line
        if not numbers and enhanced and index+1<len(lines):
            following = lines[index+1]
            nearby = following.region.page==line.region.page and 0 < following.region.y-line.region.y < .045
            if nearby and re.fullmatch(r"[\s€\d.,-]+",following.text):
                numbers,evidence = AMOUNT.findall(following.text),following
        if not numbers:
            # Labels on the right of values also occur on receipts.
            numbers = AMOUNT.findall(raw[:anchor.start()]) if enhanced else []
        if numbers:
            v=amount(numbers[-1])
            if v is not None:
                specificity = 3 if re.search(r"\b(?:total|valor|amount)\b",anchor.group()) and len(anchor.group())>6 else 1
                if enhanced and key in {"total","tax","subtotal"}:
                    score = specificity + evidence.region.y + (0.3 if re.search(r"[€]|eur",raw) else 0)
                else:
                    score = -index
                matches.append((score,v,evidence))
    return max(matches,key=lambda result: result[0])[1:] if matches else (None,None)


def headers(lines,enhanced):
    fields = {}
    doc, evidence = classify(lines)
    if doc:
        fields["document_type"] = support(doc,evidence)
    date_candidates = []
    for index,line in enumerate(lines):
        text = fold(line.text)
        if SENSITIVE.search(text):
            continue
        if "currency" not in fields:
            found = {currency for currency,token in {"EUR":r"€|\beur\b","USD":r"\busd\b","GBP":r"£|\bgbp\b"}.items()
                     if re.search(token,text)}
            if len(found)==1:
                fields["currency"] = support(found.pop(),line)
        if value := date_value(line.text):
            rank = float(bool(re.search(r"\b(?:data|date|emissao)\b",text)))*2 - float(bool(re.search(r"vencimento|due|validade",text)))*3
            date_candidates.append((rank-index/max(1,len(lines)),value,line))
        ref=REFERENCE_ANCHOR.search(text)
        if ref and "reference" not in fields and line.region.y < .8:
            raw = line.text[ref.end():].strip()
            raw = WHEN.sub("",raw)
            match = REFERENCE.search(raw)
            if match and not re.fullmatch(r"\d{9}",match.group()):
                fields["reference"] = support(match.group().strip(),line)
    if date_candidates:
        _,value,line = max(date_candidates,key=lambda item:item[0]) if enhanced else date_candidates[0]
        fields["date"]=support(value,line)
    for key in ANCHORS:
        value,line = candidates([l for l in lines if not SENSITIVE.search(fold(l.text))],key,enhanced)
        if value is not None:
            fields[key]=support(value,line)
    return fields


def columns(line):
    names = {}
    for i,word in enumerate(line.words):
        left=word.region.x
        options = (word.text, " ".join(w.text for w in line.words[i:i+2]))
        for key,pattern in TABLE.items():
            if key not in names and any(re.fullmatch(pattern, option, flags=re.I) for option in options):
                names[key]=left
    if "description" in names and ("unit_price" in names or "total" in names) and len(names)>=3:
        return sorted((x,k) for k,x in names.items())
    return None


def items_from_rows(lines):
    result = []
    scales = None
    active_page = 0
    carry = []
    for line in lines:
        if line.region.page!=active_page:
            active_page = line.region.page
            scales = None
            carry = []
        if discovered := columns(line):
            scales = discovered
            carry = []
            continue
        if not scales:
            continue
        text=fold(line.text)
        if re.match(r"\s*(?:sub[\s-]*total|total|iva|vat|taxa|troco|pagamento|desconto)\b",text):
            scales = None
            continue
        if SENSITIVE.search(text):
            continue
        cells = defaultdict(list)
        for word in line.words:
            eligible = [key for x,key in scales if word.region.x >= x-.035]
            if eligible:
                cells[eligible[-1]].append(word)
        found = {}
        regions = {}
        for key,words in cells.items():
            cell = Line(tuple(words))
            value = cell.text
            if key=="description":
                found[key]=" ".join([*carry,value])[:160]
            else:
                parsed=amount(value.rstrip("%"))
                if parsed is None:
                    continue
                found[key]=parsed
            regions[key]=cell.region
        if len(found)==1 and "description" in found:
            carry=[found["description"]]
        elif any(key in found for key in ("total","unit_price")):
            result.append(Item(**found,regions=regions))
            carry=[]
        else:
            carry=[]
    return result[:500]


def process(raw, document, engine, *, method="layout",profile="contrast",psm=6,orient=False,deskew=False):
    lines,pages,modes,ocr_ms = read_document(raw,document.format,engine,profile,psm,orient,deskew)
    started=perf_counter()
    enhanced=method=="layout"
    rows=visual_rows(lines) if enhanced else lines
    fields=headers(rows,enhanced)
    items=items_from_rows(visual_rows(lines))
    return Prediction(fields=fields,items=items,pages=pages,modes=sorted(set(modes)),
                      timings={"ocr_ms":ocr_ms,"extract_ms":(perf_counter()-started)*1000})
