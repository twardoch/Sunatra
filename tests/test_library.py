# this_file: tests/test_library.py
import json

import pytest
from test_catalogue import CLIP, OTHER
from test_tagging import make_audio

from sunatra import library as lib


def export(path, clips, stamp=None):
    payload = {"schema": "sunatra.library.v1", "clips": clips}
    if stamp:
        payload["exported_at"] = stamp
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_library_folder_defaults_to_music_suno_and_remembers_an_existing_choice(home, tmp_path):
    assert lib.library_folder() == home / "Music" / "Suno"
    lib.remember_folder(tmp_path)
    assert lib.library_folder() == tmp_path
    lib.remember_folder(tmp_path / "unplugged drive")
    assert lib.library_folder() == tmp_path / "unplugged drive"


def test_find_library_uses_export_time_and_skips_damaged_files(home):
    music, downloads = home / "Music" / "Suno", home / "Downloads"
    newest = export(downloads / "sunatra-library-2026-12-30 (1).json", {CLIP: {}}, "2026-12-30T10:00:00.000Z")
    export(music / "sunatra-library-2026-12-13.json", {}, "2026-12-13T10:00:00.000Z")
    (music / "sunatra-library-broken.json").write_text("{")
    assert lib.find_library(music).path == newest


def test_find_library_returns_none_when_nothing_was_exported(home):
    assert lib.find_library(home / "Music" / "Suno") is None


def test_snapshot_separates_missing_unlisted_duplicate_and_unidentified(home):
    folder = home / "Music" / "Suno"
    third = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    make_audio(folder / f"{CLIP}.wav")
    (folder / "copy").mkdir()
    make_audio(folder / "copy" / f"{CLIP}.wav")
    make_audio(folder / f"{third}.wav")
    make_audio(folder / "nameless.wav")
    export(folder / "sunatra-library.json", {CLIP: {}, OTHER: {}})
    snapshot = lib.take_snapshot(folder)
    assert snapshot.missing == [OTHER]
    assert snapshot.unlisted == [third]
    assert list(snapshot.duplicates) == [CLIP]
    assert [item.path.name for item in snapshot.unidentified] == ["nameless.wav"]


def test_take_snapshot_when_folder_is_absent_then_explains(tmp_path):
    with pytest.raises(ValueError, match="no folder"):
        lib.take_snapshot(tmp_path / "absent")


def test_collect_moves_one_copy_of_each_new_song_and_never_replaces(home):
    folder, downloads = home / "Music" / "Suno", home / "Downloads" / "Suno"
    make_audio(folder / f"{CLIP}.wav")
    make_audio(downloads / f"261129123456 [{CLIP}].wav")
    make_audio(downloads / f"261129123456 [{OTHER}] (1).wav")
    original = make_audio(downloads / f"261129123456 [{OTHER}].wav")
    moves = lib.plan_collect(folder, downloads, {CLIP})
    assert [move.source for move in moves] == [original]

    moves[0].target.write_bytes(b"already here")
    done, problems = lib.collect(moves)
    assert done == 0 and "already exists" in problems[0]
    assert moves[0].target.read_bytes() == b"already here" and original.exists()

    moves[0].target.unlink()
    assert lib.collect(moves) == (1, [])
    assert moves[0].target.exists() and not original.exists()


@pytest.mark.parametrize("failure", [OSError("disk full"), KeyboardInterrupt()])
def test_interrupted_copy_to_another_volume_leaves_no_partial_song(home, monkeypatch, failure):
    folder = home / "Music" / "Suno"
    source = make_audio(home / "Downloads" / "Suno" / f"{OTHER}.wav")
    real_stat = lib.Path.stat

    def other_volume(path, **options):
        result = real_stat(path, **options)
        return type("Stat", (), {"st_dev": -1, "st_mode": result.st_mode})() if path == folder else result

    def interrupted(_, target):
        target.write_bytes(b"half")
        raise failure

    monkeypatch.setattr(lib.Path, "stat", other_volume)
    monkeypatch.setattr(lib.shutil, "copy2", interrupted)
    move = lib.Move(source, folder / source.name)
    if isinstance(failure, OSError):
        assert lib.collect([move])[0] == 0
    else:
        with pytest.raises(KeyboardInterrupt):
            lib.collect([move])
    monkeypatch.undo()
    assert source.exists() and list(folder.iterdir()) == []


def test_plan_collect_refuses_a_source_inside_the_library(home):
    folder = home / "Music" / "Suno"
    (folder / "new").mkdir()
    for source in (folder, folder / "new"):
        with pytest.raises(ValueError, match="already inside"):
            lib.plan_collect(folder, source, set())


@pytest.mark.parametrize(
    ("clip", "name"),
    [
        ({"title": " A\n B "}, "A B"),
        ({"lyrics": "[Verse]\n(ooh)\n Hello \nx"}, "“Hello”"),
        ({"lyrics": "[Instrumental]"}, "Untitled"),
        ({}, "Untitled"),
    ],
)
def test_song_name(clip, name):
    assert lib.song_name(clip) == name
