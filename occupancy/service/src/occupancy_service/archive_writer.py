"""Write to an archive that is a folder. ``rails49-r49`` only reads (org ADR-0022)."""

import hashlib
import os
import secrets
import shutil
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import r49
from r49.manifest import stays_in_archive

from occupancy_service.railroad import PLACEHOLDER, archive_for

MANIFEST = "manifest.json"
SENSORS = "sensors.json"
_SAME_ID = "layout/same-id"
_IMAGE_MISSING = "images/missing"


class Refused(Exception):
    """A write that is not done. ``status`` is its HTTP status, and ``rule`` the rule it broke when
    the contract names one."""

    def __init__(self, status: int, rule: str | None = None) -> None:
        super().__init__(f"{status} {rule}")
        self.status = status
        self.rule = rule


def can_name(name: str) -> bool:
    """Whether a file may have this name: one ``manifest/filename`` lets through, which a folder
    does not ignore as a dot path, and which a path can hold."""
    return (
        stays_in_archive(name)
        and not any(segment.startswith(".") for segment in name.split("/"))
        and "\0" not in name
    )


def etag_of(manifest: bytes) -> str:
    return f'"{hashlib.sha256(manifest).hexdigest()}"'


class ArchiveWriter:
    """Saves to the archive at ``archive()``, and calls ``reload`` once a new manifest, or a new or
    deleted sensors file, is in place.
    A save that finds no archive there is refused with 412, as one from an older copy is.

    One lock covers each look at the current manifest and the rename that depends on it, so that of
    two saves from one copy only the first succeeds. A body is taken before the lock, so a slow
    client holds up no other. An ``OSError`` or ``R49Error`` raised before a rename leaves the old
    file in place. One raised by ``reload`` comes after the rename: the new manifest stays on disk,
    and the save still answers 500.

    With ``refuse_same_id_change``, as on the box's archive, a save that changes what the id names
    under the same id is refused. Without it, as on an archive of the box's copy of the corpus, it
    is accepted.
    ``lock`` is the one lock, which writers can share; each writer has its own by default.
    """

    def __init__(
        self,
        archive: Callable[[], str | os.PathLike[str] | None],
        reload: Callable[[], None],
        refuse_same_id_change: bool = True,
        lock: threading.Lock | None = None,
    ) -> None:
        self._archive = archive
        self._reload = reload
        self._refuse_same_id_change = refuse_same_id_change
        self._lock = lock or threading.Lock()

    def offered(self) -> bool:
        """Whether there is an archive, and it is a folder this process can write to, as of now."""
        archive = self._archive()
        if archive is None:
            return False
        return Path(archive).is_dir() and os.access(archive, os.W_OK | os.X_OK)

    def etag(self) -> str:
        return etag_of((self._folder() / MANIFEST).read_bytes())

    def check_copy(self, if_match: str) -> None:
        """Refuse a save based on anything but the current manifest."""
        if if_match != self.etag():
            raise Refused(412)

    def put_file(self, if_match: str, name: str, body: Iterable[bytes]) -> None:
        """Store ``body`` at ``name``, replacing a file already there: an image, a label file or
        the sensors file. At the archive's root only the reference image, its label file and the
        sensors file go, and every other image under ``images/``. A label file or a sensors file
        is refused with 422 and its rule when ``rails49-r49`` refuses it. With
        ``refuse_same_id_change``, a reference image with other bytes than the one there is refused
        with 422, as its id names it. A sensors file reloads."""
        folder = self._folder()
        target = folder / name
        try:
            with temp_beside(target, body) as temp:
                with self._lock:
                    self.check_copy(if_match)
                    reference = r49.load(folder).manifest.reference
                    if "/" not in name and name not in (SENSORS, reference, f"{reference}.json"):
                        raise Refused(409)
                    if (
                        self._refuse_same_id_change
                        and name == reference
                        and target.exists()
                        and temp.read_bytes() != target.read_bytes()
                    ):
                        raise Refused(422, _SAME_ID)
                    if name.endswith(".json"):
                        _check_json(name, temp.read_bytes())
                    os.replace(temp, target)
                    if name == SENSORS:
                        self._reload()
        except (FileExistsError, IsADirectoryError, NotADirectoryError):
            raise Refused(409) from None  # A folder is at the name, or a file on the way to it.

    def put_manifest(self, if_match: str, body: bytes) -> str:
        """Put ``body`` in place as the manifest, and reload. The new manifest's ETag. With
        ``refuse_same_id_change``, a manifest that changes what the id names under the same id is
        refused with 422. One with a new id stays in the same folder."""
        try:
            manifest = r49.parse_manifest(body)
        except r49.R49Error as error:
            raise Refused(422, error.rule) from None
        folder = self._folder()
        target = folder / MANIFEST
        with self._lock:
            self.check_copy(if_match)
            current = r49.load(folder)
            if manifest.reference not in current.entries():
                raise Refused(422, _IMAGE_MISSING)
            if (
                self._refuse_same_id_change
                and manifest.id == current.manifest.id
                and _what_an_id_names(manifest) != _what_an_id_names(current.manifest)
            ):
                raise Refused(422, _SAME_ID)
            with temp_beside(target, [body]) as temp:
                os.replace(temp, target)
            self._reload()
        return etag_of(body)

    def replace_reference(self, if_match: str, body: bytes, image: bytes) -> str:
        """Put ``image`` in place as the reference image that the manifest ``body`` names, with
        ``body`` as the manifest, delete the old reference image, its label file and everything
        under ``images/``, and reload. The new manifest's ETag. A manifest that keeps the id is
        refused with 422.

        The files that go are first renamed into a dot-named folder in the archive, which a reader
        ignores. The new manifest's rename is the step that makes the change. A failure before it
        puts every file back, and the folder is deleted after it."""
        try:
            manifest = r49.parse_manifest(body)
        except r49.R49Error as error:
            raise Refused(422, error.rule) from None
        if not can_name(manifest.reference):
            raise Refused(422, _IMAGE_MISSING)  # A reader ignores a dot name.
        folder = self._folder()
        with self._lock:
            self.check_copy(if_match)
            current = r49.load(folder).manifest
            if manifest.id == current.id:
                raise Refused(422, _SAME_ID)
            aside = folder / f".{secrets.token_hex(8)}.old"
            aside.mkdir()
            moved: list[str] = []
            placed = False
            try:
                with (
                    temp_beside(folder / manifest.reference, [image]) as new_image,
                    temp_beside(folder / MANIFEST, [body]) as new_manifest,
                ):
                    for name in (current.reference, f"{current.reference}.json", "images"):
                        if os.path.lexists(folder / name):
                            os.rename(folder / name, aside / name)
                            moved.append(name)
                    os.replace(new_image, folder / manifest.reference)
                    placed = True
                    os.replace(new_manifest, folder / MANIFEST)
            except BaseException:
                if placed:
                    (folder / manifest.reference).unlink()
                for name in moved:
                    os.rename(aside / name, folder / name)
                aside.rmdir()
                raise
            shutil.rmtree(aside, ignore_errors=True)
            self._reload()
        return etag_of(body)

    def delete(self, if_match: str, name: str) -> None:
        """Remove the file at ``name``, which is neither the manifest nor the reference image. A
        sensors file's removal reloads."""
        folder = self._folder()
        target = folder / name
        with self._lock:
            self.check_copy(if_match)
            if name in (MANIFEST, r49.load(folder).manifest.reference):
                raise Refused(409)
            if not target.is_file():
                raise Refused(404)
            target.unlink()
            if name == SENSORS:
                self._reload()

    def _folder(self) -> Path:
        archive = self._archive()
        if archive is None:
            raise Refused(412)
        return Path(archive)


@contextmanager
def temp_beside(target: Path, body: Iterable[bytes]) -> Iterator[Path]:
    """A dot-named file holding ``body``, on disk, in ``target``'s folder, which this makes if need
    be. It is gone afterwards, unless the caller has renamed it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.parent / f".{secrets.token_hex(8)}.tmp"
    try:
        with temp.open("xb") as out:
            for chunk in body:
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        yield temp
    finally:
        temp.unlink(missing_ok=True)


class ArchiveCreator:
    """Creates the archive at ``pattern``, with the name ``railroad()`` gives in place of any
    ``{railroad}``, and calls ``opened`` with its path once it is in place.

    A page saves the reference image, then the manifest. The image goes into a dot-named folder
    beside the archive's path, which each such save starts afresh. The manifest goes into it
    once it names the image there, and the folder is renamed to the archive's path. Until then
    there is no archive. An ``OSError`` or ``R49Error`` raised before the rename leaves no
    archive. One raised by ``opened`` comes after it: the archive stays on disk, and the save
    still answers 500. One lock covers the look for an archive at the path and each change to
    the folder, so that of two creates only the first succeeds.
    """

    def __init__(
        self, pattern: str, railroad: Callable[[], str | None], opened: Callable[[Path], None]
    ) -> None:
        self._pattern = pattern
        self._railroad = railroad
        self._opened = opened
        self._lock = threading.Lock()

    def offered(self) -> bool:
        """Whether the archive's folder is one this process can write to, as of now."""
        folder = Path(self._pattern).parent
        return folder.is_dir() and os.access(folder, os.W_OK | os.X_OK)

    def check_absent(self) -> Path:
        """The archive's path. Refused with 409 when it needs a railroad and none is loaded, and
        with 412 while something is at it."""
        target = self._target()
        if target is None:
            raise Refused(409)
        if os.path.lexists(target):
            raise Refused(412)
        return target

    def put_reference(self, name: str, body: Iterable[bytes]) -> None:
        """Start the archive afresh with ``body`` as its reference image, at the root as ``name``.
        Any other name is refused with 409."""
        if "/" in name or name in (MANIFEST, SENSORS) or name.endswith(".json"):
            raise Refused(409)
        target = self.check_absent()
        with temp_beside(target, body) as temp:
            with self._lock:
                staged = _staged(self.check_absent())
                shutil.rmtree(staged, ignore_errors=True)
                staged.mkdir()
                os.replace(temp, staged / name)

    def put_manifest(self, body: bytes) -> str:
        """Put ``body`` in place as the manifest, rename the archive to its path, and open it. The
        manifest's ETag. Refused with 422 and ``images/missing`` when its reference image was not
        saved."""
        try:
            manifest = r49.parse_manifest(body)
        except r49.R49Error as error:
            raise Refused(422, error.rule) from None
        with self._lock:
            target = self.check_absent()
            staged = _staged(target)
            if not can_name(manifest.reference) or not (staged / manifest.reference).is_file():
                raise Refused(422, _IMAGE_MISSING)
            with temp_beside(staged / MANIFEST, [body]) as temp:
                os.replace(temp, staged / MANIFEST)
            try:
                r49.load(staged)
            except r49.R49Error as error:
                (staged / MANIFEST).unlink()
                raise Refused(422, error.rule) from None
            staged.rename(target)
        if self._target() == target:  # Unless another railroad was loaded meanwhile.
            self._opened(target)
        return etag_of(body)

    def _target(self) -> Path | None:
        if PLACEHOLDER not in self._pattern:
            return Path(self._pattern)
        name = self._railroad()
        path = None if name is None else archive_for(self._pattern, name)
        return None if path is None else Path(path)


def _what_an_id_names(manifest: r49.Manifest) -> object:
    """The calibration, tracks, scale, resolution and reference image a manifest's id names."""
    layout = manifest.layout
    return (
        layout.calibration,
        layout.tracks,
        layout.scale,
        manifest.camera.resolution,
        manifest.reference,
    )


def _staged(target: Path) -> Path:
    """The dot-named folder an archive at ``target`` is put together in."""
    return target.parent / f".{target.name}.new"


def _check_json(name: str, body: bytes) -> None:
    """Refuse a sensors file or a label file that ``rails49-r49`` refuses, with 422 and its rule."""
    try:
        if name == SENSORS:
            r49.parse_sensors_file(body)
        else:
            r49.parse_label_file(body, name)
    except r49.R49Error as error:
        raise Refused(422, error.rule) from None
