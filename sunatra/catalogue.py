# this_file: sunatra/catalogue.py
"""Read the Chrome library export and write the desktop's local index."""

import json
import math
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict, cast

LIBRARY_SCHEMA = "sunatra.library.v1"
LOCAL_SCHEMA = "sunatra.local.v1"
UUID_PATTERN = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE | re.ASCII)
COVER_URL_PATTERN = re.compile(
    r"https://cdn[0-9]*\.suno\.ai/[a-z0-9_./%-]+\.(?:jpe?g|png|webp|avif)",
    re.IGNORECASE | re.ASCII,
)
TEXT_FIELDS = {"title", "artist", "lyrics", "created_at", "tags", "cover_url", "model"}


class Clip(TypedDict, total=False):
    title: str
    artist: str
    lyrics: str
    created_at: str
    tags: str
    cover_url: str
    model: str
    duration: float
    liked: bool


def parse_library(payload: object) -> dict[str, Clip]:
    if (
        not isinstance(payload, dict)
        or payload.get("schema") != LIBRARY_SCHEMA
        or not isinstance(payload.get("clips"), dict)
        or payload.keys() - {"schema", "clips", "exported_at"}
    ):
        raise ValueError("Expected a sunatra.library.v1 export.")
    if "exported_at" in payload:
        stamp = payload["exported_at"]
        if not isinstance(stamp, str) or "T" not in stamp:
            raise ValueError("Expected an ISO timestamp for exported_at.")
        datetime.fromisoformat(stamp[:-1] + "+00:00" if stamp.endswith("Z") else stamp)
    return {clip_id: _parse_clip(clip_id, metadata) for clip_id, metadata in payload["clips"].items()}


def _parse_clip(clip_id: str, metadata: object) -> Clip:
    if not isinstance(clip_id, str) or not UUID_PATTERN.fullmatch(clip_id) or clip_id != clip_id.lower():
        raise ValueError("Clip IDs must be lowercase UUIDs.")
    if not isinstance(metadata, dict) or metadata.keys() - (TEXT_FIELDS | {"duration", "liked"}):
        raise ValueError(f"Unexpected metadata fields for {clip_id}.")
    for key in metadata.keys() & TEXT_FIELDS:
        if not isinstance(metadata[key], str):
            raise ValueError(f"Expected text for {key} on {clip_id}.")
        try:
            metadata[key].encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError(f"Invalid Unicode for {key} on {clip_id}.") from error
    if "cover_url" in metadata and not COVER_URL_PATTERN.fullmatch(metadata["cover_url"]):
        raise ValueError(f"Invalid Suno cover URL on {clip_id}.")
    if "duration" in metadata:
        duration = metadata["duration"]
        if (
            type(duration) not in (int, float)
            or duration < 0
            or (isinstance(duration, float) and not math.isfinite(duration))
        ):
            raise ValueError(f"Invalid duration for {clip_id}.")
    if "liked" in metadata and type(metadata["liked"]) is not bool:
        raise ValueError(f"Expected a boolean for liked on {clip_id}.")
    return cast(Clip, metadata.copy())


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("The export contains a duplicate JSON key.")
        result[key] = value
    return result


def read_library(path: Path) -> dict[str, Clip]:
    with path.open(encoding="utf-8") as file:
        try:
            return parse_library(json.load(file, object_pairs_hook=_unique_object))
        except RecursionError as error:
            raise ValueError("The export contains excessively nested JSON.") from error


def write_local_index(path: Path, clip_ids: set[str]) -> None:
    if any(not UUID_PATTERN.fullmatch(clip_id) or clip_id != clip_id.lower() for clip_id in clip_ids):
        raise ValueError("Local index requires lowercase UUIDs.")
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            json.dump({"schema": LOCAL_SCHEMA, "clip_ids": sorted(clip_ids)}, file, indent=2)
            file.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
