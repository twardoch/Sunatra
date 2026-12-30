# this_file: sunatra/tagging.py
"""Match local audio by clip ID and apply verified metadata updates."""

import math
import os
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG
from tempfile import NamedTemporaryFile

from mutagen import MutagenError
from mutagen.flac import FLAC
from mutagen.id3 import TIT2, TPE1, TXXX, USLT
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4FreeForm
from mutagen.wave import WAVE

from sunatra.catalogue import UUID_PATTERN, Clip

Audio = MP3 | WAVE | MP4 | FLAC
FORMATS: dict[str, type[Audio]] = {".mp3": MP3, ".wav": WAVE, ".wave": WAVE, ".m4a": MP4, ".mp4": MP4, ".flac": FLAC}
FILENAME_ID = re.compile(rf"(?<![0-9a-f]){UUID_PATTERN.pattern}(?![0-9a-f])", UUID_PATTERN.flags)
DOWNLOAD_ID = re.compile(
    rf"[0-9]{{12}}(?: - .+)? \[({UUID_PATTERN.pattern})\](?: \([0-9]+\))?",
    UUID_PATTERN.flags,
)
MP4_PREFIX = "----:com.apple.iTunes:"
ID_TAG = "SUNO_UUID"
LEGACY_LYRICS = "USLT::eng"
SUNATRA_LYRICS = "USLT:Sunatra:eng"
FIELDS = {
    "title": ("TIT2", "\xa9nam", "TITLE"),
    "artist": ("TPE1", "\xa9ART", "ARTIST"),
    "lyrics": (SUNATRA_LYRICS, "\xa9lyr", "LYRICS"),
}
CUSTOM_FIELDS = ("created_at", "tags", "cover_url", "model", "duration", "liked")


FILE_ERRORS = (OSError, ValueError, MutagenError)


@dataclass(frozen=True)
class LocalAudio:
    path: Path
    clip_id: str | None = None
    problem: str = ""


@dataclass(frozen=True)
class TagUpdate:
    audio: LocalAudio
    fields: dict[str, str]
    source: os.stat_result


def _open(path: Path) -> Audio:
    reader = FORMATS[path.suffix.lower()]
    audio = reader(path, translate=False) if reader in (MP3, WAVE) else reader(path)
    info = audio.info
    if info is None or not math.isfinite(info.length) or info.length <= 0:
        raise ValueError("No audio with a positive duration was found.")
    return audio


def _clip_id(audio: Audio, path: Path) -> str | None:
    tags = audio.tags
    values: list[str] = []
    if tags is not None:
        if isinstance(audio, (MP3, WAVE)):
            values = [value for frame in tags.getall("TXXX") if frame.desc.upper() == ID_TAG for value in frame.text]
        elif isinstance(audio, MP4):
            values = [value.decode("utf-8") for value in tags.get(MP4_PREFIX + ID_TAG, [])]
        else:
            values = tags.get(ID_TAG, [])
    if any(not UUID_PATTERN.fullmatch(value) for value in values):
        raise ValueError("Invalid Suno clip ID tag.")
    download = DOWNLOAD_ID.fullmatch(path.stem)
    # A title can itself contain a UUID. The canonical name puts the clip ID last.
    filename_ids = [download[1]] if download else FILENAME_ID.findall(path.stem)
    ids = {value.lower() for value in (*values, *filename_ids)}
    if len(ids) > 1:
        raise ValueError("Conflicting Suno clip IDs.")
    return next(iter(ids), None)


def scan_audio(folder: Path) -> list[LocalAudio]:
    result: list[LocalAudio] = []

    def unreadable(error: OSError) -> None:
        path = Path(error.filename or folder)
        if path == Path(folder):
            raise error
        result.append(LocalAudio(path, problem=f"Folder skipped: {error.strerror}"))

    for directory, _, names in os.walk(folder, onerror=unreadable):
        for name in names:
            path = Path(directory) / name
            if path.suffix.lower() not in FORMATS or path.is_symlink() or not path.is_file():
                continue
            try:
                clip_id = _clip_id(_open(path), path)
                result.append(LocalAudio(path, clip_id))
            except (MutagenError, OSError, ValueError) as error:
                result.append(LocalAudio(path, problem=str(error) or type(error).__name__))
    return sorted(result, key=lambda item: (str(item.path).casefold(), item.path))


def _field_key(audio: Audio, field: str) -> str:
    index = 0 if isinstance(audio, (MP3, WAVE)) else 1 if isinstance(audio, MP4) else 2
    if field in FIELDS:
        tags = audio.tags
        if (
            field == "lyrics"
            and isinstance(audio, (MP3, WAVE))
            and tags is not None
            and LEGACY_LYRICS in tags
            and SUNATRA_LYRICS not in tags
            and any(frame.desc.upper() == ID_TAG for frame in tags.getall("TXXX"))
        ):
            return LEGACY_LYRICS
        return FIELDS[field][index]
    name = ID_TAG if field == "clip_id" else f"SUNO_{field.upper()}"
    return (f"TXXX:{name}", MP4_PREFIX + name, name)[index]


def _get_field(audio: Audio, key: str) -> list[str]:
    if audio.tags is None or key not in audio.tags:
        return []
    value = audio.tags[key]
    if key.startswith("USLT:"):
        return [value.text]
    if isinstance(audio, (MP3, WAVE)):
        return value.text
    if key.startswith(MP4_PREFIX):
        return [item.decode("utf-8", errors="replace") for item in value]
    return list(value)


def preview_update(local: LocalAudio, metadata: Clip) -> TagUpdate:
    source = local.path.lstat()
    if local.clip_id is None or not S_ISREG(source.st_mode):
        raise ValueError("A matched regular audio file is required.")
    audio = _open(local.path)
    if _clip_id(audio, local.path) != local.clip_id:
        raise ValueError("The file's clip ID changed. Scan the folder again.")
    fields = {"clip_id": local.clip_id}
    for field, value in metadata.items():
        if field in (*FIELDS, *CUSTOM_FIELDS) and value != "":
            fields[field] = str(value).lower() if isinstance(value, bool) else str(value)
    changed = {
        field: value for field, value in fields.items() if _get_field(audio, _field_key(audio, field)) != [value]
    }
    return TagUpdate(local, changed, source)


def _set_field(audio: Audio, key: str, value: str) -> None:
    tags = audio.tags
    assert tags is not None
    if key.startswith("TXXX:"):
        tags.add(TXXX(encoding=3, desc=key.split(":", 1)[1], text=[value]))
    elif key.startswith("USLT:"):
        _, description, language = key.split(":")
        tags.add(USLT(encoding=3, lang=language, desc=description, text=value))
    elif key in ("TIT2", "TPE1"):
        frame = TIT2 if key == "TIT2" else TPE1
        tags.add(frame(encoding=3, text=[value]))
    elif key.startswith(MP4_PREFIX):
        tags[key] = [MP4FreeForm(value.encode("utf-8"))]
    else:
        tags[key] = [value]


def _unrelated_tags(audio: Audio, changes: dict[str, str]) -> dict:
    if audio.tags is None:
        return {}
    keys = changes if not isinstance(audio, FLAC) else {key.lower() for key in changes}
    return {key: value for key, value in audio.tags.items() if key not in keys}


def _check_source(path: Path, source: os.stat_result) -> None:
    current = path.lstat()
    # Reading may update atime without changing the file.
    if current[:7] != source[:7] or (current.st_mtime_ns, current.st_ctime_ns) != (
        source.st_mtime_ns,
        source.st_ctime_ns,
    ):
        raise ValueError("The original changed after preview. Scan and preview again.")


def apply_update(update: TagUpdate) -> bool:
    if not update.fields:
        return False
    path = update.audio.path
    _check_source(path, update.source)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as file:
            temporary = Path(file.name)
        shutil.copy2(path, temporary)
        _write_verified(temporary, update.fields)
        _check_source(path, update.source)
        os.replace(temporary, path)
        return True
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def preview_all(rows: list[LocalAudio], clips: dict[str, Clip]) -> tuple[list[TagUpdate], list[str]]:
    """Return the files whose tags would change, and the files that could not be read."""
    updates, problems = [], []
    for audio in rows:
        if audio.clip_id is None or audio.clip_id not in clips:
            continue
        try:
            update = preview_update(audio, clips[audio.clip_id])
            if update.fields:
                updates.append(update)
        except FILE_ERRORS as error:
            problems.append(f"{audio.path} — {error}")
    return updates, problems


def apply_all(updates: list[TagUpdate], stopped: Callable[[], bool] = lambda: False) -> tuple[int, list[str]]:
    changed, problems = 0, []
    for update in updates:
        if stopped():
            break
        try:
            changed += apply_update(update)
        except FILE_ERRORS as error:
            problems.append(f"{update.audio.path} — {error}")
    return changed, problems


def _write_verified(path: Path, fields: dict[str, str]) -> None:
    audio = _open(path)
    changes = {_field_key(audio, field): value for field, value in fields.items()}
    others = _unrelated_tags(audio, changes)
    unknown = list(getattr(audio.tags, "unknown_frames", []))
    pictures = list(audio.pictures) if isinstance(audio, FLAC) else []
    mp3_data_size = path.stat().st_size - getattr(audio.tags, "size", 0) if isinstance(audio, MP3) else None
    if audio.tags is None:
        audio.add_tags()
    for key, value in changes.items():
        _set_field(audio, key, value)
    _save(audio, path)
    reopened = _open(path)
    if (
        _unrelated_tags(reopened, changes) != others
        or getattr(reopened.tags, "unknown_frames", []) != unknown
        or (isinstance(reopened, FLAC) and reopened.pictures != pictures)
        or (mp3_data_size is not None and path.stat().st_size - getattr(reopened.tags, "size", 0) != mp3_data_size)
        or any(_get_field(reopened, key) != [value] for key, value in changes.items())
    ):
        raise ValueError("The replacement's tags did not survive reopening.")


def _save(audio: Audio, path: Path) -> None:
    if not isinstance(audio, (MP3, WAVE)):
        audio.save()
        return
    assert audio.tags is not None
    original_version = audio.tags.version
    if original_version[:2] == (2, 2):
        raise ValueError("ID3v2.2 tags need conversion before a safe update.")
    options = {"v2_version": 3 if original_version[:2] == (2, 3) else 4, "v23_sep": None}
    if isinstance(audio, WAVE):
        audio.save(**options)
        return
    # Mutagen rewrites ID3v1 on save. Keep the exact original 128-byte tag.
    with path.open("rb") as file:
        file.seek(-min(128, path.stat().st_size), os.SEEK_END)
        tail = file.read()
    audio.save(v1=0, **options)
    if len(tail) == 128 and tail.startswith(b"TAG"):
        with path.open("ab") as file:
            file.write(tail)
