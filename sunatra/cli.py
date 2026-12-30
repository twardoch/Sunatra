# this_file: sunatra/cli.py
"""The ``sunatra-cli`` command: scan, compare, tag and collect a local Suno library."""

import inspect
import json as jsonlib
import os
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

import fire

from sunatra import library as lib
from sunatra.browser import PROFILE
from sunatra.catalogue import library_text, local_index_text, write_atomic
from sunatra.tagging import FILE_ERRORS, apply_all, preview_all

# Fire lists this public attribute as a command group in every help page; a dunder name is hidden.
fire.decorators.FIRE_METADATA = "__fire_metadata__"

SHOW = ("all", "on-disk", "missing", "liked", "duplicates")


class _Job:
    """Work that starts only once Fire has accepted every argument."""

    def __init__(self, work: Callable[[], None]) -> None:
        self._work = work


def _command(function):
    """Defer the command and check its flags.

    Fire calls a function before it reports leftover arguments, so a mistyped flag
    after ``tag --apply`` would otherwise be reported only once files had changed.
    """
    parameters = inspect.signature(function).parameters
    booleans = {name for name, item in parameters.items() if isinstance(item.default, bool)}
    numbers = {name for name, item in parameters.items() if isinstance(item.default, float)}

    @wraps(function)
    def wrapper(*args, **kwargs):
        given = inspect.signature(function).bind(*args, **kwargs).arguments
        for name, value in given.items():
            flag = f"--{name.replace('_', '-')}"
            if name in booleans and not isinstance(value, bool):
                raise ValueError(f"{flag} takes no value. Put the folder before {flag}.")
            if name in numbers and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ValueError(f"{flag} needs a number.")
            if name not in booleans | numbers | {"search"} and value is not None and str(value).strip() in ("", "True"):
                raise ValueError(f"{flag} needs a value.")  # An unset shell variable must not mean "here".
        return _Job(lambda: function(*args, **kwargs))

    # Keep names such as 2026 or [a] as text instead of Python literals.
    texts = [name for name in parameters if name not in booleans | numbers | {"self"}]
    return fire.decorators.SetParseFn(str, *texts)(wrapper)


def _note(message: str) -> None:
    print(message, file=sys.stderr)


def _problems(problems: list[str]) -> None:
    for problem in problems:
        _note(f"  skipped: {problem}")


def _emit(text: str, output: str | None) -> None:
    if output is None:
        sys.stdout.write(text)
    else:
        path = Path(output).expanduser()
        write_atomic(path, text)
        _note(f"Saved {path}")


def _folder(value: str | None) -> Path:
    return Path(value).expanduser() if value is not None else lib.library_folder()


def _snapshot(folder: str | None, library: str | None) -> lib.Snapshot:
    chosen = lib.open_library(Path(library).expanduser()) if library is not None else None
    return lib.take_snapshot(_folder(folder), chosen)


def _needs_library(snapshot: lib.Snapshot) -> lib.Library:
    if snapshot.library is None:
        raise ValueError(
            f"No {lib.LIBRARY_GLOB} was found in {snapshot.folder} or your Downloads folder. "
            "Export it from the Sunatra side panel in Chrome, or pass --library FILE."
        )
    return snapshot.library


class Commands:
    """Manage a local Suno library.

    FOLDER defaults to the folder chosen in the Sunatra app, or Music/Suno.
    The library is the newest sunatra-library*.json in that folder or in Downloads.
    """

    @_command
    def scan_local(self, folder=None, *, output=None):
        """Print the local index JSON that the Chrome extension imports.

        Args:
            folder: Folder with your audio, searched recursively.
            output: Write the JSON to this file instead of standard output.
        """
        root = _folder(folder)
        if not root.is_dir():
            raise ValueError(f"There is no folder at {root}.")
        snapshot = lib.Snapshot(root, lib.scan_audio(root))
        _emit(local_index_text(set(snapshot.files)), output)
        _note(f"{len(snapshot.files):,} songs in {len(snapshot.audio):,} files in {root}")
        _problems([f"{item.path} — {item.problem or 'no Suno clip ID'}" for item in snapshot.unidentified])

    @_command
    def scan_suno(self, *, output=None, account=False, wait=300.0, profile=PROFILE):
        """Read your whole Suno library and print the library JSON.

        Uses the Sunatra extension in its signed-in Chrome for Testing profile.

        Args:
            output: Write the JSON to this file instead of standard output.
            account: Read through the mcx-suno-mcpo account reader instead (usually no lyrics).
            wait: Seconds to wait for a signed-in Suno session.
            profile: Chrome profile name.
        """
        if account:
            from sunatra.suno_account import load_account_library

            stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            payload = {"schema": "sunatra.library.v1", "clips": load_account_library(), "exported_at": stamp}
        else:
            from sunatra.bridge import scan_with_browser

            payload = scan_with_browser(profile=profile, wait_seconds=wait)
        _emit(library_text(payload), output)
        _note(f"{len(payload['clips']):,} songs on Suno")

    @_command
    def status(self, folder=None, *, library=None, json=False):
        """Compare the audio on disk with your Suno library.

        Args:
            folder: Folder with your audio.
            library: Library JSON exported from Chrome.
            json: Print the numbers as JSON.
        """
        snapshot = _snapshot(folder, library)
        source = snapshot.library
        try:
            waiting = _plan(snapshot, None)
        except ValueError:
            waiting = []  # The folder being examined holds the downloads itself.
        counts = {
            "folder": str(snapshot.folder),
            "library": str(source.path) if source else None,
            "exported_at": source.exported.isoformat() if source else None,
            "on_suno": len(snapshot.clips) if source else None,
            "on_disk": len(snapshot.files),
            "missing": len(snapshot.missing) if source else None,
            "not_in_library": len(snapshot.unlisted) if source else None,
            "duplicates": len(snapshot.duplicates),
            "unidentified_files": len(snapshot.unidentified),
            "ready_to_collect": len(waiting),
        }
        if json:
            print(jsonlib.dumps(counts, ensure_ascii=False, indent=2))
            return
        for name, value in counts.items():
            if value is not None:
                print(f"{name.replace('_', ' '):<20}{value:,}" if isinstance(value, int) else f"{name:<20}{value}")
        if waiting:
            _note(f"Run sunatra-cli collect to move {len(waiting):,} songs from {lib.downloads_folder()}.")

    @_command
    def songs(self, folder=None, *, show="all", search="", library=None, json=False):
        """List songs, one per line: clip ID, creation date, title.

        Args:
            folder: Folder with your audio.
            show: all, on-disk, missing, liked or duplicates.
            search: Only songs whose metadata contains this text.
            library: Library JSON exported from Chrome.
            json: Print full metadata and local paths as JSON.
        """
        if show not in SHOW:
            raise ValueError(f"--show must be one of {', '.join(SHOW)}.")
        snapshot = _snapshot(folder, library)
        clips = _needs_library(snapshot).clips
        rows = {}
        for clip_id in (*clips, *snapshot.unlisted):
            clip, paths = clips.get(clip_id, {}), snapshot.files.get(clip_id, [])
            wanted = {
                "all": True,
                "on-disk": bool(paths),
                "missing": not paths,
                "liked": bool(clip.get("liked")),
                "duplicates": len(paths) > 1,
            }[show]
            text = " ".join([clip_id, *map(str, clip.values()), *map(str, paths)]).casefold()
            if wanted and search.casefold() in text:
                rows[clip_id] = {**clip, "files": [str(path) for path in paths]}
        if json:
            print(jsonlib.dumps(rows, ensure_ascii=False, indent=2))
        else:
            for clip_id, row in rows.items():
                name = lib.song_name(clips[clip_id]) if clip_id in clips else Path(row["files"][0]).stem
                print(clip_id, str(row.get("created_at", ""))[:10], name, sep="\t")
        _note(f"{len(rows):,} songs")

    @_command
    def tag(self, folder=None, *, library=None, apply=False):
        """Preview titles, lyrics and metadata to write into matched files.

        Nothing changes without --apply.

        Args:
            folder: Folder with your audio.
            library: Library JSON exported from Chrome.
            apply: Write the tags.
        """
        snapshot = _snapshot(folder, library)
        updates, problems = preview_all(snapshot.audio, _needs_library(snapshot).clips)
        if apply:
            changed, failed = apply_all(updates)
            print(f"Tagged {changed:,} of {len(updates):,} files.")
            problems += failed
        else:
            for update in updates:
                print(update.audio.path, ", ".join(update.fields), sep="\t")
            _note(f"{len(updates):,} files would change. Add --apply to write the tags.")
        _problems(problems)

    @_command
    def collect(self, folder=None, *, source=None, apply=False):
        """Preview moving newly downloaded songs into your library folder.

        Songs already in the library folder stay where they are. Nothing moves without --apply.

        Args:
            folder: Your library folder.
            source: Where the downloads are. Defaults to Downloads/Suno.
            apply: Move the files.
        """
        root = _folder(folder)
        if not root.is_dir():
            raise ValueError(f"There is no folder at {root}.")
        moves = _plan(lib.Snapshot(root, lib.scan_audio(root)), source)
        if apply:
            done, problems = lib.collect(moves)
            print(f"Moved {done:,} of {len(moves):,} songs to {root}.")
            _problems(problems)
        else:
            for move in moves:
                print(move.source)
            _note(f"{len(moves):,} songs would move to {root}. Add --apply to move them.")

    @_command
    def download(self, song_id, *, format="original", folder="Suno", wait=300.0, json=False, profile=PROFILE):
        """Save one song by its clip ID through the Sunatra Chrome extension.

        Spends no Suno download credits.

        Args:
            song_id: Suno clip ID (UUID).
            format: original saves the player's file, mp3 converts it locally.
            folder: Folder inside Chrome's Downloads directory.
            wait: Seconds to wait for a signed-in Suno session.
            json: Print the saved path, format and byte count as JSON.
            profile: Chrome profile name.
        """
        if format not in ("original", "mp3"):
            raise ValueError("--format must be original or mp3.")
        from sunatra.bridge import download_with_browser

        result = download_with_browser(song_id, format=format, folder=folder, profile=profile, wait_seconds=wait)
        print(jsonlib.dumps(result, ensure_ascii=False) if json else result["savedPath"])

    @_command
    def browser(self):
        """Open Suno in Sunatra's own Chrome profile, with the extension loaded."""
        from sunatra.browser import open_suno_browser

        open_suno_browser()
        _note("Sign in to Suno in that window. The other commands reuse the session.")

    @_command
    def extension(self):
        """Print the folder to choose with Load unpacked in chrome://extensions."""
        from sunatra.browser import installed_extension

        print(installed_extension())

    @_command
    def credits(self):
        """Print the remaining Suno download credits (needs mcx-suno-mcpo)."""
        from sunatra.suno_account import load_download_credits

        print(load_download_credits())


for _name in ("scan_local", "scan_suno"):  # Help should show the names people type.
    setattr(Commands, _name.replace("_", "-"), getattr(Commands, _name))
    delattr(Commands, _name)


def _plan(snapshot: lib.Snapshot, source: str | None) -> list[lib.Move]:
    origin = Path(source).expanduser() if source is not None else lib.downloads_folder()
    if source is not None and not origin.is_dir():
        raise ValueError(f"There is no folder at {origin}.")
    return lib.plan_collect(snapshot.folder, origin, set(snapshot.files))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        job = fire.Fire(
            Commands(),
            command=argv,
            name="sunatra-cli",
            serialize=lambda result: None if isinstance(result, _Job) else result,
        )
        if isinstance(job, _Job):
            job._work()
            sys.stdout.flush()
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:  # The reader, such as head, has seen enough.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except (*FILE_ERRORS, RuntimeError) as error:
        _note(f"sunatra-cli: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
