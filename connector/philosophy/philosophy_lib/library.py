"""Library-level service for the philosophy connector (formatting only)."""

from __future__ import annotations

import re

from .drive_backend import DriveFolderError


class PhilosophyError(Exception):
    """Owner-safe philosophy library failure."""


def _document_title(content: str, file_name: str, path: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# "):
            title = stripped[2:].strip().strip("#").strip()
            if title:
                return title
        break
    source = path or file_name
    for extension in (".markdown", ".md"):
        if source.lower().endswith(extension):
            source = source[: -len(extension)]
            break
    title = re.sub(r"[/_\-]+", " ", source)
    return re.sub(r"\s+", " ", title).strip() or file_name


class PhilosophyLibraryService:
    """Turns the configured Drive folder into the tool result the model reads."""

    def __init__(self, store) -> None:
        self._store = store

    def read_library(self) -> dict:
        try:
            folder_name = self._store.folder_title()
            raw_documents = self._store.list_markdown_documents()
        except DriveFolderError as exc:
            raise PhilosophyError(str(exc)) from exc
        documents: list[dict] = []
        for doc in raw_documents:
            content = str(doc.get("content") or "")
            file_name = str(doc.get("name") or "")
            path = str(doc.get("path") or file_name)
            documents.append(
                {
                    "title": _document_title(content, file_name, path),
                    "file_name": file_name,
                    "path": path,
                    "modified": doc.get("modified"),
                    "characters": len(content),
                    "content": content,
                }
            )
        result: dict = {
            "ok": True,
            "folder": {"name": folder_name},
            "count": len(documents),
            "documents": documents,
        }
        if not documents:
            result["note"] = (
                "No markdown documents were found in the configured philosophy folder."
            )
        return result
