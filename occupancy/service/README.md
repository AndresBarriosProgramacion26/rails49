# The occupancy service

A process that takes one archive and one camera, runs the models where the frames are, and publishes each sensor's occupancy. It reports what the models see, which is sometimes wrong. It is not a safety interlock.

[LIVE.md](LIVE.md) is the HTTP contract for its live data. Anyone can implement it.

## Install

```sh
uv sync
../../scripts/install-hooks.sh # refuse commits on main, and run the root gate before each push
```

`rails49-classifier` and `rails49-testing` are path sources on the folders beside occupancy. The two pins are the r49 version in `pyproject.toml`, set from the root's `r49.toml`, and the model files in occupancy's `deploy/service.Dockerfile`. The rules: the root's [`docs/PINS.md`](../../docs/PINS.md).

## Run

```sh
uv run python -m occupancy_service --archive <path> --camera /dev/video0 --broker <host>:<port>
```

This starts `Capture`, `L1Loop`, `Publisher` and `LiveServer`, and logs to stderr. With a detector model in the image, `L1Loop` also runs the [detector](#l0). The camera's size is the open archive's `camera.resolution`, and with no archive the largest MJPEG size `ffmpeg -list_formats` gives for the camera. Each archive `L1Loop` opens, after a save too, sets it, and a new size starts `ffmpeg` again.

`--camera` is a V4L2 device path, or the URL of an MJPEG stream: any value with `://` in it. A stream is not asked for a size or a rate: its source sets both, so `--frame-rate` does not apply to it, and its frames must already be at the archive's `camera.resolution`. See [A camera that is not a USB webcam](#a-camera-that-is-not-a-usb-webcam).

`--archive` may hold `{railroad}`, as in `--archive=/archives/{railroad}.r49`. Then the service starts with no archive, and opens the loaded railroad's archive once a profile's [railroad topic](#profile-files) names it. A new name, or a new stamp on the same name, opens that railroad's archive for the next frame, as a save does: `events` clients are closed at its first result. A row with `built: false` or an empty name is ignored. A name with a `/` in it has no archive. With no profile naming a railroad topic, `{railroad}` stays unfilled and the service runs with no archive. `occupancy_service.railroad` follows the topic on a connection of its own. A lost broker changes nothing, and the retained row comes again on the next connection.

With no archive at the path, or none yet for the railroad, the service runs, publishes no L1 and no L0, and answers as [LIVE.md](LIVE.md#no-archive) says. A path with no `{railroad}` is the archive whatever railroad is loaded, and the railroad's name is still followed for that answer.

| Flag | Goes to | Default |
| :--- | :--- | :--- |
| `--archive` | `L1Settings.archive`, or with `{railroad}` in it `RailroadSettings.archive` | Required |
| `--camera` | `CaptureSettings.device`: a device path or an MJPEG stream URL | Required |
| `--broker <host>:<port>` | `PublisherSettings.host`, `port` | Required |
| `--profile`, repeated | `PublisherSettings.profiles` | `occupancy` |
| `--address` | `ServerSettings.address` | `127.0.0.1` |
| `--port` | `ServerSettings.port` | `8000` |
| `--engine` | `L1Settings.engine` | `auto` |
| `--device` | `L1Settings.device` | `auto` |
| `--frame-rate` | `CaptureSettings.frame_rate`, for a device only | `20` |
| `--detector-engine` | `L1Settings.detector_engine` | `auto` |
| `--detector-device` | `L1Settings.detector_device` | `auto` |
| `--detector-threads N` | `L1Settings.detector_threads` | `2` |
| `--detect-every SECONDS` | `L1Settings.detect_every` | `10` |
| `--combine-l0` | `L1Settings.combine_l0` | Off: L1 is the classifier's alone |
| `--power-topic` | `PowerSettings.topic`, on the `--broker` | None: never [paused](#track-power) |
| `--corpus FOLDER` | `Corpus.folder`: the folder of the box's [copy of the corpus](#the-copy-of-the-corpus). The findings files are kept in `FOLDER-findings` beside it. Empty is none | None: no copy |
| `--corpus-remote URL` | `Corpus.remote`: the repository the copy is cloned from | `https://github.com/rails49/r49` |

`auto` lets the service pick, and any other value is used as given. For the classifier:

- OpenVINO on `GPU`, when `openvino` imports, lists a device named `GPU`, and the model loads there. `GPU.0` and `GPU.1` do not count.
- Else OpenVINO on `CPU`, when `openvino` imports.
- Else onnxruntime on `CPU`.

For the detector, OpenVINO on `CPU` when `openvino` imports, else onnxruntime with no device. `latest` reports that as `CPU`, where `rails49-detector` runs a model given no device. It never tries the GPU, which rails49/occupancy-service#13 measures. An explicit `--detector-device=GPU` still works.

One log line at start names the classifier's engine and device, with the reason it is not on the GPU: the error when the model did not load on a listed GPU, the devices OpenVINO lists when it lists no `GPU`, or that `openvino` did not import. Another names the detector's, when one loads. `latest` reports them in [`classifier` and `detector`](LIVE.md#optional-fields).

Each of these refuses the process: it exits 1 with one line on stderr, with no `ffmpeg` started and no port left bound. A flag that argparse refuses, such as a malformed `--broker`, exits 2.

- An archive that cannot be read, which is anything `r49.load` raises but for a path with nothing at it, including a manifest with no `id` and an archive of format version 4. `control`'s timer per sensor reports the silence, and a restart policy picks up a repaired archive with no person restarting anything. A running service that loses its archive keeps its geometry. A railroad's archive that cannot be read is logged, and leaves the service with no archive.
- A profile that raises `ProfileError`, and two active profiles that name different railroad topics.
- An address that cannot be bound.

None of these refuses it. The process starts, and the parts report and recover as they do at any other time:

- A camera that is absent: sensors read `no frames`.
- A broker that is absent: it is retried, and `latest` answers meanwhile.
- A model that does not load: sensors read `no model`.
- A detector model that does not load, or a detector model with `rails49-detector` not installed: `latest` says so in [`detector`](LIVE.md#optional-fields), and L1 comes from the classifier alone.

SIGTERM and SIGINT both stop the parts and exit 0. `service stopped` goes out for every sensor while a broker is connected, and no `ffmpeg` is left behind.

`live-check` tests a running implementation against the contract:

```sh
uv run live-check http://localhost:8000/live
uv run live-check --save http://localhost:8000/live    # also rewrites manifest.json with its own bytes
```

Its tests run it on [the answers](LIVE.md#answers) in `conformance/live/latest.json` and `conformance/live/events.json`, beside `conformance/l1.json`. The UI's `liveContract.test.ts` runs the page's parser on the same files.

### The copy of the corpus

With `--corpus`, `occupancy_service.corpus` keeps a clone of r49 in that folder, and the service serves the corpus's archives beside its own for review, as [LIVE.md](LIVE.md#basecorpus) says. At start, a folder that is empty or absent is cloned into from `--corpus-remote`, in the background, so the service answers meanwhile. A folder that holds a clone is left as it is, with any change in it. A folder that holds other files leaves the service running with no copy, and one log line says why. A clone that fails also leaves it with no copy, logs one line, and is tried again each minute. The service names the files of the copy that differ from its commit, and fetches `--corpus-remote` and brings the copy to `main` when asked. The camera, the loop and what the service publishes do not read the copy. The copy needs `git` on the `PATH`, which the service image holds.

`occupancy_service.findings` fetches the findings file of the newest model tag of each trainer from GitHub's API and keeps it, with its tag, in the folder `<FOLDER>-findings` beside the clone. It asks GitHub when a page asks for a file, at most once in ten minutes for each file, with no token. A failure leaves the kept file as it is, and logs one line.

## L1

`occupancy_service.l1` turns the newest frame into L1. It reads the archive's manifest and sensors file, and only the drift check reads an image. An archive with no sensors file has no sensors. `L1Settings` holds the archive's path, the distance from a track past which a sensor has no track (0.3 G), the time until `scoring stalled` (`stalled_after`, 1 s), the [drift check](#drift)'s settings, and the engine, device and model, which default to `auto` and the [model in the image](#models). `CaptureSettings` holds the time until the camera is `lost` (`lost_after`, 1 s).

The `openvino` engine needs the `openvino` extra (`uv sync --extra openvino`). The dev group holds it too, so the tests run it on the CPU. onnxruntime runs only on the CPU, and any other device reads `no model`.

Each frame is judged through the newest [alignment](#drift). A sensor's position goes through the homography, its track direction through the homography's local linear part, and the classifier cuts its patch there, so `latest?patches=1` serves the patch it judged. No frame is warped. DPT, and with it the patch's scale, stays the reference image's. With no alignment, as with the check off or `unmeasured`, frames are used as if the camera had not moved.

At or above the model's threshold a sensor is `occupied`, and below it `clear`. There is no smoothing across frames. With the detector and `combine_l0`, [L0](#l0) is combined with this, and can make a sensor `occupied`, or answer `no track` and `no model`. A sensor is `unknown`, with one of these reasons, the first that applies:

| Reason | When |
| :--- | :--- |
| `drift` | The newest [drift fit](#drift) failed, or its alignment error is past the tolerance. This reason is on every sensor, whatever else applies to it. |
| `no model` | The model did not load. |
| `DPT unresolved` | The calibration gives no DPT. |
| `no track` | The sensor is farther than the limit from every track. |
| `no frames` | The camera is `lost`, which takes about 1 s without a frame. Nothing is served from before the loss. |
| `track power off` | Scoring is [paused](#track-power), or has resumed and no result has come yet. |
| `classifier paused` | The classifier is [paused](LIVE.md#put-baseclassify-paused), or has resumed and no result has come yet. Track power off comes first. |
| `scoring stalled` | The camera is fine, and for about 1 s no result has come. |
| `wrong frame size` | The frame does not match `camera.resolution`. |
| `outside the frame` | The sensor's patch, where the alignment puts it, does not lie wholly inside the frame. The patch is the model's, `across_g` × `along_g` gauges at the reference image's DPT, along the track. The sensor is not scored, and has no score and no patch. |

**The turnout limit:** a sensor near a turnout is scored like any other, but the training data leaves such positions out, so the classifier's accuracy there is not known. The service does not detect these sensors, and reports nothing special for them.

## L0

The detector is `rails49-detector`, which is AGPL and installed separately: no dependency of this package names it, and the gate installs it nowhere. `occupancy_service.detector_model` is the one module that imports it, and only when `L1Settings.detector_model` is set. The command line sets it when the image holds a [detector model](#models). With none, the default, the service runs as it would without the detector. The [image](#box) installs it from the detector folder.

The model loads once, at start, as the classifier's does, and a restart tries again. `latest` reports the load in `detector`: `ok`, with what it runs on and its model's file name, or `failed` with the reason. A detector that raises or hangs after a good load stays `ok`: its L0 goes stale, `l0_age_ms` grows, and the log says why. With `combine_l0`, L1 stops counting that L0 at `l0_limit`.

The detector runs on its own thread, so it never holds up the classifier: it takes the newest frame, runs, and waits `detect_every` (10 s). A very large `detect_every` gives one run, on the first frame. [`PUT /live/detect-every`](LIVE.md#put-basedetect-every) changes it while the service runs. [`PUT /live/detect-paused`](LIVE.md#put-basedetect-paused) [pauses](../GLOSSARY.md#paused) the detector while the service runs. `detector_engine` and `detector_device` are its own settings, and `detector_threads` (2) is the most threads a run uses. With no DPT, or a frame not at `camera.resolution`, there is no run. A reload of the archive and a camera loss drop the newest L0, and a run in progress then keeps none. `timings` reports `detect_ms`, `l0_rate_fps` and `l0_age_ms`.

The target: with the detector running, no service delay is over 500 ms in a one-hour run, and the largest is at most 100 ms above the largest with the detector off.

Measured on a 2018 Mac mini (i7-8700B), turbo off, 30 sensors, 3840×2160 at 20 fps (#199):

| | A detection every | Largest service delay in an hour |
| :--- | :--- | :--- |
| Detector off | – | 261 ms (ten minutes) |
| Two threads, interval 0.1 s | 1.6 s | 318 ms |
| Three threads, interval 0.1 s | 1.3 s | 1083 ms: the box overheated |

Six threads, OpenVINO's default on that box, added about 155 ms to the largest delay at an interval of 10 s.

With `combine_l0` off, the default, L1 is the classifier's alone, as with no detector. With it on, each classifier result is combined with the newest L0 no older than `l0_limit` (5 s), when the result is read. Past the limit the detector says nothing. Results that are not the classifier's, such as `no frames` or `drift`, are not combined. On or off, `latest` has the newest L0, as [LIVE.md](LIVE.md#optional-fields) says: `l0_limit` applies to combining only.

L0 is kept in reference pixels. Each detection's centre goes through the inverse of the newest [alignment](#drift), its angle through the inverse's local linear part, and its length and width are kept. With no alignment, frame pixels are taken as reference pixels.

A detection whose centre is then in one of the archive's exclusion zones is dropped, before L0 is kept: `latest` and the profiles carry the others alone, and L1 is combined with them alone. A zone is in reference pixels, so it moves with the camera as a sensor does. A sensor in a zone is scored as any other. An archive with no zones drops nothing.

The detector says a sensor is occupied when the sensor's position in the reference image lies strictly inside a box. A box keeps a detection's centre and angle, takes the car width, `DPT × 3000 / 1435`, in place of the predicted width, and is `margin_g` (2 G) longer at both ends, with the reference image's DPT. Where several boxes cover it, the highest confidence wins. A sensor in the frame and in no box is clear, and the detector says nothing of a sensor outside the frame. A sensor is in the frame when the alignment puts it there. [`conformance/l1.json`](LIVE.md#l1-cases) holds these cases, for rails49/occupancy#337 to share.

With `combine_l0` on:

| Classifier | Detector | L1 |
| :--- | :--- | :--- |
| `occupied` | any | `occupied` with the higher confidence |
| any answer but the reasons in the last row | `occupied` | `occupied` |
| `clear` | `clear`, or no fresh L0 | `clear` |
| `no track` or `no model` | `clear` | `clear` |
| `no track` or `no model` | no fresh L0 | `unknown` with the classifier's reason |
| `no frames`, `scoring stalled`, `wrong frame size`, `DPT unresolved`, `outside the frame` | any | `unknown` with the classifier's reason |

`drift` stands over all of these, as in [L1](#l1).

The own-vocabulary [profile](#profile-files) publishes each L0 on `occupancy/<archive id>/l0`.

## Track power

With `--power-topic`, `occupancy_service.power` follows control's track power on a connection of its own to the broker, and pauses the `L1Loop` while the newest message there reads `off`. Control publishes it retained, as `{"power": "on" | "draining" | "off", ...}`, on `tc49/layout/state/power`. `on`, `draining`, a message that cannot be read and a lost connection all resume it, so a fault never leaves scoring paused.

While paused, no frame is decoded, scored, given to the detector or checked for drift. `ffmpeg` keeps running and the models stay loaded, so the first result after a resume comes with the next frame. Until that first result a sensor reads `track power off`, unless a reason above it in [L1](#l1)'s table applies, and `latest` carries the camera's newest frame, [not scored](LIVE.md#a-frame-that-was-not-scored). The same holds for `classifier paused`. The profiles keep repeating, so control's timer per sensor gets its reports.

A [paused classifier](LIVE.md#put-baseclassify-paused) is a separate flag. Scoring runs only when neither it nor track power is set, and track power coming back does not set the classifier running. The detector and the drift check keep running while only the classifier is paused.

## Drift

`occupancy_service.drift` fits an alignment of each sampled frame to the archive's reference image, the image its manifest names in `reference`: the homography that takes a point of the reference image to the same point of the layout in the frame. [L1](#l1) and [L0](#l0) judge each sensor through the newest alignment.

The fit:

- Both images go to Rec. 601 luma, stretched bilinearly to the working width, and are cut into square blocks that overlap by half. A block is halved in size while the image is too small for it.
- Each block has its mean taken out and a Hann window applied. Its shift is the peak of the whitened cross-power spectrum, so lighting drops out with the magnitude. The fraction of a pixel is the ratio of the peak's larger neighbour to the sum of the two.
- A block is usable when its peak stands at least 10 times above the spread of the correlation of two unrelated blocks, about 1 / the block size. Blank table and parallel rails give low peaks, so they are left out.
- The homography is fitted to the usable blocks' shifts by RANSAC over 200 sets of four blocks, the same sets on every reading. The blocks within 2 working pixels of the best set's homography are fitted again by least squares, weighted by peak height, three times. Blocks a train moved fall outside and are dropped.
- The fit fails with `too few usable blocks` when fewer than the smallest number of usable blocks are kept.
- The alignment error is how far the shifts of the blocks the fit kept disagree with the homography: their root mean square, weighted as in the fit. `px` is the largest movement the homography gives at any sensor. Both are in pixels of the reference image.
- A frame of another size is stretched onto the reference, and the homography ends in that frame's pixels.

`L1Settings` holds:

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `drift_every` | 3 s | The time between readings. |
| `drift_tolerance_g` | 0.25 G | The drift tolerance, the largest alignment error accepted, in track gauges. It is multiplied by the layout's DPT. `None` turns the check off. |
| `drift_min_blocks` | 16 | The smallest number of usable blocks a fit needs. |
| `drift_block_size` | 128 px | The block size, in working pixels. |
| `drift_working_width` | 960 px | The working width, or the reference's own width if that is smaller. |

The check takes the newest frame on its own thread, at once and then every interval, so a slow check does not delay L1. Every sensor is `unknown` with the reason `drift` while the fit has failed or its error is past the tolerance. Models and sampling keep running through a refusal, so a fit that holds again ends it with no restart. Each fit replaces the last, with no filter across samples and no override.

`latest` reports the alignment in [`drift`](LIVE.md#drift), and every MQTT profile carries the refusal as it carries any `unknown`.

| `unmeasured` | When |
| :--- | :--- |
| `no reading yet` | The check has not read a frame yet. |
| `no reference image` | The archive does not hold the reference image. |
| `DPT unresolved` | The calibration gives no DPT. |
| `check failed` | The reference image or a frame does not decode, the reference image is too small to hold a block, or the check raised. A failed reference image stays so until a reload, and a failed frame until the next sample. |

With any of these, L1 goes on as if the camera had not moved. A reload rebuilds the check, on the thread that samples, from the new reference image and sensors. The last alignment, and any refusal, stands until the next reading, under the reload's DPT and so its tolerance, unless the reload leaves nothing to measure against.

The alignment error is in pixels of the reference image and DPT is in `camera.resolution` pixels, so the two compare directly only when the reference image is at `camera.resolution`.

## HTTP

`occupancy_service.server` serves [LIVE.md](LIVE.md) under a fixed `/live`, with a thread per request. `ServerSettings` holds the address and port, which default to `127.0.0.1:8000`, and the limits of `events`. The caller owns the `L1Loop`. There are no `Access-Control-*` headers. Only a write, `flip` and `row` check `Origin`.

| Route | Answer |
| :--- | :--- |
| `GET /live/latest` | The newest scored frame, not the newest captured one. It does not wait: with no frame to serve it is the JSON part alone. |
| `GET /live/latest?after=<frame id>` | The same, once there is a newer frame, or after about 1 s. An id from before a restart counts as older than any frame. |
| `GET /live/latest?patches=1` | Also one PNG part per sensor with a patch, encoded only then. |
| `GET /live/latest?times=1` | Also `times`, the service delay of each frame scored in the last 2 s. |
| `GET /live/events` | Every sensor's state, then each new state or reason, with a comment line every 15 s. |
| `GET /live/archive/` | [Every file of the archive](LIVE.md#the-list-of-files), named by `rails49-r49`'s `entries()`, each read from disk to hash it. A file being saved has a dot name until its rename, so it is not listed. With no archive, a 404 with a [JSON body](LIVE.md#no-archive). |
| `GET /live/archive/<path>` | The file, through `rails49-r49`'s `image()`, from the archive's folder. What it reports absent, or a path with a segment that starts with a dot, is a 404. With no archive, `manifest.json` is a 404 with a [JSON body](LIVE.md#no-archive). |
| `POST /live/align` | [The frame in the body in the reference image's pose](LIVE.md#post-basealign). Each request builds a drift check with the [drift settings](#drift) and no sensors, on its own thread. The frame is warped with Pillow's bilinear perspective transform and encoded at JPEG quality 95. The drift check's own reading is left as it is. |
| `POST /live/row` | [The scores of a row of points along a track past a sensor](LIVE.md#post-baserow), on the newest frame, which is [saved](#scoring-a-row). |
| `POST /live/delays/reset` | [Starts a new period](LIVE.md#post-basedelaysreset) of `delays`. The period is kept in memory only, so a restart starts one too. |
| `POST /live/reference` | [A new reference image](LIVE.md#a-new-reference-image) in place of the old one. The body is parsed with Python's `email` package. |
| `PUT /live/detect-every` | [Sets the detector's interval](LIVE.md#put-basedetect-every) in place of `detect_every` until the service stops. |
| `PUT /live/detect-paused` | [Pauses the detector](LIVE.md#put-basedetect-paused), or sets it running again, until the service stops. |
| `PUT /live/classify-paused` | [Pauses the classifier](LIVE.md#put-baseclassify-paused), or sets it running again, until the service stops. |
| `POST /live/flip` | `{"delay_ms": <number>}`, the camera's delay for one flip of a screen in front of it. It is for [camera calibration](#camera-calibration), and not part of LIVE.md. |
| `PUT /live/camera-delay` | Stores the camera's delay over a run of flips, for [camera calibration](#camera-calibration). Not part of LIVE.md. |
| `GET /live/setup` | The [stored camera delay and bench result](#stored-results) of the running setup. Not part of LIVE.md. |

`PUT` and `DELETE` under `/live/archive/` [save back to a folder archive](LIVE.md#saving). `occupancy_service.archive_writer` does the writing, because `rails49-r49` only reads: each file goes to a dot-named temp file in its folder, is flushed to disk, then renamed. A saved manifest, and a saved or deleted `sensors.json`, reloads the `L1Loop`. A label file and `sensors.json` are parsed with `rails49-r49` before they go in place. A `PUT` with `If-None-Match: *` [creates the archive](LIVE.md#creating-an-archive) at `--archive`'s path, the loaded railroad's name in place of `{railroad}`, where nothing is: `ArchiveCreator` puts the reference image in a fresh dot-named folder beside that path, adds the manifest once it names that image, loads the folder with `rails49-r49`, and renames it to the path. The `L1Loop` then opens it. `occupancy_service.origin` holds a copy of `is_own_page` from `control`, with the code unchanged, and a change there is copied here by hand.

`POST /live/reference` is written by `ArchiveWriter.replace_reference`. It writes the new image and manifest to dot-named temp files, renames the old reference image, its label file and `images/` into a dot-named folder in the archive, then renames the image and the manifest into place. A failure before the manifest's rename moves everything back. After it, the dot-named folder is deleted and the `L1Loop` reloads.

`latest`, `events` and `manifest.json` are `no-store`. `frame_id` holds a token for this run of the service, and readers treat it as opaque.

A frame not at `camera.resolution` is left out of `latest`, because the contract has the frame part at that size, and each sensor says `wrong frame size`. With no frame served, `timings` still holds the figures of the last 2 s of results.

An `events` client that takes over 2 s over one write, or has over 1000 changes waiting, is dropped, and gets the full state when it reconnects. Each client waits on its own thread, so it holds up neither the others nor the scoring loop.

A client that closes or resets a connection ends that connection's thread, and nothing is printed.

### Camera calibration

The camera's own delay is measured with a screen in front of it that flips between black and white. The caller sends `POST /live/flip` at the moment its screen flips. The service notes when the request arrived, on its own clock, and answers when the first frame that shows the change has arrived: `{"delay_ms": <number>}`, the time between the two. After 1 s with no such frame it answers `{"delay_ms": null}`.

The body may name the area of the frame the screen covers, in frame pixels: `{"area": {"x": 8, "y": 16, "width": 64, "height": 48}}`, its top left corner, its width and its height, each a whole number. With an empty body, or no `area`, the area is the middle quarter of the frame's width and of its height. An area of one pixel is taken.

A frame shows the change when the mean brightness of the area has crossed the midpoint between the two levels. The levels are the area's brightness in the newest frame at each of the last two flips. A frame at the midpoint does not count, nor does one after the flip that the area is not wholly inside. The first flip of a run has one level only and is answered `null` at once. So is a flip with no frame before it.

While a flip is awaited, `Capture.every_frame()` gives the request's thread every frame that arrives, so none is skipped. The scoring loop still takes only the newest. Each of these frames is decoded at an eighth of its size. `occupancy_service.flip` holds the detection, as a function from the brightness of the frames' area and the flip time to the delay. Flips are timed one at a time: a flip that arrives while another is awaited is answered `null` at once, and is not one of the last two flips.

`POST /live/flip` is refused:

| Status | When |
| :--- | :--- |
| 403 | A foreign `Origin`, as for a write. |
| 411 | No `Content-Length`. |
| 422 `body/json` | The body is neither empty nor a JSON object. |
| 422 `area/number` | `area` is not an object of `x`, `y`, `width` and `height`, each a whole number. |
| 422 `area/frame` | The area is not wholly inside the newest frame, or has no width or height. A JSON `reason` field names the frame's size, as `the frame is 1920 × 1080`. |

A 422 has the rule in a JSON `error` field, as a refused save has. A refused flip is not timed, and is not one of the last two flips.

`PUT /live/camera-delay` takes the delays of one run of flips, `{"samples_ms": [...], "screen": "<name>"}`, and answers 204. `screen` names the screen that flipped, whose own delay is in the samples. The service stores them with the setup they were measured on, as `camera-delay.json` in the [setup folder](#stored-results). It makes the folder, writes a dot-named temp file there, flushes it to disk and renames it. A new run replaces the file.

| Status | When |
| :--- | :--- |
| 403 | A foreign `Origin`, as for a write. |
| 411 | No `Content-Length`. |
| 422 `body/json` | The body is not a JSON object. |
| 422 `samples/none` | `samples_ms` is absent, not an array, or empty. |
| 422 `samples/number` | A sample is not a number from 0. |
| 422 `screen/none` | `screen` is absent, not a string, or empty. |
| 409 `camera/stream` | The camera is a stream. No stored delay [matches a stream](#stored-results), so none is stored, and what was stored before stands. |
| 500 | The file could not be written. The log says why, and what was stored before stands. |

A 422 and the 409 have the rule in a JSON `error` field, as a refused save has.

### Stored results

The service keeps what was measured on its setup in the `setup` folder beside the archive: `setup` in the folder that holds `--archive`'s path, which is `/archives/setup` on a [box](#box). Where a folder of that path holds `{railroad}`, it is `setup` in the last folder above it, so every railroad shares one. `PUT /live/camera-delay` writes `camera-delay.json` there, and [`sensor-bench`](#the-sensor-bench) writes `bench.json`. Each file holds, under `setup`, the setup it was measured on, with no field where the setup has none:

```json
{
  "camera_model": "HD Pro Webcam C920", "usb_id": "046d:082d",
  "mode_asked": { "width": 1920, "height": 1080, "rate_fps": 30 },
  "frame_size": { "width": 1920, "height": 1080 },
  "processor": { "cpu": "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "gpu": "Intel(R) UHD Graphics 630" },
  "engine": "openvino", "device": "GPU", "classifier_version": "0.1.0"
}
```

A bench runs on recorded frames, so `bench.json` names no camera. `occupancy_service.setup` holds the record and the folder's name.

A stored camera delay is used when the running camera's model, USB id and mode asked are the ones it was measured on. A stream has none of the three, so no stored delay matches it. A stored bench result is used when the frame size, the processor, the engine, the device and the classifier's version are the ones it was measured on. None matches while no model has loaded. A result that does not match is left on disk and not used. Each file is read once, at start. One that cannot be read is logged, left as it is, and not used.

With a stored camera delay that matches, `latest` has `report_delay_ms` and `spread_ms` in [`timings`](LIVE.md#timings). With a bench result that matches as well, it has `predicted_delay_ms`. `GET /live/setup` answers with each that matches, and with `{}` where none does:

```json
{
  "camera_delay": { "count": 100, "mean_ms": 85, "p5_ms": 68.5, "p95_ms": 101.5, "longest_ms": 118, "screen": "Studio Display" },
  "bench": {
    "counts": [
      { "sensors_asked": 0, "sensors_scored": 0, "frames": 300, "mean_ms": 31.2, "p5_ms": 29.8, "p95_ms": 33.9, "longest_ms": 41.0, "from_line_ms": 0 },
      { "sensors_asked": 10, "sensors_scored": 10, "frames": 300, "mean_ms": 34.1, "p5_ms": 32.5, "p95_ms": 36.8, "longest_ms": 44.2, "from_line_ms": 0 }
    ],
    "fit": { "fixed_ms": 31.2, "per_sensor_ms": 0.29 }
  }
}
```

`count` is the number of samples, `p5_ms` and `p95_ms` their 5th and 95th percentile, and `longest_ms` the longest. `bench` is `bench.json` without its setup, and [the sensor bench](#the-sensor-bench) says what it holds. `occupancy_service.camera_delay` holds the camera delay's file and match, and `occupancy_service.sensor_bench` the bench result's.

### Scoring a row

`POST /live/row` is for `control`'s stop test, which measures how far a train ran past a sensor. `L1Loop.row` scores the row on the newest frame the camera gives, so while the loop is paused there is none. `occupancy_service.row` places the points. The detector's L0 is not combined, and nothing is published: no MQTT message, no L1 change and no figure in `timings` comes from a row.

The frame's JPEG bytes, as captured, are saved in the `frames` folder beside the archive, found as the [setup folder](#stored-results) is: `/archives/frames` on a [box](#box), and `<store>/occupancy/frames` on a box with `control`. The name is when the frame arrived, in UTC, as `%Y%m%dT%H%M%S.%fZ`, then `.jpg`, and the answer's `frame` gives it. The file is written as `camera-delay.json` is: the folder is made if need be, and a dot-named temp file is flushed to disk and renamed. A second row on the same frame writes the same bytes under the same name. Nothing prunes the folder. A frame that cannot be written is a 500, and the log says why.

The loop's scorer is not run from two threads at once: a lock of its own is held around each call, by the loop for a frame and by a row.

## MQTT

`occupancy_service.publisher` publishes L1 as its active profiles say, over `paho-mqtt`, on one connection that every profile shares. `PublisherSettings` holds the broker's host and port, with no authentication, and the active profiles, which default to the own-vocabulary profile only. It also holds how often to retry a lost broker (1 s), the MQTT keepalive (5 s), and the timeout of connecting (2 s). The connection has no last will: [When the service dies or hangs](#when-the-service-dies-or-hangs) says what each controller sees. The [command](#run) passes `publisher.last_messages` to `LiveServer`, so `latest` reports them. What each active profile sends and last sent is an `ActiveProfile`, in `occupancy_service.active_profile`; `Publisher` keeps the thread and the connection, and hands each pass to a `Sender`, which sends L0 and runs each `ActiveProfile`.

Every sensor goes out on each connect and on each repeat, and each [L1 change](../GLOSSARY.md#l1-change) goes out at once. What goes out for an L1 change is that sensor's entry in the newest result, so an L1 change a later one has already replaced never goes out, and a sensor with more than one L1 change before the publisher looks sends that entry once. Sensors and the archive's `id` come from the newest result each time, so a reload needs no restart, and a sensor the manifest no longer names stops being reported. It says nothing more, and neither does a topic that a new archive `id` moves. Until the first result every sensor is `unknown`, as [L1](#l1) says, and a repeat is never older than `scoring stalled` allows. A clean stop publishes `unknown` with the reason `service stopped` for every sensor, then disconnects. A lost broker is retried with no restart. Nothing goes out while a connection is down, and every message but the [block lengths](#block-lengths) goes out unretained at QoS 0, so the new connection sends only what is current.

An error in the publisher's own loop, such as a connection that cannot be made, is logged once. Then the connection disconnects cleanly, and nothing more is published. The process goes on, with `latest` and `events`, and a restart publishes again.

### Profile files

A profile is a TOML file the service ships. `--profile` takes a shipped profile's name, and refuses anything else. `PublisherSettings.profiles` also takes a path holding a `/` or ending in `.toml`. A profile is called by its file's name, and two active ones cannot share a name. A file with anything wrong or unknown in it stops the `Publisher` being made.

| Key | Holds |
| :--- | :--- |
| `topic` | The topic template. It may hold `{sensor}` and `{archive_id}`. |
| `payload.occupied`, `payload.clear`, `payload.unknown` | What to send: a table, sent as JSON. Each may hold `{sensor}`, `occupied` also `{confidence}`, and `unknown` also `{reason}`. |
| `repeat` | Seconds between sending every sensor, above 0. |
| `l0_topic` | Optional. The topic of [L0](#l0), which may hold `{archive_id}`. Absent means no L0. |
| `block_lengths_topic` | Optional. The topic of the [block lengths](#block-lengths), with no placeholder. Absent means no block lengths. |
| `railroad_topic`, `railroad_field`, `railroad_stamp` | Optional, all three or none. A topic whose JSON object names the loaded railroad, which fills `{railroad}` in `--archive`, and the fields of its name and of its build's stamp. |

In a table, a string that is only `{confidence}` becomes a JSON number. Anywhere else a placeholder becomes text.

A placeholder is a name of letters, digits and `_` between braces. Braces around a name with a space or a hyphen, such as `{ sensor }` or `{archive-id}`, would go out as text, so a profile holding them in a topic, a payload or a table's key is refused. A table's key cannot hold a placeholder either, since a key is not filled.

A `topic`, `l0_topic` or `block_lengths_topic` that starts with `$`, which a broker keeps for its own topics, is refused, and so is one whose text without its placeholders is over 65535 bytes in UTF-8, the most MQTT allows.

A profile with an `l0_topic` publishes one message per detector run there, never retained, at QoS 0. The message is the [`l0` object of `latest`](LIVE.md#l0) without its `frame_id`, which only `latest` can give. L0 does not repeat, and does not go out on a connect.

#### Block lengths

A profile with a `block_lengths_topic` publishes there, retained at QoS 0, the length of each block the open archive lists, as `block_length` of `rails49-r49` gives it: whole mm at the reference height. A block with no length, its sensors on different tracks or the archive not calibrated, is left out, and two sensors `<name>.A` and `<name>.B` that are no listed block get no length. The message is a JSON object: `at`, the wall time it was sent in seconds, and `lengths`, each block's name to its length. With no archive `lengths` is `{}`:

```json
{"at": 1797420777.1, "lengths": {"Main": 1240, "Siding": 2380}}
```

It goes out on each connect, and when the lengths change. After the service opens another archive, the old lengths stand until the first frame scored against the new one, as the sensors' readings and the archive id do, and that frame's result replaces them. With no frame scored, as with the camera lost, the open archive's lengths go out. A clean stop leaves it on the broker.

A sensor id or archive `id` that a topic holding it cannot carry, because it has `+`, `#`, `/`, a control character or a Unicode non-character, or makes a topic MQTT does not allow, is logged once, and again if a reload removes the sensor and adds it back, and that sensor is not published on that profile. The other sensors and profiles keep reporting.

### When the service dies or hangs

The connection has no last will. MQTT allows one will per connection, so a will on each sensor's topic would need a connection per sensor, and a will never covered a hung service whose connection stays up. A service that is killed, whose host or network fails, that hangs, or whose publisher fails, stops sending, and the broker sends nothing for it. What each controller sees then:

- `control`: its timer per sensor reads `unknown` after 3 s with no report.

### The shipped profiles

`occupancy`, this service's own vocabulary. Each message is an [L1 entry](LIVE.md#l1-entry). With the detector installed, it also publishes L0 on `occupancy/<archive id>/l0`:

```toml
topic = "occupancy/{archive_id}/sensor/{sensor}"
repeat = 1
l0_topic = "occupancy/{archive_id}/l0"

[payload.occupied]
state = "occupied"
confidence = "{confidence}"

[payload.clear]
state = "clear"

[payload.unknown]
state = "unknown"
reason = "{reason}"
```

`control`, whose contract is rails49/control#1147. `layout` has a timer per sensor, which reports a [dead or hung service](#when-the-service-dies-or-hangs) and wants every sensor at least once a second, so `repeat` leaves room for one to be late. It reads the loaded railroad from `tc49/layout/state/railroad`, and publishes the [block lengths](#block-lengths) on `tc49/occupancy/state/block_lengths` ([`bus/docs/BUS.md`](../../bus/docs/BUS.md#event-inventory)):

```toml
topic = "tc49/layout/sensor"
repeat = 0.9
railroad_topic = "tc49/layout/state/railroad"
railroad_field = "name"
railroad_stamp = "at"
block_lengths_topic = "tc49/occupancy/state/block_lengths"

[payload.occupied]
addr = "{sensor}"
occupancy = "occupied"

[payload.clear]
addr = "{sensor}"
occupancy = "clear"

[payload.unknown]
addr = "{sensor}"
occupancy = "unknown"
reason = "{reason}"
```

`addr` is the sensor's id in the archive, so for `control` each id is `<block>.<end>`, the block end the sensor watches. A block end has one publisher ([the bus contract](../../bus/docs/BUS.md#event-inventory)). A railroad may also have detectors of its own, such as current detection, reported by a script of the layout owner's on block ends the archive places no sensor at. How that script publishes is [control's SENSORS.md](../../control/docs/SENSORS.md).

### Other programs

A program other than control reads the `occupancy` profile: subscribe to `occupancy/+/sensor/+`, and each message is an [L1 entry](LIVE.md#l1-entry) for the sensor at the end of the topic, repeated every second. To see them:

```sh
mosquitto_sub -h box -v -t 'occupancy/+/sensor/+'
```

The service ships nothing for JMRI, Rocrail or any other program. A program with only two sensor states needs a bridge that subscribes to these messages, decides what `unknown` means, and publishes what that program reads.

## Box

occupancy's `deploy/compose.yaml` runs the service and the [occupancy page](../) behind the box's door. Both containers join the installation's `rails49` network and publish no ports. On a box with a box name, `compose.https.yaml` is loaded beside it: `occupancy.$BOX_DOMAIN` goes to the page over HTTPS, and `/live` on that host goes to the service, with the prefix kept. The page talks to the service on its own origin.

The door serves both on `occupancy`'s [UI port](../../installation/README.md#two-kinds-of-box), 8084, over plain HTTP, at any host. On a box with no certificate (`BOX_DOMAIN=`) that is the only way in: `http://<hostname>.local:8084` or `http://<address>:8084`. A box with a box name serves the page on 8084 too.

The box's settings for this stack are in `/etc/rails49/occupancy.env`, beside `box.env`. It holds no secret, and is written by hand:

```sh
TC49_UID=1000
TC49_GID=1000
VIDEO_GID=44
RENDER_GID=992
OCCUPANCY_ARCHIVES=/var/lib/rails49/tc49/occupancy
OCCUPANCY_CAMERA=/dev/v4l/by-id/usb-<camera>-video-index0
OCCUPANCY_CORPUS=/var/lib/rails49/corpus
```

The stack is started with both files, from `deploy/`:

```sh
docker compose --env-file /etc/rails49/box.env --env-file /etc/rails49/occupancy.env \
  -f compose.yaml -f compose.https.yaml up -d
```

On a box with no box name, `-f compose.https.yaml` is left out.

The installation runs first: it creates the network and runs `broker`, which the service dials on port 1883. Then, from a clone of this repository on another machine:

```sh
scripts/deploy.sh
scripts/deploy.sh <branch>
OCCUPANCY_SERVICE_BOX=<user>@<host> scripts/deploy.sh
```

The box is the ssh alias `rails49`, which each developer maps to their own box in `~/.ssh/config`, and `OCCUPANCY_SERVICE_BOX` names another. `scripts/deploy.sh` goes over ssh to the box's one checkout of the one repository at `~/rails49`, which every stack's deploy shares, cloned once by hand from `https://github.com/rails49/rails49`. It stops on a box with no `occupancy.env`. It brings the checkout to the head of `main` (or of the branch given as its argument), and refuses a checkout that is not clean. It builds both images from the `occupancy/deploy` folder, so the occupancy, classifier, detector and look folders come from the same commit. It starts them with both settings files and `compose.https.yaml`.

| Setting | Holds | Set in | Default |
| :--- | :--- | :--- | :--- |
| `BOX_DOMAIN` | The box name; empty on a box with no certificate | `box.env` | None |
| `OCCUPANCY_ARCHIVES` | The folder of archives on the box, one `<railroad>.r49` per railroad, mounted read-write at `/archives` | `occupancy.env` | None |
| `OCCUPANCY_CAMERA` | The camera: its path under `/dev/v4l/by-id/`, or an MJPEG stream URL ([below](#a-camera-that-is-not-a-usb-webcam)) | `occupancy.env` | None |
| `TC49_UID`, `TC49_GID` | The user and group the service runs as, so the files it saves are the person's (`id -u`, `id -g`) | `occupancy.env` | None |
| `VIDEO_GID`, `RENDER_GID` | The host's `video` and `render` groups, for the camera and the GPU (`getent group video`, `getent group render`) | `occupancy.env` | None |
| `OCCUPANCY_CORPUS` | The folder of the box's [copy of the corpus](#the-copy-of-the-corpus), mounted read-write at `/corpus`. It holds the clone in `r49/` and the findings files in `r49-findings/`. It must be outside `control`'s store, so that the store's backup does not carry the corpus. Create it, owned by `TC49_UID`, before the first start | `occupancy.env` | None: no copy |
| `OCCUPANCY_DETECTOR_THREADS` | The most threads a detector run uses, passed as `--detector-threads` | `occupancy.env` | `2` |
| `OCCUPANCY_DETECT_EVERY` | The seconds the detector waits after each run, passed as `--detect-every` | `occupancy.env` | `10` |
| `OCCUPANCY_SERVICE_COMMIT` | The commit the images are named by and carry as `org.opencontainers.image.revision` | `scripts/deploy.sh` | `dev`, and an empty revision |

Compose names a missing setting and the file it belongs in, and starts nothing.

The images are `ghcr.io/rails49/occupancy-service:<commit>` and `ghcr.io/rails49/occupancy-page:<commit>`, for amd64 and arm64. The `images` workflow builds and publishes them when an [installation release](../../GLOSSARY.md) is made, and a box runs them from one. `scripts/deploy.sh` builds them on the box under the same names.

The service is passed `--archive=/archives/{railroad}.r49`, so it opens the archive of the railroad `control` has loaded, and runs with none for a railroad that has none yet. A page creates that railroad's archive in the folder by saving its reference image and then its manifest with `If-None-Match: *`. On a box with `control` the folder is `<store>/occupancy`, inside `control`'s store, so the store's backup carries the archives. The folder must exist: compose does not create it.

The service runs the `occupancy` and `control` profiles, pauses while control's track power is off, with OpenVINO on the GPU when the GPU is there, and on the CPU otherwise. It restarts unless stopped, so an archive that could not be read is picked up again once it is repaired. The host's `/dev` is mounted, with video devices and the GPU allowed, so a camera that is unplugged and plugged back in appears with no restart.

An archive is a folder named `*.r49`, of r49's format version 5.

Each image is built from one checkout, with the occupancy folder as its build context. The page's build gets the look folder as the build context `look`. The service's build gets the classifier and detector folders as the build contexts `classifier` and `detector`.

The service image holds `rails49-detector` (AGPL) from the detector folder at the same commit. The license text is at `/usr/share/doc/rails49-detector/LICENSE` in the image, and in `SOURCE` beside it the URL of the detector folder in rails49/rails49 at the commit in `OCCUPANCY_SERVICE_COMMIT`, or at `main` for a build that names none. The detector runs when the image holds a [detector model](#models). To change its interval or thread count, edit `occupancy.env` and run `docker compose ... up -d` again.

The service image builds `ffmpeg` (LGPL) from source, at the version `FFMPEG_VERSION` pins in occupancy's `deploy/service.Dockerfile`, with only what [capture](#a-camera-that-is-not-a-usb-webcam) runs: MJPEG from a V4L2 device, or over HTTP or RTSP, copied to MJPEG with `mjpeg2jpeg`. It has no other codec and no HTTPS. The license text is at `/usr/share/doc/ffmpeg/COPYING.LGPLv2.1`, and the URL of that version's source in `SOURCE` beside it.

With no camera at `OCCUPANCY_CAMERA`, the service keeps running: `latest` has `camera` `lost`, and every sensor reads `no frames`. Occupancy's `deploy/check.r49` is a small archive, with two sensors and a plain grey reference image, that the installation release's check starts the service with, with no camera.

Two steps belong to the box and are not code here:

- On a box with a box name, an `A` record for the `occupancy` label. The door gets a certificate per router, and holds no wildcard.
- `occupancy` in `BOX_UIS` in `/etc/rails49/box.env`, so the installation's page links the UI.

### Models

The service image holds the models: the classifier's, and the detector's when its pins are set. Occupancy's `deploy/service.Dockerfile` pins each file: `CLASSIFIER_ONNX`, `CLASSIFIER_JSON`, `DETECTOR_ONNX` and `DETECTOR_JSON`. What a pin holds and how a model tag is published: the root's [`docs/MODELS.md`](../../docs/MODELS.md). `uv run scripts/model.py publish` at the root publishes a model and opens the pull request that moves that model's pins (detector [README § Models](../../detector/README.md#models), classifier [`docs/models.md`](../../classifier/docs/models.md)). For each set pin the build runs `deploy/fetch-model.sh`, which puts the file in `/opt/models` under its own name, or fails the build when the file does not match the pin's sha256. A download that fails is tried again, except after most 4xx answers (`deploy/fetch-model.sh`).

The service loads the classifier from `/opt/models/classifier.onnx` and the detector from `/opt/models/detector.onnx`, each with its JSON file beside it (`occupancy_service.models`). No flag or setting names another model. With the detector pins empty, the image holds no detector model and the detector is off. With them set, the detector model's license, the AGPL, is the one `rails49-detector` carries. The build copies it to `/usr/share/doc/rails49-detector-model/LICENSE`, and writes the URL of the model's tag to `SOURCE` beside it.

To try a model that has no model tag, see MODELS.md's [Try an unpublished model on a box](../../docs/MODELS.md#try-an-unpublished-model-on-a-box).

Outside the image, `sh ../deploy/fetch-model.sh <pin> /opt/models` puts a pinned file where the service looks for it.

## A camera that is not a USB webcam

A camera that is not a USB webcam is read as an MJPEG stream, served by a program on the box's host or by the camera itself. `OCCUPANCY_CAMERA` is then the stream's URL, over `rtsp://` or `http://`. `ffmpeg` copies the stream's JPEGs as it copies a webcam's, and reads RTSP over TCP. The service's container reaches the box's own host as `host.docker.internal`.

- Only MJPEG is read. A stream in H.264 or any other codec gives no frames: `ffmpeg` fails and is started again, and every sensor reads `no frames`.
- Frames are not scaled. The stream's size must be the archive's `camera.resolution`; at any other size each sensor reads `wrong frame size`.
- A stream that ends or stalls is handled as an unplugged webcam: the camera is `lost`, and `ffmpeg` is started again until the stream is back.
- The service sets no camera controls. Exposure, white balance and focus are set where the stream is made: in the program that serves it, or in the camera's own settings.
- A user and password in the URL are passed to `ffmpeg` as given, and show in `ps` and in `ffmpeg`'s error lines.
- `capture_ms`, `service_delay_ms` and a frame's age count from when the frame reached the service. Time in the program that serves the stream, or on the network, is not in them.

### The Raspberry Pi camera with mediamtx

[mediamtx](https://github.com/bluenviron/mediamtx) serves the Pi's ribbon camera over RTSP. Download its `arm64` release onto the Pi, and replace the `paths` section of `mediamtx.yml` with:

```yml
paths:
  cam:
    source: rpiCamera
    rpiCameraCodec: mjpeg
    rpiCameraWidth: 1920   # the archive's camera.resolution
    rpiCameraHeight: 1080
```

`rpiCameraCodec` must be `mjpeg`: its default, `auto`, picks H.264, which the service does not read. Then, in `/etc/rails49/occupancy.env`:

```sh
OCCUPANCY_CAMERA=rtsp://host.docker.internal:8554/cam
```

To keep mediamtx running across a reboot, install it as a systemd service:

```sh
sudo mkdir -p /usr/local/bin /usr/local/etc/mediamtx
sudo mv mediamtx /usr/local/bin/
sudo mv mediamtx.yml /usr/local/etc/mediamtx/
sudo tee /etc/systemd/system/mediamtx.service >/dev/null <<EOF
[Unit]
After=network-online.target
Wants=network-online.target
[Service]
WorkingDirectory=/usr/local/etc/mediamtx
ExecStart=/usr/local/bin/mediamtx
Restart=always
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now mediamtx
```

With its default settings, mediamtx serves the stream to anyone on the LAN. Its `authInternalUsers` setting limits who may read it.

## Test

```sh
../bin/test.sh          # occupancy's gate: the UI's checks, then Ruff, Black, Pyright and pytest
```

`tests/test_compose.py` runs `docker compose config` and reads the project it resolves, which needs the docker CLI and no daemon. `tests/test_deploy.py` runs `scripts/deploy.sh` with a fake `ssh` that runs the box's half on this machine, and is skipped where `/etc/rails49/occupancy.env` exists. `tests/test_images.py` runs against built images, and only when `OCCUPANCY_SERVICE_IMAGE` and `OCCUPANCY_PAGE_IMAGE` name them, with `OCCUPANCY_SERVICE_COMMIT` for the revision. Its check with no camera waits 60 seconds. Its check that a detector model pin with no detector fails the build runs a `docker build` that takes the built service image as its base and stops at its first step.

The `images` workflow (`.github/workflows/images-occupancy-service.yml`) takes a commit. The installation's release workflow calls it, and it can be run by hand. For each image not yet on GHCR at that commit, it builds the image on an amd64 and an arm64 runner, runs `tests/test_images.py` against it, pushes it by digest, and joins the two under `:<commit>`. An image already there is not built again. It outputs the full commit as `commit` and both digests, as `occupancy-service` and `occupancy-page`. The caller grants `packages: write`. It uploads occupancy's `deploy/compose.yaml`, `deploy/compose.https.yaml` and `deploy/check.r49` as the artifact `occupancy-service-box-files`, each at its root. The service image installs the Intel compute runtime only on amd64, and holds neither uv nor its cache. The bases of both images are pinned by tag and digest, in `deploy/service.Dockerfile` and `deploy/page.Dockerfile`, and a newer one is a change to each FROM line that names it.

On a pull request that changes a file an image is built from (occupancy's Dockerfiles, nginx config, `fetch-model.sh`, `check.r49`, `compose.yaml`, `.dockerignore`, the UI and its package files, and here `src/`, `pyproject.toml`, `uv.lock`, `.python-version` and `README.md`), the root `.github/workflows/ci.yml`, `tests/test_images.py` or a test module it uses, or a file in the classifier, detector or look folder, the root `ci` workflow's `occupancy-service-images` job builds both images on amd64, as the `images` workflow does, and runs `tests/test_images.py` against them. It runs beside the `occupancy` job, whether or not that job runs. It fails if a test is skipped. It reads the build cache on GHCR and writes nothing there. On any other pull request it is skipped.

The L1 tests use a fake capture source and the classifier model that `deploy/service.Dockerfile` pins, on the CPU. The tests fetch every file the Dockerfile pins with occupancy's `deploy/fetch-model.sh`, once per set of pins, into pytest's cache, `.pytest_cache`, which needs the network on the first run. So a pin whose file does not match its sha256 fails the gate. `tests/test_fetch_model.py` tests the script against a local HTTP server, and runs the Dockerfile's model step with a stand-in for the script, so a step that goes on after a failed fetch fails the gate. Each test sets the paths of `occupancy_service.models` to the pinned classifier and to a detector path that holds no model (`tests/conftest.py`). The detector's tests use a fake detector, and the tests of the command a fake `detector` module on the child's path, so no AGPL package is installed. The drift check's tests build synthetic layouts and move them by known homographies. The drift tests over the loop use a fake check, and the real one on small noise pictures. The server tests run real HTTP and `live-check` against the real loop, on the same fake source. The tests of `flip` show that source black and white frames. The row's tests show it a frame with a white band where a train stands, scored by a fake scorer that reads the frame. The capture tests use a fake `ffmpeg`, so they need no camera. The tests of the real `ffmpeg` run its command line on a file, and on MJPEG and PNG streams from a local HTTP server, and are skipped when `ffmpeg` is not on the `PATH`. The MQTT tests of what goes out on the wire run a real `mosquitto`, which they start themselves on a free port with `rails49-testing`'s `Broker`. They are skipped when it is not installed, except under `CI`, where they fail. The tests of what the publisher decides run on a test connection, with no broker. CI installs both. The tests of the command run it as a real child process, with the fake `ffmpeg` on the `PATH`, and with the test's paths of `occupancy_service.models`.

### The alignment bench

`bench/alignment.py` measures the drift check on real frames. It is a measurement, not part of the gate. Its helpers' tests are in `tests/test_alignment_bench.py`.

```sh
uv run python bench/alignment.py http://box:8000/live --save frames/still
uv run python bench/alignment.py frames/still --block-size 64 128 --min-blocks 8 16 --tolerance-g 0.1 0.25
```

It takes a frame about every second for 30 s through `GET <base>/latest`, with the archive's manifest for the DPT and its sensors file for the sensors, or reads a folder that `--save` wrote. The camera must stay still meanwhile. The first frame is the reference. Each later frame is moved by known homographies, a slide, a pan, a tilt, a roll and a mix of them, each moving the frame's farthest corner by 0.5, 1 and 2 G (`--gauges`), and lit four ways: unchanged, dimmed, brightened and lit from one side (`--lights`). A turn is taken about the frame's centre, with the focal length of a lens with an 86° diagonal field of view (`--fov`). Frames are cut down by a margin that covers the largest move, so no moved frame has an empty edge. Run it once with a train running and once without, saving each. A frame moved by a homography is moved by exactly one, so the bench does not measure what the lens's distortion adds.

Each of `--working-width`, `--block-size`, `--min-blocks` and `--tolerance-g` takes one or more values, and every combination is run. For each, it prints a row per move, a row per light, and one for all fits: the fits that failed, those past the tolerance, the error at the reference's corners and at the sensors, and the alignment error, each in gauges as median and largest, the usable and kept blocks as least and median, and the time per fit. `--csv` writes every fit.


### The sensor bench

`sensor-bench` measures how the processing time per frame grows with the number of sensors. It runs on the box, in the service's image, with the service stopped. Its input is a folder that `bench/alignment.py --save` wrote, copied into the archives folder:

```sh
uv run python bench/alignment.py http://<box>:8084/live --save frames
scp -r frames <user>@<box>:<OCCUPANCY_ARCHIVES>/bench-frames
```

On the box, from the clone, with the same settings files as `up`:

```sh
compose="docker compose --env-file /etc/rails49/box.env --env-file /etc/rails49/occupancy.env -f occupancy/deploy/compose.yaml"
$compose stop service
$compose run --rm --no-deps --entrypoint sensor-bench service /archives/bench-frames
$compose start service
```

For each of 0, 10, 100 and 1000 sensors (`--counts`) it makes that many points, spaced evenly along the manifest's tracks taken one after the other. It decodes, cuts and scores 300 frames per count (`--frames`) as the service does, cycling through the folder's frames. `--engine` and `--device` are the service's: give the bench the ones the service runs with, and with neither it picks as the service does. The detector does not run. One frame more goes first at each count, and is not timed. A sensor whose patch is not wholly inside the frame is not scored.

It prints, per count, the sensors scored and the processing time per frame: mean, 5th and 95th percentile, and longest. It fits a straight line through the means against the sensors scored, by least squares, and prints its fixed part, its cost per sensor, and each mean's distance above the line. It writes all of it to `bench.json` in the [setup folder](#stored-results), `/archives/setup` or `--setup`, with the setup it ran on: frame size, processor, engine, device and classifier version. A new run replaces the file. The service reads it at start.

### The spec sheet

`spec-sheet` writes the [spec sheet](../GLOSSARY.md) of the running setup. It runs on a computer whose screen faces the camera, as a client of the running service, from a clone of this repository:

```sh
uv run spec-sheet http://<box>:8084/live --screen "<screen model>" --firmware <version>
```

Give the base URL an address that answers at once, an IP address such as `192.0.2.10` rather than a `.local` name. A name that takes seconds to resolve delays each flip and shows in the delay.

- It opens a borderless window the size of the screen, above other windows, and flips it between black and white 11 times, or as many as `--flips` gives, at random intervals of 0.5 to 1.5 s, sending `POST <base>/flip` at each flip. `--area x,y,width,height` names the area of the frame the screen covers, in frame pixels, and each flip sends it as the request's `area`. Without it, the service reads the middle quarter of the frame. A refused request ends the run, and the program prints the service's answer, which for an area that is not in the frame names the frame's size. The first answer is dropped, and a flip answered `null` is left out, so 11 flips give at most 10 delays. Keep the display awake while it runs, or the window does not appear. The window stays in the camera's view, and the camera's settings stay as they are in operation.
- It appends each flip's answer to a samples file in the output folder as it arrives, one line per flip: the delay in ms, or `null`. The first line is the first flip's. The file is named from the time the run started, as `flips-20261202-101530.txt`, and the program prints its path when the run starts.
- Esc, closing the window, or Ctrl-C ends the flipping early. The window closes as soon as the flipping ends, and the person can put the screen down. The run then goes on with the delays measured so far.
- It sends the delays with `PUT <base>/camera-delay`, under the name `--screen` gives. With no delay, it says so and stores none. A service whose camera is a stream answers 409 and stores none, and the sheet is written all the same.
- It times 10 `GET <base>/setup` requests for a request's round trip, reads `latest?times=1` once a second for 60 s, or as many seconds as `--window` gives, then `GET <base>/setup` for the bench result.
- It writes the sheet to occupancy's `docs/hardware/`, or to `--out`, named from the camera's model, the mode asked and the CPU, as `hd-pro-webcam-c920-1920x1080-30fps-intel-r-core-tm-i7-8700b-cpu-3-20ghz.md`.

`--samples <file>` finishes a run from a samples file, with no window and no flipping. It stores the file's delays and writes the sheet as above:

```sh
uv run spec-sheet http://<box>:8084/live --screen "<screen model>" --firmware <version> --samples ../docs/hardware/flips-20261202-101530.txt
```

`--no-flips` opens no window and flips nothing, so it stores no delay and needs no `--screen`. It reads the running service and writes the sheet as above. This run reads it for 15 minutes:

```sh
uv run spec-sheet http://<box>:8084/live --firmware <version> --no-flips --window 900
```

The sheet holds:

- the setup: the camera's model and USB id, the firmware, the mode asked and got, the CPU and GPU, the classifier's engine, device and version, and the detector's model, engine and device where one runs. The service does not read the camera's firmware, so `--firmware` gives it, and the sheet marks it "as given", or says "not given";
- the camera delay: the flips kept out of those made, the first left out; their mean, spread and longest, unless none was kept; the screen's name, whose own delay is in the figure; and the request's round trip. With `--no-flips`, it says the camera delay was not measured, and gives the round trip;
- the bench: its table and line, and the sensor count at which the line reaches the camera's frame interval, 1000 ms over the mean `camera.rate_fps` of the readings, where the prediction stops holding; or "not run";
- the running service: the frame rate and the sensors, as the means of the readings, and the service delay and the report delay, each with its mean, spread, sample count and longest. The service delay is over every frame scored while `latest` was read, from [`times`](LIVE.md#optional-fields), a frame in two readings counted once. The report delay is over every such frame's service delay added to every camera delay the flips gave. A service that gives no `times` has neither. With `--no-flips` there is no report delay;
- the date.

Every spread is the 95th percentile less the 5th, with its sample count and the longest beside it. The sheet names hardware by model only, with no host name and no URL.
