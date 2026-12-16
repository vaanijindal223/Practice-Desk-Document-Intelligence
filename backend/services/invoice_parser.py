"""Generic invoice field/line-item extraction with displayed-total reconciliation."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

FIELD_PATTERNS: dict[str, str] = {
    "vendor": r"(?:Legal name|Supplier|Vendor|Seller|From)[ \t]*:?[ \t]*(.+)",
    "invoice_number": r"(?:Invoice no\.?|Document no\.?|Invoice number|Document number|Invoice)[ \t]*:?[ \t]*([A-Z0-9][A-Z0-9\-]*)",
    "invoice_date": r"(?:Invoice date|Document date|Date)[ \t]*:?[ \t]*([0-9]{1,2}[ \t]+[A-Za-z]{3,9}[ \t]+[0-9]{4}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{4})",
    "currency": r"(?:Currency|Amount due)[ \t]*:?[ \t]*(INR|USD|EUR|GBP|AUD|CAD)",
    "gstin": r"(?:GSTIN(?: sample)?|GST registration(?: no\.?)?)[ \t]*:?[ \t]*([A-Z0-9\-]{10,})",
    "buyer": r"(?:Bill to|Buyer|Billed to)[ \t]*:?[ \t]*(.+)",
    "manufacturer": r"Manufacturer[ \t]*:?[ \t]*(.+)",
    "subtotal": r"Subtotal[ \t]*:?[ \t]*(?:[A-Z]{3}[ \t]*)?([0-9,]+\.\d{2})",
    "taxes": r"(?:Total tax|GST total|Tax total)[ \t]*:?[ \t]*(?:[A-Z]{3}[ \t]*)?([0-9,]+\.\d{2})",
    "displayed_total": r"(?:Amount due|Total due|Grand total|Invoice total|Total amount)[ \t]*:?[ \t]*(?:[A-Z]{3}[ \t]*)?([0-9,]+\.\d{2})",
}

LINE_RE = re.compile(
    r"(?P<sku>[A-Z]{2,5}[-\d]+)[ \t]+(?P<description>.+?)[ \t]+"
    r"(?P<hsn>\d{4})[ \t]+(?P<quantity>-?[\d,]+(?:\.\d+)?[ \t]+[A-Z]{2,4})[ \t]+"
    r"(?P<rate>-?[\d,]+\.\d{2})[ \t]+(?P<gst>\d+%)[ \t]+(?P<amount>-?[\d,]+\.\d{2})"
)


def _money(value: str) -> Decimal | None:
    try:
        return Decimal(value.replace(",", ""))
    except (InvalidOperation, AttributeError):
        return None


def _first_match(text: str, pattern: str) -> tuple[str | None, str | None]:
    for match in re.finditer(pattern, text, re.I):
        value = match.group(1).strip().rstrip("| ").strip()
        if re.search(r"\b(Document no\.?|GSTIN|Branch|PO /|Accounts ref|Email|Supply location|Invoice no\.?)\b", value, re.I):
            value = re.split(
                r"\b(Document no\.?|GSTIN|Branch|PO /|Accounts ref|Email|Supply location|Invoice no\.?)\b",
                value,
                flags=re.I,
            )[0].strip()
        if not value or "/" in value and len(value) > 30:
            continue
        if re.search(r"\b(page|specimen|sample|challan|documents)\b", value, re.I):
            continue
        return value, match.group(0).strip()
    return None, None


def parse_invoice(document_id: str, pages: list[dict[str, Any]], flags: list[dict[str, Any]]) -> dict[str, Any]:
    """Return evidence-mapped invoice fields, rows and reconciliation warnings."""
    all_text = "\n".join(page["text"] for page in pages)
    fields: list[dict[str, Any]] = []
    for name, pattern in FIELD_PATTERNS.items():
        for page in pages:
            value, anchor = _first_match(page["text"], pattern)
            if value:
                fields.append(
                    {
                        "field_name": name,
                        "field_value": value,
                        "page_number": page["page_number"],
                        "bbox": None,
                        "anchor": anchor,
                        "confidence": 0.9 if page.get("source") != "ocr" else 0.6,
                    }
                )
                break

    line_items: list[dict[str, Any]] = []
    for page in pages:
        row_number = 0
        for match in LINE_RE.finditer(page["text"]):
            row_number += 1
            line_items.append(
                {
                    "page_number": page["page_number"],
                    "row_number": row_number,
                    "sku": match.group("sku"),
                    "description": match.group("description").strip(),
                    "hsn": match.group("hsn"),
                    "quantity": match.group("quantity").strip(),
                    "unit_price": match.group("rate"),
                    "tax_rate": match.group("gst"),
                    "amount": match.group("amount"),
                    "bbox": None,
                    "anchor": match.group(0)[:180],
                    "confidence": 0.85 if page.get("source") != "ocr" else 0.55,
                    **{"document_id": document_id},
                }
            )

    warnings: list[dict[str, Any]] = []
    row_total = sum((_money(item["amount"]) or Decimal(0) for item in line_items), Decimal(0))
    totals = {f["field_name"]: _money(f["field_value"]) for f in fields}
    displayed = totals.get("displayed_total")
    subtotal = totals.get("subtotal")
    taxes = totals.get("taxes")
    if line_items:
        if displayed is not None and row_total != displayed:
            warnings.append(
                {
                    "page_number": next((f["page_number"] for f in fields if f["field_name"] == "displayed_total"), None),
                    "warning_type": "total_mismatch",
                    "message": (
                        f"Extracted line items sum to {row_total:,.2f}; displayed total is {displayed:,.2f}. "
                        "Taxes, discounts or adjustments may explain the difference. Displayed total was not changed."
                    ),
                }
            )
        if subtotal is not None and row_total != subtotal:
            warnings.append(
                {
                    "page_number": next((f["page_number"] for f in fields if f["field_name"] == "subtotal"), None),
                    "warning_type": "subtotal_mismatch",
                    "message": f"Extracted line items sum to {row_total:,.2f}; displayed subtotal is {subtotal:,.2f}.",
                }
            )
        if taxes is None and displayed is not None and subtotal is not None and row_total == subtotal:
            warnings.append(
                {
                    "page_number": None,
                    "warning_type": "tax_detail_unavailable",
                    "message": "A displayed tax total was not found; reconciliation used the displayed subtotal and total.",
                }
            )
    return {
        "fields": fields,
        "line_items": line_items,
        "warnings": warnings,
        "flags": flags,
        "row_total": str(row_total),
    }
