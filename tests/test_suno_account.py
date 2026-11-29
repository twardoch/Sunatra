# this_file: tests/test_suno_account.py
"""Exercise the read-only account adapter with sanitized provider responses."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from sunatra.catalogue import parse_library
from sunatra.suno_account import AccountLibraryError, load_account_library, load_download_credits

CLIP_ID = "12345678-90ab-4cde-8fab-1234567890ab"


@pytest.fixture
def cli(monkeypatch):
    run = Mock()
    monkeypatch.setattr("sunatra.suno_account.subprocess.run", run)
    return run


def result(page):
    return subprocess.CompletedProcess([], 0, json.dumps(page), "")


def test_library_follows_empty_pages_and_exports_only_catalogue_fields(cli):
    item = {
        "id": CLIP_ID.upper(),
        "title": "Étude",
        "handle": "artist",
        "created_at": "2026-11-29T10:00:00Z",
        "cover_image_url": "https://cdn2.suno.ai/image.jpg",
        "audio_url": "private",
        "song_url": "private",
        "liked": False,
        "metadata": {"duration": 30.5, "lyrics": "A line", "style": "Jazz", "model": "v5", "access_token": "private"},
    }
    cli.side_effect = [
        result({"items": [], "next_cursor": "-next"}),
        result({"items": [item], "next_cursor": "finish"}),
        result({"items": [item]}),
    ]

    envelope = load_account_library()

    assert parse_library(envelope) == {
        CLIP_ID: {
            "title": "Étude",
            "artist": "artist",
            "created_at": "2026-11-29T10:00:00Z",
            "cover_url": "https://cdn2.suno.ai/image.jpg",
            "duration": 30.5,
            "liked": False,
            "lyrics": "A line",
            "tags": "Jazz",
            "model": "v5",
        }
    }
    command = ["mcx-suno-mcpo", "library-list", "--limit", "50"]
    assert [call.args[0] for call in cli.call_args_list] == [
        command,
        [*command, "--cursor=-next"],
        [*command, "--cursor=finish"],
    ]
    assert all(call.kwargs["env"]["CLITW_MCP_NONINTERACTIVE"] == "1" for call in cli.call_args_list)
    assert all(call.kwargs["stdin"] == subprocess.DEVNULL for call in cli.call_args_list)


@pytest.mark.parametrize(
    "bad_page",
    [
        {"items": [], "next_cursor": "again"},
        {"items": [], "next_cursor": False},
        {"items": ""},
        {"items": [{}]},
        {"items": [{"id": CLIP_ID, "liked": "false"}]},
        {"items": [{"id": CLIP_ID, "metadata": {"duration": float("nan")}}]},
        {"items": [{"id": CLIP_ID, "metadata": []}]},
        {"items": [{"id": CLIP_ID, "title": "Changed"}]},
        {"error": "denied"},
    ],
)
def test_invalid_second_page_rejects_the_whole_import(cli, bad_page):
    cli.side_effect = [
        result({"items": [{"id": CLIP_ID, "title": "Original"}], "next_cursor": "again"}),
        result(bad_page),
    ]
    with pytest.raises(AccountLibraryError, match="page 2"):
        load_account_library()


@pytest.mark.parametrize(
    ("failure", "guidance"),
    [
        (FileNotFoundError(), "PATH"),
        (subprocess.TimeoutExpired(["private"], timeout=30), "timed out"),
        (subprocess.CompletedProcess([], 1, "", "HTTP 401 private"), "auth oauth"),
        (subprocess.CompletedProcess([], 1, "", "HTTP 429 private"), "rate limit"),
        (subprocess.CompletedProcess([], 0, "private", ""), "invalid JSON"),
        (subprocess.CompletedProcess([], 0, '{"items": [], "items": []}', ""), "invalid JSON"),
    ],
)
def test_cli_failure_reports_guidance_without_private_output(cli, failure, guidance):
    cli.side_effect = [failure]
    with pytest.raises(AccountLibraryError, match=guidance) as error:
        load_account_library()
    assert "private" not in str(error.value)


def test_empty_library_is_valid(cli):
    cli.return_value = result({"items": [], "next_cursor": None})
    assert parse_library(load_account_library()) == {}


@pytest.mark.parametrize("cover", ["https://cdn2.suno.ai/image.jpg?signature=private", "https://example.org/image.jpg"])
def test_cover_must_match_shared_catalogue_policy(cli, cover):
    cli.return_value = result({"items": [{"id": CLIP_ID, "cover_image_url": cover}]})
    assert parse_library(load_account_library()) == {CLIP_ID: {}}


def test_scan_deadline_never_starts_the_next_page(cli, monkeypatch):
    monkeypatch.setattr("sunatra.suno_account.monotonic", Mock(side_effect=[0, 899, 900]))
    cli.return_value = result({"items": [], "next_cursor": "second"})

    with pytest.raises(AccountLibraryError, match="timed out at page 2"):
        load_account_library()

    cli.assert_called_once()
    assert cli.call_args.kwargs["timeout"] == 1


@pytest.mark.parametrize(
    ("valid", "invalid"),
    [
        ({"metadata": {"duration": 1}}, {"metadata": {"duration": True}}),
        ({"liked": False}, {"liked": 0}),
    ],
)
def test_malformed_duplicate_is_rejected_before_value_comparison(cli, valid, invalid):
    cli.return_value = result({"items": [{"id": CLIP_ID, **valid}, {"id": CLIP_ID, **invalid}]})

    with pytest.raises(AccountLibraryError, match="page 1"):
        load_account_library()


def test_account_import_cancelled_before_first_request(cli):
    with pytest.raises(AccountLibraryError, match="was cancelled"):
        load_account_library(cancelled=lambda: True)

    cli.assert_not_called()


@pytest.mark.parametrize("cursor", ["second", None])
def test_account_import_cancelled_during_read_discards_page(cli, cursor):
    cancelled = Mock(side_effect=[False, True])
    cli.return_value = result({"items": [{"id": CLIP_ID}], "next_cursor": cursor})

    with pytest.raises(AccountLibraryError, match="was cancelled"):
        load_account_library(cancelled=cancelled)
    cli.assert_called_once()


@pytest.mark.parametrize(("display_name", "artist"), [(None, "handle"), ("", ""), ("Artist", "Artist")])
def test_account_artist_falls_back_to_handle_only_for_null_name(cli, display_name, artist):
    cli.return_value = result({"items": [{"id": CLIP_ID, "display_name": display_name, "handle": "handle"}]})

    assert parse_library(load_account_library()) == {CLIP_ID: {"artist": artist}}


@pytest.mark.parametrize("balance", [0, 12])
def test_reads_only_the_download_credit_balance(cli, balance):
    cli.return_value = result(
        {
            "suno_account": {"download_credits_remaining": balance, "credits_remaining": 100},
            "visuals": {"credits_remaining": 100},
        }
    )

    assert load_download_credits() == balance
    assert cli.call_args.args[0] == ["mcx-suno-mcpo", "account-usage"]
    assert cli.call_args.kwargs["timeout"] == 30
    assert cli.call_args.kwargs["env"]["CLITW_MCP_NONINTERACTIVE"] == "1"


@pytest.mark.parametrize("balance", [None, True, -1, 4.0, "4"])
def test_download_credit_balance_rejects_invalid_types_and_negative_values(cli, balance):
    cli.return_value = result({"suno_account": {"download_credits_remaining": balance}})

    with pytest.raises(AccountLibraryError, match="valid download credit balance"):
        load_download_credits()
