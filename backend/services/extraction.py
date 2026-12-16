"""Document validation and page-wise text/table extraction."""
from __future__ import annotations

import hashlib
import io
import os
import re
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

from .. import config
from . import ocr

HANDWRITING_HINTS = re.compile(
    r"\b(checked|verified|approved|handwritten|note|notes|signed|observed|counted|ok|okay|recheck|revise)\b",
    re.I,
)


def detect_file_type(data: bytes, filename: str) -> tuple[str, str]:
    extension = Path(filename).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        raise ValueError("Only PDF, PNG and JPEG files are supported")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ValueError(f"File exceeds the {config.MAX_UPLOAD_BYTES // (1024*1024)} MB limit")
    if not data:
        raise ValueError("File is empty")
    if data.startswith(b"%PDF-"):
        if extension != ".pdf":
            raise ValueError("File signature does not match the filename extension")
        return ".pdf", "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if extension != ".png":
            raise ValueError("File signature does not match the filename extension")
        return ".png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        if extension not in {".jpg", ".jpeg"}:
            raise ValueError("File signature does not match the filename extension")
        return ".jpg", "image/jpeg"
    raise ValueError("Unsupported or corrupted file signature")


def safe_filename(filename: str) -> str:
    name = os.path.basename(filename.replace("\\", "/")).strip()
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    name = name.lstrip(".") or "document"
    return name[:180]


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _clean_text(value: str) -> str:
    lines = [re.sub(r"\s+", " ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


def _looks_like_table(text: str) -> bool:
    lowered = text.lower()
    header_hits = sum(
        1
        for word in ("sku", "description", "hsn", "qty", "rate", "taxable", "counterparty", "gstin", "section", "gross", "evidence ref", "recorded by")
        if word in lowered
    )
    pipe_rows = sum(1 for line in text.splitlines() if line.count("|") >= 2)
    return header_hits >= 3 or pipe_rows >= 3


def extract_tables(page: pymupdf.Page, page_number: int, text: str = "") -> list[dict[str, Any]]:
    """Use pdfplumber only when a page appears to contain a ruled table."""
    if not _looks_like_table(text):
        return []
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(page.parent.tobytes())) as pdf:
            if page_number - 1 >= len(pdf.pages):
                return []
            table = pdf.pages[page_number - 1].extract_table()
    except Exception:
        return []
    if not table or len(table) < 2:
        return []
    header = [str(cell or "").strip() for cell in table[0]]
    if sum(bool(h) for h in header) < 2:
        return []
    rows = []
    for raw in table[1:]:
        values = [str(cell or "").replace("\n", " ").strip() for cell in raw]
        if any(values):
            rows.append(dict(zip(header, values)))
    return [{"page_number": page_number, "header": header, "rows": rows}]


def _words_with_boxes(page: pymupdf.Page) -> list[dict[str, Any]]:
    words = page.get_text("words", sort=True)
    return [
        {
            "text": word[4],
            "bbox": [round(word[0], 1), round(word[1], 1), round(word[2], 1), round(word[3], 1)],
        }
        for word in words
    ]


def _render_page(page: pymupdf.Page, dpi: int = 160) -> bytes:
    pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    return pixmap.tobytes("png")


def extract_document(path: Path, extension: str) -> dict[str, Any]:
    """Extract every page. Never loads more than one rendered image at a time."""
    pages: list[dict[str, Any]] = []
    flags: list[dict[str, Any]] = []
    if extension != ".pdf":
        image_bytes = path.read_bytes()
        result = ocr.ocr_image(image_bytes)
        pages.append(
            {
                "page_number": 1,
                "text": _clean_text(result["text"]),
                "blocks": [],
                "words": result["words"],
                "source": "ocr" if result["text"] else "unknown",
                "tables": [],
                "confidence": result["confidence"],
            }
        )
        if result["error"] or not result["text"]:
            flags.append(
                {
                    "page_number": 1,
                    "flag_type": "ocr_unavailable" if result["error"] else "illegible_region",
                    "message": result["error"] or "No legible text detected; manual review required.",
                    "bbox": None,
                    "anchor": None,
                    "confidence": result["confidence"],
                }
            )
        return {"pages": pages, "flags": flags}

    doc = pymupdf.open(path)
    try:
        if len(doc) > config.MAX_PAGES:
            raise ValueError(f"Document has {len(doc)} pages; limit is {config.MAX_PAGES}")
        for index, page in enumerate(doc):
            page_number = index + 1
            raw_text = page.get_text("text", sort=True)
            text = _clean_text(raw_text)
            blocks = []
            for block in page.get_text("blocks", sort=True):
                blocks.append(
                    {
                        "text": _clean_text(block[4]),
                        "bbox": [round(block[0], 1), round(block[1], 1), round(block[2], 1), round(block[3], 1)],
                    }
                )
            words = _words_with_boxes(page)
            source = "text"
            confidence = 1.0
            if len(text.strip()) < 40:
                ocr_result = ocr.ocr_image(_render_page(page))
                if ocr_result["text"]:
                    text = _clean_text(ocr_result["text"])
                    words = ocr_result["words"]
                    source = "ocr"
                    confidence = ocr_result["confidence"]
                if ocr_result["error"] or not ocr_result["text"]:
                    flags.append(
                        {
                            "page_number": page_number,
                            "flag_type": "ocr_unavailable" if ocr_result["error"] else "illegible_region",
                            "message": ocr_result["error"] or "Scanned page has no legible text; manual review required.",
                            "bbox": None,
                            "anchor": None,
                            "confidence": ocr_result["confidence"],
                        }
                    )
                else:
                    uncertain = [w["text"] for w in ocr_result["words"] if w["confidence"] < 65]
                    flags.append(
                        {
                            "page_number": page_number,
                            "flag_type": "handwritten_or_scanned_region",
                            "message": (
                                "Scanned/handwritten page recognised with OCR; review uncertain tokens: "
                                + (" ".join(uncertain[:20]) or "none")
                            ),
                            "bbox": None,
                            "anchor": " ".join(uncertain[:6]) or None,
                            "confidence": ocr_result["confidence"],
                        }
                    )
            elif len(page.get_images(full=True)) > 0:
                # Mixed page: OCR the full page once, but keep it only when it adds distinct evidence.
                ocr_result = ocr.ocr_image(_render_page(page, dpi=110), scale=1.0)
                if ocr_result["text"]:
                    ocr_words = {w["text"].lower() for w in ocr_result["words"]}
                    text_words = {w["text"].lower() for w in words}
                    novel = sorted(ocr_words - text_words)
                    if novel:
                        flags.append(
                            {
                                "page_number": page_number,
                                "flag_type": "handwritten_or_image_region",
                                "message": "Additional text detected in image/handwritten region: " + " ".join(novel[:30]),
                                "bbox": None,
                                "anchor": " ".join(novel[:6]),
                                "confidence": ocr_result["confidence"],
                            }
                        )
                if ocr_result["error"]:
                    flags.append(
                        {
                            "page_number": page_number,
                            "flag_type": "ocr_unavailable",
                            "message": ocr_result["error"],
                            "bbox": None,
                            "anchor": None,
                            "confidence": 0.0,
                        }
                    )
            pages.append(
                {
                    "page_number": page_number,
                    "text": text,
                    "blocks": blocks,
                    "words": words,
                    "source": source,
                    "tables": extract_tables(page, page_number, text) if source == "text" else [],
                    "confidence": confidence,
                }
            )
        return {"pages": pages, "flags": flags}
    finally:
        doc.close()
