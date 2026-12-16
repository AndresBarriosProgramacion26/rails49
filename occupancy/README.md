# 🚂 Rails49

Computer vision suite for model railroaders to detect track occupancy using deep neural networks.

---

## 🌟 Overview

This project detects track occupancy from an overhead camera. An oriented-box object detector finds the cars in each frame, and the live view reports which sensors they cover.

**WARNING**: The detector sometimes misses rolling stock and sometimes reports trains where there are none. It is not a safety interlock. Responsibility for safe operation rests with the user.

The application is a webapp that an [occupancy service](GLOSSARY.md#occupancy) serves on a box with the camera. It edits the service's archive and shows the service's frames and sensor states in the browser. A page where no service answers says so and offers nothing else.

The occupancy service is in [`service/`](service/), and the images and compose files that run it and the page on a box are in `deploy/`.

## 🛠 Development

Requires [pnpm](https://pnpm.io/) and Node at the version in `.nvmrc`, and [uv](https://docs.astral.sh/uv/) for the service and the checks on the Python scripts in `bin/`. Run from the repository root unless noted.

| Task | Command |
| :--- | :--- |
| Install dependencies | `pnpm install` |
| Full check (typecheck, UI lint, TS tests, look-check, Python checks, UI build, then the service's Ruff, Black, Pyright and pytest) | `bin/test.sh` |
| Install the hooks: pre-commit refuses commits on `main`, pre-push runs the root gate | `../scripts/install-hooks.sh` |
| Typecheck all packages | `pnpm typecheck` |
| Lint `ui/src` (`eslint.config.mjs`) | `pnpm lint` |
| All TS tests | `pnpm test` |
| A single test file | `pnpm --filter @occupancy/ui test tests/carMarker.test.ts` |
| Watch mode (ui) | `pnpm --filter @occupancy/ui test:watch` |
| The chrome check alone | `ui/node_modules/.bin/look-check ui/src ui/index.html` |
| UI dev server | `pnpm --filter @occupancy/ui dev` (`dev:http` for plain HTTP) |
| Serve the built page with a stand-in occupancy service | `node bin/live-stub.mjs` (see below) |
| Build the UI | `pnpm build` |
| Propose cars with Claude on the images not labeled complete | `bin/propose-cars.py [<service base URL>]` (see below) |

The dev server serves HTTPS with a self-signed certificate; `dev:http` serves plain HTTP.

## 🛰 Checking the live view against a service

The page looks for an [occupancy service](GLOSSARY.md#occupancy) at `/live` on its own origin when
it loads ([#331](https://github.com/rails49/occupancy/issues/331)). Where it finds one, pressing
Live shows that service's frames, its sensor states, its L0 where it sends any, and its drift
state. The page loads no model and measures no drift: it only shows what the service decided; the
detection that runs the railroad happens in the service. Where it finds none, the page says that it
found no occupancy service and offers nothing else.

`bin/live-stub.mjs` is a stand-in for checking that by hand. It is **not** the service — that is
[the occupancy service](service/), whose `LIVE.md` is the
contract — but it answers `latest`, `events` and the archive with a real JPEG and a car moving along
a length of track, which is enough to see frames, states and boxes on a device. It also sends
every optional field of `LIVE.md`, with a PNG patch per sensor but one, for the Details panel
([#332](https://github.com/rails49/occupancy/issues/332)), and with `--archive <dir>` it serves and
**accepts writes into** that folder, which is what the editor opens and saves
([#333](https://github.com/rails49/occupancy/issues/333)). It serves the
built page from the same origin, because `/live` is on the page's own origin and there is no setting
for anything else.

```sh
pnpm --filter @occupancy/ui build     # the page it serves
node bin/live-stub.mjs                # port 8080, bound on every interface
```

Then open `http://<this machine's IP>:8080/` on the phone or tablet; the page opens in Live. Plain
HTTP is enough: the page uses no camera here, so it needs no secure context. Flags worth knowing:
`--port`, `--fps`, `--no-frames` (the service saying it has no frame: the last picture should stay
under "No picture from the camera", every sensor should read `unknown` with the reason, and Details
should keep the camera line, read `lost`), `--churn` (drops the event-stream clients every 20 s, as the real service does
after a save, so the page re-reads the manifest), `--power-off` (track power off for the whole run:
the picture keeps moving with no boxes, and every sensor but Refused reads `unknown` with the
reason `track power off`) and `--archive <dir>` (below).

Besides `PUT /live/classify-paused`, the stand-in takes `PUT /live/detect-paused` and
`PUT /live/detect-every` as `LIVE.md` gives them. Its detector runs once each interval, 10 s at the
start, and the L0 boxes stay where they are between runs. A paused detector sends no `l0`. Both
settings hold until the stand-in stops.

### Checking the archive on a service

The stand-in serves a version 5 archive as `LIVE.md` gives it: the list of files at
`GET /live/archive/` and each file under it. Without `--archive` it serves its own made-up archive
(a manifest with a camera height, the frame as the reference image, and four sensors) and no `ETag`, which is a
**read-only** archive from the page's side: the page opens it with editing off.
With `--archive <dir>` the folder is the archive, and the stand-in follows `LIVE.md`'s saving rules
over it — `PUT` and `DELETE` per file, the SHA-256 of the manifest in `ETag`, `If-Match` on every
write, 412 on a stale one, and **411 on a body with no `Content-Length`**. It does not serve a new
reference image, the create of an archive, or the corpus.

```sh
cp -R <some archive>.r49 /tmp/yard    # a version 5 archive folder, such as one of rails49/r49's archives/
pnpm --filter @occupancy/ui build
node bin/live-stub.mjs --archive /tmp/yard
```

The page opens that archive at load. Add an image, label it, wait for the save (10 s, or press
Cmd/Ctrl+S), reload: the image and the label are there, and the folder holds the image under
`images/` with its label file beside it. Delete it, save, and both files are gone.

Press the editor's camera button ([#381](https://github.com/rails49/occupancy/issues/381)) and the
stand-in's next frame is added to that archive: the editor shows the new image, and the next save
writes it into the folder. With `--no-frames` the button is disabled, because the stand-in sends no
frame.

The occupancy service's conformance check passes against the stand-in, with frames on and off, and
with track power on and off. The service's `tests/test_live_stub.py` runs it so in the gate. By hand:

```sh
uvx --from git+https://github.com/rails49/rails49#subdirectory=occupancy/service live-check http://localhost:8080/live
```

## 📷 Capture

A 48 MP ceiling capture of the layout, from the iPhone into an archive with no
hand conversion. The editor's "Capture from Camera" takes the occupancy
service's next frame, which is not a 48 MP still, so the photographs that train
the detector come from the Camera app and reach the archive as files.

1. iPhone 16 Pro Max face down on the ceiling, about 1500 mm above the layout.
   Camera app at ProRAW 48 MP, 1x lens. Shutter and preview from the Apple Watch
   Camera Remote.
2. iCloud Photos syncs the shots to the Mac. Photos set to "Download Originals
   to this Mac", or wait until the originals have downloaded.
3. In Photos, select the session's shots, File → Export → Export Unmodified
   Original, into `<capture>/raw/`.
4. `bin/dng-to-jpeg.py <capture>` writes `<capture>/jpg/`.
5. In the editor on the occupancy service's page, add all of `<capture>/jpg/`
   in one pick.

`<capture>` is a folder of your own, outside this repository. The DNGs stay
there, in `<capture>/raw/`, and only the JPEGs go into the archive, converted at
quality 95 — the format
[rails49/detector#25](https://github.com/rails49/detector/issues/25) trained on.
No browser decodes DNG, which is why step 4 runs on the Mac rather than in the
app.

The pick is one undo entry, and each image keeps the filename
`bin/dng-to-jpeg.py` gave it, which is the DNG's stem — the name the shot had on
the phone ([#262](https://github.com/rails49/occupancy/issues/262)). That is how
the corpus is indexed outside this program. A shot the pick cannot store is left
out and named, and the rest of the session still lands.

Face down, iOS cannot tell which way is up, so a shot decodes portrait or
carries an orientation tag. The editor sets the tag to 1 in the bytes it stores,
and refuses an image whose stored array is portrait
([#255](https://github.com/rails49/occupancy/issues/255)).

Stay on the 1x lens for the whole session. Every image in an archive is the size
`camera.resolution` declares — the first one sets it, and the editor refuses one
of another size, naming both
([#260](https://github.com/rails49/occupancy/issues/260)). A 0.5x shot is
another field of view at another pixel count, so a label authored on it lands in
the wrong place.

## 🤖 Proposing cars

`bin/propose-cars.py` asks Claude for the cars on every image of an archive
that is not labeled complete, and saves them into it as proposals
([#419](https://github.com/rails49/occupancy/issues/419)). It reads and saves
the archive of an occupancy service, so it works on whatever the editor opens
there.

```sh
ant auth login                                  # once: the API sign-in it uses
bin/propose-cars.py http://<service>:8080/live  # the service's base URL
```

With no URL it takes `$OCCUPANCY_SERVICE`, and a URL given wins over it. A line such as
`export OCCUPANCY_SERVICE=https://occupancy.example.org/live` in your shell's
startup file saves typing it.

It says how many images it will send and what that costs, about $0.60 an
image, and waits for a yes. A run takes minutes, and saves once, at the end.
Do not edit the archive while it runs: once it saves, a page still holding the
earlier copy is refused on its next save. When it is done, reload the page.

Then check each image in the editor. A proposal is a label like any other: move
its ends, split it, change its class or delete it, and add the cars it missed.
An edited proposal becomes `corrected`. Set labeled complete when the image is
right. It misses light cars on a light background, a car cut by the frame edge,
a car that leans far from its track, and a crane with its jib wagon.

## 🤝 Contributing

See [SPEC.md](SPEC.md) for what the system is meant to do and why — the requirements,
the `.r49` format, and the reasoning behind the design. Much of it is the target rather
than a description of what ships today.

See [docs/SYSTEM.md](docs/SYSTEM.md) for how the stages fit together. The detector, its training and the training data
are in [detector](../detector/).

Pull requests are welcome. By contributing you agree that your contributions
are licensed under the [MIT License](LICENSE), the same terms that cover the
rest of the project. There is no CLA.

## 📄 License

The code in this repository is MIT. See [LICENSE](LICENSE).

