"""Pydantic request and response models."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    firm_name: Optional[str] = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str


class FirmOut(BaseModel):
    id: int
    name: str


class FirmCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class WorkspaceOut(BaseModel):
    id: int
    firm_id: int
    name: str
    firm_name: Optional[str] = None
    index_version: int = 0


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class AssignmentCreate(BaseModel):
    user_id: int
    role_in_workspace: str = Field(pattern="^(admin|accountant|client)$")


class MembershipCreate(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(admin|accountant|client)$")
    workspace_id: Optional[int] = None


class DocumentOut(BaseModel):
    id: str
    workspace_id: int
    filename: str
    content_hash: str
    mime_type: str
    size_bytes: int
    status: str
    stage: Optional[str] = None
    error: Optional[str] = None
    created_at: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    document_id: Optional[str] = None


class EvidenceItem(BaseModel):
    document_id: str
    document_name: str
    page_number: int
    section: Optional[str] = None
    passage: str
    context: str
    anchor: Optional[str] = None
    bbox: Any = None


class ChatResponse(BaseModel):
    question: str
    answer: str
    evidence: list[EvidenceItem]
    cache_status: str
    elapsed_ms: int
    conflicting: bool = False


class ExtractionOut(BaseModel):
    document: DocumentOut
    pages: list[dict]
    invoice_fields: list[dict]
    line_items: list[dict]
    warnings: list[dict]
    flags: list[dict]
