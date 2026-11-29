# this_file: sunatra/suno_account.py
"""Import finished songs through an already-authorized Suno MCP CLI."""

import json
import os
import re
import subprocess
from collections.abc import Callable
from time import monotonic
from typing import Any

from sunatra.catalogue import COVER_URL_PATTERN, LIBRARY_SCHEMA, UUID_PATTERN, Clip, _parse_clip, _unique_object

_EXECUTABLE = "mcx-suno-mcpo"
_PAGE_TIMEOUT = 30
_SCAN_TIMEOUT = 15 * 60
_EXPORT_GUIDANCE = "You can import a Chrome extension export instead."


class AccountLibraryError(ValueError):
    """The optional provider could not complete a read."""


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
        command = ["library-list", "--limit", "50"]
        if cursor is not None:
            command.append(f"--cursor={cursor}")
        page = _run_cli(command, timeout, f"on page {page_number}", f" {_EXPORT_GUIDANCE}")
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


def load_download_credits() -> int:
    """Read the remaining download credits from the signed-in account."""
    usage = _run_cli(["account-usage"], _PAGE_TIMEOUT, "while reading download credits")
    account = usage.get("suno_account") if isinstance(usage, dict) else None
    credits = account.get("download_credits_remaining") if isinstance(account, dict) else None
    if type(credits) is not int or credits < 0:
        raise AccountLibraryError("The Suno CLI did not report a valid download credit balance.")
    return credits


def _run_cli(args: list[str], timeout: float, context: str, fallback: str = "") -> object:
    try:
        result = subprocess.run(
            [_EXECUTABLE, *args],
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
            env={**os.environ, "CLITW_MCP_NONINTERACTIVE": "1"},
        )
    except FileNotFoundError:
        raise AccountLibraryError(f"Install {_EXECUTABLE} and make it available on PATH.{fallback}") from None
    except subprocess.TimeoutExpired:
        raise AccountLibraryError(f"The Suno CLI timed out {context}.{fallback}") from None
    except (OSError, UnicodeError):
        raise AccountLibraryError(f"The Suno CLI failed {context}.{fallback}") from None
    if result.returncode:
        if re.search(r"\bHTTP(?:/[\d.]+)?\s+429\b", result.stderr, re.IGNORECASE):
            guidance = "Suno reached its rate limit. Try again later."
        else:
            guidance = f"Check the Suno CLI in a terminal. If needed, run clitwy auth oauth {_EXECUTABLE}."
        raise AccountLibraryError(f"The Suno CLI failed {context}. {guidance}{fallback}")
    try:
        return json.loads(result.stdout, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise AccountLibraryError(f"The Suno CLI returned invalid JSON {context}.{fallback}") from None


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
    return value if COVER_URL_PATTERN.fullmatch(value) else None
