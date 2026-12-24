"""
mm.common.http — HTTP utilities for the Mapping Momentum pipeline.

Provides ``fetch_bytes``, ``fetch_json``, and ``post_json`` as thin wrappers around
``urllib`` so the rest of the codebase never imports ``urllib`` directly.
All three raise ``HTTPError`` on non-2xx responses or connection failures.
Temporary failures are retried with a growing wait before the error is raised.
"""

from __future__ import annotations

import http.client
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Collection
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import sleep
from typing import Any

_USER_AGENT = "mapping-momentum/1.0 (github.com/taskarcenteratuw/mapping-momentum)"
_MAX_RESPONSE_BYTES = 25 * 1024 * 1024
_READ_CHUNK_BYTES = 64 * 1024

RETRY_STATUSES = frozenset({429, 502, 503, 504})
_MAX_ATTEMPTS = 4
_FIRST_RETRY_WAIT_SECONDS = 2.0  # Doubles on each retry: 2, 4, and 8 seconds.
_MAX_RETRY_AFTER_SECONDS = 60.0
# A refused connection or failed certificate check is not a dropped connection.
_DROPPED_CONNECTION_ERRORS = (
    ConnectionResetError,  # Includes http.client.RemoteDisconnected.
    ConnectionAbortedError,
    BrokenPipeError,
    ssl.SSLEOFError,
)


class HTTPError(OSError):
    """Raised when an HTTP request returns a non-2xx response or the
    connection fails."""


class ResponseTooLargeError(HTTPError):
    """Raised when a response body exceeds its configured byte limit."""


class IncompleteResponseError(HTTPError):
    """Raised when a response body ends before it is complete."""


def fetch_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30,
    max_bytes: int = _MAX_RESPONSE_BYTES,
    data: bytes | None = None,
    retry_statuses: Collection[int] = RETRY_STATUSES,
    retry_incomplete: bool = True,
    retry_post: bool = False,
) -> bytes:
    """Fetch the response body from *url* as raw bytes.

    Dropped connections, timeouts, incomplete bodies, and *retry_statuses* are
    tried up to ``_MAX_ATTEMPTS`` times. Other failures are raised immediately.

    Parameters
    ----------
    url:
        The URL to request (GET).
    headers:
        Optional additional request headers.  ``User-Agent`` is always
        set automatically.
    timeout:
        Socket timeout in seconds (default: 30).
    max_bytes:
        Maximum response size in bytes. Callers handling large, structured
        API payloads may provide a higher endpoint-specific limit.
    data:
        Optional request body. When provided, ``urllib`` sends a POST request.
    retry_statuses:
        HTTP status codes to retry. Callers with their own recovery for a
        status can leave it out.
    retry_incomplete:
        Whether to retry a body that ends early.
    retry_post:
        Whether to retry when *data* is provided. Set this only for requests
        that are safe to repeat.

    Raises
    ------
    HTTPError
        If the server returns a non-2xx status code or the connection
        fails.
    ResponseTooLargeError
        If the response body exceeds *max_bytes*.
    IncompleteResponseError
        If the response body ends early.
    """
    all_headers: dict[str, str] = {"User-Agent": _USER_AGENT}
    if headers:
        all_headers.update(headers)
    attempts = _MAX_ATTEMPTS if data is None or retry_post else 1
    attempt = 1
    while True:
        retry_after: float | None = None
        try:
            req = urllib.request.Request(url, data=data, headers=all_headers)
            return _fetch_once(req, timeout=timeout, max_bytes=max_bytes)
        except urllib.error.HTTPError as exc:
            error = HTTPError(f"HTTP {exc.code} from {url}: {exc.reason}")
            cause: Exception = exc
            retry = exc.code in retry_statuses
            problem = f"HTTP {exc.code}"
            retry_after = _retry_after_seconds(exc)
            exc.close()
        except IncompleteResponseError as exc:
            error, cause = exc, exc
            retry = retry_incomplete
            problem = "Incomplete response"
        except (
            urllib.error.URLError,
            TimeoutError,
            *_DROPPED_CONNECTION_ERRORS,
        ) as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            cause = exc
            if isinstance(reason, TimeoutError):
                error = HTTPError(
                    f"Request to {url} timed out after {timeout:g} seconds: {reason}"
                )
                retry = True
                problem = "Request timed out"
            else:
                error = HTTPError(f"Request failed for {url}: {reason}")
                retry = isinstance(reason, _DROPPED_CONNECTION_ERRORS)
                problem = "Connection dropped"

        if not retry or attempt >= attempts:
            if error is cause:
                raise error
            raise error from cause

        wait = _FIRST_RETRY_WAIT_SECONDS * 2 ** (attempt - 1)
        if retry_after is not None:
            wait = max(wait, min(retry_after, _MAX_RETRY_AFTER_SECONDS))
        attempt += 1
        # stderr keeps this out of JSON that commands print to stdout.
        print(
            f"{problem} for {_loggable_url(url)}; retrying in {wait:.0f} seconds "
            f"(attempt {attempt} of {attempts})",
            file=sys.stderr,
            flush=True,
        )
        sleep(wait)


def _fetch_once(
    req: urllib.request.Request, *, timeout: float, max_bytes: int
) -> bytes:
    """Make one request and return its complete body."""
    url = req.full_url
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        expected: int | None = None
        content_length = resp.headers.get("Content-Length")
        if content_length is not None:
            try:
                expected = int(content_length)
            except ValueError:
                # Ignore malformed advisory headers and enforce the limit
                # while reading the body below.
                pass
        if expected is not None and expected > max_bytes:
            raise ResponseTooLargeError(
                f"Response from {url} exceeds the {max_bytes} byte limit"
            )

        chunks: list[bytes] = []
        total = 0
        while True:
            try:
                chunk = resp.read(_READ_CHUNK_BYTES)
            except http.client.IncompleteRead as exc:
                raise IncompleteResponseError(
                    f"Response from {url} ended early: {exc}"
                ) from exc
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ResponseTooLargeError(
                    f"Response from {url} exceeds the {max_bytes} byte limit"
                )
            chunks.append(chunk)

        # Sized reads return a short body without an error when the connection
        # closes early. Content-Length does not apply to chunked responses.
        if (
            expected is not None
            and total < expected
            and resp.headers.get("Transfer-Encoding") is None
        ):
            raise IncompleteResponseError(
                f"Response from {url} ended early: received {total} of {expected} bytes"
            )
        return b"".join(chunks)


def _retry_after_seconds(exc: urllib.error.HTTPError) -> float | None:
    """Return the wait requested by a ``Retry-After`` header, if it is valid."""
    value = exc.headers.get("Retry-After") if exc.headers else None
    if value is None:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _loggable_url(url: str) -> str:
    """Return the host and path of *url*, without any login or query string."""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.hostname or ''}{parts.path}"


def fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
) -> object:
    """Fetch JSON from *url* and return the decoded Python object.

    Parameters
    ----------
    url:
        The URL to request (GET).
    headers:
        Optional additional request headers.
    timeout:
        Socket timeout in seconds (default: 30).

    Raises
    ------
    HTTPError
        If the server returns a non-2xx status code or the connection
        fails.
    json.JSONDecodeError
        If the response body is not valid JSON.
    """
    raw = fetch_bytes(url, headers=headers, timeout=timeout)
    return json.loads(raw)


def post_json(
    url: str,
    payload: Any,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30,
    retry: bool = False,
) -> object:
    """POST a JSON payload to *url* and decode the JSON response.

    Set *retry* only when the request is safe to repeat.
    """
    request_headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if headers:
        request_headers.update(headers)
    raw = fetch_bytes(
        url,
        headers=request_headers,
        timeout=timeout,
        data=json.dumps(payload).encode("utf-8"),
        retry_post=retry,
    )
    return json.loads(raw)
