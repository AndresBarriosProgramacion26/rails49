"""The box's copy of the corpus: a clone of r49 in a folder of its own, outside control's store.
LIVE.md owns what its routes answer."""

import hashlib
import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import r49

from occupancy_service.archive_writer import MANIFEST, ArchiveWriter, can_name
from occupancy_service.findings import API, Findings

_log = logging.getLogger(__name__)

REMOTE = "https://github.com/rails49/r49"
_ARCHIVES = "archives"


@dataclass(frozen=True)
class CorpusArchive:
    """An archive of the copy: its path under ``archives/``, its id and its railroad's name."""

    path: str
    id: str
    name: str | None


@dataclass(frozen=True)
class Checked:
    """A checked point of an image of an archive, with its reason, or None where it has none."""

    image: str
    x: float
    y: float
    reason: str | None


@dataclass(frozen=True)
class ArchiveStatistics:
    """An archive of the copy with its statistics: its path under
    ``archives/``, the DPT ``rails49-r49`` fits for its calibration, or None where the calibration
    gives none, the SHA-256 of its reference image, or None with no such file, and the checked
    points of its images in order of path."""

    path: str
    dpt: float | None
    reference_sha256: str | None
    checked: list[Checked]


@dataclass(frozen=True)
class Changes:
    """The files of the copy added or changed since ``commit``, and those removed, each in order of
    its path under ``archives/``."""

    commit: str
    changed: list[str]
    deleted: list[str]


class FetchFailed(Exception):
    """Fetching the remote failed. The message is git's reason."""


class Unsent(Exception):
    """The copy holds changes the fetched ``main`` does not: ``files``, by path under
    ``archives/``."""

    def __init__(self, files: list[str]) -> None:
        super().__init__(files)
        self.files = files


class Corpus:
    """The clone of ``remote`` in ``folder``. ``start`` clones it there when the folder is empty or
    absent, and leaves a folder that holds a clone as it is. A clone that fails is tried again
    every ``retry_s`` seconds. Until one succeeds there is no copy. ``findings`` keeps the findings
    files fetched from GitHub at ``api`` in the folder beside the clone, ``<folder>-findings``, so
    the clone never holds them."""

    def __init__(
        self,
        folder: Path,
        remote: str = REMOTE,
        api: str = API,
        clock: Callable[[], float] = time.monotonic,
        retry_s: float = 60.0,
    ) -> None:
        self.folder = folder
        self.remote = remote
        self._retry_s = retry_s
        self.findings = Findings(folder.with_name(f"{folder.name}-findings"), api, clock)
        self._ready = threading.Event()
        self._writers: dict[str, ArchiveWriter] = {}
        self._lock = threading.Lock()
        self._following = threading.Lock()
        self._saving = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._prepare, name="corpus", daemon=True).start()

    def ready(self) -> bool:
        """Whether there is a copy."""
        return self._ready.is_set()

    def commit(self) -> str:
        """The commit the copy is at."""
        return self._git("rev-parse", "HEAD")

    def archives(self) -> list[CorpusArchive]:
        """Every archive under ``archives/``, in order of path."""
        found = []
        for path, folder in self._folders():
            manifest = r49.parse_manifest((folder / MANIFEST).read_bytes())
            found.append(CorpusArchive(path, manifest.id, manifest.layout.name))
        return found

    def statistics(self) -> list[ArchiveStatistics]:
        """Every archive under ``archives/``, in order of path, with its statistics."""
        found = []
        for path, folder in self._folders():
            archive = r49.load(folder)
            reference = archive.image(archive.manifest.reference)
            checked = [
                Checked(image.filename, point.x, point.y, point.reason)
                for image in archive.images
                for point in image.checked
            ]
            found.append(
                ArchiveStatistics(
                    path,
                    r49.calibration_fit(archive.manifest).dpt,
                    None if reference is None else hashlib.sha256(reference).hexdigest(),
                    checked,
                )
            )
        return found

    def _folders(self) -> list[tuple[str, Path]]:
        """Each archive under ``archives/``, in order of path: its path there and its folder."""
        root = self.folder / _ARCHIVES
        return [
            (manifest.parent.relative_to(root).as_posix(), manifest.parent)
            for manifest in sorted(root.glob(f"*/*.r49/{MANIFEST}"))
        ]

    def changes(self) -> Changes:
        """The files under ``archives/`` that differ from the commit the copy is at. A dot path,
        such as a save's file still being written, is none of them."""
        commit = self.commit()
        listed = self._git(
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--no-renames",
            _ARCHIVES,
            strip=False,
        )
        changed, deleted = [], []
        for entry in filter(None, listed.split("\0")):
            status, path = entry[:2], entry[3:].removeprefix(f"{_ARCHIVES}/")
            if any(segment.startswith(".") for segment in path.split("/")):
                continue
            (deleted if "D" in status else changed).append(path)
        return Changes(commit, sorted(changed), sorted(deleted))

    def follow_main(self, discard: bool = False) -> str:
        """Fetch the remote and bring the copy to its ``main``, and return that commit. Unless
        ``discard``, raise ``Unsent`` and leave the copy while it holds a change ``main`` does not:
        a changed file with other bytes than ``main``'s, or a deleted file ``main`` still holds. A
        fetch that fails raises ``FetchFailed`` and leaves the copy. A save to an archive of the
        copy waits while the copy is checked and brought to ``main``, and the file it is writing,
        a dot path, stays."""
        with self._following:
            try:
                self._git("fetch", "--quiet", "origin", "main")
            except subprocess.CalledProcessError as error:
                raise FetchFailed(error.stderr.strip()) from None
            main = self._git("rev-parse", "FETCH_HEAD")
            with self._saving:
                if not discard:
                    unsent = self._unsent(main)
                    if unsent:
                        raise Unsent(unsent)
                self._git("reset", "--quiet", "--hard", main)
                self._git("clean", "--quiet", "-fd", "--exclude=.*")
            return main

    def _unsent(self, main: str) -> list[str]:
        changes = self.changes()
        held = {}
        for entry in filter(
            None, self._git("ls-tree", "-r", "-z", main, _ARCHIVES, strip=False).split("\0")
        ):
            mode_type_blob, path = entry.split("\t", 1)
            held[path.removeprefix(f"{_ARCHIVES}/")] = mode_type_blob.split()[2]
        paths = [f"{_ARCHIVES}/{path}" for path in changes.changed]
        blobs = self._git("hash-object", "--", *paths).split() if paths else []
        unsent = [
            path
            for path, blob in zip(changes.changed, blobs, strict=True)
            if held.get(path) != blob
        ]
        unsent += [path for path in changes.deleted if path in held]
        return sorted(unsent)

    def _git(self, *args: str, strip: bool = True) -> str:
        return _git("-C", str(self.folder), *args, strip=strip)

    def archive(self, path: str) -> tuple[Path, ArchiveWriter] | None:
        """The folder of the archive at ``path`` under ``archives/``, and its writer, which accepts
        a layout change under the same id. None when the copy holds no archive there."""
        handle, _, name = path.partition("/")
        folder = self.folder / _ARCHIVES / path
        if not (
            handle and name.endswith(".r49") and can_name(path) and (folder / MANIFEST).is_file()
        ):
            return None
        with self._lock:
            if path not in self._writers:
                self._writers[path] = ArchiveWriter(
                    lambda: folder, lambda: None, refuse_same_id_change=False, lock=self._saving
                )
            return folder, self._writers[path]

    def _prepare(self) -> None:
        if (self.folder / ".git").exists():
            self._ready.set()
            return
        if self.folder.exists() and any(self.folder.iterdir()):
            _log.error("no copy of the corpus: %s holds files and no clone", self.folder)
            return
        while True:
            _log.info("cloning %s into %s", self.remote, self.folder)
            try:
                _git("clone", "--quiet", self.remote, str(self.folder))
                break
            except (OSError, subprocess.CalledProcessError) as error:
                reason = getattr(error, "stderr", None) or error
                _log.error("no copy of the corpus: cloning %s failed: %s", self.remote, reason)
            time.sleep(self._retry_s)
        self._ready.set()


def _git(*args: str, strip: bool = True) -> str:
    # A remote that asks for a password fails.
    done = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        check=True,
        env=os.environ | {"GIT_TERMINAL_PROMPT": "0"},
    )
    return done.stdout.strip() if strip else done.stdout
