"""Checking whether a newer version of RDG Checker has been released on GitHub.

The program asks the GitHub API for the newest release of its repository
(``GET /repos/<owner>/<repo>/releases/latest``) and compares the release's tag (``v2.5.0``) with
:data:`check_gif.__version__`. It only tells the user and opens the release page: nothing is
downloaded or installed.

* No token: GitHub allows 60 such requests an hour from one IP address; the app asks at start and
  then once a day. Nothing about the user is sent, only a ``User-Agent`` with the program's version.
* ``releases/latest`` never returns drafts or pre-releases; they are ignored here as well, and so is
  a tag that is not a plain version (``v2.5.0-rc1``, ``nightly``).
* A repository without releases answers 404: that is "nothing newer", not an error.

``updates.json`` (next to the settings) remembers the newest version the user has already been
told about, so a new version is announced once, not at every start::

    {"version": 1, "notified_version": "2.5.0"}

``CHECK_GIF_UPDATES_URL`` points the check at another server, e.g. a local imitation of GitHub.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import requests

from check_gif import REPOSITORY_NAME, REPOSITORY_OWNER, REPOSITORY_URL, __version__
from check_gif.i18n import tr
from check_gif.storage import atomic_write_text

log = logging.getLogger(__name__)

DEFAULT_URL = f"https://api.github.com/repos/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/latest"
URL = os.environ.get("CHECK_GIF_UPDATES_URL", DEFAULT_URL)
# Opened when the release's own address is not one of this repository's release pages.
RELEASES_PAGE_URL = f"{REPOSITORY_URL}/releases/latest"
# How often a running program asks again (it also asks at every start).
CHECK_INTERVAL_SECONDS = 24 * 60 * 60
# After a failed check (e.g. no network yet right after the computer started): ask again sooner.
RETRY_AFTER_ERROR_SECONDS = 60 * 60

# (connect timeout, read timeout) in seconds.
TIMEOUT = (5, 15)
# The answer is a few KB (more with a long description); anything far bigger is not read.
MAX_RESPONSE_BYTES = 1024 * 1024
USER_AGENT = f"RDG-Checker/{__version__}"
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

# "2.5.0", "v2.5.0", "V2.5" (a missing part counts as 0). Nothing after the numbers: "2.5.0-rc1"
# and "2.5.0.dev1" are pre-releases, which are never offered.
_VERSION = re.compile(r"[vV]?(\d+)\.(\d+)(?:\.(\d+))?")

STATE_SCHEMA_VERSION = 1

Version = tuple[int, int, int]


class UpdateError(Exception):
    """The update check failed; the message is for the user, in the current language."""


def parse_version(text: str) -> Version | None:
    """``(major, minor, patch)`` of a version or tag, or None if it is not a plain version."""
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def format_version(version: Version) -> str:
    return ".".join(map(str, version))


# check_gif.__version__ must stay a plain version (tests/test_updates.py checks it): otherwise this
# would be 0.0.0 and every release would look newer.
CURRENT_VERSION: Version = parse_version(__version__) or (0, 0, 0)


@dataclass(frozen=True, slots=True)
class Release:
    version: Version
    tag: str
    page_url: str

    @property
    def version_text(self) -> str:
        return format_version(self.version)


@dataclass(frozen=True, slots=True)
class UpdateCheck:
    """The newest release (None: the repository has none yet) and whether it is newer than this program."""

    latest: Release | None
    current: Version = CURRENT_VERSION

    @property
    def update_available(self) -> bool:
        return self.latest is not None and self.latest.version > self.current


def release_page_url(url: object) -> str:
    """``url`` if it is a release page of this repository on github.com, otherwise the releases page.

    The answer comes from the network: whatever it says, the browser only ever opens this project's
    own pages, never an address someone slipped in.
    """
    if isinstance(url, str):
        parts = urlsplit(url)
        path = parts.path.split("/")
        if (
            parts.scheme == "https"
            and parts.hostname == "github.com"
            and parts.port is None
            and not parts.username
            and not parts.password
            and len(path) >= 4
            and path[0] == ""
            and path[1].lower() == REPOSITORY_OWNER.lower()
            and path[2].lower() == REPOSITORY_NAME.lower()
            and path[3] == "releases"
        ):
            return url
    return RELEASES_PAGE_URL


def fetch_latest_release(
    url: str = URL,
    *,
    session: requests.Session | None = None,
    timeout: float | tuple[float, float] = TIMEOUT,
) -> Release | None:
    """The newest release, or None if there is none (or none with a plain version tag).

    Raises UpdateError when GitHub cannot be asked or answers something unexpected.
    """
    http = session or requests.Session()
    try:
        with http.get(url, timeout=timeout, headers=HEADERS, stream=True) as response:
            if response.status_code == requests.codes.not_found:
                log.info("No releases published at %s", url)
                return None
            if response.status_code in (requests.codes.forbidden, requests.codes.too_many_requests) and (
                response.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in response.headers
            ):
                raise UpdateError(tr("updates.error.rate_limit"))
            if response.status_code >= 400:
                log.warning("GitHub answered %s for %s", response.status_code, url)
                raise UpdateError(tr("updates.error.status", status=response.status_code))
            content = _read_limited(response)
    except requests.RequestException as exc:
        # The details (a long text with the address and the socket error) go to the log only.
        log.warning("Cannot reach %s: %s", url, exc)
        raise UpdateError(tr("updates.error.download")) from exc
    finally:
        if session is None:
            http.close()
    return _parse_release(content)


def _read_limited(response: requests.Response) -> bytes:
    chunks = []
    size = 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise UpdateError(tr("updates.error.invalid"))
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_release(content: bytes) -> Release | None:
    try:
        data = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        log.warning("The release information is not JSON: %s", exc)
        raise UpdateError(tr("updates.error.invalid")) from exc
    if not isinstance(data, dict) or not isinstance(data.get("tag_name"), str):
        log.warning("The release information has no tag_name: %.200r", data)
        raise UpdateError(tr("updates.error.invalid"))
    tag = data["tag_name"]
    if data.get("draft") is True or data.get("prerelease") is True:
        log.info("Ignoring release %s: draft or pre-release", tag)
        return None
    version = parse_version(tag)
    if version is None:
        log.info("Ignoring release %s: the tag is not a version", tag)
        return None
    return Release(version, tag, release_page_url(data.get("html_url")))


def check_for_update(url: str = URL, *, current: Version = CURRENT_VERSION, **kwargs: object) -> UpdateCheck:
    return UpdateCheck(fetch_latest_release(url, **kwargs), current)  # type: ignore[arg-type]


# --- the version the user has been told about (updates.json) -------------------------------------
def load_notified_version(path: Path) -> Version | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        log.warning("Cannot read %s (%s), ignoring it", path, exc)
        return None
    if not isinstance(data, dict) or data.get("version") != STATE_SCHEMA_VERSION:
        log.warning("File %s has an unsupported content, ignoring it", path)
        return None
    notified = data.get("notified_version")
    return parse_version(notified) if isinstance(notified, str) else None


def save_notified_version(path: Path, version: Version) -> None:
    data = {"version": STATE_SCHEMA_VERSION, "notified_version": format_version(version)}
    atomic_write_text(path, json.dumps(data, indent=2) + "\n")
