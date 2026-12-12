"""The box's copy of the corpus: a clone of r49 in a folder of its own, outside control's store.
LIVE.md owns what its routes answer."""

import logging
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import r49

from occupancy_service.archive_writer import MANIFEST, ArchiveWriter, can_name

_log = logging.getLogger(__name__)

REMOTE = "https://github.com/rails49/r49"
_ARCHIVES = "archives"


@dataclass(frozen=True)
class CorpusArchive:
    """An archive of the copy: its path under ``archives/``, its id and its railroad's name."""

    path: str
    id: str
    name: str | None


class Corpus:
    """The clone of ``remote`` in ``folder``. ``start`` clones it there when the folder is empty or
    absent, and leaves a folder that holds a clone as it is. Until that is done, and after a clone
    that fails, there is no copy."""

    def __init__(self, folder: Path, remote: str = REMOTE) -> None:
        self.folder = folder
        self.remote = remote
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
