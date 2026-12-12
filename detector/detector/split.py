"""Which images a run trains on, validates on, holds out, and puts in each fold."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import r49
import yaml


@dataclass(frozen=True)
class Split:
    """Each list holds `<archive id>/<path>` entries in sorted order, an image
    named by its path in its archive."""

    train: list[str]
    validation: list[str]
    held_out: list[str]
    folds: list[list[str]]


FOLDS = 3


def split_corpus(
    archives: Sequence[r49.R49Archive], held_out: Iterable[str], val_fraction: float
) -> Split:
    """The split of the labeled-complete images of `archives`, by the data rule
    in rails49/.github `docs/MODELS.md`. An image with no label file is not
    labeled complete, so a reference image that a second archive shares
    without its label file is split once.

    Held out: the entries of `held_out` that name a labeled-complete image.
    Validation: whole placements, taken in order of a hash of their first
    image until they hold `val_fraction` of the images not held out. Train:
    the rest. Folds: the placements not held out, taken by the archive id and
    then the path of their first image, and dealt to the folds in turn.
    """
    fitted = []
    for archive in archives:
        manifest = archive.manifest
        dpt = r49.calibration_fit(manifest).dpt
        if dpt is None:
            raise ValueError(f"archive {manifest.id} has no DPT")
        fitted.append((manifest.id, manifest, archive.images, dpt))

    members: dict[int, list[tuple[str, str]]] = {}
    for image, placement in r49.placements(fitted).items():
        members.setdefault(placement, []).append(image)
    named = set(held_out)
    held: list[str] = []
    groups: list[list[str]] = []
    for images in sorted(sorted(images) for images in members.values()):
        entries = [f"{archive}/{filename}" for archive, filename in images]
        on_list = [entry in named for entry in entries]
        if all(on_list):
            held += entries
        elif any(on_list):
            raise ValueError(
                "a placement has images on both sides of the held-out list: "
                + ", ".join(entries)
            )
        else:
            groups.append(entries)

    folds: list[list[str]] = [[] for _ in range(FOLDS)]
    for i, group in enumerate(groups):
        folds[i % FOLDS] += group

    target = val_fraction * sum(len(group) for group in groups)
    train: list[str] = []
    validation: list[str] = []
    for group in sorted(groups, key=lambda group: (_hash(group[0]), group[0])):
        (validation if len(validation) < target else train).extend(group)

    return Split(
        train=sorted(train),
        validation=sorted(validation),
        held_out=sorted(held),
        folds=[sorted(fold) for fold in folds],
    )


def _hash(entry: str) -> str:
    return hashlib.md5(entry.encode()).hexdigest()


def read_corpus(archives: Path) -> tuple[list[r49.R49Archive], list[str]]:
    """Every `.r49` folder under `archives`, read through `rails49-r49`, and
    the entries of its `held-out.txt`."""
    listed = archives / "held-out.txt"
    if not listed.exists():
        raise SystemExit(
            f"{listed} does not exist. A corpus names its held-out images there,"
            " one <archive id>/<path> per line."
        )
    loaded = [r49.load(path) for path in sorted(archives.rglob("*.r49"))]
    return loaded, listed.read_text(encoding="utf-8").splitlines()


def write_split(split: Split, data: Path, run: Path, names: Sequence[str]) -> None:
    """Write `split` into `run`: `split.json` and the lists of `write_lists`,
    with the held-out images as `test.txt`."""
    run.mkdir(parents=True, exist_ok=True)
    (run / "split.json").write_text(json.dumps(asdict(split), indent=2) + "\n")
    write_lists(data, run, split.train, split.validation, split.held_out, names)


def write_lists(
    data: Path,
    directory: Path,
    train: Sequence[str],
    val: Sequence[str],
    test: Sequence[str],
    names: Sequence[str],
) -> None:
    """Write into `directory` the image lists `train.txt`, `val.txt` and
    `test.txt`, and the `data.yaml` that names them and the class `names`. A
    list holds the tiles of its images, which `data/tiles.json` names, as
    files under `data/images/`."""
    frames = json.loads((data / "tiles.json").read_text())["frames"]
    tiles = {
        f"{frame['archive']}/{frame['filename']}": [t["stem"] for t in frame["tiles"]]
        for frame in frames
    }
    images = (data / "images").resolve()
    directory.mkdir(parents=True, exist_ok=True)
    for name, entries in [("train", train), ("val", val), ("test", test)]:
        paths = [f"{images / stem}.jpg\n" for entry in entries for stem in tiles[entry]]
        (directory / f"{name}.txt").write_text("".join(paths))
    (directory / "data.yaml").write_text(
        yaml.safe_dump(
            {
                "path": str(directory.resolve()),
                "train": "train.txt",
                "val": "val.txt",
                "test": "test.txt",
                "names": dict(enumerate(names)),
            },
            sort_keys=False,
        )
    )
