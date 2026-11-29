# this_file: tests/test_revival.py
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from test_catalogue import CLIP
from test_tagging import make_audio

from sunatra.revival import CatalogueWindow, _apply, _preview
from sunatra.tagging import scan_audio


def test_preview_cancel_and_rerun(tmp_path):
    path = make_audio(tmp_path / f"{CLIP}.wav")
    rows = scan_audio(tmp_path)
    original = path.read_bytes()
    clips = {CLIP: {"title": "Example", "lyrics": "Song lyrics"}}
    updates, problems = _preview(rows, clips)
    assert len(updates) == 1 and not problems
    assert path.read_bytes() == original

    stop = Event()
    stop.set()
    assert _apply(updates, stop) == (0, [])
    assert path.read_bytes() == original

    stop.clear()
    assert _apply(updates, stop) == (1, [])
    assert _preview(rows, clips) == ([], [])


def test_optional_import_passes_adapter_clips_directly_to_the_desktop(monkeypatch):
    clips = {CLIP: {"title": "From adapter"}}
    adapter = Mock(return_value=clips)
    monkeypatch.setattr("sunatra.suno_account.load_account_library", adapter)
    window = SimpleNamespace(
        stop=Event(),
        cancel_button=Mock(),
        _load=Mock(),
        _background=lambda label, work, done: done(work()),
    )

    CatalogueWindow.import_account(window)

    adapter.assert_called_once_with(cancelled=window.stop.is_set)
    assert window._load.call_args.args[0] is clips


def test_credit_check_shows_zero_as_known_balance(monkeypatch):
    monkeypatch.setattr("sunatra.suno_account.load_download_credits", lambda: 0)
    messages = []
    window = SimpleNamespace(
        credits=SimpleNamespace(set=messages.append),
        status=SimpleNamespace(set=messages.append),
        _background=lambda label, work, done: done(work()),
    )
    CatalogueWindow.check_download_credits(window)
    assert "Suno download credits remaining: 0" in messages
    assert "Review download charges and confirm in Suno." in messages
