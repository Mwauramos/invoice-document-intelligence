"""Experimental field candidates. No auto-approval. Keep locales separate."""
import re
from decimal import Decimal
from collections import defaultdict
from .phase2_extract import valid_nif, identity_token
from .extract import support, fold


def rupiah(text):
    text = re.sub(r"^rp\.?\s*", "", str(text).strip(), flags=re.I)
    if not re.fullmatch(r"(?:\d{1,3}(?:[.,]\d{3})+|\d+)(?:[,.]00)?", text):
        return None
    digits = re.sub(r"[.,]00$", "", text)
    return int(re.sub(r"[.,]", "", digits))


def idr_fields(lines):
    buckets = defaultdict(set)
    for line in lines:
        text = line.text.lower()
        if re.search(r"\b(?:sub\s*total|cash|tunai|change|kembali\w*|discount|diskon|bayar|payment)\b", text):
            continue
        tax = re.search(r"\b(?:ppn|pb1|pajak|tax|pbn)\b", text)
        total = re.search(r"\b(?:grand\s*total|total|jumlah)\b", text)
        if not (tax or total):
            continue
        tail = re.sub(r"\d+(?:[.,]\d+)?\s*%", "", text[(tax or total).end():])
        tail = re.sub(r"(?<=\d)\s*([.,])\s*(?=\d)", r"\1", tail)
        m = re.search(r"(?<![\d.,-])(\d[\d.,]*)\s*$", tail)
        if m and not re.search(r"\d|[-(]",tail[:m.start()]) and (value := rupiah(m[1])) is not None:
            key = "tax" if tax else "grand" if "grand" in text else "total"
            buckets[key].add(value)
    if buckets.get("grand"):
        buckets["total"] = buckets.pop("grand")
    fields = {k: next(iter(v)) for k, v in buckets.items() if len(v) == 1}
    if fields.get("tax", 0) > fields.get("total", float("inf")):
        fields.pop("tax")
    return fields


def pt_candidates(lines, secret):
    """Emit only checksum-valid seller tokens and explicit Portuguese VAT amounts."""
    found = defaultdict(dict)
    for row in lines:
        text = fold(row.text).lower()
        if re.search(r"\b(cliente|adquirente|comprador|consumidor)\b", text):
            continue
        if secret and re.search(r"\b(fornecedor|emitente|vendedor)\b", text) and re.search(r"\b(nif|nipc)\b", text):
            for match in re.finditer(r"(?<!\d)\d{3}[ .-]?\d{3}[ .-]?\d{3}(?!\d)", text):
                nif = re.sub(r"\D", "", match[0])
                if valid_nif(nif):
                    token = identity_token(secret, nif)
                    found["vendor"][token] = support(token, row)
        if re.search(r"\biva\b", text) and not re.search(r"\b(?:com|sem|inclui|isento|incluido)\s+iva\b", text):
            tail = re.sub(r"\d+(?:[.,]\d+)?\s*%", "", text.split("iva", 1)[1])
            amounts = re.findall(r"(?<![\d.,-])\d+[.,]\d{2}(?!\d)", tail)
            if len(amounts) == 1 and re.fullmatch(r"[ :€=]*"+re.escape(amounts[0])+r"[ €]*(?:eur)?",tail):
                value = str(Decimal(amounts[0].replace(",", ".")))
                found["tax"][value] = support(value, row)
    return {k: next(iter(v.values())) for k,v in found.items() if len(v)==1}
