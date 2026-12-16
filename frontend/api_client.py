"""Thin HTTP client. Every request carries the token stored in the Streamlit session."""
from __future__ import annotations

import os
from typing import Any

import requests


def backend_url() -> str:
    try:
        import streamlit as st

        value = st.secrets.get("BACKEND_URL", "")
        if value:
            return value.rstrip("/")
    except Exception:
        pass
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class PracticeDeskApi:
    def __init__(self, token: str | None = None):
        self.base_url = backend_url()
        self.token = token

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        kwargs.setdefault("timeout", 120)
        return requests.request(method, self.base_url + path, headers={**self.headers, **kwargs.pop("headers", {})}, **kwargs)

    @staticmethod
    def _result(response: requests.Response) -> Any:
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise RuntimeError(f"{response.status_code}: {detail}")
        if not response.content:
            return None
        return response.json()

    def register(self, email: str, full_name: str, password: str, firm_name: str | None = None):
        payload = {"email": email, "full_name": full_name, "password": password}
        if firm_name:
            payload["firm_name"] = firm_name
        return self._result(self._request("POST", "/api/auth/register", json=payload))

    def login(self, email: str, password: str):
        return self._result(self._request("POST", "/api/auth/login", json={"email": email, "password": password}))

    def me(self):
        return self._result(self._request("GET", "/api/auth/me"))

    def firms(self):
        return self._result(self._request("GET", "/api/firms"))

    def create_firm(self, name: str):
        return self._result(self._request("POST", "/api/firms", params={"name": name}))

    def workspaces(self):
        return self._result(self._request("GET", "/api/workspaces"))

    def workspace_users(self, workspace_id: int):
        return self._result(self._request("GET", f"/api/workspaces/{workspace_id}/users"))

    def create_workspace(self, firm_id: int, name: str):
        return self._result(
            self._request("POST", "/api/workspaces", params={"firm_id": firm_id}, json={"name": name})
        )

    def add_member(self, firm_id: int, email: str, role: str, workspace_id: int | None = None):
        payload = {"email": email, "role": role}
        if workspace_id:
            payload["workspace_id"] = workspace_id
        return self._result(self._request("POST", f"/api/firms/{firm_id}/members", json=payload))

    def upload(self, workspace_id: int, files, simulate: bool = False):
        file_parts = [("files", (name, data, "application/octet-stream")) for name, data in files]
        return self._result(
            self._request(
                "POST",
                "/api/documents/upload",
                data={"workspace_id": workspace_id, "simulate_transient_failure": str(simulate).lower()},
                files=file_parts,
            )
        )

    def documents(self, workspace_id: int):
        return self._result(self._request("GET", f"/api/workspaces/{workspace_id}/documents"))

    def document(self, document_id: str):
        return self._result(self._request("GET", f"/api/documents/{document_id}"))

    def extraction(self, document_id: str):
        return self._result(self._request("GET", f"/api/documents/{document_id}/extraction"))

    def export_json(self, document_id: str):
        return self._result(self._request("GET", f"/api/documents/{document_id}/export.json"))

    def retry(self, document_id: str):
        return self._result(self._request("POST", f"/api/documents/{document_id}/retry"))

    def ask(self, workspace_id: int, question: str, document_id: str | None = None):
        payload = {"question": question}
        if document_id:
            payload["document_id"] = document_id
        return self._result(self._request("POST", f"/api/workspaces/{workspace_id}/chat", json=payload))

    def history(self, workspace_id: int):
        return self._result(self._request("GET", f"/api/workspaces/{workspace_id}/chat/history"))

    def file_bytes(self, document_id: str) -> bytes:
        response = self._request("GET", f"/api/documents/{document_id}/file")
        if response.status_code >= 400:
            raise RuntimeError(self._result(response))
        return response.content

    def preview_bytes(self, document_id: str, page: int = 1) -> bytes:
        response = self._request("GET", f"/api/documents/{document_id}/preview", params={"page": page})
        if response.status_code >= 400:
            raise RuntimeError(self._result(response))
        return response.content

    def health(self):
        return self._result(self._request("GET", "/health"))
