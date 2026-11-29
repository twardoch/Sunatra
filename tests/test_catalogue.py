# this_file: tests/test_catalogue.py
import json

import pytest

from sunatra.catalogue import parse_library, read_library, write_local_index

CLIP = "12345678-1234-1234-1234-123456789abc"
OTHER = "87654321-4321-4321-4321-cba987654321"


def test_saved_library_and_local_index_can_be_reopened(tmp_path):
    export = tmp_path / "library.json"
    metadata = {"title": "Piosenka", "lyrics": "Zażółć\nGęślą", "duration": 0.0, "liked": False}
    export.write_text(
        json.dumps({"schema": "sunatra.library.v1", "clips": {CLIP: metadata}, "exported_at": "2026-11-29T14:08:30Z"}),
        encoding="utf-8",
    )
    assert read_library(export) == read_library(export) == {CLIP: metadata}
    index = tmp_path / "local.json"
    write_local_index(index, {OTHER, CLIP})
    assert json.loads(index.read_text()) == {"schema": "sunatra.local.v1", "clip_ids": [CLIP, OTHER]}


@pytest.mark.parametrize(
    "clip_id, metadata",
    [
        (CLIP.upper(), {}),
        ("", {}),
        (CLIP, None),
        (CLIP, {"duration": True}),
        (CLIP, {"duration": -1}),
        (CLIP, {"duration": float("inf")}),
        (CLIP, {"liked": 1}),
        (CLIP, {"artist": 1}),
        (CLIP, {"lyrics": "\ud800"}),
        (CLIP, {"stream_url": "https://example.invalid/"}),
    ],
)
def test_rejects_wrong_clip_metadata(clip_id, metadata):
    with pytest.raises(ValueError):
        parse_library({"schema": "sunatra.library.v1", "clips": {clip_id: metadata}})


def test_duplicate_keys_are_rejected(tmp_path):
    export = tmp_path / "duplicate.json"
    export.write_text(f'{{"schema":"sunatra.library.v1","clips":{{"{CLIP}":{{}},"{CLIP}":{{}}}}}}')
    with pytest.raises(ValueError, match="duplicate"):
        read_library(export)


@pytest.mark.parametrize(
    "cover_url",
    [
        "https://user:credential@cdn1.suno.ai/image.png",
        "https://cdn1.suno.ai/image.png?signature=secret",
        "https://cdn1.suno.ai/image.png#secret",
        "https://unrelated.example/image.png",
        "https://cdn1.suno.ai/audio.mp3",
    ],
)
def test_rejects_cover_urls_outside_public_suno_images(cover_url):
    with pytest.raises(ValueError, match="Invalid Suno cover URL"):
        parse_library({"schema": "sunatra.library.v1", "clips": {CLIP: {"cover_url": cover_url}}})


def test_accepts_public_suno_cover_url():
    cover = {"cover_url": "https://cdn1.suno.ai/image_123.png"}
    assert parse_library({"schema": "sunatra.library.v1", "clips": {CLIP: cover}}) == {CLIP: cover}
