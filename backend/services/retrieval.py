"""FTS5/BM25 passage retrieval with generic query normalization."""
from __future__ import annotations

import json
import re
import time
from typing import Any

from .. import database

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for", "from", "in", "is", "it",
    "of", "on", "or", "our", "that", "the", "their", "this", "to", "was", " were", "what", "when",
    "where", "which", "who", "with", "you", "your", "please", "tell", "me", "about", "give", "show",
}
SYNONYMS = {
    "supplied": {"supplier", "supply", "sold", "billed"},
    "supplier": {"supplied", "seller", "vendor", "billed"},
    "manufactured": {"manufacturer", "made", "produced"},
    "manufacturer": {"manufactured", "made", "produced"},
    "gstin": {"gst", "registration"},
    "deadline": {"days", "within", "claim", "receive"},
    "claim": {"deadline", "remedy", "request"},
    "steel": {"steelworks", "steel"},
    "timber": {"timber", "wood"},
    "shoes": {"footwear", "boots"},
    "temperature": {"temperature-controlled", "chilled", "cold"},
}


def normalize_query(question: str) -> str:
    tokens = re.findall(r"[a-z0-9][a-z0-9-]*", question.lower())
    tokens = [t for t in tokens if t not in STOPWORDS and len(t) > 1]
    return " ".join(dict.fromkeys(tokens))


def _fts_expression(query: str) -> str:
    terms = normalize_query(query).split()
    expanded = set(terms)
    for term in terms:
        expanded.update(SYNONYMS.get(term, set()))
    return " OR ".join('"' + term.replace('"', "") + '"' for term in sorted(expanded))


def retrieve(query: str, workspace_id: int, document_id: str | None = None, limit: int = 12) -> dict[str, Any]:
    started = time.perf_counter()
    expression = _fts_expression(query)
    if not expression:
        return {"items": [], "elapsed_ms": 0, "expression": expression}
    sql = """
        SELECT c.id, c.document_id, d.filename, c.page_number, c.section, c.text,
               c.context_before, c.context_after, c.anchor, c.bbox_json,
               bm25(chunks_fts, 8.0, 2.0, 1.0, 1.0) AS rank
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.rowid
        JOIN documents d ON d.id = c.document_id
        WHERE chunks_fts MATCH ? AND c.workspace_id=? AND d.status='ready'
    """
    params: list[Any] = [expression, workspace_id]
    if document_id:
        sql += " AND c.document_id=?"
        params.append(document_id)
    sql += " ORDER BY rank LIMIT ?"
    params.append(limit)
    conn = database.connect()
    try:
        rows = conn.execute(sql, params).fetchall()
    except Exception:
        rows = []
    finally:
        conn.close()
    items = []
    for row in rows:
        items.append(
            {
                "chunk_id": row["id"],
                "document_id": row["document_id"],
                "document_name": row["filename"],
                "page_number": row["page_number"],
                "section": row["section"],
                "passage": row["text"],
                "context_before": row["context_before"],
                "context_after": row["context_after"],
                "anchor": row["anchor"],
                "bbox": json.loads(row["bbox_json"] or "null"),
                "rank": float(row["rank"]),
            }
        )
    return {
        "items": items,
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "expression": expression,
    }
