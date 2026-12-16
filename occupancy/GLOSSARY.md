# occupancy

Camera-based track occupancy detection for model railroads: photographs of a layout are labeled, a detector is trained on them in [detector](../detector/), and the live view reports occupancy at points the author chose.

## Language

### Layout and archive

**Layout**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Archive**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Exclusion zone**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Format**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Outside reader**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Corpus**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Box's copy of the corpus**:
A clone of the corpus repository that a box's occupancy service keeps for review and serves beside the box's own archive. See [docs/UI.md § Review lists the box's copy of the corpus](docs/UI.md#review-lists-the-boxs-copy-of-the-corpus-463).
_Avoid_: local corpus, corpus clone

**Corpus rule**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Reader requirement**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Fixture**:
One of the six archives kept to exercise the code. See [docs/SYSTEM.md](docs/SYSTEM.md#the-pipeline).

**Image**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Scale**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Prototype**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

### Calibration

**DPT**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Recommended DPT**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Target DPT**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Calibration**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Reference point**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Camera height**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Reference height**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Residual**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

### Drift

**Pose**:
The camera position a reference image was taken from. Archives that share a reference image are one pose. See [docs/UI.md § Review shows the statistics table](docs/UI.md#review-shows-the-statistics-table-464).

**Reference image**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Drift**:
How far the camera has moved from the pose, measured in pixels of the reference image. See [SPEC § Image Alignment](SPEC.md#image-alignment).
_Avoid_: misalignment

**Alignment**:
The homography that takes a point of the reference image to the same point of the layout in a frame.
_Avoid_: correction, registration, warp

**Alignment error**:
How far the measured shifts across a frame disagree with the alignment, in track widths.

**Drift tolerance**:
The largest alignment error accepted, as a fraction of a track width.

### Cars and labels

**Car**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Span**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Car width**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**Standard width**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**Train**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Coupling**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Class**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Stock**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Vocabulary**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Checked point**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Labeled complete**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Provenance**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Proposal**:
A car label suggested by a model, the detector or an LLM, for a person to accept, correct or reject. See [SPEC § Assisted Labeling](SPEC.md#assisted-labeling).

**Lean**:
How far a car's image sits from its track, because the camera sees a tall car from an angle. It grows toward the edge of the layout. See [ADR 0023](docs/adr/0023-occupied-has-a-two-gauge-margin.md).
_Avoid_: parallax, offset

### Track

**Track**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Centerline**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Click**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Gap**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Straight gap**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Free gap**:
`r49`'s word, owned by its [GLOSSARY.md § Tracks](https://github.com/rails49/r49/blob/main/GLOSSARY.md#tracks).

**Node**:
A point of a stored track with the direction the track runs there. Each join is stored as a node. See rails49/r49's [FORMAT § Node](https://github.com/rails49/r49/blob/main/FORMAT.md#node).
_Avoid_: control point, vertex

**Part**:
One straight or one arc of constant curvature in a track. Neighbouring parts are tangent where they meet. See [SPEC § Track centerlines](SPEC.md#track-centerlines).
_Avoid_: segment, section

**Join**:
Where two neighbouring parts of a track meet, with one heading shared by both. Each join is stored as a node.
_Avoid_: part boundary, break

**Tolerance**:
How far a click of a run of straight gaps may lie off the run's line. See [SPEC § Track centerlines](SPEC.md#track-centerlines).

**Chain**:
A run of clicks under the car tool or the track tool, each one going on from the last: the next car of a train, or more of a track. See [docs/UI.md § Chaining](docs/UI.md#chaining-33).

### Measuring

**Ruler**:
The editor tool that measures a length on the layout in millimetres, along a chain of marks, at one height the person gives. Nothing it measures is stored.
_Avoid_: measure tool, tape

**Mark**:
One point of the ruler. A mark near a sensor or a track lands on it.
_Avoid_: click (a click is a track's)

**Leg**:
The line between two neighbouring marks: along the track when both marks are on the same track, straight otherwise.
_Avoid_: gap (a gap is a track's), segment, path, route (a route is `control`'s)

### Occupancy

**Sensor**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Block**:
`control`'s word, owned by its [GLOSSARY.md](../control/GLOSSARY.md). In an archive, the two sensors `<name>.A` and `<name>.B` on one track that the block tool listed. See [SPEC § Blocks](SPEC.md#blocks).

**Detector**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**Classifier**:
The model that judges whether a car covers a sensor, from the patch at that sensor.
_Avoid_: point detector

**Patch**:
The rectangle of image the classifier judges: centered on a sensor and turned to the direction of the track under it.
_Avoid_: crop

**Detection**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**L0**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**L1**:
Each sensor's state, from the detector's L0, the classifier, or both. With both, a sensor is occupied if either says so. See [ADR 0005](docs/adr/0005-l1-is-geometry-over-l0-biased-toward-occupied.md).

**Occupied**:
An L1 state: a car on the sensor's track comes within the margin of the sensor, as a detection or the classifier reports it. See [SPEC § The occupancy test](SPEC.md#the-occupancy-test).

**Clear**:
An L1 state: no car on the sensor's track comes within the margin of the sensor. See [SPEC § Confidence](SPEC.md#confidence).

**Margin**:
How far beyond a car's end, along the track, a sensor still reads occupied: two gauges. The same number for the detector and the classifier. See [ADR 0023](docs/adr/0023-occupied-has-a-two-gauge-margin.md).

**Unknown**:
An L1 state: the system could not look, because no model is loaded, the camera gives no frame, DPT is unresolved, the sensor is outside the frame, the classifier finds no track under the sensor, the camera has drifted, or an occupancy service the page is watching has no frames to send. Not a confidence outcome. A cause the page found is one of a closed set; a cause a service found is the service's own words. See [SPEC § The vocabulary](SPEC.md#the-vocabulary).

**Phantom**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**Miss**:
`detector`'s word, owned by its [GLOSSARY.md](../detector/GLOSSARY.md).

**Finding**:
A place where a model's output and the labels disagree. The detector's are a miss, a phantom or a pose-off; a duplicate is not one. The classifier's are a false clear or a false occupied at consecutive positions of one track, shown as one stretch of track. The editor lists them from a run's predictions file and scored-positions file and steps through them. See [docs/UI.md § The editor steps through a findings file](docs/UI.md#the-editor-steps-through-a-findings-file-439).

**Occupancy service**:
A process that takes one archive and one camera, runs the models where the frames are, and publishes L1, and L0 when the detector is installed.

**Paused**:
The state of an occupancy service's detector that is loaded and makes no runs, so the service has no L0. The classifier can be paused too: it scores no frame, so each sensor is unknown until the first result after it runs again. Each is set from the live view while the service runs, and apart from track power.
_Avoid_: detector off or classifier off (that is a service with none), disabled, stopped

**Live contract**:
The rules in [service/LIVE.md](service/LIVE.md).

**Service page**:
The UI as an occupancy service serves it, on the service's own origin. It is the only page there is: where no service answers, the UI says so and offers nothing else. Its camera is the service's. It holds the archive of the railroad the service has loaded, and opens the archives of the box's copy of the corpus. See [SPEC § Features](SPEC.md#features).

### Service

**Profile**:
A TOML file that says how L1 goes out over MQTT, and L0 where it has an L0 topic: its topic, its payloads and how often it repeats.

**Active profile**:
A profile the service publishes on, with what it has sent.

**L1 change**:
A sensor's new state or new reason, or the first state of a sensor a reload brought. A new confidence alone is not one.

**Service delay**:
The time from the arrival of the first frame after the previous scored frame to the L1 of the next scored frame being ready. Report delay is camera delay plus service delay. Defined in [service/LIVE.md](service/LIVE.md#timings).
_Avoid_: service time, latency

**Spec sheet**:
A Markdown page in `docs/hardware/` for one setup: camera, camera mode, processor and inference engine. The service writes it from what the hardware reports, calibration runs, the bench and a window of the running service. It gives the setup's report delay and spread, and how the report delay grows with the number of sensors.
_Avoid_: datasheet, benchmark

**Report delay**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Spread**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Label file**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Installation release**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Model tag**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Railroad**:
`control`'s word, owned by its [GLOSSARY.md](../control/GLOSSARY.md).

**Box**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Door**:
The organisation's word, owned by its [GLOSSARY.md](../GLOSSARY.md).

**Box name**:
`installation`'s word, owned by its [GLOSSARY.md](../installation/GLOSSARY.md).

**Box with no certificate**:
`installation`'s word, owned by its [GLOSSARY.md](../installation/GLOSSARY.md).

**UI port**:
`installation`'s word, owned by its [GLOSSARY.md](../installation/GLOSSARY.md).
