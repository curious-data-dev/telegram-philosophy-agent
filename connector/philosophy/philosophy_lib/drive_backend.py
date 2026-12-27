"""Read-only Google Drive folder backend for the philosophy connector.

The folder ID and service-account key path are operator-configured environment
values; the model never supplies folder or file IDs. Only markdown documents
inside this one folder (and its subfolders) are ever read.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

DRIVE_SCOPES = ("https://www.googleapis.com/auth/drive.readonly",)
FOLDER_MIME = "application/vnd.google-apps.folder"
GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
MARKDOWN_EXTENSIONS = (".md", ".markdown")
MAX_FILES = 100
MAX_TOTAL_CHARS = 250_000
MAX_SUBFOLDER_DEPTH = 5
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{5,}$")


class DriveFolderError(Exception):
    """A clear, owner-safe Drive access/read failure."""


def _http_status(exc: Exception) -> int | None:
    resp = getattr(exc, "resp", None)
    status = getattr(resp, "status", None) if resp is not None else None
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def _explain_http_error(exc: Exception) -> str:
    status = _http_status(exc)
    if status == 404:
        return (
            "The configured Drive folder was not found. Check the folder link/ID and make "
            "sure the folder is shared with the service-account email as Viewer."
        )
    if status == 403:
        return (
            "Google Drive refused access (HTTP 403). Make sure the Google Drive API is enabled "
            "in the service account's Google Cloud project and the folder is shared with the "
            "service-account email as Viewer."
        )
    if status == 400:
        return "Google Drive rejected the request (HTTP 400)."
    if status is not None:
        return f"Google Drive request failed (HTTP {status})."
    return f"Google Drive request failed ({type(exc).__name__})."


class GoogleDriveFolderStore:
    """Lists and downloads markdown documents from one configured Drive folder."""

    def __init__(self, folder_id: str, service_account_file: str) -> None:
        self.folder_id = (folder_id or "").strip()
        self.service_account_file = (service_account_file or "").strip()
        if not _ID_RE.fullmatch(self.folder_id):
            raise DriveFolderError(
                "PHILOSOPHY_DRIVE_FOLDER_ID is not a valid Google Drive folder ID. "
                "The operator must run scripts/configure_local.py."
            )
        if not self.service_account_file:
            raise DriveFolderError(
                "PHILOSOPHY_SERVICE_ACCOUNT_FILE is not set for the philosophy connector. "
                "The operator must run scripts/configure_local.py."
            )
        if not Path(self.service_account_file).expanduser().is_file():
            raise DriveFolderError(
                "The Google service-account key file was not found. "
                "The operator must run scripts/configure_local.py."
            )
        self._service = None

    def _drive(self):
        if self._service is None:
            try:
                from google.oauth2.service_account import Credentials
                from googleapiclient.discovery import build
            except ImportError as exc:
                raise DriveFolderError(
                    "Google client libraries are not installed in this environment. "
                    "Re-run scripts/setup_local.py to install the plugin dependencies."
                ) from exc
            try:
                credentials = Credentials.from_service_account_file(
                    str(Path(self.service_account_file).expanduser()),
                    scopes=list(DRIVE_SCOPES),
                )
                self._service = build(
                    "drive", "v3", credentials=credentials, cache_discovery=False
                )
            except Exception as exc:  # noqa: BLE001 - never leak key contents
                raise DriveFolderError(
                    f"Could not initialise Google Drive access ({type(exc).__name__}). "
                    "Check the service-account key file."
                ) from exc
        return self._service

    def folder_title(self) -> str:
        try:
            metadata = (
                self._drive()
                .files()
                .get(fileId=self.folder_id, fields="id,name,mimeType", supportsAllDrives=True)
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            if isinstance(exc, DriveFolderError):
                raise
            raise DriveFolderError(_explain_http_error(exc)) from exc
        if str(metadata.get("mimeType") or "") != FOLDER_MIME:
            raise DriveFolderError(
                "PHILOSOPHY_DRIVE_FOLDER_ID does not point to a Google Drive folder."
            )
        return str(metadata.get("name") or "").strip() or "Philosophy folder"

    def _list_children(self, folder_id: str) -> list[dict[str, Any]]:
        files: list[dict[str, Any]] = []
        page_token: str | None = None
        query = f"'{folder_id}' in parents and trashed = false"
        while True:
            try:
                response = (
                    self._drive()
                    .files()
                    .list(
                        q=query,
                        fields="nextPageToken, files(id, name, mimeType, modifiedTime)",
                        pageSize=1000,
                        pageToken=page_token,
                        supportsAllDrives=True,
                        includeItemsFromAllDrives=True,
                    )
                    .execute()
                )
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, DriveFolderError):
                    raise
                raise DriveFolderError(_explain_http_error(exc)) from exc
            files.extend(response.get("files", []) or [])
            page_token = response.get("nextPageToken")
            if not page_token:
                return files

    def _download_bytes(self, request) -> bytes:
        from googleapiclient.http import MediaIoBaseDownload

        buffer = io.BytesIO()
        downloader = MediaIoBaseDownload(buffer, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buffer.getvalue()

    def _export_google_doc(self, file_id: str) -> str:
        last_error: Exception | None = None
        for mime_type in ("text/markdown", "text/plain"):
            try:
                request = self._drive().files().export_media(
                    fileId=file_id, mimeType=mime_type
                )
                return self._download_bytes(request).decode("utf-8", errors="replace")
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        if last_error is not None:
            raise DriveFolderError(_explain_http_error(last_error)) from last_error
        return ""

    def _download_text(self, file_id: str) -> str:
        try:
            request = self._drive().files().get_media(fileId=file_id)
            return self._download_bytes(request).decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            raise DriveFolderError(_explain_http_error(exc)) from exc

    def list_markdown_documents(self) -> list[dict[str, Any]]:
        """Return every markdown document in the folder tree (sorted by path)."""
        documents: list[dict[str, Any]] = []
        queue: list[tuple[str, str, int]] = [(self.folder_id, "", 0)]
        seen_folders: set[str] = set()
        total_chars = 0
        while queue:
            folder_id, prefix, depth = queue.pop(0)
            if folder_id in seen_folders:
                continue
            seen_folders.add(folder_id)
            children = sorted(
                self._list_children(folder_id),
                key=lambda item: str(item.get("name") or "").lower(),
            )
            for item in children:
                name = str(item.get("name") or "").strip()
                mime_type = str(item.get("mimeType") or "")
                item_id = str(item.get("id") or "")
                if not name or not item_id:
                    continue
                if mime_type == FOLDER_MIME:
                    if depth < MAX_SUBFOLDER_DEPTH:
                        queue.append((item_id, f"{prefix}{name}/", depth + 1))
                    continue
                if name.startswith("."):
                    continue
                is_markdown = name.lower().endswith(MARKDOWN_EXTENSIONS)
                is_google_doc = mime_type == GOOGLE_DOC_MIME
                if not (is_markdown or is_google_doc):
                    continue
                content = (
                    self._export_google_doc(item_id)
                    if is_google_doc
                    else self._download_text(item_id)
                )
                if not content.strip():
                    continue
                total_chars += len(content)
                if total_chars > MAX_TOTAL_CHARS:
                    raise DriveFolderError(
                        "The philosophy folder is too large to load in full "
                        f"({total_chars:,} characters; limit {MAX_TOTAL_CHARS:,}). "
                        "Reduce the number or size of markdown documents for now."
                    )
                if len(documents) >= MAX_FILES:
                    raise DriveFolderError(
                        f"The philosophy folder has more than {MAX_FILES} markdown documents. "
                        "Reduce the number of documents for now."
                    )
                documents.append(
                    {
                        "name": name,
                        "path": f"{prefix}{name}",
                        "mime_type": mime_type,
                        "modified": item.get("modifiedTime"),
                        "content": content,
                    }
                )
        documents.sort(key=lambda doc: doc["path"].lower())
        return documents
