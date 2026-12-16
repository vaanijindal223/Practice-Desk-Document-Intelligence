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


def _candidate(text: str, variant: str, confidence: float) -> dict:
    return {
        "text": text,
        "confidence": confidence,
        "bbox": [130, 10, 60, 12],
        "line": None,
        "variant": variant,
    }


def test_recover_label_values_inserts_only_the_missing_value(monkeypatch):
    words = [
        _word("Registry", 10),
        _word("sample:", 90),
        _word("Training", 150),
        _word("number:", 220),
    ]
    candidates = [
        _candidate("ABC123", "binary", 42.0),
        _candidate("ABC123", "otsu", 60.0),
    ]
    monkeypatch.setattr(ocr, "_value_candidates", lambda image, grayscale, box, label_key: candidates)

    merged = ocr._recover_label_values(SimpleNamespace(width=1000, height=100), words)

    assert [word["text"] for word in merged] == ["Registry", "sample:", "ABC123", "Training", "number:"]
    assert merged[2]["confidence"] == 60.0


def test_recover_label_values_skips_tokens_already_present(monkeypatch):
    words = [
        _word("Registry", 10),
        _word("sample:", 90),
        _word("ABC123", 150),
        _word("Training", 220),
    ]
    candidates = [
        _candidate("ABC123", "binary", 42.0),
        _candidate("ABC123", "otsu", 60.0),
    ]
    monkeypatch.setattr(ocr, "_value_candidates", lambda image, grayscale, box, label_key: candidates)

    merged = ocr._recover_label_values(SimpleNamespace(width=1000, height=100), words)

    assert [word["text"] for word in merged] == ["Registry", "sample:", "ABC123", "Training"]


def test_recover_label_values_requires_consensus(monkeypatch):
    words = [
        _word("Registry", 10),
        _word("sample:", 90),
        _word("Training", 150),
    ]
    candidates = [_candidate("ABC123", "binary", 42.0)]
    monkeypatch.setattr(ocr, "_value_candidates", lambda image, grayscale, box, label_key: candidates)

    merged = ocr._recover_label_values(SimpleNamespace(width=1000, height=100), words)

    assert [word["text"] for word in merged] == ["Registry", "sample:", "Training"]
