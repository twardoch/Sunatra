# this_file: tests/test_app.py
import time
import tkinter as tk

import pytest
from test_catalogue import CLIP, OTHER
from test_library import export
from test_tagging import make_audio

from sunatra import app
from sunatra import library as lib
from sunatra.tagging import scan_audio


@pytest.fixture(scope="module")
def root():
    """One Tk per run, as in the app. Reopening Tk is unreliable on Windows CI runners."""
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(f"no display: {error}")
    root.withdraw()
    app.apply_theme(root)
    yield root
    root.destroy()


@pytest.fixture
def window(root, home, monkeypatch):
    monkeypatch.setattr(app.messagebox, "askokcancel", lambda *_, **__: True)
    monkeypatch.setattr(app.messagebox, "showerror", lambda *args, **__: pytest.fail(str(args)))
    opened = app.SunatraWindow(root)
    settle(opened)
    yield opened
    settle(opened)
    opened.pool.shutdown()
    for child in root.winfo_children():
        child.destroy()


def settle(window):
    deadline = time.monotonic() + 20
    window.root.update()
    while window.busy:
        assert time.monotonic() < deadline, "background work did not finish"
        window.root.update()
        time.sleep(0.01)
    window.root.update()


def test_window_opens_on_music_suno_and_runs_the_whole_workflow(window, home):
    music, downloads = home / "Music" / "Suno", home / "Downloads"
    assert window.folder == music
    assert "Export your library" in window.notice_text.cget("text")

    make_audio(music / f"One [{CLIP}].wav")
    make_audio(downloads / "Suno" / f"Two [{OTHER}].wav")
    export(downloads / "sunatra-library-2026-12-30.json", {CLIP: {"title": "One"}, OTHER: {"title": "Two"}})
    window.reload()
    settle(window)
    assert window.headline.get() == "1 of 2 songs on disk"
    assert window.notice_text.cget("text").startswith("1 new song is waiting")

    window.collect()
    settle(window)
    assert window.headline.get() == "2 of 2 songs on disk"

    window.save_index()
    settle(window)
    assert "Saved 2 songs" in window.status.get()
    assert (music / lib.INDEX_NAME).is_file()

    updates, problems = app.preview_all(scan_audio(music), window.snapshot.clips)
    assert len(updates) == 2 and not problems
    window._apply_tags(updates)
    settle(window)
    assert window.status.get() == "Tagged 2 of 2 files."
    window.preview_tags()
    settle(window)
    assert window.status.get() == "Every matched file already has the right tags."


def test_filter_search_and_sort(window, home):
    folder = home / "Music" / "Suno"
    make_audio(folder / f"{CLIP}.wav")
    make_audio(folder / "nameless.wav")
    export(
        folder / "sunatra-library.json",
        {CLIP: {"title": "beta", "duration": 9}, OTHER: {"title": "Alpha", "duration": 80}},
    )
    window.reload()
    settle(window)
    window.sort_by("title")
    assert [row["title"] for _, row in window.visible_rows()] == ["Alpha", "beta", "nameless.wav"]
    window.sort_by("length")
    assert [row["length"] for _, row in window.visible_rows()] == ["", "0:09", "1:20"]
    window.shown.set("missing")
    assert [key for key, _ in window.visible_rows()] == [OTHER]
    window.shown.set("other")
    assert [row["title"] for _, row in window.visible_rows()] == ["nameless.wav"]
    window.shown.set("all")
    window.search.set("ALPHA")
    assert [key for key, _ in window.visible_rows()] == [OTHER]


def test_missing_folder_is_a_welcome_not_an_error(window, home):
    window.folder = home / "Nowhere" / "Suno"
    window.reload()
    settle(window)
    assert window.headline.get() == "Welcome to Sunatra"
    window.create_folder()
    settle(window)
    assert window.folder.is_dir()


def test_length_formats_minutes_and_seconds():
    assert (app.length(0), app.length(61.9), app.length(None)) == ("0:00", "1:01", "")


def test_failed_folder_change_keeps_the_old_folder_and_its_moves(window, home, monkeypatch):
    make_audio(home / "Downloads" / "Suno" / f"{CLIP}.wav")
    window.reload()
    settle(window)
    before, errors, chosen = window.folder, [], home / "Drive"
    chosen.mkdir()
    monkeypatch.setattr(app.filedialog, "askdirectory", lambda **_: str(chosen))
    monkeypatch.setattr(app.messagebox, "showerror", lambda *args, **_: errors.append(args))
    with monkeypatch.context() as patch:
        patch.setattr(app.lib, "take_snapshot", lambda *_: (_ for _ in ()).throw(OSError("unreadable")))
        window.choose_folder()
        settle(window)
    assert errors and window.folder == before == lib.library_folder()
    assert window.moves[0].target.parent == before

    window.choose_folder()
    settle(window)
    assert window.folder == chosen == lib.library_folder()
    assert window.moves[0].target.parent == chosen
