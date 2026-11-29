# this_file: sunatra/suno_account.py
"""Import finished songs through an already-authorized Suno MCP CLI."""

import json
import os
import re
import subprocess
from collections.abc import Callable
from time import monotonic
from typing import Any
from urllib.parse import urlsplit

from sunatra.catalogue import LIBRARY_SCHEMA, UUID_PATTERN, Clip, _parse_clip, _unique_object

_EXECUTABLE = "mcx-suno-mcpo"
_PAGE_TIMEOUT = 30
_SCAN_TIMEOUT = 15 * 60
_EXPORT_GUIDANCE = "You can import a Chrome extension export instead."


class AccountLibraryError(ValueError):
    """The optional provider could not return a complete catalogue."""


def load_account_library(*, cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Read every page and return the same validated envelope as Chrome."""
    clips: dict[str, Clip] = {}
    cursors: set[str] = set()
    cursor = None
    deadline = monotonic() + _SCAN_TIMEOUT
    while True:
        if cancelled is not None and cancelled():
            raise AccountLibraryError("Suno account import was cancelled.")
        page_number = len(cursors) + 1
        timeout = min(_PAGE_TIMEOUT, deadline - monotonic())
        if timeout <= 0:
            raise AccountLibraryError(f"The library scan timed out at page {page_number}. {_EXPORT_GUIDANCE}")
        page = _read_page(cursor, timeout, page_number)
        try:
            if not isinstance(page, dict) or not isinstance(page.get("items"), list) or "error" in page:
                raise ValueError
            for item in page["items"]:
                clip_id, fields = _normalize(item)
                clip = _parse_clip(clip_id, fields)
                if clips.setdefault(clip_id, clip) != clip:
                    raise ValueError
            cursor = page.get("next_cursor")
            if cursor is not None:
                if not isinstance(cursor, str) or not cursor.strip() or "\0" in cursor or cursor in cursors:
                    raise ValueError
                cursor.encode("utf-8")
        except ValueError:
            raise AccountLibraryError(
                f"Suno returned invalid library data on page {page_number}. {_EXPORT_GUIDANCE}"
            ) from None
        if cursor is None:
            if cancelled is not None and cancelled():
                raise AccountLibraryError("Suno account import was cancelled.")
            return {"schema": LIBRARY_SCHEMA, "clips": clips}
        cursors.add(cursor)


def _read_page(cursor: str | None, timeout: float, page_number: int) -> object:
    command = [_EXECUTABLE, "library-list", "--limit", "50"]
    if cursor is not None:
        command.append(f"--cursor={cursor}")
    try:
        result = subprocess.run(
            command,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
            env={**os.environ, "CLITW_MCP_NONINTERACTIVE": "1"},
        )
    except FileNotFoundError:
        raise AccountLibraryError(f"Install {_EXECUTABLE} and make it available on PATH. {_EXPORT_GUIDANCE}") from None
    except subprocess.TimeoutExpired:
        raise AccountLibraryError(f"The Suno CLI timed out on page {page_number}. {_EXPORT_GUIDANCE}") from None
    except (OSError, UnicodeError):
        raise AccountLibraryError(f"The Suno CLI failed on page {page_number}. {_EXPORT_GUIDANCE}") from None
    if result.returncode:
        if re.search(r"\bHTTP(?:/[\d.]+)?\s+429\b", result.stderr, re.IGNORECASE):
            guidance = "Suno reached its rate limit. Try again later."
        else:
            guidance = f"Check the Suno CLI in a terminal. If needed, run clitwy auth oauth {_EXECUTABLE}."
        raise AccountLibraryError(f"The Suno CLI could not read page {page_number}. {guidance} {_EXPORT_GUIDANCE}")
    try:
        return json.loads(result.stdout, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise AccountLibraryError(
            f"The Suno CLI returned invalid JSON on page {page_number}. {_EXPORT_GUIDANCE}"
        ) from None


def _normalize(item: object) -> tuple[str, dict[str, Any]]:
    if not isinstance(item, dict):
        raise ValueError
    clip_id = item.get("id")
    if not isinstance(clip_id, str) or not UUID_PATTERN.fullmatch(clip_id):
        raise ValueError
    metadata = item.get("metadata")
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise ValueError

    display_name = item.get("display_name")
    candidates = {
        "title": item.get("title"),
        "artist": item.get("handle") if display_name is None else display_name,
        "lyrics": metadata.get("lyrics"),
        "tags": metadata.get("style"),
        "created_at": item.get("created_at"),
        "cover_url": _cover_url(item.get("cover_image_url") or item.get("cover_image_large_url")),
        "duration": metadata.get("duration"),
        "model": metadata.get("model"),
        "liked": item.get("liked"),
    }
    return clip_id.lower(), {key: value for key, value in candidates.items() if value is not None}


def _cover_url(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError
    parts = urlsplit(value)
    # Forward only public HTTPS cover URLs without embedded credentials or signatures.
    if parts.scheme == "https" and parts.hostname and "@" not in parts.netloc and not (parts.query or parts.fragment):
        return value
    return None
