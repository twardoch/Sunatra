# this_file: tests/conftest.py
import pytest

from sunatra import library as lib


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch):
    """Keep every test away from the real Music, Downloads and settings folders."""
    root = tmp_path_factory.mktemp("home")
    (root / "Music" / "Suno").mkdir(parents=True)
    (root / "Downloads" / "Suno").mkdir(parents=True)
    monkeypatch.setattr(lib, "user_music_path", lambda: root / "Music")
    monkeypatch.setattr(lib, "user_downloads_path", lambda: root / "Downloads")
    monkeypatch.setattr(lib, "_settings_path", lambda: root / "config" / "settings.json")
    return root
