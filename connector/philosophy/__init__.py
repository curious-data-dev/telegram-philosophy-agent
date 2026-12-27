"""Hermes plugin: read-only Philosophy Library connector.

The assistant gets one library-level tool and nothing else. The Drive folder ID
and service-account path are fixed by the operator's environment; the model
cannot supply folders, files, or Google API parameters.
"""

from __future__ import annotations

import logging
import threading

from hermes_sdk import Plugin, ToolCall, ToolError, ToolParams

from .philosophy_lib.drive_backend import GoogleDriveFolderStore
from .philosophy_lib.library import PhilosophyError, PhilosophyLibraryService

logger = logging.getLogger("philosophy")

plugin = Plugin()

_services: dict[tuple[str, str], PhilosophyLibraryService] = {}
_services_lock = threading.Lock()


def _secret(ctx: ToolCall, name: str) -> str:
    """Read a declared secret from the active profile's secret scope.

    Under Hermes's multiplexed gateway, ``os.environ`` holds the launch
    profile's variables only; the SDK's per-profile secret scope is the
    supported way for a plugin to read its own profile's .env values.
    """
    try:
        value = ctx.services.secrets.get(name)
    except Exception:  # noqa: BLE001 - no services bound (unit tests/tools)
        value = None
    return str(value or "").strip()


def _service(ctx: ToolCall) -> PhilosophyLibraryService:
    folder_id = _secret(ctx, "PHILOSOPHY_DRIVE_FOLDER_ID")
    key_file = _secret(ctx, "PHILOSOPHY_SERVICE_ACCOUNT_FILE")
    if not folder_id:
        raise PhilosophyError(
            "PHILOSOPHY_DRIVE_FOLDER_ID is not set for the philosophy connector. "
            "The operator must run scripts/configure_local.py."
        )
    if not key_file:
        raise PhilosophyError(
            "PHILOSOPHY_SERVICE_ACCOUNT_FILE is not set for the philosophy connector. "
            "The operator must run scripts/configure_local.py."
        )
    cache_key = (folder_id, key_file)
    with _services_lock:
        service = _services.get(cache_key)
        if service is None:
            store = GoogleDriveFolderStore(
                folder_id=folder_id,
                service_account_file=key_file,
            )
            service = PhilosophyLibraryService(store)
            _services[cache_key] = service
        return service


def _invoke(ctx: ToolCall, operation):
    """Run one library operation, returning ToolError for expected failures."""
    try:
        return operation(_service(ctx))
    except PhilosophyError as exc:
        return ToolError(str(exc))
    except Exception as exc:  # noqa: BLE001 - never leak internals to the model
        logger.exception("Unexpected philosophy library tool failure")
        return ToolError(
            f"Unexpected philosophy library error ({type(exc).__name__}). "
            "The library could not be read; do not invent citations."
        )


class ReadLibraryParams(ToolParams):
    """No inputs: always reads the whole configured philosophy library."""


@plugin.tool(
    toolset="philosophy",
    summary="Read the full philosophy library from the configured Drive folder",
    emoji="📚",
)
def read_philosophy_library(ctx: ToolCall, params: ReadLibraryParams) -> object:
    """Read every markdown philosophy document in the owner's configured Drive folder.

    Always call this at the start of every reply. The returned documents are the owner's own
    philosophy notes and your only source of truth. Cite the document title and section you
    use; never invent a philosophy, script, or quote that is not in the returned text.
    """
    return _invoke(ctx, lambda service: service.read_library())
