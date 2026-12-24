"""Unit tests for retries in mm.common.http.

All tests are offline. ``urlopen`` is mocked and waits are recorded, not slept.
"""

from __future__ import annotations

import http.client
import ssl
import urllib.error
from datetime import datetime, timedelta, timezone
from email.message import Message
from email.utils import format_datetime
from unittest.mock import MagicMock, patch

import pytest

from mm.common.http import (
    HTTPError,
    IncompleteResponseError,
    ResponseTooLargeError,
    fetch_bytes,
    post_json,
)
from mm.sources.workspace import authenticate, fetch_osm_xml

_URL = "https://example.com/data"
_BBOX = (-122.5, 49.0, -122.4, 49.1)


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record retry waits instead of sleeping."""
    waits: list[float] = []
    monkeypatch.setattr("mm.common.http.sleep", waits.append)
    return waits


def _response(*reads: bytes | Exception, length: int | None = None) -> MagicMock:
    resp = MagicMock()
    resp.headers = {} if length is None else {"Content-Length": str(length)}
    resp.read.side_effect = [*reads, b""]
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _status(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(_URL, code, "Problem", headers, None)


def _reset() -> ConnectionResetError:
    return ConnectionResetError(10054, "forcibly closed by the remote host")


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.URLError(_reset()),
        http.client.RemoteDisconnected("closed without response"),
        ConnectionAbortedError("aborted"),
        urllib.error.URLError(ssl.SSLEOFError("unexpected EOF")),
        TimeoutError("timed out"),
        urllib.error.URLError(TimeoutError("timed out")),
        _response(b"par", _reset()),
        _response(b"par", http.client.IncompleteRead(b"")),
        _response(b"par", length=8),
    ],
    ids=[
        "reset",
        "disconnected",
        "aborted",
        "tls-eof",
        "timeout",
        "connect-timeout",
        "reset-in-body",
        "incomplete-chunked-body",
        "short-body",
    ],
)
def test_retries_temporary_connection_failure(
    failure: object, sleeps: list[float]
) -> None:
    with patch(
        "urllib.request.urlopen", side_effect=[failure, _response(b"complete")]
    ) as urlopen:
        assert fetch_bytes(_URL) == b"complete"
    assert urlopen.call_count == 2
    assert sleeps == [2]


@pytest.mark.parametrize("code", [429, 502, 503, 504])
def test_retries_temporary_status(code: int, sleeps: list[float]) -> None:
    with patch("urllib.request.urlopen", side_effect=[_status(code), _response(b"ok")]):
        assert fetch_bytes(_URL) == b"ok"
    assert sleeps == [2]


def test_gives_up_after_last_attempt(sleeps: list[float]) -> None:
    with patch(
        "urllib.request.urlopen", side_effect=urllib.error.URLError(_reset())
    ) as urlopen:
        with pytest.raises(HTTPError, match="Request failed for .*forcibly closed"):
            fetch_bytes(_URL)
    assert urlopen.call_count == 4
    assert sleeps == [2, 4, 8]


@pytest.mark.parametrize(
    "failure",
    [
        *(_status(code) for code in (400, 401, 403, 404, 500)),
        urllib.error.URLError(ConnectionRefusedError("refused")),
        urllib.error.URLError(ssl.SSLCertVerificationError("bad certificate")),
    ],
    ids=["400", "401", "403", "404", "500", "refused", "certificate"],
)
def test_does_not_retry_other_failures(failure: Exception, sleeps: list[float]) -> None:
    with patch("urllib.request.urlopen", side_effect=failure) as urlopen:
        with pytest.raises(HTTPError):
            fetch_bytes(_URL)
    assert urlopen.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize("length", [None, 5])
def test_does_not_retry_too_large_response(
    length: int | None, sleeps: list[float]
) -> None:
    with patch(
        "urllib.request.urlopen", return_value=_response(b"12345", length=length)
    ) as urlopen:
        with pytest.raises(ResponseTooLargeError):
            fetch_bytes(_URL, max_bytes=4)
    assert urlopen.call_count == 1
    assert sleeps == []


@pytest.mark.parametrize(
    ("value", "wait"),
    [("10", 10), ("0", 2), ("3600", 60), ("soon", 2)],
    ids=["seconds", "shorter-than-backoff", "capped", "invalid"],
)
def test_retry_after(value: str, wait: float, sleeps: list[float]) -> None:
    with patch(
        "urllib.request.urlopen", side_effect=[_status(429, value), _response(b"ok")]
    ):
        fetch_bytes(_URL)
    assert sleeps == [wait]


def test_retry_after_http_date(sleeps: list[float]) -> None:
    value = format_datetime(
        datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True
    )
    with patch(
        "urllib.request.urlopen", side_effect=[_status(503, value), _response(b"ok")]
    ):
        fetch_bytes(_URL)
    assert sleeps == [pytest.approx(30, abs=5)]


def test_retry_message_has_no_credentials(
    sleeps: list[float], capsys: pytest.CaptureFixture[str]
) -> None:
    with patch(
        "urllib.request.urlopen",
        side_effect=[urllib.error.URLError(_reset()), _response(b"ok")],
    ):
        fetch_bytes(
            "https://user:secret@example.com/data?token=secret",
            headers={"Authorization": "Basic secret"},
        )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "Connection dropped for example.com/data; retrying in 2 seconds "
        "(attempt 2 of 4)\n"
    )


def test_post_is_not_retried_by_default(sleeps: list[float]) -> None:
    with patch(
        "urllib.request.urlopen", side_effect=urllib.error.URLError(_reset())
    ) as urlopen:
        with pytest.raises(HTTPError):
            post_json(_URL, {})
    assert urlopen.call_count == 1
    assert sleeps == []


def test_login_is_retried(
    sleeps: list[float], capsys: pytest.CaptureFixture[str]
) -> None:
    with patch(
        "urllib.request.urlopen",
        side_effect=[
            urllib.error.URLError(_reset()),
            _response(b'{"access_token":"token"}'),
        ],
    ):
        assert authenticate("prod", "test-user", "test-password") == "token"
    assert sleeps == [2]
    message = capsys.readouterr().err
    assert "test-user" not in message
    assert "test-password" not in message


def test_map_splits_server_error_without_waiting(sleeps: list[float]) -> None:
    with patch(
        "urllib.request.urlopen",
        side_effect=[_status(504), *(_response(b"<osm/>") for _ in range(4))],
    ) as urlopen:
        fetch_osm_xml("prod", 931, _BBOX, "key")
    assert urlopen.call_count == 5
    assert sleeps == []


def test_map_retries_server_error_when_it_cannot_split(sleeps: list[float]) -> None:
    with (
        patch("mm.sources.workspace._MAX_MAP_SERVER_ERROR_SPLIT_DEPTH", 0),
        patch(
            "urllib.request.urlopen",
            side_effect=[_status(503), _response(b"<osm/>")],
        ),
    ):
        assert fetch_osm_xml("prod", 931, _BBOX, "key") == b"<osm/>"
    assert sleeps == [2]


def test_map_splits_incomplete_tile_without_waiting(sleeps: list[float]) -> None:
    with patch(
        "urllib.request.urlopen",
        side_effect=[
            _response(b"<osm>", length=99),
            _response(b"<osm>", length=99),
            *(_response(b"<osm/>") for _ in range(4)),
        ],
    ) as urlopen:
        fetch_osm_xml("prod", 931, _BBOX, "key")
    assert urlopen.call_count == 6
    assert sleeps == []


def test_map_reports_incomplete_tile_at_maximum_depth(sleeps: list[float]) -> None:
    with (
        patch("mm.sources.workspace._MAX_MAP_SPLIT_DEPTH", 0),
        patch("mm.sources.workspace._MAX_MAP_SERVER_ERROR_SPLIT_DEPTH", 0),
        patch(
            "urllib.request.urlopen",
            side_effect=lambda *_, **__: _response(b"<osm>", length=99),
        ),
    ):
        with pytest.raises(ValueError, match="remained truncated") as caught:
            fetch_osm_xml("prod", 931, _BBOX, "key")
    assert isinstance(caught.value.__cause__, IncompleteResponseError)
    assert sleeps == []
