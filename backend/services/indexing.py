"""Search chunk construction and atomic FTS5 publication."""
from __future__ import annotations

import json
import re
from typing import Any

from .. import config, database

SECTION_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})*)\.?\s+([A-Z][A-Za-z /-]{3,70})\s*$")


def build_chunks(document_id: str, workspace_id: int, pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build clause/line sized chunks with surrounding context."""
    chunks: list[dict[str, Any]] = []
    for page in pages:
        lines = [re.sub(r"\s+", " ", line).strip() for line in page["text"].splitlines()]
        lines = [line for line in lines if line]
        section = "Page " + str(page["page_number"])
        for line_number, line in enumerate(lines):
            section_match = SECTION_RE.match(line)
            if section_match:
                section = f"{section_match.group(1)}. {section_match.group(2)}"
            before = " ".join(lines[max(0, line_number - 1) : line_number])
            after = " ".join(lines[line_number + 1 : line_number + 2])
            anchor = line[:180]
            chunks.append(
                {
                    "document_id": document_id,
                    "workspace_id": workspace_id,
                    "page_number": page["page_number"],
                    "section": section,
                    "text": line,
                    "context_before": before,
                    "context_after": after,
                    "bbox": None,
                    "anchor": anchor,
                }
            )
        for table in page.get("tables", []):
            header = " | ".join(table.get("header", []))
            for row_number, row in enumerate(table.get("rows", [])):
                chunks.append(
                    {
                        "document_id": document_id,
                        "workspace_id": workspace_id,
                        "page_number": page["page_number"],
                        "section": section + " / table",
                        "text": header + "\n" + " | ".join(str(v) for v in row.values()),
                        "context_before": "",
                        "context_after": "",
                        "bbox": None,
                        "anchor": "table row " + str(row_number + 1),
                    }
                )
    return chunks


def publish_document_index(document_id: str, workspace_id: int, chunks: list[dict[str, Any]]) -> None:
    """Replace one document's index and bump the workspace version atomically."""
    with database.transaction() as conn:
        conn.execute("DELETE FROM chunks WHERE document_id=?", (document_id,))
        for chunk in chunks:
            cursor = conn.execute(
                """INSERT INTO chunks(document_id,workspace_id,page_number,section,text,
                   context_before,context_after,bbox_json,anchor)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    document_id,
                    workspace_id,
                    chunk["page_number"],
                    chunk["section"],
                    chunk["text"],
                    chunk["context_before"],
                    chunk["context_after"],
                    json.dumps(chunk.get("bbox")),
                    chunk.get("anchor"),
                ),
            )
        conn.execute("UPDATE workspaces SET index_version=index_version+1 WHERE id=?", (workspace_id,))


def drop_document_index(document_id: str, workspace_id: int) -> None:
    with database.transaction() as conn:
        conn.execute("DELETE FROM chunks WHERE document_id=?", (document_id,))
        conn.execute("UPDATE workspaces SET index_version=index_version+1 WHERE id=?", (workspace_id,))


def query_version(workspace_id: int) -> int:
    conn = database.connect()
    try:
        row = conn.execute("SELECT index_version FROM workspaces WHERE id=?", (workspace_id,)).fetchone()
        return int(row["index_version"]) if row else 0
    finally:
        conn.close()
