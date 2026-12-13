"""The findings files of the newest model tags, fetched from GitHub and kept in a folder.
LIVE.md owns what their routes answer."""

import http.client
import json
import logging
import os
import re
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

_log = logging.getLogger(__name__)

API = "https://api.github.com"
CHECK_EVERY = 600.0  # Seconds between two asks of GitHub for the same file.
_TIMEOUT_S = 10.0

REPOSITORY = "rails49/rails49"
# Each findings file, by the model tags of the repository that publish it.
FILES = {
    "scored-positions.json": re.compile(r"classifier-model-\d{4}-\d{2}-\d{2}[b-z]?"),
    "predictions.json": re.compile(r"detector-model-\d{4}-\d{2}-\d{2}[b-z]?"),
}


class Findings:
    """The findings files kept in ``folder``. ``get`` asks GitHub at ``api`` for a newer model
    tag first, at most once in ``CHECK_EVERY`` seconds for each file."""

    def __init__(
        self, folder: Path, api: str = API, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.folder = folder
        self.api = api
        self._clock = clock
        self._asked: dict[str, float] = {}
        self._lock = threading.Lock()

    def get(self, name: str) -> tuple[str, bytes] | None:
        """The model tag and the bytes of the findings file ``name``, or None when there is none:
        GitHub has no model tag whose release holds it, or nothing is kept and GitHub cannot be
        reached."""
        with self._lock:
            now = self._clock()
            if name not in self._asked or now - self._asked[name] >= CHECK_EVERY:
                self._asked[name] = now
                self._fetch(name)
            try:
                tag = (self.folder / f"{name}.tag").read_text()
                return tag, (self.folder / name).read_bytes()
            except FileNotFoundError:
                return None

    def _fetch(self, name: str) -> None:
        """Keep the file of the newest model tag of ``FILES[name]`` whose release holds ``name``,
        or keep none when no such release holds it. The list of releases is read page by page
        until a page holds such a release. On a failure, what is kept stays."""
        url: str | None = f"{self.api}/repos/{REPOSITORY}/releases?per_page=100"
        holding: list[tuple[str, str, str]] = []
        try:
            while url and not holding:
                with _open(url, {"Accept": "application/vnd.github+json"}) as response:
                    releases = json.loads(response.read())
                    url = _next_page(response.headers.get("Link"))
                holding = [
                    (release["published_at"], release["tag_name"], asset["browser_download_url"])
                    for release in releases
                    if not release["draft"]
                    and release["published_at"]
                    and FILES[name].fullmatch(release["tag_name"])
                    for asset in release["assets"]
                    if asset["name"] == name
                ]
            if not holding:
                (self.folder / name).unlink(missing_ok=True)
                (self.folder / f"{name}.tag").unlink(missing_ok=True)
                return
            _, tag, download = max(holding)
            tag_file = self.folder / f"{name}.tag"
            if tag_file.is_file() and tag_file.read_text() == tag:
                return
            body = _get(download)
            self.folder.mkdir(parents=True, exist_ok=True)
            _replace(self.folder / name, body)
            _replace(tag_file, tag.encode())
        except (OSError, ValueError, KeyError, TypeError) as error:
            _log.warning("fetching %s from %s failed: %s", name, self.api, error)


def _open(url: str, headers: dict[str, str] | None = None) -> http.client.HTTPResponse:
    request = urllib.request.Request(url, headers=headers or {})
    return urllib.request.urlopen(request, timeout=_TIMEOUT_S)


def _get(url: str) -> bytes:
    with _open(url) as response:
        return response.read()


def _next_page(link: str | None) -> str | None:
    """The next page a ``Link`` header names, or None on the last page."""
    found = re.search(r'<([^>]+)>;\s*rel="next"', link or "")
    return found[1] if found else None


def _replace(path: Path, body: bytes) -> None:
    """Write ``path`` under a dot name and rename it, so a reader never sees half a file."""
    part = path.with_name(f".{path.name}.part")
    part.write_bytes(body)
    os.replace(part, path)
