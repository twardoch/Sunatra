# this_file: tests/test_tagging.py
import shutil
import subprocess
import wave
from pathlib import Path

import pytest
from mutagen.id3 import TALB, TXXX, USLT
from test_catalogue import CLIP, OTHER

from sunatra.tagging import MP4_PREFIX, _open, apply_update, preview_update, scan_audio

FIXTURES = Path(__file__).parent / "fixtures" / "audio"
LYRICS = "Zażółć\nGęślą"


def make_audio(path):
    if path.suffix == ".wav":
        with wave.open(str(path), "wb") as audio:
            audio.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x04\x00" * 1024)
    else:
        shutil.copyfile(FIXTURES / f"tone{path.suffix}", path)
    return path


def decoded_audio(path):
    return subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-f",
            "s16le",
            "-acodec",
            "pcm_s16le",
            "-",
        ]
    )


@pytest.mark.parametrize("suffix", [".mp3", ".wav", ".m4a", ".flac"])
def test_write_and_reopen_preserves_unrelated_tags_and_audio(tmp_path, suffix):
    path = make_audio(tmp_path / f"Tone ({CLIP.upper()}){suffix}")
    audio = _open(path)
    if audio.tags is None:
        audio.add_tags()
    if suffix in (".mp3", ".wav"):
        audio.tags.add(TALB(encoding=1, text=["Existing album"]))
        audio.tags.add(USLT(encoding=1, lang="pol", desc="", text="Existing lyrics"))
        audio.save(v2_version=3)
    elif suffix == ".m4a":
        audio.tags["\xa9alb"] = ["Existing album"]
        audio.save()
    else:
        audio.tags["ALBUM"] = ["Existing album"]
        audio.save()
    ffmpeg = shutil.which("ffmpeg")
    pcm = decoded_audio(path) if ffmpeg else None

    [row] = scan_audio(tmp_path)
    assert row.clip_id == CLIP
    metadata = {"title": "Title", "artist": "Artist", "lyrics": LYRICS, "created_at": "2026-11-29", "liked": False}
    update = preview_update(row, metadata)
    assert update.fields == {"clip_id": CLIP, **metadata, "liked": "false"}
    assert apply_update(update)
    path = path.rename(tmp_path / ("Filename without ID" + suffix))
    [tag_matched] = scan_audio(tmp_path)
    assert tag_matched.clip_id == CLIP
    assert preview_update(tag_matched, metadata).fields == {}
    rerun = path.read_bytes()
    assert not apply_update(preview_update(tag_matched, metadata))
    assert path.read_bytes() == rerun

    tags = _open(path).tags
    if suffix in (".mp3", ".wav"):
        assert tags["TALB"].text == ["Existing album"]
        assert tags["USLT::pol"].text == "Existing lyrics"
        assert tags["USLT:Sunatra:eng"].text == LYRICS
        assert tags["TXXX:SUNO_CREATED_AT"].text == ["2026-11-29"]
    elif suffix == ".m4a":
        assert tags["\xa9alb"] == ["Existing album"]
        assert tags["\xa9lyr"] == [LYRICS]
        assert tags[MP4_PREFIX + "SUNO_CREATED_AT"] == [b"2026-11-29"]
    else:
        assert tags["ALBUM"] == ["Existing album"]
        assert tags["LYRICS"] == [LYRICS]
    if pcm is not None:
        assert pcm and decoded_audio(path) == pcm


def test_safe_failure_when_reopening_modified_copy_fails(tmp_path, monkeypatch):
    path = make_audio(tmp_path / f"{CLIP}.wav")
    original = path.read_bytes()
    [row] = scan_audio(tmp_path)
    update = preview_update(row, {"title": "My title"})

    def write_then_fail(copy, fields):
        copy.write_bytes(b"broken copy")
        raise ValueError("Reopen failed")

    monkeypatch.setattr("sunatra.tagging._write_verified", write_then_fail)
    with pytest.raises(ValueError, match="Reopen failed"):
        apply_update(update)
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_changes_after_preview_and_conflicting_ids_are_never_tagged(tmp_path):
    path = make_audio(tmp_path / f"{CLIP}.wav")
    [row] = scan_audio(tmp_path)
    update = preview_update(row, {"title": "My title"})
    audio = _open(path)
    audio.add_tags()
    audio.tags.add(TXXX(encoding=3, desc="SUNO_UUID", text=[OTHER]))
    audio.save()
    before = path.read_bytes()
    with pytest.raises(ValueError, match="changed after preview"):
        apply_update(update)
    [conflicting] = scan_audio(tmp_path)
    assert conflicting.clip_id is None
    assert "Conflicting" in conflicting.problem
    assert path.read_bytes() == before


def test_invalid_audio_with_a_uuid_is_unmatched(tmp_path):
    path = tmp_path / f"{CLIP}.m4a"
    path.write_bytes(b"not audio")
    [row] = scan_audio(tmp_path)
    assert row.clip_id is None
    assert row.problem


@pytest.mark.parametrize("copy_suffix", ["", " (1)"])
def test_download_signature_identifies_clip_even_if_title_contains_an_id(tmp_path, copy_suffix):
    make_audio(tmp_path / f"261129123456 - Title {OTHER} [{CLIP}]{copy_suffix}.m4a")
    [row] = scan_audio(tmp_path)
    assert row.clip_id == CLIP
    assert preview_update(row, {"title": "Title"}).fields["clip_id"] == CLIP


def test_titleless_download_signature_still_checks_embedded_tag(tmp_path):
    path = make_audio(tmp_path / f"261129123456 [{CLIP}].wav")
    audio = _open(path)
    audio.add_tags()
    audio.tags.add(TXXX(encoding=3, desc="SUNO_UUID", text=[OTHER]))
    audio.save()
    [row] = scan_audio(tmp_path)
    assert row.clip_id is None
    assert row.problem == "Conflicting Suno clip IDs."


def test_preserves_exact_original_id3v1_tag(tmp_path):
    path = make_audio(tmp_path / f"{CLIP}.mp3")
    old_tag = b"TAG" + b"Legacy track".ljust(30, b"\0") + b"\0" * 94 + b"\xff"
    with path.open("ab") as file:
        file.write(old_tag)
    [row] = scan_audio(tmp_path)
    assert apply_update(preview_update(row, {"title": "New track"}))
    assert path.read_bytes()[-128:] == old_tag
    assert _open(path).tags["TIT2"].text == ["New track"]


def test_wave_without_audio_data_is_unmatched(tmp_path):
    path = make_audio(tmp_path / f"{CLIP}.wav")
    header = bytearray(path.read_bytes()[:36])
    header[4:8] = (len(header) - 8).to_bytes(4, "little")
    path.write_bytes(header)
    [row] = scan_audio(tmp_path)
    assert row.clip_id is None
    assert "positive duration" in row.problem
    assert path.read_bytes() == header


@pytest.mark.parametrize("existing_uuid_tag", [True, False])
def test_legacy_lyrics_slot_is_used_only_for_existing_sunatra_files(tmp_path, existing_uuid_tag):
    path = make_audio(tmp_path / f"{CLIP}.wav")
    audio = _open(path)
    audio.add_tags()
    if existing_uuid_tag:
        audio.tags.add(TXXX(encoding=3, desc="SUNO_UUID", text=[CLIP]))
    audio.tags.add(USLT(encoding=3, lang="eng", desc="", text="Old lyrics"))
    audio.tags.add(USLT(encoding=3, lang="eng", desc="User notes", text="Keep this"))
    audio.tags.add(USLT(encoding=3, lang="pol", desc="", text="Keep this too"))
    audio.save()

    [row] = scan_audio(tmp_path)
    assert apply_update(preview_update(row, {"lyrics": LYRICS}))
    tags = _open(path).tags
    assert tags["USLT::eng"].text == (LYRICS if existing_uuid_tag else "Old lyrics")
    if not existing_uuid_tag:
        assert tags["USLT:Sunatra:eng"].text == LYRICS
    assert tags["USLT:User notes:eng"].text == "Keep this"
    assert tags["USLT::pol"].text == "Keep this too"
    assert not preview_update(row, {"lyrics": LYRICS}).fields
