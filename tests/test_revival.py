# this_file: tests/test_revival.py
from threading import Event

from test_catalogue import CLIP
from test_tagging import make_audio

from sunatra.revival import _apply, _preview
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


def test_optional_adapter_uses_the_same_validation_and_cancellation(monkeypatch):
    from sunatra.revival import _read_account

    stop = Event()

    def adapter(*, cancelled):
        assert cancelled()
        return {"schema": "sunatra.library.v1", "clips": {CLIP: {"title": "From adapter"}}}

    monkeypatch.setattr("sunatra.suno_account.load_account_library", adapter)
    stop.set()
    assert _read_account(stop.is_set) == {CLIP: {"title": "From adapter"}}


def test_credit_check_shows_zero_as_known_balance(monkeypatch):
    from types import SimpleNamespace

    from sunatra.revival import CatalogueWindow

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
