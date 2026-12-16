# The live contract

How a program reads live data from an occupancy service, over HTTP. Anyone can implement it. [`live-check`](#conformance) tests an implementation against it.

[L0](../../detector/GLOSSARY.md) means what `detector`'s GLOSSARY says, and [L1](../../GLOSSARY.md) what `occupancy`'s GLOSSARY says. Sensor, archive and `camera.resolution` are [r49's](https://github.com/rails49/r49/blob/main/FORMAT.md). A frame is one picture from the live camera.

Nothing here is a safety interlock.

## Rules for every part

- Everything sits under a base URL, written `<base>`.
- All coordinates are `camera.resolution` pixels.
- A reader ignores keys it does not know.
- An absent optional field means the service does not offer it. `patches` and `times` are the exceptions: see [Optional fields](#optional-fields).
- JSON is UTF-8. It holds no `NaN` or `Infinity`.

| URL | Required | Holds |
| :--- | :--- | :--- |
| `GET <base>/latest` | yes | The latest frame and its L1 |
| `GET <base>/events` | yes | Every [L1 change](../GLOSSARY.md#l1-change) |
| `<base>/archive/` | yes | The archive |
| `PUT` and `DELETE` under `<base>/archive/` | no | [Saving](#saving) back to the archive, and [creating one](#creating-an-archive) where there is none |
| `POST <base>/reference` | no | [A new reference image](#a-new-reference-image) in place of the old one |
| `POST <base>/align` | no | A frame [in the reference image's pose](#post-basealign) |
| `POST <base>/row` | no | The [scores of a row of points](#post-baserow) along a track past a sensor |
| `POST <base>/delays/reset` | no | [Starts a new period](#post-basedelaysreset) of service delays |
| `PUT <base>/detect-every` | no | [Sets the detector's interval](#put-basedetect-every) while the service runs |
| `PUT <base>/detect-paused` | no | [Pauses the detector](#put-basedetect-paused), or sets it running again, while the service runs |
| `PUT <base>/classify-paused` | no | [Pauses the classifier](#put-baseclassify-paused), or sets it running again, while the service runs |

MQTT is not in the contract. The [README](README.md#mqtt) documents the profiles.

## `GET <base>/latest`

The answer is `multipart/form-data`, with everything from one frame.

| Part | Required | Holds |
| :--- | :--- | :--- |
| `json` | yes | The fields below, with no `filename`, so a reader gets it as a string |
| `frame` | when there is a frame | The captured JPEG at `camera.resolution`, or with [no archive](#no-archive) at the camera's own size, with a `filename` |
| `patch-0`, `patch-1`, ... | with `?patches=1`, when offered | One image per sensor's patch, each with a `filename`, and its type in `Content-Type` |

A binary part needs its `filename` because of `response.formData()`: without one, Chromium 156 rejects the whole answer and WebKit 27.2 returns an empty string.

### Query parameters

- `?patches=1` asks for the patch parts. A service that does not offer patches ignores it.
- `?times=1` asks for `times`, the service delay of each frame scored in the last 2 s. A service that does not offer them ignores it.
- `?after=<frame id>` waits up to about 1 s for a frame newer than that one, then answers with what it has.

They work together: `latest?after=<frame id>&patches=1&times=1`.

### When there is no frame

With no frame in about 1 s, the answer is only the JSON part. Every sensor is `unknown` with its reason, and `frame_id` and `captured_at` are `null`.

A frame part can also come with every sensor `unknown`, for example when the camera has moved.

### A frame that was not scored

While nothing is scored because track power is off or the classifier is [paused](#put-baseclassify-paused), and the camera delivers frames, the frame part is the camera's newest frame. Its `frame_id`, `captured_at` and the wait on `after` work as for a scored frame. It has no `scores`, no `patches` and no `timings`, and it adds nothing to `times` or `delays`. Each sensor is `unknown`, with the reason `track power off` or `classifier paused` where no other reason applies, until the first frame scored after both have ended. From the end of both until that frame, the frame part stays the one it was at the end. With no frame from the camera there is no frame part.

### The JSON part

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `version` | the integer `1` | The version of this contract. |
| `frame_id` | non-empty string, or `null` with no frame | The frame's id. Opaque to a reader, which only compares it and sends it back in `after`. |
| `captured_at` | RFC 3339 time with an offset, or `null` with no frame | When the frame reached the service, so USB delay is not in it. |
| `l1` | object | Sensor id to [L1 entry](#l1-entry), with one entry per sensor in the archive's manifest and no others. |

### L1 entry

| `state` | Other fields |
| :--- | :--- |
| `occupied` | `confidence`, a number from 0 to 1 |
| `clear` | No `confidence` field |
| `unknown` | `reason`, non-empty free text, and no `confidence` field |

A classifier's number for a clear sensor goes in the optional `scores`.

### Optional fields

Everything except `l0`, `detector`, `classifier`, `processor`, `drift`, `last_messages`, `timings`, `times` and `delays` comes from the served frame.

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `l0` | object | The newest L0, however old. `l0_age_ms` in [`timings`](#timings) says how old. See [L0](#l0). |
| `detector` | object | Whether the detector loaded: `{ "state": "ok", "engine": <string>, "device": <string> }`, or `{ "state": "failed", "reason": <non-empty string> }`. `engine` and `device` are what the detector runs on, each a non-empty string. An `ok` detector may also have `model`, a non-empty string: the file name of its model, and `dpt`, a number above 0: the DPT its model was trained at. It may also have `every_s`, a number above 0: the seconds the detector waits after each run, and with it `paused`, a boolean: whether the detector is [paused](#put-basedetect-paused). Present only on a service set up to run one. |
| `classifier` | object | What the classifier runs on: `{ "engine": <string>, "device": <string> }`, both non-empty, and `version`, the non-empty version of the classifier package. It may also have `dpt`, a number above 0: the DPT the classifier's model was trained at, and `paused`, a boolean: whether the classifier is [paused](#put-baseclassify-paused). Absent while no model has loaded. |
| `processor` | object | The machine the service runs on: `{ "cpu": <string>, "gpu": <string> }`, the model names of its CPU and GPU, each non-empty. `gpu` is absent where there is none. Neither holds a host name. |
| `scores` | object | Sensor id to P(occupied), from 0 to 1. |
| `threshold` | number from 0 to 1 | The number a score is compared with. |
| `patches` | object | Sensor id to the name of a part in this answer, such as `patch-0`, a different part for each sensor. A sensor with no patch has no entry. Sent only in answer to `?patches=1`. |
| `changes` | object | Sensor id to the count of [L1 changes](../GLOSSARY.md#l1-change), an integer from 0. |
| `timings` | object | How fast the service works. See [Timings](#timings). |
| `times` | object | Frame id to that frame's service delay in ms, a number from 0: one entry for each frame scored in the [window](#timings), whether or not a frame is served. A key has the form of `frame_id`. `service_delay_ms` is the mean of these delays. A reader that pools several answers counts each frame id once. Sent only in answer to `?times=1`. |
| `delays` | object | The service delays of every frame scored in the period. See [Delays](#delays). |
| `camera` | object | Any of `state` (`ok` or `lost`), `rate_fps` and `frame_age_ms`, the last two numbers from 0, and what the camera is. See [Camera](#camera). |
| `drift` | object | How the camera has moved, from its own sampled frame. See [Drift](#drift). |
| `last_messages` | object | Sensor id to profile name to `{ message, time }`: the last message that profile published for that sensor, and when. A sensor or a profile with nothing published has no entry. `message` is an object, the payload as sent in JSON. `time` has the form of `captured_at`. |

### Timings

Each field of `timings` is optional, and each is a number from 0. All but the detector's are over the classifier's results of the last 2 s, the window, whether or not a frame is served. A time from a frame reaching the service counts from when it reached the service's own process.

A frame's wait starts when the first frame after the one the classifier scored before it reached the service. That is the frame itself unless the classifier skipped frames while it was busy or did not score them, so the wait for the loop is counted. The first frame scored after the service starts, after a pause for track power, after the camera comes back, or after a [reset](#post-basedelaysreset) waits from its own arrival.

| Field | Meaning |
| :--- | :--- |
| `rate_fps` | Results per second over the window. |
| `capture_ms` | The mean time from the start of a frame's wait to the classifier taking it. |
| `decode_ms`, `cut_ms`, `classify_ms` | The mean time to decode a frame, to cut its patches and to classify them. `cut_ms` and `classify_ms` count only frames that were classified. |
| `sensors` | An integer: the sensors scored on the newest frame scored in the window. A sensor outside the frame is not scored. |
| `service_delay_ms` | The mean service delay, from the start of a frame's wait to its L1 being ready to send, over every frame scored in the window. The four stage times of a frame add up to its service delay less the time from the end of classify until its L1 is ready to send. |
| `service_spread_ms` | The 95th percentile of those times less their 5th, 0 for one frame. |
| `report_delay_ms` | The mean of the camera's measured delay plus `service_delay_ms`. |
| `spread_ms` | Each of those times is added to each sample of the camera's measured delay. This is the 95th percentile of the sums less their 5th. |
| `predicted_delay_ms` | The mean of the camera's measured delay, plus the processing time per frame a bench measured for `sensors`: its fixed part plus its cost per sensor times `sensors`. It leaves out the wait for the loop to take the frame. |
| `detect_ms`, `l0_rate_fps`, `l0_age_ms` | The detector's: its newest run, its rate of runs, and the age of its newest L0, however old. Absent while the detector is [paused](#put-basedetect-paused), and back with its first run after. |

The four stage times are present when the window has a frame that has them. `sensors`, `service_delay_ms` and `service_spread_ms` are present whenever a frame has been scored in the window. `report_delay_ms` and `spread_ms` are present only then, and only on a service that holds a measured delay for the camera it runs on. `predicted_delay_ms` is present only with them, and only on a service that also holds a bench result for the setup it runs on. This service's rule for when a stored result is for its camera or its setup is in its [README](README.md#stored-results).

These figures are the classifier's path. On a service that combines L0 with its classifier, an `occupied` that only the detector gives comes at the detector's rate, `l0_rate_fps`, and takes about `detect_ms`.

### Delays

`delays` covers a period: from the service's start, from the last [reset](#post-basedelaysreset) or from the last [change of the detector's interval](#put-basedetect-every), or from the last [pause or resume of the detector](#put-basedetect-paused) or of the [classifier](#put-baseclassify-paused), whichever came last. It holds the service delay, as [Timings](#timings) defines it, of every frame scored in the period. It is present once a frame has been scored in the period.

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `since` | RFC 3339 time with an offset | When the period started, on the service's clock. |
| `count` | integer from 0 | The frames scored in the period. |
| `max_ms`, `median_ms`, `mean_ms` | numbers from 0 | The largest, the median and the mean service delay. The median may be taken over the delays rounded to whole milliseconds. |
| `slowest` | list | The slowest frames scored in the period, slowest first, at most 10, as below. |
| `by_load` | object | The frames scored in the period split by what else ran during their span, as below. |

A frame's span runs from the start of its wait, as [Timings](#timings) defines it, to its L1 being ready to send. A detector run is the detector's decode of a frame and its run on it. A drift fit is the drift check's reading of a frame.

| Field of a `slowest` entry | Type | Meaning |
| :--- | :--- | :--- |
| `at` | RFC 3339 time with an offset | When the frame's L1 was ready to send, on the service's clock. |
| `service_delay_ms` | number from 0 | Its service delay. |
| `capture_ms`, `decode_ms`, `cut_ms`, `classify_ms` | numbers from 0 | Its stage times, as in [Timings](#timings). |
| `sensors` | integer from 0 | The sensors scored on it. |
| `detector` | boolean | Whether a detector run overlapped its span. |
| `drift` | boolean | Whether a drift fit overlapped its span. |

`by_load` has up to three rows: `neither` for frames with neither flag, `detector` for frames with `detector` true, and `drift` for frames with `drift` true. A frame with both flags counts in both of their rows. A row with no frames is absent. Each row is an object:

| Field of a `by_load` row | Type | Meaning |
| :--- | :--- | :--- |
| `count` | integer from 1 | The frames in the row. |
| `max_ms`, `median_ms` | numbers from 0 | The largest and the median service delay of those frames. The median may be taken over the delays rounded to whole milliseconds. |

### Camera

`camera` may also say what the camera is and how it runs. Each field is optional.

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `model` | non-empty string | The camera's name as Linux reports it for a USB camera. Absent for a stream. |
| `usb_id` | non-empty string | The camera's USB vendor and product ids as Linux reports them, `vendor:product` in hexadecimal as `lsusb` writes them. Absent for a stream. |
| `mode_asked` | `{ width, height, rate_fps }` | The size in whole pixels and the frame rate asked of the camera. Absent for a stream, which sets its own. |
| `mode_got` | `{ width, height }` | The size in whole pixels of the frames that arrive. Absent before the first frame. The rate got is `rate_fps`. |

### L0

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `frame_id` | non-empty string | The id of L0's own frame, in the form of the top-level `frame_id`. It differs from the served frame when the detector is slower than the camera. |
| `captured_at` | RFC 3339 time with an offset | When L0's frame reached the service. |
| `detections` | list | One object per car the detector found, as below, but for a car whose centre is in one of the archive's exclusion zones. An empty list means the detector ran and found nothing outside them. |

| Detection field | Type | Meaning |
| :--- | :--- | :--- |
| `centre` | `{ x, y }`, two numbers | The box's centre. It may lie outside the frame. |
| `length`, `width` | numbers from 0 | The box's size. `width` is the model's own prediction. |
| `angle` | number | The direction of `length`, in radians, as a track's heading. |
| `class` | non-empty string | What the detector says the car is. |
| `confidence` | number from 0 to 1 | How sure the detector is. |

Positions and sizes are in reference pixels, the pixels of the archive's reference image (see [Drift](#drift)), so a detection and a sensor are in the same pixels whatever the camera did. The detector finds a car in frame pixels, as its SPEC states. Its centre then goes through the inverse of the newest alignment, its angle through the inverse's local linear part, and its length and width are kept. With no alignment, frame pixels are taken as reference pixels. An absent `l0` means there is no L0: no detector, no archive, or no run since the archive was loaded or the camera came back. `l0` says nothing of whether L1 counts it: whether and how the service combines L0 with its classifier is in its [README](README.md#l0).

#### L1 cases

[`conformance/l1.json`](conformance/l1.json) holds cases of what detections say about each sensor, for an implementation to run in its own tests. It covers the geometry of detections only. How the service combines them with its classifier is in the [README](README.md#l0).

| Key | Holds |
| :--- | :--- |
| `standard_width_mm`, `standard_gauge_mm` | The prototype's car width and gauge. |
| `cases` | A list of `{ name, width, height, dpt, car_width, margin_g, detections, sensors, expected }`. `width` and `height` are the frame's. `detections` are as in [L0](#l0). `sensors` maps an id to `{ x, y }`. |

A box keeps a detection's centre and angle, takes `car_width` in place of the detection's width, and is `margin_g × dpt` pixels longer at both ends. `car_width` is `dpt × standard_width_mm / standard_gauge_mm`. A sensor strictly inside a box is `occupied`, with the highest `confidence` of the boxes it is in, a sensor in the frame and in no box is `clear`, and a sensor outside the frame is `unknown`. An implementation passes a case when it gives each sensor in `expected` its `state`, and its `confidence` when `occupied`.

`patches` maps ids to part names because a sensor id is any non-empty string, and a part name cannot carry one safely: browsers return a `"` written as `%22` as those three characters.

### Example

`GET <base>/latest?after=f-1041&patches=1&times=1` on an archive with the sensors `C3.A` and `C3.B`, at 1920 by 1080. The service offers every optional field:

```http
HTTP/1.1 200 OK
Content-Type: multipart/form-data; boundary=r49-live

--r49-live
Content-Disposition: form-data; name="json"
Content-Type: application/json

{
  "version": 1,
  "frame_id": "f-1042",
  "captured_at": "2026-11-05T10:15:30.125Z",
  "l1": {
    "C3.A": { "state": "occupied", "confidence": 0.93 },
    "C3.B": { "state": "clear" }
  },
  "l0": {
    "frame_id": "f-1040",
    "captured_at": "2026-11-05T10:15:29.991Z",
    "detections": [
      { "centre": { "x": 412.5, "y": 630 }, "length": 160, "width": 41.5, "angle": 0.02, "class": "passenger", "confidence": 0.88 }
    ]
  },
  "detector": { "state": "ok", "engine": "openvino", "device": "CPU", "model": "detector.onnx", "dpt": 16, "every_s": 10, "paused": false },
  "classifier": { "engine": "openvino", "device": "GPU", "version": "0.1.0", "dpt": 16 },
  "processor": { "cpu": "Intel(R) Core(TM) i7-8700B CPU @ 3.20GHz", "gpu": "Intel(R) UHD Graphics 630 (iGPU)" },
  "scores": { "C3.A": 0.93, "C3.B": 0.02 },
  "threshold": 0.5,
  "patches": { "C3.A": "patch-0", "C3.B": "patch-1" },
  "changes": { "C3.A": 4, "C3.B": 3 },
  "timings": { "capture_ms": 2.5, "decode_ms": 11, "cut_ms": 1.25, "classify_ms": 30, "sensors": 2, "service_delay_ms": 46, "service_spread_ms": 9, "report_delay_ms": 131, "spread_ms": 38, "predicted_delay_ms": 126, "rate_fps": 14.5, "detect_ms": 640, "l0_rate_fps": 0.6, "l0_age_ms": 134 },
  "times": { "f-1041": 41, "f-1042": 51 },
  "delays": {
    "since": "2026-11-05T09:58:12.500Z", "count": 1716, "max_ms": 212, "median_ms": 45, "mean_ms": 47.5,
    "slowest": [
      { "at": "2026-11-05T10:03:41.882Z", "service_delay_ms": 212, "capture_ms": 150, "decode_ms": 12, "cut_ms": 1.5, "classify_ms": 48.5, "sensors": 2, "detector": true, "drift": false },
      { "at": "2026-11-05T10:11:07.310Z", "service_delay_ms": 96, "capture_ms": 40, "decode_ms": 11, "cut_ms": 1.25, "classify_ms": 43.75, "sensors": 2, "detector": false, "drift": true }
    ],
    "by_load": {
      "neither": { "count": 1452, "max_ms": 88, "median_ms": 44 },
      "detector": { "count": 171, "max_ms": 212, "median_ms": 61 },
      "drift": { "count": 95, "max_ms": 96, "median_ms": 52 }
    }
  },
  "camera": {
    "state": "ok", "rate_fps": 15, "frame_age_ms": 20,
    "model": "HD Pro Webcam C920", "usb_id": "046d:082d",
    "mode_asked": { "width": 1920, "height": 1080, "rate_fps": 15 },
    "mode_got": { "width": 1920, "height": 1080 }
  },
  "drift": { "px": 2.1, "alignment": [1.0003, -0.0012, 1.8, 0.0009, 1.0002, -0.6, 0, 0, 1], "error_px": 0.4, "tolerance_px": 4.875, "past": false },
  "last_messages": {
    "C3.A": {
      "occupancy": { "message": { "state": "occupied", "confidence": 0.93 }, "time": "2026-11-05T10:15:30.140Z" }
    },
    "C3.B": {
      "occupancy": { "message": { "state": "clear" }, "time": "2026-11-05T10:15:30.141Z" }
    }
  }
}
--r49-live
Content-Disposition: form-data; name="frame"; filename="frame.jpg"
Content-Type: image/jpeg

<JPEG bytes>
--r49-live
Content-Disposition: form-data; name="patch-0"; filename="patch-0.jpg"
Content-Type: image/jpeg

<JPEG bytes>
--r49-live
Content-Disposition: form-data; name="patch-1"; filename="patch-1.jpg"
Content-Type: image/jpeg

<JPEG bytes>
--r49-live--
```

The JSON part with no frame in about 1 s:

```json
{
  "version": 1,
  "frame_id": null,
  "captured_at": null,
  "l1": {
    "C3.A": { "state": "unknown", "reason": "no frames" },
    "C3.B": { "state": "unknown", "reason": "no frames" }
  }
}
```

### Drift

`drift` says how the camera has moved since the archive's reference image, the image its manifest names in `reference`, as an [alignment](../../GLOSSARY.md): the homography that takes a point of the reference image to the same point of the layout in a frame. Every pixel value is in pixels of the reference image. `drift` has one of three forms.

An alignment:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `px` | number from 0 | The largest movement the alignment gives at any sensor. |
| `alignment` | 9 numbers | The homography from reference pixels to frame pixels, row by row, normalised so that the last is 1. A pixel's centre is at whole numbers. |
| `error_px` | number from 0 | The alignment error: how far the shifts of the blocks the fit kept disagree with the alignment. |
| `tolerance_px` | number from 0 | The drift tolerance: the largest alignment error accepted, a setting in track gauges, multiplied by the layout's DPT. |
| `past` | boolean | Whether `error_px` is above `tolerance_px`. Exactly at it is not past it. |

A failed fit:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `failed` | non-empty string | Why no alignment could be fitted: `too few usable blocks`. |
| `tolerance_px` | number from 0 | As for an alignment. |
| `past` | boolean | Always true. |

No reading:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `unmeasured` | non-empty string | Why there is no reading. |

While `past` is true, every sensor is `unknown` with the reason `drift`. Each reading replaces the last, with nothing filtered across readings. With `unmeasured`, L1 goes on as if the camera had not moved. A service with the check turned off has no `drift` field and never refuses.

The service's way of fitting the alignment is in its [README](README.md#drift).

## `GET <base>/events`

Server-Sent Events: every sensor's state on connect, then each change. Each event is one sensor's [L1 entry](#l1-entry) with its id in `sensor`, as a message with no `event` field, so `EventSource.onmessage` sees it.

```http
HTTP/1.1 200 OK
Content-Type: text/event-stream

: every sensor's state on connect
data: {"sensor": "C3.A", "state": "occupied", "confidence": 0.93}

data: {"sensor": "C3.B", "state": "clear"}

: then each change
data: {"sensor": "C3.A", "state": "clear"}

data: {"sensor": "C3.B", "state": "unknown", "reason": "no frames"}

```

## `<base>/archive/`

Serves the archive, a folder of [r49's FORMAT.md](https://github.com/rails49/r49/blob/main/FORMAT.md) version 5: `<base>/archive/manifest.json`, and each other file at `<base>/archive/<path>`, its path from the archive's root. The sensors are in `<base>/archive/sensors.json`, and an archive with no sensors file has no sensors. `manifest.json` has the content type `application/json`.

### The list of files

A version 5 manifest lists no images. `GET <base>/archive/` lists every file of the archive instead, as JSON:

```json
{"files": [{"path": "images/a.jpg", "size": 3145728, "sha256": "<64 hex digits>"}]}
```

- `files` holds every file of the archive, in order of `path`: the manifest, the sensors file, the reference image, every image and every label file. A path with a segment that starts with a dot is not listed.
- `path` is the file's path from the archive's root, as `<base>/archive/<path>` serves it. `size` is its length in bytes, and `sha256` the SHA-256 of its bytes, in lowercase hex.
- A file the service is still writing is not listed.
- The answer is not stored: it has `Cache-Control: no-store`.

A request with no `Origin` lists, reads and [deletes](#saving) under the same checks as any other.

### No archive

A service may run with no archive. Then `GET <base>/archive/manifest.json` and `GET <base>/archive/` answer 404 with a JSON body:

```json
{"error": "archive/none", "railroad": "Riverton"}
```

`railroad` is there when the archive's path depends on the loaded railroad. It is the railroad's name, or `null` when none is loaded. With a path that does not depend on it, the answer has no `railroad`. Every other file under `<base>/archive/` is 404. `PUT` and `DELETE` under it answer 405 where the service offers no [create](#creating-an-archive).

`latest` answers with an empty `l1`, and still carries each frame, so a page can make the railroad's first archive from it. With no `camera.resolution`, a frame is at the camera's own size. `events` sends no event.

## `<base>/corpus/`

A service may keep a copy of the corpus: a clone of [r49](https://github.com/rails49/r49), for review. It serves the copy's archives beside its own. The camera, L1 and what the service publishes do not read the copy. It is not required, and [`live-check`](#conformance) does not test it.

`GET <base>/corpus/` answers 200, `no-store`:

```json
{"commit": "<40 hex digits>", "archives": [{"path": "alice/yard.r49", "id": "yard-2026-03", "name": "Alice's Yard"}]}
```

- `commit` is the commit the copy is at.
- `archives` holds every archive under the copy's `archives/`, in order of `path`. `path` is the archive's folder under `archives/`, `<handle>/<slug>.r49`. `id` is its manifest's `id`, and `name` its railroad's name, or `null` when the manifest has none.

With no copy it answers 404 with `{"error": "corpus/none"}`. A service has no copy when it was given no folder for one, and until a clone succeeds. A clone that fails is tried again.

### `GET <base>/corpus/statistics`

Each archive of the copy with its DPT, the hash of its reference image and its checked points. It answers 200, `no-store`:

```json
{"archives": [{"path": "alice/yard.r49", "dpt": 16.49, "reference_sha256": "<64 hex digits>", "checked": [{"image": "images/a.jpg", "x": 412.0, "y": 233.5, "reason": "car end"}]}]}
```

- `archives` holds every archive under the copy's `archives/`, in order of `path`, as `<base>/corpus/` names them.
- `dpt` is the DPT `rails49-r49` fits for the archive's calibration, or `null` where the calibration gives none, as with no reference points.
- `reference_sha256` is the SHA-256 of the reference image's bytes, in lowercase hex, or `null` when the archive holds no such file. Archives whose reference images have the same bytes have the same `reference_sha256`.
- `checked` holds the checked points of every image, in order of the image's path and then as its label file lists them. `image` is the image's path in the archive, `x` and `y` the point, and `reason` its reason, or `null` where it has none.

The answer reads the copy as it is, so a label file saved through a corpus archive is in the next answer. With no copy it answers 404 with `{"error": "corpus/none"}`.

### A corpus archive

Each archive of the copy has the face the service's own archive has, at `<base>/corpus/<path>/` in place of `<base>/archive/`:

- `GET <base>/corpus/<path>/` [lists its files](#the-list-of-files).
- `GET <base>/corpus/<path>/<file>` serves a file, the manifest with its `ETag`.
- [Saving](#saving) works as on the service's own archive, with the same checks, against that archive's own manifest and `ETag`.

On a corpus archive a manifest that keeps the `id` and changes the calibration, the tracks, the scale, `camera.resolution` or `reference` is accepted, and so is the reference image with other bytes. `layout/same-id` holds for the service's own archive alone. There is no [create](#creating-an-archive) under `<base>/corpus/`.

### The findings files

A service with a copy serves the findings file of the newest model tag of each trainer, for review:

- `GET <base>/corpus/scored-positions.json` serves `scored-positions.json` from the release of the newest `classifier-model-…` tag of [rails49/rails49](https://github.com/rails49/rails49) whose release holds that file.
- `GET <base>/corpus/predictions.json` serves `predictions.json` from the release of the newest `detector-model-…` tag of [rails49/rails49](https://github.com/rails49/rails49) whose release holds that file.

Newest is by the release's publish time. A model tag whose release has no such file is passed over, and so is every other release of the repository. Each answers 200, `no-store`, with the bytes of the release's file as `application/json`, and the header `Model-Tag` names the model tag. This contract does not define the files' content.

The service keeps the files it fetched, outside the clone, so they are never among the copy's changes. When a page asks for a file, the service first asks GitHub for a newer model tag, at most once in ten minutes for each file. When GitHub cannot be reached, it serves the file it kept.

Each answers 404 with `{"error": "findings/none"}` when there is none: with no copy, when GitHub names no model tag whose release holds the file, and when nothing is kept and GitHub cannot be reached. With no copy the service does not ask GitHub.

### The changes in the copy

`GET <base>/corpus/changes` answers 200, `no-store`:

```json
{"commit": "<40 hex digits>", "changed": ["alice/yard.r49/images/a.jpg.json"], "deleted": ["alice/yard.r49/images/b.jpg"]}
```

- `commit` is the commit the copy is at, as in `GET <base>/corpus/`.
- `changed` holds each file under the copy's `archives/` that was added or changed since `commit`, and `deleted` each file removed. Each is a path under `archives/`, in order of path. An image and its label file are two entries.
- A file in `changed` is served at `GET <base>/corpus/<path>`, the file of its [corpus archive](#a-corpus-archive).

With no copy it answers 404 with `{"error": "corpus/none"}`.

### Bringing the copy to `main`

`POST <base>/corpus/main` fetches the remote the copy was cloned from and brings the copy to that remote's `main`. A body, if any, is ignored. A file of the copy that `main` holds takes `main`'s bytes, and one `main` does not hold is removed.

While the copy holds a change that `main` does not hold, the copy stays as it is. A changed file is such a change when its bytes are not `main`'s, and a deleted file when `main` still holds it. So a copy whose changes have all merged follows `main`.

`POST <base>/corpus/main?discard` brings the copy to `main` whatever changes it holds, and they are lost.

The answers, with the refusals checked in this order:

| Status | When |
| :--- | :--- |
| 200 | The copy is at `main`: `{"commit": "<40 hex digits>"}`, the commit it is now at. `no-store`. |
| 404 | There is no copy: `{"error": "corpus/none"}`. |
| 403 | A foreign `Origin`, as for a [write](#every-write). No `Origin` passes. |
| 411 | The body has no known length. |
| 502 | The fetch failed: `{"error": "corpus/fetch", "reason": <git's reason>}`. The copy is unchanged. |
| 409 | The copy holds changes `main` does not: `{"error": "corpus/unsent", "files": [<path under archives/>]}`, in order of path. The copy is unchanged. |
| 500 | Bringing the copy to `main` failed for another reason. |

Any other path under `<base>/corpus/` is 404, and so is every path with no copy.

## `POST <base>/align`

Takes a frame and answers it in the reference image's pose, so that a picture added to the archive lines up with the sensors and tracks. The body is a JPEG at `camera.resolution`. A `POST` to a path the service does not offer answers 404.

The service fits a new [alignment](#drift) of the frame to the reference image, and answers 200 with a JPEG of the frame's size. Each of its pixels, stretched onto the reference image, goes through the alignment to a point of the frame, read bilinearly. A pixel the frame does not cover is black. With nothing to measure against, the answer is 200 with the body unchanged: with [no archive](#no-archive), no reference image, an unresolved DPT, or the drift check turned off. L1 then goes on as if the camera had not moved.

It changes nothing on the service, so a service that does not offer [saving](#saving) answers it too.

The answers, with the refusals checked in this order:

| Status | When |
| :--- | :--- |
| 200 | The frame in the reference image's pose, or the body unchanged with nothing to measure against. |
| 411 | There is no `Content-Length`. |
| 422 | The body does not decode as a JPEG: `{"error": "frame/jpeg"}`. |
| 422 | The body is not at `camera.resolution`: `{"error": "frame/size"}`. Not checked with no archive. |
| 422 | The fit failed, or its alignment error is past the drift tolerance: `{"error": "drift", "reason": <non-empty string>}`. A failed fit's `reason` is as in `drift`'s `failed`. |
| 500 | Fitting the alignment raised, as when the reference image does not decode or is too small to hold a block. |

## `POST <base>/row`

Scores a row of points along a track past a sensor on the newest frame, as a stop test needs to see how far a train ran past it. The body is a JSON object:

```json
{"sensor": "east.B", "away_from": "east.A", "step_mm": 2, "length_mm": 150}
```

- `sensor` and `away_from` are ids of sensors of the open archive.
- `step_mm` is a number from 0.5 to 100, and `length_mm` a number from 0 to 1000. A bool is not a number.

The answer is 200, `no-store`:

```json
{"points": [{"mm": 0, "score": 0.97, "occupied": true}, {"mm": 2, "score": 0.95, "occupied": true}], "frame": "20261202T201405.123456Z.jpg"}
```

- `points` are at `mm` = 0, `step_mm`, 2 × `step_mm`, … up to `length_mm`, along the track.
- `score` is the classifier's P(occupied) at the point, and `occupied` is `score` at or above the model's threshold, as for a sensor's L1. The detector's L0 is not combined.
- `frame` is the name the service saved the frame the points were scored on under.

Where the points go:

- The track is the one `sensor`'s point is nearest. `away_from` is on the same track, and each is within the distance from it past which a sensor reads `no track`. The service's [README](README.md#l1) gives that distance.
- Point 0 is the point on the track nearest `sensor`. The row runs along the track's line, across its nodes, away from the point on the track nearest `away_from`. `mm` is measured along the line. The pixels per mm are DPT ÷ the gauge at the layout's scale, in mm.
- Each point is scored as a sensor there with the track's heading, where the newest [alignment](#drift) puts it in the frame.
- The row ends at the track's end, and before the first point whose patch would leave the frame.

It changes nothing on the service: no L1, no L1 change and no event comes from it.

The answers, with the refusals checked in this order:

| Status | When |
| :--- | :--- |
| 200 | The row. |
| 403 | A foreign `Origin`, as for a [write](#every-write). No `Origin` passes. |
| 411 | There is no `Content-Length`. |
| 422 | The body is not a JSON object: `{"error": "body/json"}`. |
| 422 | `step_mm` is absent, not a number, or outside 0.5 to 100: `{"error": "step/number"}`. |
| 422 | `length_mm` is absent, not a number, or outside 0 to 1000: `{"error": "length/number"}`. |
| 422 | `sensor` or `away_from` is absent, not a string, or no sensor of the open archive: `{"error": "sensor/unknown", "reason": <the id>}`, with no `reason` for an id that is absent or not a string. With [no archive](#no-archive) every id is unknown. |
| 409 | The row cannot be scored now: `{"error": "row/unscored", "reason": <non-empty string>}`. The `reason` is `no model` while the model has not loaded, `sensor`'s reason while its [L1 entry](#l1-entry) is `unknown`, `no frames` with no frame to take, and `wrong frame size` for a frame not at `camera.resolution`. |
| 422 | The two ids are the same sensor, are not on one track, or either is farther from it than the distance past which a sensor reads `no track`: `{"error": "sensor/track"}`. |
| 500 | Scoring the row raised, or the frame could not be saved. |

It is not required, and [`live-check`](#conformance) does not test it.

## `POST <base>/delays/reset`

Starts a new period of [`delays`](#delays): `since` becomes the time of the reset, and the figures cover only frames scored after it. The first frame scored after a reset waits from its own arrival. A body, if any, is ignored.

| Status | When |
| :--- | :--- |
| 204 | A new period has started. |
| 403 | A foreign `Origin`, as for a [write](#every-write). No `Origin` passes. |

It is not required, and [`live-check`](#conformance) does not test it.

## `PUT <base>/detect-every`

Takes `{"seconds": <number above 0>}`. The detector waits that many seconds after each run from now on, the wait in progress included, and a new period of [`delays`](#delays) starts as with a [reset](#post-basedelaysreset). A very large value gives no run after the one in progress. A non-finite `seconds` (NaN, infinity) is refused with `seconds/number`. The value is not stored: a restart goes back to the service's own setting. `every_s` in `detector` gives the interval in use.

The answers, with the refusals checked in this order:

| Status | When |
| :--- | :--- |
| 204 | The interval is in use. |
| 403 | A foreign `Origin`, as for a [write](#every-write). No `Origin` passes. |
| 411 | There is no `Content-Length`. |
| 422 | The body is not a JSON object: `{"error": "body/json"}`. |
| 422 | `seconds` is absent, or not a number above 0: `{"error": "seconds/number"}`. |
| 409 | The service runs no detector, or its detector failed to load: `{"error": "detector/none"}`. |

It is not required, and [`live-check`](#conformance) does not test it.

## `PUT <base>/detect-paused`

Takes `{"paused": <boolean>}`. A [paused](../GLOSSARY.md#paused) detector is loaded and starts no run. Pausing drops the newest L0 at once, and a run in progress keeps none: `latest` has no `l0`, and on a service that combines L0 with its classifier, L1 is the classifier's alone. Setting it running again runs it on the newest frame at once, then it waits its interval as before. The interval can be [set](#put-basedetect-every) while paused, and is used once the detector runs again. Each pause and each resume starts a new period of [`delays`](#delays) as with a [reset](#post-basedelaysreset). The state in use sent again changes nothing. The state is not stored: a restart sets the detector running. `paused` in `detector` gives the state in use.

The answers, with the refusals checked in this order:

| Status | When |
| :--- | :--- |
| 204 | The state is in use. |
| 403 | A foreign `Origin`, as for a [write](#every-write). No `Origin` passes. |
| 411 | There is no `Content-Length`. |
| 422 | The body is not a JSON object: `{"error": "body/json"}`. |
| 422 | `paused` is absent, or not a boolean: `{"error": "paused/boolean"}`. |
| 409 | The service runs no detector, or its detector failed to load: `{"error": "detector/none"}`. |

It is not required, and [`live-check`](#conformance) does not test it.

## `PUT <base>/classify-paused`

Takes `{"paused": <boolean>}`. A [paused](../GLOSSARY.md#paused) classifier scores no frame: it decodes none, cuts no patches and makes no L1 update. The detector, the drift check and the camera go on. Each sensor is `unknown` with the reason `classifier paused` until the first result after the classifier runs again. Meanwhile `latest` carries [frames that were not scored](#a-frame-that-was-not-scored). A paused classifier is separate from a pause for track power: scoring runs only when neither holds, and track power coming back does not set the classifier running. Each pause and each resume starts a new period of [`delays`](#delays) as with a [reset](#post-basedelaysreset). The state in use sent again changes nothing. The state is not stored: a restart sets the classifier running. `paused` in `classifier` gives the state in use.

The answers, with the refusals checked in this order:

| Status | When |
| :--- | :--- |
| 204 | The state is in use. |
| 403 | A foreign `Origin`, as for a [write](#every-write). No `Origin` passes. |
| 411 | There is no `Content-Length`. |
| 422 | The body is not a JSON object: `{"error": "body/json"}`. |
| 422 | `paused` is absent, or not a boolean: `{"error": "paused/boolean"}`. |

It is not required, and [`live-check`](#conformance) tests only the shape of `paused`.

## Saving

Saving back to the archive is optional. A service offers it when the archive is a folder it can write to. `GET <base>/archive/manifest.json` then carries a strong `ETag`: the SHA-256 of the file's bytes, in hex, in double quotes.

With no `ETag`, as with a read-only folder, `PUT` and `DELETE` answer 405 with `Allow: GET`.

A page writes the images, their label files and the sensors file, then the manifest, then deletes the files it removed. It sends the `ETag` it read in `If-Match` each time, and takes the new one from the manifest's answer.

### Every write

Under `<base>/archive/<path>`, checked in this order:

| Status | When |
| :--- | :--- |
| 403 | The `Origin` is foreign, by the rule in [control's ADR-0057](../../control/docs/adr/0057-one-origin-rule-and-both-faces-read-it.md). No `Origin` passes. |
| 428 | There is no `If-Match`. |
| 412 | `If-Match` is anything but the current manifest's `ETag`. |
| 404 | `manifest/filename` refuses the name, or a segment starts with a dot. Names are percent-decoded as on `GET`. |
| 411 | A write has no `Content-Length` for its body. A `DELETE` with no body needs none. |

### Routes

| Route | Answer |
| :--- | :--- |
| `PUT <path>` | 204. Stores an image, a label file or `sensors.json`, creating folders as needed, and replaces a file already there. At the archive's root only the reference image, its label file and `sensors.json` go: any other name there is 409. Every other image and its label file go under `images/`. The reference image with other bytes than the one there is 422 with `{"error": "layout/same-id"}`. 409 if a folder is at that name, or a file on the way to it. A label file, any name ending in `.json`, or `sensors.json` is 422 with the rule in a JSON `error` field when `parse_label_file` or `parse_sensors_file` refuses it. |
| `PUT manifest.json` | 204 with the new `ETag`. 422 with the rule in a JSON `error` field if it is refused, as below. |
| `DELETE <path>` | 204. 409 for `manifest.json` and for the reference image. 404 if there is no such file. |

| `error` | A manifest is refused because |
| :--- | :--- |
| A rule of [r49's FORMAT.md](https://github.com/rails49/r49/blob/main/FORMAT.md) | `parse_manifest` refuses it, under that rule. |
| `images/missing` | Its `reference` names an image that is absent. |
| `layout/same-id` | It keeps the archive's `id` and changes the calibration, the tracks, the scale, `camera.resolution` or `reference`. |

An archive's `id` names one reference image with its calibration, tracks, scale and resolution, so a change to any of them is a new archive. A manifest with a new `id` is accepted with any of them changed. The archive stays in its folder, with every image in it. A manifest that changes only the name, the description, the contact or the camera's model may keep the `id`. `sensors.json` is not part of what the `id` names.

### After a save

- Of two saves from one copy, one succeeds and the other gets 412.
- A failed write leaves the old file in place. A crash or a refused save may leave a file a reader reports as an orphan, which does no harm.
- The next frame scored uses the new manifest, or the new or deleted `sensors.json`. A sensor that stays gets no `unknown` from the save.
- `events` clients are closed at the first result under the new manifest or sensors file. A reader treats a connect as the full list of sensors.
- The service does not watch the folder. A hand edit takes effect at restart, and a page holding the earlier copy is refused.

### A new reference image

When the camera or the rails moved, the images on the box are in the old pose and fit no layout drawn on a new image. `POST <base>/reference` replaces the reference image and deletes them, in one request. A service offers it where it offers saving. A page asks the person to confirm before it sends it, since the images it deletes are not kept.

The body is `multipart/form-data`, as a browser's `FormData` sends it, with two parts and no other:

- `manifest`: the new manifest, with a new `id` and with `reference` naming the new image.
- `image`: the new reference image's bytes. Its `filename` is not read: the image is stored at the root under the name `reference` gives.

The service puts the image and the manifest in place, deletes the old reference image, its label file and everything under `images/`, and reloads. `sensors.json` stays. The [drift check](#drift) measures against the new image from the next reading. The new image has no label file.

Checked in this order:

| Status | When |
| :--- | :--- |
| 405 | The service does not offer saving. The answer has `Allow: GET`. |
| 403 | The `Origin` is foreign, as for [every write](#every-write). |
| 428 | There is no `If-Match`. |
| 412 | `If-Match` is anything but the current manifest's `ETag`. |
| 411 | There is no `Content-Length`. |
| 422 | The body is not `multipart/form-data` with the parts `manifest` and `image` and no other: `{"error": "body/multipart"}`. |
| 422 | The manifest is refused, with the rule in a JSON `error` field: a rule of [r49's FORMAT.md](https://github.com/rails49/r49/blob/main/FORMAT.md) that `parse_manifest` applies, `images/missing` for a `reference` with a segment that starts with a dot, or `layout/same-id` for a manifest that keeps the archive's `id`. |

204 carries the new manifest's `ETag`. A refused or failed request leaves every file as it was. A crash during the request may leave a folder with a dot name in the archive, which a reader ignores, holding the files that were to go.

### Creating an archive

A page creates the archive where there is none by saving its reference image, then its manifest, each with `If-None-Match: *` in place of `If-Match`. The archive exists once the manifest is saved. A service offers it when it can write to the archive's folder. The archive's path may depend on the loaded railroad.

Under `<base>/archive/<path>`, a `PUT` with `If-None-Match: *` is checked in this order:

| Status | When |
| :--- | :--- |
| 405 | There is no archive and the service cannot write to the archive's folder, or there is an archive and saving is not offered. The answer has `Allow: GET`. |
| 403 | The `Origin` is foreign, as for [every write](#every-write). |
| 412 | An archive exists. |
| 409 | The archive's path depends on the loaded railroad, and none is loaded. |
| 404 | `manifest/filename` refuses the name, or a segment starts with a dot. |
| 411 | There is no `Content-Length`. |

With no archive, a `PUT` or `DELETE` with neither `If-None-Match: *` nor `If-Match` is 428, and one with `If-Match` is 412.

| Route | Answer |
| :--- | :--- |
| `PUT <name>` | 204. Starts the archive afresh with this file as its reference image. Any name with a `/`, or ending in `.json`, is 409. |
| `PUT manifest.json` | 204 with the new manifest's `ETag`, as `GET manifest.json` gives it, for the page's next save to send in `If-Match`. 422 with the rule in a JSON `error` field when `parse_manifest` refuses it, or `images/missing` when its `reference` names an image the page did not save. A manifest of another format version is refused under its rule. |

The image is kept in a folder beside the archive's path, and the manifest's save renames that folder to it. Until then there is no archive: `GET manifest.json` answers as with [no archive](#no-archive), and the next reference image saved starts the archive afresh. A refused or failed manifest save leaves no archive. Of two manifest saves at once, one succeeds and the other gets 412. The next frame scored uses the new archive. The page then saves the sensors file and the rest with `If-Match`.

## Conformance

One command checks a running implementation against this document:

```sh
uvx --from git+https://github.com/rails49/rails49#subdirectory=occupancy/service live-check <base>
```

It exits non-zero and names each broken rule. It accepts an implementation that omits every optional field, and checks an optional field's shape when present. If it cannot read the manifest or the sensors file it stops there, because the other rules need it. With [no archive](#no-archive) it checks the rest with no sensors, and `--save` checks only the create.

With `--save` it also checks saving: 428, 412, 403 and 422, and that a rewrite of the same bytes succeeds. With no `ETag` it checks for 405. It tries each of these on `manifest.json`, so run it with care on an archive that matters: a service that wrongly accepts the refused manifest has it overwritten, and then put back. It checks creating with a manifest that is not JSON. Over the archive it read, it checks for 412. With no archive, it checks for 428 and 403, and then for 422, or for 409 when the answer has `"railroad": null`. A service that answers 405 with `Allow: GET` does not offer creating. Without the flag it writes nothing.

It checks format and consistency only, so it does not run the [L1 cases](#l1-cases). Timing rules need control of a camera, so they stay in rails49/occupancy-service#2 and rails49/occupancy-service#5. It checks the answer the service gives at that moment, so run it with the camera on and off to cover both forms of `latest`.

| Rule | Broken by |
| :--- | :--- |
| `http/unreachable` | A required URL does not answer. |
| `archive/status` | `manifest.json` answers neither 200 nor [no archive](#no-archive)'s 404, or `sensors.json` neither 200 nor 404. |
| `archive/none` | A 404 with `archive/none` has a `railroad` that is neither a non-empty string nor `null`. |
| `archive/content-type` | `manifest.json` is not `application/json`. |
| `archive/manifest` | The published `rails49-r49` refuses `manifest.json`. |
| `archive/sensors` | The published `rails49-r49` refuses `sensors.json`. |
| `latest/status` | `latest` does not answer 200. |
| `latest/content-type` | The answer is not `multipart/form-data` with a boundary. |
| `latest/multipart` | The body has no closing delimiter. |
| `latest/json-part` | No part named `json`, or it has a `filename`, or it is not a JSON object. |
| `latest/version` | `version` is not the integer 1. |
| `latest/frame-id` | No non-empty `frame_id` with a frame, or anything but `null` with no frame. |
| `latest/captured-at` | No RFC 3339 `captured_at` with a frame, or anything but `null` with no frame. |
| `latest/no-frame-state` | No frame part while a sensor is not `unknown`. |
| `latest/no-frame-parts` | No frame part, and a part other than `json`. |
| `latest/unscored` | `scores` or `patches` names a sensor that is `unknown` with `track power off` or `classifier paused`, or the answer has a frame part and `timings` while a sensor is. |
| `frame/no-filename` | The `frame` part has no `filename`. |
| `frame/jpeg` | The `frame` part does not decode as a JPEG. |
| `frame/size` | The frame is not at `camera.resolution`. Not checked with no archive. |
| `l1/shape` | `l1` is not an object. |
| `l1/missing-sensor` | A sensor in the manifest has no entry. |
| `l1/extra-sensor` | An entry names a sensor not in the manifest. |
| `l1/state` | An entry has no `state` of `occupied`, `clear` or `unknown`. |
| `l1/occupied-confidence` | `occupied` with no `confidence` from 0 to 1. |
| `l1/clear-confidence` | `clear` with a `confidence`. |
| `l1/unknown-reason` | `unknown` with no non-empty `reason`. |
| `l1/unknown-confidence` | `unknown` with a `confidence`. |
| `optional/l0` | `l0` has the wrong shape, or a detection in it does. |
| `optional/detector` | `detector` has the wrong shape, an `every_s` or a `dpt` that is not a number above 0, or `every_s` without a boolean `paused` or `paused` without `every_s`. |
| `optional/classifier` | `classifier` has the wrong shape, or a `dpt` that is not a number above 0. |
| `optional/processor` | `processor` has the wrong shape. |
| `optional/scores` | `scores` has the wrong shape, or names a sensor not in the manifest. |
| `optional/threshold` | `threshold` has the wrong shape. |
| `optional/patches` | `patches` has the wrong shape, or names a sensor not in the manifest. |
| `optional/times` | `times` has the wrong shape. |
| `optional/changes` | `changes` has the wrong shape, or names a sensor not in the manifest. |
| `optional/timings` | `timings` has the wrong shape. |
| `optional/delays` | `delays` has the wrong shape, `slowest` holds more than 10 entries or is not slowest first, or `by_load` has a row other than `neither`, `detector` and `drift`. |
| `optional/camera` | `camera` has the wrong shape. |
| `optional/drift` | `drift` has the wrong shape, `past` disagrees with `error_px` and `tolerance_px`, or a failed fit has `past` false. |
| `optional/last_messages` | `last_messages` has the wrong shape, or names a sensor not in the manifest. |
| `patches/missing-part` | `patches` names a part the answer does not have. |
| `patches/no-filename` | A part `patches` names has no `filename`. |
| `patches/after` | `?patches=1` gives `patches`, and with a frame `?after=<frame id>&patches=1` does not. |
| `events/status` | `events` does not answer 200. |
| `events/content-type` | The stream is not `text/event-stream`. |
| `events/data` | An event's data is not a JSON object with a non-empty `sensor`. |
| `events/extra-sensor` | An event names a sensor not in the manifest. |
| `events/missing-sensor` | A sensor in the manifest has no state on connecting. |
| `save/not-offered` | With `--save` and no `ETag`, a write does not answer 405 with `Allow: GET`. |
| `save/etag` | With `--save`, the `ETag` is not the SHA-256 of the manifest's bytes in double quotes. |
| `save/if-match-missing` | With `--save`, a save with no `If-Match` does not answer 428. |
| `save/if-match-stale` | With `--save`, a save with another `If-Match` does not answer 412. |
| `save/origin` | With `--save`, a save with a foreign `Origin` does not answer 403. |
| `save/manifest-refused` | With `--save`, a manifest with no version does not answer 422 with a JSON `error` field. |
| `save/rewrite` | With `--save`, a rewrite of the same bytes does not answer 204 with the same `ETag`. |
| `create/not-offered` | With `--save` and no archive, a save answers 405 with no `Allow: GET`. |
| `create/if-none-match-missing` | With `--save` and no archive, a save of `manifest.json` with no `If-None-Match` does not answer 428. |
| `create/origin` | With `--save` and no archive, a create with a foreign `Origin` does not answer 403. |
| `create/exists` | With `--save`, a save of `manifest.json` with `If-None-Match: *` over the archive it read does not answer 412. |
| `create/refused` | With `--save` and no archive, a create of a manifest that is not JSON does not answer 422 with a JSON `error` field, or 409 with `"railroad": null`. |

An event breaks the `l1/` rules as an entry in `latest` does.

### Answers

[`conformance/live/latest.json`](conformance/live/latest.json) and [`conformance/live/events.json`](conformance/live/events.json), beside [`conformance/l1.json`](conformance/l1.json), hold answers of `latest` and `events`, for an implementation or a reader to run in its own tests. They cover the shape of the JSON only: not the HTTP exchange, the frame part, or the sensors of the manifest.

| Key | Holds |
| :--- | :--- |
| `conforming` | Answers that conform. In `latest.json` each is `{ name, answer }`, `answer` the JSON part. In `events.json` each is `{ name, events }`, the data of each event in order. |
| `broken` | Answers that each break one rule. `rule` is the rule's id, as in the table above. In `latest.json` each is `{ answer, fields, removed, rule }`. `answer` names a conforming answer. Each top-level field in `fields` takes the place of that answer's own. Each field that `removed` names is left out. Either of `fields` and `removed` may be absent. In `events.json` each is `{ events, rule }`. |

An answer of `latest.json` has a frame part where the `frame_id` of its conforming answer is not `null`. It has a part for each name of the form `patch-<n>` in its own `patches`. Its manifest's sensors are the keys of its conforming answer's `l1`. The events of `events.json` name every sensor of their manifest.
