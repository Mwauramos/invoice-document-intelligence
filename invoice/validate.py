from decimal import Decimal
import re

from .extract import amount, date_value
from .schema import Finding, MONEY_KEYS

MINOR_UNITS = {"EUR": 2, "USD": 2, "GBP": 2, "JPY": 0, "CHF": 2}


def findings(prediction, *, repeated_reference=False):
    values = {key: field.value for key,field in prediction.fields.items()}
    results = []

    def add(code,severity,field,message):
        results.append(Finding(code=code,severity=severity,field=field,message=message))

    for key in ("reference","date","currency","total"):
        if not values.get(key):
            add("required_missing","missing",key,"Required for a complete extraction.")
    if values.get("date") and date_value(values["date"]) != values["date"]:
        add("date_invalid","inconsistent","date","Use a real calendar date in ISO format.")
    currency = values.get("currency")
    places = MINOR_UNITS.get(currency)
    if currency and places is None:
        add("currency_unsupported","unresolved","currency","Currency scale is outside the configured set.")
    parsed = {key: decimal_value(values[key]) for key in MONEY_KEYS if key in values}
    for key,value in parsed.items():
        if value is None:
            add("money_invalid","inconsistent",key,"A decimal amount could not be read unambiguously.")
        elif places is not None and value != value.quantize(Decimal(1).scaleb(-places)):
            add("decimal_precision","warning",key,"Value has more precision than the currency minor unit.")
    if repeated_reference:
        add("reference_duplicate","warning","reference","This vendor and reference appear on another document.")
    total, tax, net = (parsed.get(key) for key in ("total","tax","subtotal"))
    unit = Decimal(1).scaleb(-places) if places is not None else Decimal(".01")
    if total is not None and tax is not None and net is not None:
        tax_to_add = 0 if prediction.tax_basis=="inclusive" else tax
        balance = net + tax_to_add + (parsed.get("shipping") or 0) - (parsed.get("discount") or 0)
        if abs(balance-total) > unit:
            if prediction.tax_basis:
                add("header_reconciliation","inconsistent","total",
                    "The total differs from the arithmetic using the reviewer-confirmed tax basis.")
            else:
                add("header_reconciliation","unresolved","total",
                    "The displayed amounts do not reconcile under a tax-exclusive model. Confirm inclusive tax, discount scope and rounding.")
    elif total is not None:
        add("header_basis_missing","unresolved","total","Subtotal or tax evidence is missing. Total reconciliation is unavailable.")
    line_totals = []
    for i,item in enumerate(prediction.items):
        if item.total is not None:
            line_totals.append(item.total)
        if None in (item.quantity,item.unit_price,item.total):
            continue
        base = item.quantity*item.unit_price
        # Discount units and tax inclusion are unspecified by the generic schema.
        if abs(base-item.total)>unit:
            add("line_reconciliation","unresolved",f"items.{i}.total",
                "Quantity times unit price differs from the stated line total. Confirm tax and discount basis.")
    if prediction.items and len(line_totals)==len(prediction.items) and net is not None:
        if abs(sum(line_totals)-net)>unit*len(line_totals):
            add("lines_subtotal","unresolved","subtotal","Sum of detected lines differs from subtotal. Verify table coverage and pricing basis.")
    return results


def decimal_value(value):
    if re.fullmatch(r"-?\d{1,15}(?:\.\d{1,4})?",value):
        return Decimal(value)
    return amount(value)


def safe_review_value(key,value):
    value=value.strip()
    if key in MONEY_KEYS:
        parsed=decimal_value(value)
        if parsed is None:
            raise ValueError("invalid_amount")
        return str(parsed)
    if key=="date" and date_value(value)==value:
        return value
    if key=="document_type" and value in {"invoice","receipt","other"}:
        return value
    if key=="currency" and re.fullmatch(r"[A-Z]{3}",value):
        return value
    if key=="reference" and re.fullmatch(r"[A-Za-z0-9 ./_-]{1,64}",value) and not re.fullmatch(r"\d{9}",value):
        return value
    if key=="vendor" and re.fullmatch(r"[a-f0-9]{16}",value):
        return value
    raise ValueError("invalid_review_value")
