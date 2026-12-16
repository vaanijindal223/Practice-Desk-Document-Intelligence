"""Tesseract OCR with conservative image preprocessing."""
from __future__ import annotations

import io
import os
import re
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


def _page_grayscale(image_bytes: bytes, scale: float = 2.0) -> np.ndarray:
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        if scale != 1.0:
            new_size = (max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale)))
            rgb = rgb.resize(new_size, Image.Resampling.LANCZOS)
        gray = cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2GRAY)
        gray = _deskew(gray)
        return cv2.fastNlMeansDenoising(gray, None, 8, 7, 21)


def preprocess(image_bytes: bytes, scale: float = 2.0) -> bytes:
    gray = _page_grayscale(image_bytes, scale)
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )
    ok, encoded = cv2.imencode(".png", binary)
    if not ok:
        raise RuntimeError("Unable to preprocess image")
    return encoded.tobytes()


def _token_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _line_groups(words: list[dict]) -> list[list[tuple[int, dict]]]:
    groups: dict[tuple, list[tuple[int, dict]]] = {}
    for index, word in enumerate(words):
        groups.setdefault(word["line"], []).append((index, word))
    return list(groups.values())


def _label_needs_value(line: list[tuple[int, dict]]) -> bool:
    """True when a recognised label is followed by another label or nothing."""
    for position, (_, word) in enumerate(line):
        if not word["text"].endswith(":"):
            continue
        rest = [candidate for _, candidate in line[position + 1:]]
        if not rest:
            return True
        lookahead = rest[:3]
        if any(candidate["text"].endswith(":") for candidate in lookahead) and not any(
            re.search(r"\d", candidate["text"]) for candidate in lookahead
        ):
            return True
    return False


def _value_candidates(
    image,
    grayscale: np.ndarray | None,
    crop_box: tuple[int, int, int, int],
    label_key: str,
) -> list[dict]:
    """OCR one label line under several image variants and keep the value tokens."""
    x0, y0, x1, y1 = crop_box
    variants = [("binary", np.array(image.crop(crop_box)))]
    if grayscale is not None:
        gray = grayscale[y0:y1, x0:x1]
        if gray.size:
            variants.extend(
                [
                    ("grayscale", gray),
                    ("otsu", cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]),
                    ("threshold", cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)[1]),
                    (
                        "clahe",
                        cv2.threshold(
                            cv2.createCLAHE(2.0, (8, 8)).apply(gray),
                            0,
                            255,
                            cv2.THRESH_BINARY + cv2.THRESH_OTSU,
                        )[1],
                    ),
                ]
            )
    candidates = []
    for variant_name, variant in variants:
        for scale in (2, 3):
            enlarged = cv2.resize(variant, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            try:
                data = pytesseract.image_to_data(
                    Image.fromarray(enlarged),
                    config="--oem 3 --psm 7",
                    output_type=pytesseract.Output.DICT,
                    timeout=30,
                )
            except Exception:
                continue
            tokens = []
            for index, value in enumerate(data.get("text", [])):
                text = str(value).strip()
                if not text:
                    continue
                confidence = float(data["conf"][index])
                if confidence < 25:
                    continue
                tokens.append(
                    {
                        "text": text,
                        "confidence": confidence,
                        "bbox": [
                            int(data["left"][index]),
                            int(data["top"][index]),
                            int(data["width"][index]),
                            int(data["height"][index]),
                        ],
                    }
                )
            match = next(
                (position for position, token in enumerate(tokens) if label_key in _token_key(token["text"])),
                None,
            )
            chosen = None
            if match is not None:
                chosen = next(
                    (
                        token
                        for token in tokens[match + 1:]
                        if _token_key(token["text"]) and not token["text"].endswith(":")
                    ),
                    None,
                )
            if chosen is None:
                chosen = next(
                    (
                        token
                        for token in tokens
                        if re.search(r"\d", token["text"]) and len(_token_key(token["text"])) >= 4
                    ),
                    None,
                )
            if chosen is None:
                continue
            candidates.append(
                {
                    "text": chosen["text"],
                    "confidence": chosen["confidence"],
                    "bbox": [
                        int(round(x0 + chosen["bbox"][0] / scale)),
                        int(round(y0 + chosen["bbox"][1] / scale)),
                        int(round(chosen["bbox"][2] / scale)),
                        int(round(chosen["bbox"][3] / scale)),
                    ],
                    "line": None,
                    "variant": variant_name,
                }
            )
    return candidates


def _recover_label_values(image, words: list[dict], grayscale_factory=None) -> list[dict]:
    """Re-OCR lines whose label has no value and merge only consensus tokens."""
    insertions: dict[int, list[dict]] = {}
    known = {_token_key(word["text"]) for word in words}
    grayscale = None
    for line in _line_groups(words):
        if not _label_needs_value(line):
            continue
        if grayscale_factory is not None and grayscale is None:
            grayscale = grayscale_factory()
        left = min(word["bbox"][0] for _, word in line)
        top = min(word["bbox"][1] for _, word in line)
        bottom = max(word["bbox"][1] + word["bbox"][3] for _, word in line)
        # Generous padding and full line width: Tesseract's line model degrades on tight crops.
        crop_box = (
            max(0, left - 48),
            max(0, top - 12),
            image.width,
            min(image.height, bottom + 8),
        )
        for label_index, label in line:
            if not label["text"].endswith(":"):
                continue
            candidates = _value_candidates(image, grayscale, crop_box, _token_key(label["text"]))
            groups: dict[str, list[dict]] = {}
            for candidate in candidates:
                groups.setdefault(_token_key(candidate["text"]), []).append(candidate)
            if not groups:
                continue
            best = max(groups.values(), key=lambda group: (len(group), max(c["confidence"] for c in group)))
            if len({candidate["variant"] for candidate in best}) < 2:
                continue
            chosen = max(best, key=lambda candidate: candidate["confidence"])
            key = _token_key(chosen["text"])
            future = {_token_key(word["text"]) for word in words[label_index + 1:]}
            if key in future or key in known:
                continue
            known.add(key)
            insertions.setdefault(label_index, []).append(chosen)
    if not insertions:
        return words
    merged = list(words)
    for index in sorted(insertions, reverse=True):
        for word in reversed(insertions[index]):
            merged.insert(index + 1, word)
    return merged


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
        raw_words = []
        for i, word in enumerate(data.get("text", [])):
            value = str(word).strip()
            if not value:
                continue
            raw_words.append(
                {
                    "text": value,
                    "bbox": [
                        int(data["left"][i]),
                        int(data["top"][i]),
                        int(data["width"][i]),
                        int(data["height"][i]),
                    ],
                    "confidence": float(data["conf"][i]),
                    "line": (data["block_num"][i], data["par_num"][i], data["line_num"][i]),
                }
            )
        recovered = _recover_label_values(
            image,
            raw_words,
            grayscale_factory=lambda: _page_grayscale(image_bytes, scale),
        )
        words = []
        confidences = []
        for word in recovered:
            if word["confidence"] < 25:
                continue
            words.append({key: value for key, value in word.items() if key != "line"})
            confidences.append(word["confidence"])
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
