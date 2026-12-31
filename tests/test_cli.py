# this_file: tests/test_cli.py
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from test_catalogue import CLIP, OTHER
from test_library import export
from test_tagging import make_audio

from sunatra import bridge, cli
from sunatra import library as lib
from sunatra.browser import extension_folder
from sunatra.catalogue import write_local_index
from sunatra.tagging import scan_audio


def test_main_prints_saved_path_and_json(monkeypatch, capsys):
    calls = []

    def fake(clip_id, **kwargs):
        calls.append((clip_id, kwargs))
        return {"id": clip_id, "savedPath": "/tmp/Suno/a.m4a", "format": "m4a", "bytes": 3}

    monkeypatch.setattr(bridge, "download_with_browser", fake)
    assert cli.main(["download", "abc"]) == 0
    assert capsys.readouterr().out.strip() == "/tmp/Suno/a.m4a"
    assert calls[-1][0] == "abc"
    assert calls[-1][1]["format"] == "original"
    assert calls[-1][1]["folder"] == "Suno"

    assert cli.main(["download", "abc", "--format", "mp3", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["format"] == "m4a"
    assert calls[-1][1]["format"] == "mp3"


class FakePage:
    def __init__(self, url="https://suno.com/me", signed_in=True):
        self.url = url
        self.signed_in = signed_in
        self.closed = False
        self.front = False
        self.evaluated = []
        self.listeners = []

    def evaluate(self, expression, arg=None):
        if expression == bridge._SIGNED_IN_JS:
            return self.signed_in
        if "sunatraDownload" in expression and "async" in expression:
            self.evaluated.append(arg)
            for listener in self.listeners:
                listener(SimpleNamespace(type="info", text="Continuing in 30 seconds…"))
                listener(SimpleNamespace(type="error", text="noise"))
            return {
                "id": arg["id"],
                "savedPath": "/Downloads/Suno/test.m4a",
                "format": "m4a",
                "bytes": 8,
            }
        raise AssertionError(expression)

    def wait_for_function(self, selector, timeout=None):
        assert "sunatraDownload" in selector

    def on(self, event, listener):
        assert event == "console"
        self.listeners.append(listener)

    def remove_listener(self, event, listener):
        self.listeners.remove(listener)

    def bring_to_front(self):
        self.front = True

    def close(self):
        self.closed = True


def test_download_drives_extension_hook_in_suno_tab(capsys):
    suno = FakePage()
    extension = FakePage("chrome-extension://ext-id/library.html")
    context = SimpleNamespace(pages=[suno, extension], service_workers=[], new_page=MagicMock())
    browser = SimpleNamespace(contexts=[context])
    author = MagicMock()
    author.config = SimpleNamespace(
        browser=SimpleNamespace(engine="other", headless=True, args=[]),
        monitoring=SimpleNamespace(enabled=True),
    )
    author.__enter__.return_value = browser
    factory = MagicMock(return_value=author)

    result = bridge.download_with_browser(
        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        format="original",
        folder="Suno",
        browser_factory=factory,
    )
    assert result["savedPath"] == "/Downloads/Suno/test.m4a"
    assert extension.evaluated[-1]["id"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert author.config.browser.args == [
        f"--disable-extensions-except={extension_folder()}",
        f"--load-extension={extension_folder()}",
    ]
    assert author.config.browser.engine == "chrome"
    assert suno.front
    assert not extension.closed
    printed = capsys.readouterr()
    assert (printed.out, printed.err) == ("", "Continuing in 30 seconds…\n")
    assert extension.listeners == []


@pytest.fixture
def music(home):
    folder = home / "Music" / "Suno"
    make_audio(folder / f"Song [{CLIP}].wav")
    export(folder / "sunatra-library.json", {CLIP: {"title": "Étude", "liked": True}, OTHER: {"title": "Absent"}})
    return folder


def test_scan_local_matches_the_desktop_index_byte_for_byte(music, tmp_path, capsys):
    desktop = tmp_path / "desktop.json"
    write_local_index(desktop, {CLIP})
    assert cli.main(["scan-local"]) == 0
    captured = capsys.readouterr()
    assert captured.out == desktop.read_text()
    assert "1 songs in 1 files" in captured.err

    output = tmp_path / "cli.json"
    assert cli.main(["scan-local", str(music), "--output", str(output)]) == 0
    assert capsys.readouterr().out == ""
    assert output.read_bytes() == desktop.read_bytes()


def test_folder_that_looks_like_a_number_stays_text(tmp_path, monkeypatch, capsys):
    (tmp_path / "2026").mkdir()
    make_audio(tmp_path / "2026" / f"{CLIP}.wav")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["scan-local", "2026"]) == 0
    assert json.loads(capsys.readouterr().out)["clip_ids"] == [CLIP]


@pytest.mark.parametrize(
    "arguments",
    [
        ["tag", "--apply", "FOLDER"],
        ["tag", "", "--apply"],
        ["collect", "", "--apply"],
        ["collect", "--source=", "--apply"],
        ["scan-local", "/no/such/folder"],
        ["scan-local", "--output"],
        ["songs", "--show", "nonsense"],
        ["download", "abc", "--wait", "soon"],
        ["download", "abc", "--format", "ogg"],
    ],
)
def test_bad_arguments_fail_with_a_message_and_change_nothing(music, arguments, capsys):
    before = {path: path.read_bytes() for path in music.iterdir()}
    assert cli.main([str(music) if item == "FOLDER" else item for item in arguments]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("sunatra-cli: ") and captured.out == ""
    assert {path: path.read_bytes() for path in music.iterdir()} == before


def test_mistyped_flag_is_rejected_before_tags_are_written(music):
    before = {path: path.read_bytes() for path in music.iterdir()}
    with pytest.raises(SystemExit) as error:
        cli.main(["tag", "--apply", "--folde=/elsewhere"])
    assert error.value.code == 2
    assert {path: path.read_bytes() for path in music.iterdir()} == before


def test_tag_previews_then_applies_then_has_nothing_to_do(music, capsys):
    [audio] = scan_audio(music)
    before = audio.path.read_bytes()
    assert cli.main(["tag"]) == 0
    assert audio.path.read_bytes() == before
    assert "1 files would change" in capsys.readouterr().err
    assert cli.main(["tag", "--apply"]) == 0
    assert capsys.readouterr().out == "Tagged 1 of 1 files.\n"
    assert cli.main(["tag"]) == 0
    assert "0 files would change" in capsys.readouterr().err


def test_songs_and_status_report_missing(music, capsys):
    assert cli.main(["songs", "--show", "missing"]) == 0
    assert capsys.readouterr().out == f"{OTHER}\t\tAbsent\n"
    assert cli.main(["songs", "--search", "ÉTUDE", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[CLIP]["files"] == [str(music / f"Song [{CLIP}].wav")]
    assert cli.main(["status", "--json"]) == 0
    counts = json.loads(capsys.readouterr().out)
    assert (counts["on_suno"], counts["on_disk"], counts["missing"]) == (2, 1, 1)


def test_collect_previews_then_moves(music, home, capsys):
    waiting = make_audio(home / "Downloads" / "Suno" / f"New [{OTHER}].wav")
    assert cli.main(["collect"]) == 0
    assert capsys.readouterr().out == f"{waiting}\n" and waiting.exists()
    assert cli.main(["collect", "--apply"]) == 0
    assert (music / waiting.name).exists() and not waiting.exists()


def test_scan_suno_writes_a_library_the_desktop_can_read(tmp_path, monkeypatch, capsys):
    payload = {"schema": "sunatra.library.v1", "clips": {CLIP: {"title": "Étude"}}}
    monkeypatch.setattr(bridge, "scan_with_browser", lambda **_: payload)
    output = tmp_path / "library.json"
    assert cli.main(["scan-suno", "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8")) == payload

    monkeypatch.setattr(bridge, "scan_with_browser", lambda **_: {"error": "signed out"})
    assert cli.main(["scan-suno"]) == 1
    assert "sunatra.library.v1" in capsys.readouterr().err


def test_help_lists_the_command_names_people_type(capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(["--help"])
    assert error.value.code == 0
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert "scan-local" in text and "scan-suno" in text and "METADATA" not in text


def test_command_line_never_needs_tk():
    code = "import sys; sys.modules['tkinter'] = None; import sunatra.cli, sunatra.bridge"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_sleeping_extension_is_opened_by_its_id_and_closed_again():
    page = MagicMock()
    context = SimpleNamespace(pages=[FakePage()], new_page=lambda: page)
    assert bridge._extension_page(context) == (page, True)
    assert page.goto.call_args.args[0] == f"chrome-extension://{bridge._extension_id(extension_folder())}/library.html"
    page.goto.side_effect = RuntimeError("blocked")
    with pytest.raises(ValueError, match="not loaded"):
        bridge._extension_page(context)
    page.close.assert_called_once()


def test_collect_stops_when_the_remembered_folder_is_unavailable(music, home, capsys):
    waiting = make_audio(home / "Downloads" / "Suno" / f"New [{OTHER}].wav")
    lib.remember_folder(home / "unplugged")
    assert cli.main(["collect", "--apply"]) == 1
    assert "unplugged" in capsys.readouterr().err and waiting.exists()


def test_status_of_the_downloads_folder_itself(home, capsys):
    assert cli.main(["status", str(home / "Downloads"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ready_to_collect"] == 0


@pytest.mark.skipif(
    sys.platform == "win32" or getattr(os, "geteuid", lambda: 0)() == 0, reason="needs POSIX permissions"
)
def test_unreadable_subfolder_is_reported_and_the_rest_is_scanned(music, capsys):
    locked = music / ".Trashes"
    locked.mkdir(mode=0)
    try:
        assert cli.main(["scan-local"]) == 0
    finally:
        locked.chmod(0o700)
    captured = capsys.readouterr()
    assert json.loads(captured.out)["clip_ids"] == [CLIP] and ".Trashes" in captured.err


def test_extension_errors_are_shown_without_wrappers():
    shown = bridge._plain_message
    assert shown(RuntimeError("Page.evaluate: Error: No session.\n    at x")) == "No session."
    assert shown(RuntimeError("Page.evaluate: RateLimitError: Slow down.\n    at x")) == "Slow down."
    assert shown(OSError()) == "OSError"
