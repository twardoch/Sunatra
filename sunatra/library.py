# this_file: sunatra/library.py
"""Join the audio on disk with the newest Suno export. Shared by the app and sunatra-cli."""

import json
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path

from platformdirs import user_config_path, user_downloads_path, user_music_path

from sunatra.catalogue import Clip, load_export
from sunatra.tagging import LocalAudio, scan_audio

INDEX_NAME = "sunatra-local.json"
LIBRARY_GLOB = "sunatra-library*.json"


def _settings_path() -> Path:
    return user_config_path("Sunatra", appauthor=False) / "settings.json"


def library_folder() -> Path:
    """The folder last chosen in the app, or ``Suno`` inside the user's Music folder."""
    try:
        chosen = json.loads(_settings_path().read_text(encoding="utf-8"))["folder"]
        if isinstance(chosen, str) and chosen:
            return Path(chosen)  # Even when absent: an unplugged drive must not redirect files elsewhere.
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return user_music_path() / "Suno"


def remember_folder(folder: Path) -> None:
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"folder": str(folder)}), encoding="utf-8")


def downloads_folder() -> Path:
    """Where the Chrome extension saves songs unless told otherwise."""
    return user_downloads_path() / "Suno"


@dataclass(frozen=True)
class Library:
    path: Path
    clips: dict[str, Clip]
    exported: datetime


def song_name(clip: Clip) -> str:
    """The title, or the first sung line for the many songs Suno leaves untitled."""
    title = " ".join(clip.get("title", "").split())
    if title:
        return title
    lines = (line.strip() for line in clip.get("lyrics", "").splitlines())
    sung = next((line for line in lines if line and not line.startswith(("[", "("))), "")
    return f"“{sung[:60]}”" if sung else "Untitled"


def open_library(path: Path) -> Library:
    clips, stamp = load_export(path)
    exported = stamp or datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return Library(path, clips, exported if exported.tzinfo else exported.replace(tzinfo=timezone.utc))


def find_library(folder: Path) -> Library | None:
    """Newest valid Chrome export in the library folder or in Downloads."""
    found = []
    for place in dict.fromkeys((folder, user_downloads_path())):
        try:
            candidates = sorted(place.glob(LIBRARY_GLOB))
        except OSError:
            continue
        for path in candidates:
            try:
                found.append(open_library(path))
            except (OSError, ValueError):
                continue  # An unrelated or damaged file must not hide a good export.
    return max(found, key=lambda item: item.exported, default=None)


@dataclass(frozen=True)
class Snapshot:
    """One consistent view of a folder against an export."""

    folder: Path
    audio: list[LocalAudio] = field(default_factory=list)
    library: Library | None = None

    @property
    def clips(self) -> dict[str, Clip]:
        return self.library.clips if self.library else {}

    @cached_property
    def files(self) -> dict[str, list[Path]]:
        result: dict[str, list[Path]] = defaultdict(list)
        for item in self.audio:
            if item.clip_id is not None:
                result[item.clip_id].append(item.path)
        return dict(result)

    @cached_property
    def missing(self) -> list[str]:
        return [clip_id for clip_id in self.clips if clip_id not in self.files]

    @cached_property
    def unlisted(self) -> list[str]:
        """Songs on disk that the export does not know."""
        return [clip_id for clip_id in self.files if clip_id not in self.clips]

    @cached_property
    def unidentified(self) -> list[LocalAudio]:
        return [item for item in self.audio if item.clip_id is None]

    @cached_property
    def duplicates(self) -> dict[str, list[Path]]:
        return {clip_id: paths for clip_id, paths in self.files.items() if len(paths) > 1}


def take_snapshot(folder: Path, library: Library | None = None) -> Snapshot:
    if not folder.is_dir():
        raise ValueError(f"There is no folder at {folder}.")
    return Snapshot(folder, scan_audio(folder), library or find_library(folder))


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path


def plan_collect(folder: Path, source: Path, present: set[str]) -> list[Move]:
    """One file per song that is in ``source`` but not yet in the library folder."""
    if not source.is_dir():
        return []
    if folder.resolve() == source.resolve() or folder.resolve() in source.resolve().parents:
        raise ValueError("The downloads folder is already inside the library folder.")
    best: dict[str, Path] = {}
    for item in scan_audio(source):
        if item.clip_id is None or item.clip_id in present:
            continue
        # Chrome's "name (1).mp4" copies are longer than the original name.
        current = best.get(item.clip_id)
        if current is None or len(item.path.name) < len(current.name):
            best[item.clip_id] = item.path
    return [Move(path, folder / path.name) for path in best.values()]


def _move(source: Path, target: Path) -> None:
    """Move without replacing, and never leave a partial song under its final name."""
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    if source.stat().st_dev == target.parent.stat().st_dev:
        source.rename(target)
        return
    partial = target.with_name(f".{target.name}.part")
    try:
        shutil.copy2(source, partial)
        partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)
    source.unlink()


def collect(moves: list[Move]) -> tuple[int, list[str]]:
    """Move files without ever replacing one that exists."""
    done, problems = 0, []
    for move in moves:
        try:
            _move(move.source, move.target)
            done += 1
        except OSError as error:
            problems.append(f"{move.source.name} — {error}")
    return done, problems
