"""Tesseract OCR with conservative image preprocessing."""
from __future__ import annotations

import io
import os
import tempfile
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

# Allow a portable/system Tesseract install without changing PATH manually.
import pytesseract

_tesseract_cmd = os.getenv("TESSERACT_CMD")
if not _tesseract_cmd:
    _default_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        "/usr/bin/tesseract",
        "/usr/local/bin/tesseract",
    ]
    _tesseract_cmd = next((p for p in _default_paths if os.path.exists(p)), None)
if _tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = _tesseract_cmd


def tesseract_available() -> bool:
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _deskew(gray: np.ndarray) -> np.ndarray:
    coords = np.column_stack(np.where(gray < 180))
    if coords.size == 0:
        return gray
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = 90 + angle
    if abs(angle) < 0.5 or abs(angle) > 12:
        return gray
    h, w = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, matrix, (w, h), borderValue=255)


def preprocess(image_bytes: bytes, scale: float = 2.0) -> bytes:
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        if scale != 1.0:
            new_size = (max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale)))
            rgb = rgb.resize(new_size, Image.Resampling.LANCZOS)
        gray = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2GRAY)
        gray = _deskew(gray)
        gray = cv2.fastNlMeansDenoising(gray, None, 8, 7, 21)
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
        )
        ok, encoded = cv2.imencode(".png", binary)
        if not ok:
            raise RuntimeError("Unable to preprocess image")
        return encoded.tobytes()


def ocr_image(image_bytes: bytes, scale: float = 2.0) -> dict:
    """Return OCR text and word boxes for one image (one page/region)."""
    if not tesseract_available():
        return {
            "text": "",
            "words": [],
            "confidence": 0.0,
            "error": "Tesseract OCR binary is not installed on the server.",
            "flagged": True,
        }
    import pytesseract

    processed = preprocess(image_bytes, scale)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp.write(processed)
            temp_path = tmp.name
        image = Image.open(temp_path)
        data = pytesseract.image_to_data(
            image,
            config="--oem 3 --psm 6",
            output_type=pytesseract.Output.DICT,
            timeout=30,
        )
        words = []
        confidences = []
        for i, word in enumerate(data.get("text", [])):
            value = str(word).strip()
            if not value:
                continue
            confidence = float(data["conf"][i])
            if confidence < 25:
                continue
            words.append(
                {
                    "text": value,
                    "bbox": [
                        int(data["left"][i]),
                        int(data["top"][i]),
                        int(data["width"][i]),
                        int(data["height"][i]),
                    ],
                    "confidence": confidence,
                }
            )
            confidences.append(confidence)
        text = " ".join(w["text"] for w in words)
        return {
            "text": text,
            "words": words,
            "confidence": float(np.mean(confidences)) if confidences else 0.0,
            "error": None,
            "flagged": False,
        }
    except Exception as exc:
        return {
            "text": "",
            "words": [],
            "confidence": 0.0,
            "error": f"OCR failed: {exc}",
            "flagged": True,
        }
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
