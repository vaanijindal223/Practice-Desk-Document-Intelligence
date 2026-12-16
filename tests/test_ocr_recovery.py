"""Unit coverage for the targeted secondary OCR merge."""
from __future__ import annotations

from types import SimpleNamespace

from backend.services import ocr


def _word(text: str, left: int, confidence: float = 90.0, line=(1, 1, 1)) -> dict:
    return {
        "text": text,
        "confidence": confidence,
        "bbox": [left, 10, max(8, len(text) * 8), 12],
        "line": line,
    }


def test_recover_label_values_inserts_only_the_missing_value(monkeypatch):
    words = [
        _word("Registry", 10),
        _word("sample:", 90),
        _word("Training", 150),
        _word("number:", 220),
    ]
    secondary = [
        _word("Registry", 0, line=None),
        _word("sample:", 80, line=None),
        _word("ABC123", 130, confidence=42.0, line=None),
        _word("Training", 200, line=None),
    ]
    monkeypatch.setattr(ocr, "_secondary_words", lambda image, box: secondary)

    merged = ocr._recover_label_values(SimpleNamespace(width=1000, height=100), words)

    assert [word["text"] for word in merged] == ["Registry", "sample:", "ABC123", "Training", "number:"]
    assert merged[2]["confidence"] == 42.0


def test_recover_label_values_skips_tokens_already_present(monkeypatch):
    words = [
        _word("Registry", 10),
        _word("sample:", 90),
        _word("ABC123", 150),
        _word("Training", 220),
    ]
    secondary = [
        _word("sample:", 80, line=None),
        _word("ABC123", 130, line=None),
        _word("Training", 200, line=None),
    ]
    monkeypatch.setattr(ocr, "_secondary_words", lambda image, box: secondary)

    merged = ocr._recover_label_values(SimpleNamespace(width=1000, height=100), words)

    assert [word["text"] for word in merged] == ["Registry", "sample:", "ABC123", "Training"]
