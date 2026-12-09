#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "anthropic==2.18.0",
#   "numpy==2.5.5",
#   "pillow==13.0.0",
#   "rails49-r49==0.5.0",
# ]
# ///
"""Proposes car labels with Claude for the images of an archive (#419).

`bin/propose-cars.py [<base>]` reads the archive of the occupancy service at
`<base>` (`<base>/archive/manifest.json` and its images), asks Claude for the
cars on each image that is not labeled complete, and saves them into the
manifest as `proposed` labels. A person then checks them in the editor, fixes
them, and sets labeled complete.

Each track is straightened into a strip and cut into overlapping windows. Each
window is zoomed with its contrast stretched, under a ruler in track px, and the
model lists the cars in it. Windows are merged per track. A car the model flags
as off the middle of the strip stands on a neighbouring track and is dropped.

Labels already in an image are never changed, and a proposal that matches one
is dropped. The manifest is saved once, at the end, with the `ETag` read in
`If-Match` (occupancy-service LIVE.md § Saving). On a 412 the manifest is read
again and the proposals merged into that copy by the same rules.

With no `<base>`, it is `$OCCUPANCY_SERVICE`.

The API key comes from wherever the `anthropic` SDK finds one, an
`ant auth login` sign-in included.
"""

import asyncio
import base64
import copy
import io
import json
import math
import os
import sys
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any

import anthropic
import numpy as np
import r49
from PIL import Image, ImageDraw, ImageFont, ImageOps
from r49 import Track, point_at, segment

#: Raised whenever the prompt or the method changes; it is in `proposed_by`.
VERSION = 1
MODEL = "claude-opus-5-5"
EFFORT = "medium"
PROPOSED_BY = f"{MODEL} effort={EFFORT} propose-cars {VERSION}"

#: The estimate shown before a run, from the prototype's three images.
COST_PER_IMAGE_USD = 0.60
PRICE_IN, PRICE_OUT = 4 / 1e6, 20 / 1e6

HALF = 36  # strip half-width, image px
WINDOW, STEP = 1000, 600  # windows along a track, track px: they overlap by 400
ZOOM = 2.5
CONCURRENT = 8
SAMPLES_PER_PX = 4  # curve samples per image px of chord, before resampling
OUTSIDE = 40  # the grey of a strip where the track leaves the photo
FONT = ImageFont.load_default(size=16)

SYSTEM = """You read photos of a model railway taken from above.
Each image shows one track, straightened: the track runs left to right along \
the middle of the strip. The ruler above the strip gives the distance along \
the track in pixels.
Rolling stock (locomotives, coaches, wagons) on this track sits on the middle \
of the strip, though a tall car seen from an angle can lean toward one edge.
Parts of cars on neighbouring tracks can show at the top or bottom edge, or \
cross the strip at an angle where tracks meet.
Not rolling stock: uncoupling ramps (flat grey bars between the rails), \
turnouts, track joiners, foam blocks, cables, tunnel portals, scenery."""

PROMPT = """This is the stretch of one track from {s0} px to {s1} px, enlarged \
{zoom} times with the contrast stretched. List each car in it.
A car is one locomotive, coach or wagon: a unit that can be uncoupled from its \
neighbours. An articulated set, whose bodies are joined at a seam with no \
coupling gap, is one car.
For each car give start and end: the ends of its visible body along the track, \
read from the ruler, to the nearest 5 px. Where two cars are coupled, give both \
the same distance at the middle of the coupling gap. A car partly hidden by a \
tunnel, a bridge or the edge of the photo is its visible part.
cut_start / cut_end: the car runs past the left / right edge of this image.
off_centre: the car's body does not run along the middle of the strip (it sits \
mostly at the top or bottom edge, or crosses the strip at an angle), so it \
probably stands on a neighbouring track."""

SCHEMA = {
    "type": "object",
    "properties": {
        "cars": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "cut_start": {"type": "boolean"},
                    "cut_end": {"type": "boolean"},
                    "off_centre": {"type": "boolean"},
                },
                "required": ["start", "end", "cut_start", "cut_end", "off_centre"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["cars"],
    "additionalProperties": False,
}

#: An image point, (x, y) in px.
XY = tuple[float, float]
#: A proposed car: its two ends.
Ends = tuple[XY, XY]
Json = dict[str, Any]


@dataclass(frozen=True)
class Car:
    """A car the model saw on track `track`, from `s0` to `s1` track px."""

    track: int
    s0: float
    s1: float
    cut: bool
    off_centre: bool


# ---- the pure parts ---------------------------------------------------------


def windows(length: int) -> list[tuple[int, int]]:
    """The windows along a track `length` px long, as (start, end) track px."""
    out: list[tuple[int, int]] = []
    s = 0
    while True:
        out.append((s, min(length, s + WINDOW)))
        if s + WINDOW >= length:
            return out
        s += STEP


def merge_windows(cars: list[Car]) -> list[Car]:
    """One car per overlap on a track: windows overlap, so a car is seen twice.

    Two cars on one track are one when they overlap by more than half the
    shorter. Sightings of it that no window cut are averaged; one that a window
    cut is kept only when nothing else saw the car.
    """
    kept: list[Car] = []
    seen: list[int] = []
    for c in sorted(cars, key=lambda c: (c.cut, c.s0)):
        same = next(
            (
                i
                for i, k in enumerate(kept)
                if k.track == c.track
                and min(k.s1, c.s1) - max(k.s0, c.s0)
                > 0.5 * min(k.s1 - k.s0, c.s1 - c.s0)
            ),
            None,
        )
        if same is None:
            kept.append(c)
            seen.append(1)
        elif not c.cut and not kept[same].cut:
            k, n = kept[same], seen[same]
            kept[same] = replace(
                k, s0=(k.s0 * n + c.s0) / (n + 1), s1=(k.s1 * n + c.s1) / (n + 1)
            )
            seen[same] = n + 1
    return kept


def proposals(cars: list[Car]) -> list[Car]:
    """The cars to propose: windows merged, and every off-centre car dropped."""
    return [c for c in merge_windows(cars) if not c.off_centre]


def matches(label: Json, ends: Ends) -> bool:
    """Whether `ends` match car label `label`: both ends within half the label's
    length, either way round."""
    a = (label["p0"]["x"], label["p0"]["y"])
    b = (label["p1"]["x"], label["p1"]["y"])
    c, d = ends
    error = min(
        max(math.dist(a, c), math.dist(b, d)), max(math.dist(a, d), math.dist(b, c))
    )
    return error < 0.5 * math.dist(a, b)


def merge_proposals(
    manifest: Json, found: dict[str, list[Ends]], proposed_by: str
) -> tuple[Json, int]:
    """`manifest` with the cars in `found`, by image filename, added as
    proposals, and how many were added.

    An image that is gone or labeled complete gets none. Labels already there
    are kept as they are, and a proposal that matches one is dropped.
    """
    merged = copy.deepcopy(manifest)
    added = 0
    for image in merged["images"]:
        if image.get("labeled_complete", False):
            continue
        labels = image.setdefault("labels", [])
        for ends in found.get(image["filename"], []):
            if any(matches(label, ends) for label in labels):
                continue
            (x0, y0), (x1, y1) = ends
            labels.append(
                {
                    "id": uuid.uuid4().hex,
                    "class": "stock",
                    "provenance": "proposed",
                    "proposed_by": proposed_by,
                    "p0": {"x": x0, "y": y0},
                    "p1": {"x": x1, "y": y1},
                }
            )
            added += 1
    return merged, added


def track_path(track: Track) -> np.ndarray:
    """Points along `track`, one every image px of arc length, as rows (x, y)."""
    pts: list[XY] = []
    for a, b in pairwise(track.nodes):
        s = segment(a, b)
        n = max(8, int(math.hypot(b.x - a.x, b.y - a.y) * SAMPLES_PER_PX))
        pts += [(p.x, p.y) for p in (point_at(s, k / n) for k in range(n))]
    pts.append((track.nodes[-1].x, track.nodes[-1].y))
    xy = np.array(pts)
    arc = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    at = np.arange(0, arc[-1], 1.0)
    return np.stack([np.interp(at, arc, xy[:, 0]), np.interp(at, arc, xy[:, 1])], 1)


def ends_of(car: Car, path: np.ndarray) -> Ends:
    """The image points of `car`'s ends, on the track it is on."""

    def at(s: float) -> XY:
        x, y = path[min(round(s), len(path) - 1)]
        return (round(float(x), 1), round(float(y), 1))

    return (at(car.s0), at(car.s1))


# ---- the strips -------------------------------------------------------------


def strip(img: np.ndarray, path: np.ndarray) -> Image.Image:
    """The strip along a track, HALF px either side, one column per track px."""
    tan = np.gradient(path, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True) + 1e-9
    nor = np.stack([-tan[:, 1], tan[:, 0]], 1)
    H, W, _ = img.shape
    off = np.arange(-HALF, HALF + 1)[:, None]
    X = np.clip(path[:, 0][None] + off * nor[:, 0][None], 0, W - 1.001)
    Y = np.clip(path[:, 1][None] + off * nor[:, 1][None], 0, H - 1.001)
    x0, y0 = X.astype(int), Y.astype(int)
    fx, fy = (X - x0)[..., None], (Y - y0)[..., None]
    out = (
        img[y0, x0] * (1 - fx) * (1 - fy)
        + img[y0, x0 + 1] * fx * (1 - fy)
        + img[y0 + 1, x0] * (1 - fx) * fy
        + img[y0 + 1, x0 + 1] * fx * fy
    )
    x, y = path[:, 0], path[:, 1]
    out[:, ~((x >= 0) & (x < W) & (y >= 0) & (y < H))] = OUTSIDE
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))


def window_image(track_strip: Image.Image, s0: int, s1: int) -> Image.Image:
    """Window `s0`..`s1` of a strip, zoomed with the contrast stretched, under a
    ruler in track px."""
    part = ImageOps.autocontrast(
        track_strip.crop((s0, 0, s1, track_strip.height)), cutoff=1
    )
    part = part.resize(
        (int(part.width * ZOOM), int(part.height * ZOOM)), Image.Resampling.LANCZOS
    )
    pad, minor, major = 24, 10, 50
    c = Image.new("RGB", (part.width, part.height + pad), "white")
    c.paste(part, (0, pad))
    d = ImageDraw.Draw(c)
    for s in range(math.ceil(s0 / minor) * minor, s1 + 1, minor):
        x = (s - s0) * ZOOM
        big = s % major == 0
        d.line([(x, 8 if big else 16), (x, pad - 1)], fill="black")
        if big:
            d.text((x + 2, 0), str(s), fill=(200, 0, 0), font=FONT)
    return c


# ---- the model --------------------------------------------------------------


async def ask(
    client: anthropic.AsyncAnthropic,
    sem: asyncio.Semaphore,
    image: Image.Image,
    text: str,
    usage: list[int],
) -> list[dict[str, Any]]:
    """The cars the model lists on `image`."""
    buf = io.BytesIO()
    image.save(buf, "PNG")
    async with sem:
        r = await client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            output_config={
                "effort": EFFORT,
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": base64.b64encode(buf.getvalue()).decode(),
                            },
                        },
                        {"type": "text", "text": text},
                    ],
                }
            ],
        )
    usage[0] += r.usage.input_tokens
    usage[1] += r.usage.output_tokens
    if r.stop_reason != "end_turn":
        print(f"  stop_reason {r.stop_reason}", file=sys.stderr)
    return json.loads(next(b.text for b in r.content if b.type == "text"))["cars"]


async def propose_image(
    client: anthropic.AsyncAnthropic,
    sem: asyncio.Semaphore,
    jpeg: bytes,
    paths: list[np.ndarray],
    usage: list[int],
) -> list[Ends]:
    """The cars proposed on one image."""
    img = np.asarray(Image.open(io.BytesIO(jpeg)).convert("RGB")).astype(np.float32)
    strips = [strip(img, path) for path in paths]
    jobs = [(t, s0, s1) for t, st in enumerate(strips) for s0, s1 in windows(st.width)]
    answers = await asyncio.gather(
        *(
            ask(
                client,
                sem,
                window_image(strips[t], s0, s1),
                PROMPT.format(s0=s0, s1=s1, zoom=ZOOM),
                usage,
            )
            for t, s0, s1 in jobs
        )
    )
    cars = [
        Car(
            track=t,
            s0=min(c["start"], c["end"]),
            s1=max(c["start"], c["end"]),
            cut=c["cut_start"] or c["cut_end"],
            off_centre=c["off_centre"],
        )
        for (t, _, _), answer in zip(jobs, answers)
        for c in answer
    ]
    return [ends_of(c, paths[c.track]) for c in proposals(cars)]


# ---- the service ------------------------------------------------------------


def fetch_manifest(base: str) -> tuple[Json, str]:
    """The archive's manifest, as JSON, and its `ETag`."""
    with urllib.request.urlopen(f"{base}/archive/manifest.json") as r:
        body, etag = r.read(), r.headers.get("ETag")
    if etag is None:
        sys.exit("The service does not offer saving: its manifest has no ETag.")
    return json.loads(body), etag


def put_manifest(base: str, manifest: Json, etag: str) -> bool:
    """Saves `manifest`; False when the service answers 412, the archive having
    changed since `etag` was read."""
    body = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    request = urllib.request.Request(
        f"{base}/archive/manifest.json",
        data=body,
        method="PUT",
        headers={"Content-Type": "application/json", "If-Match": etag},
    )
    try:
        with urllib.request.urlopen(request):
            return True
    except urllib.error.HTTPError as err:
        if err.code == 412:
            return False
        sys.exit(f"Saving the manifest failed: {err.code} {err.read().decode()}")


def save(base: str, manifest: Json, etag: str, found: dict[str, list[Ends]]) -> int:
    """Merges `found` into the manifest and saves it, reading it again on each
    412. Returns how many proposals were added."""
    while True:
        merged, added = merge_proposals(manifest, found, PROPOSED_BY)
        if put_manifest(base, merged, etag):
            return added
        print("The archive changed during the run: merging into the new copy.")
        manifest, etag = fetch_manifest(base)


def base_url(arg: str | None, environ: Mapping[str, str]) -> str | None:
    """The service's base URL: the argument, else `$OCCUPANCY_SERVICE`, with no
    trailing slash. None when neither is there."""
    base = arg or environ.get("OCCUPANCY_SERVICE")
    return base.rstrip("/") if base else None


async def run(base: str) -> None:
    manifest, etag = fetch_manifest(base)
    archive = r49.load(f"{base}/archive")
    parsed = archive.manifest
    todo = [image.filename for image in parsed.images if not image.labeled_complete]
    if not todo:
        print("Every image is labeled complete: nothing to propose.")
        return
    if not parsed.layout.tracks:
        sys.exit("The archive has no tracks: cars are proposed along tracks.")
    estimate = len(todo) * COST_PER_IMAGE_USD
    answer = input(
        f"{len(todo)} images not labeled complete, about ${estimate:.2f}. "
        "Propose cars? [y/N] "
    )
    if answer.strip().lower() not in ("y", "yes"):
        return

    paths = [track_path(track) for track in parsed.layout.tracks]
    sem = asyncio.Semaphore(CONCURRENT)
    found: dict[str, list[Ends]] = {}
    async with anthropic.AsyncAnthropic() as client:
        for filename in todo:
            usage = [0, 0]
            jpeg = archive.image(filename)
            if jpeg is None:
                print(f"{filename}: not in the archive, skipped")
                continue
            found[filename] = await propose_image(client, sem, jpeg, paths, usage)
            cost = usage[0] * PRICE_IN + usage[1] * PRICE_OUT
            print(f"{filename}: {len(found[filename])} cars, ${cost:.2f}")

    added = save(base, manifest, etag, found)
    print(f"Saved {added} proposals. Reload the page to see them.")


if __name__ == "__main__":
    base = base_url(sys.argv[1] if len(sys.argv) > 1 else None, os.environ)
    if len(sys.argv) > 2 or base is None:
        sys.exit(
            "usage: bin/propose-cars.py [<service base URL>], or set OCCUPANCY_SERVICE"
        )
    asyncio.run(run(base))
