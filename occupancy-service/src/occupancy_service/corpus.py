"""The box's copy of the corpus: a clone of r49 in a folder of its own, outside control's store.
LIVE.md owns what its routes answer."""

import hashlib
import logging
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
    """What the editor's statistics table needs of an archive of the copy: its path under
    ``archives/``, the DPT ``rails49-r49`` fits for its calibration, or None where the calibration
    gives none, the SHA-256 of its reference image, or None with no such file, and the checked
    points of its images in order of path."""

    path: str
    dpt: float | None
    reference_sha256: str | None
    checked: list[Checked]


class Corpus:
    """The clone of ``remote`` in ``folder``. ``start`` clones it there when the folder is empty or
    absent, and leaves a folder that holds a clone as it is. Until that is done, and after a clone
    that fails, there is no copy. ``findings`` keeps the findings files fetched from GitHub at
    ``api`` in the folder beside the clone, ``<folder>-findings``, so the clone never holds them."""

    def __init__(
        self,
        folder: Path,
        remote: str = REMOTE,
        api: str = API,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.folder = folder
        self.remote = remote
        self.findings = Findings(folder.with_name(f"{folder.name}-findings"), api, clock)
        self._ready = threading.Event()
        self._writers: dict[str, ArchiveWriter] = {}
        self._lock = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._prepare, name="corpus", daemon=True).start()

    def ready(self) -> bool:
        """Whether there is a copy."""
        return self._ready.is_set()

    def commit(self) -> str:
        """The commit the copy is at."""
        return _git("-C", str(self.folder), "rev-parse", "HEAD")

    def archives(self) -> list[CorpusArchive]:
        """Every archive under ``archives/``, in order of path."""
        found = []
        root = self.folder / _ARCHIVES
        for manifest_file in sorted(root.glob(f"*/*.r49/{MANIFEST}")):
            manifest = r49.parse_manifest(manifest_file.read_bytes())
            path = manifest_file.parent.relative_to(root).as_posix()
            found.append(CorpusArchive(path, manifest.id, manifest.layout.name))
        return found

    def statistics(self) -> list[ArchiveStatistics]:
        """Every archive under ``archives/``, in order of path, with what the statistics table
        needs of it."""
        found = []
        root = self.folder / _ARCHIVES
        for manifest_file in sorted(root.glob(f"*/*.r49/{MANIFEST}")):
            folder = manifest_file.parent
            archive = r49.load(folder)
            reference = archive.image(archive.manifest.reference)
            checked = [
                Checked(image.filename, point.x, point.y, point.reason)
                for image in archive.images
                for point in image.checked
            ]
            found.append(
                ArchiveStatistics(
                    folder.relative_to(root).as_posix(),
                    r49.calibration_fit(archive.manifest).dpt,
                    None if reference is None else hashlib.sha256(reference).hexdigest(),
                    checked,
                )
            )
        return found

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
                self._writers[path] = ArchiveWriter(lambda: folder, lambda: None, fixed=False)
            return folder, self._writers[path]

    def _prepare(self) -> None:
        if (self.folder / ".git").exists():
            self._ready.set()
            return
        if self.folder.exists() and any(self.folder.iterdir()):
            _log.error("no copy of the corpus: %s holds files and no clone", self.folder)
            return
        _log.info("cloning %s into %s", self.remote, self.folder)
        try:
            _git("clone", "--quiet", self.remote, str(self.folder))
        except (OSError, subprocess.CalledProcessError) as error:
            reason = getattr(error, "stderr", None) or error
            _log.error("no copy of the corpus: cloning %s failed: %s", self.remote, reason)
            return
        self._ready.set()


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()
