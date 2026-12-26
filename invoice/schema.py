from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

HeaderKey = Literal["document_type", "reference", "date", "currency", "subtotal", "tax",
                    "discount", "shipping", "total", "vendor", "buyer_token", "supplier_name_token", "seller_address_token"]
HEADER_KEYS = frozenset(HeaderKey.__args__)
MONEY_KEYS = frozenset({"subtotal", "tax", "discount", "shipping", "total"})


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Region(Model):
    page: int = Field(ge=1)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(ge=0, le=1)
    h: float = Field(ge=0, le=1)


class Evidence(Model):
    value: str = Field(max_length=120)
    region: Region | None = None
    confidence: float | None = Field(default=None, ge=0, le=100)


class Item(Model):
    description: str | None = Field(default=None, max_length=160)
    quantity: Decimal | None = Field(default=None, max_digits=15)
    unit_price: Decimal | None = Field(default=None, max_digits=15)
    tax_rate: Decimal | None = Field(default=None, max_digits=6)
    discount: Decimal | None = Field(default=None, max_digits=15)
    total: Decimal | None = Field(default=None, max_digits=15)
    regions: dict[str, Region] = Field(default_factory=dict)


class Prediction(Model):
    fields: dict[HeaderKey, Evidence] = Field(default_factory=dict)
    items: list[Item] = Field(default_factory=list, max_length=500)
    pages: int = Field(ge=1, le=30)
    tax_basis: Literal["inclusive", "exclusive"] | None = None
    timings: dict[str, float] = Field(default_factory=dict)
    observed_currencies: list[str] = Field(default_factory=list)
    modes: list[str] = Field(default_factory=list)


class Finding(Model):
    code: str
    severity: Literal["missing", "inconsistent", "unresolved", "warning"]
    field: str
    message: str


class Correction(Model):
    fields: dict[HeaderKey, str | None] = Field(default_factory=dict)
    items: list[Item] | None = Field(default=None, max_length=500)
    reason: Literal["ocr_error", "incorrect_field", "incorrect_line", "verified_source", "missing_value"]
    revision: int = Field(ge=0)
    finalize: bool = False
    reject: bool = False
    tax_basis: Literal["inclusive", "exclusive", "unknown"] | None = None
