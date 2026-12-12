# occupancy-service

A process that publishes each sensor's occupancy from one camera, and the written contract for reading it. Terms this repository uses but does not own are listed at the end, with their owners.

## Language

**Occupancy service**:
A process that takes one archive and one camera, runs the models where the frames are, and publishes L1, and L0 when the detector is installed.

**Live contract**:
The rules in [LIVE.md](LIVE.md).

**Profile**:
A TOML file that says how L1 goes out over MQTT, and L0 where it has an L0 topic: its topic, its payloads and how often it repeats.

**Active profile**:
A profile the service publishes on, with what it has sent.

**L1 change**:
A sensor's new state or new reason, or the first state of a sensor a reload brought. A new confidence alone is not one.

**Service delay**:
The time from the arrival of the first frame after the previous scored frame to the L1 of the next scored frame being ready. Report delay is camera delay plus service delay. Defined in [LIVE.md](LIVE.md#timings).
_Avoid_: service time, latency

**Spec sheet**:
A Markdown page in `docs/hardware/` for one setup: camera, camera mode, processor and inference engine. The service writes it from what the hardware reports, calibration runs, the bench and a window of the running service. It gives the setup's report delay and spread, and how the report delay grows with the number of sensors.
_Avoid_: datasheet, benchmark

### Owned elsewhere

**Report delay**:
The organisation's word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Spread**:
The organisation's word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Archive**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Sensor**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**DPT**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Corpus**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Reference image**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Label file**:
`r49`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/r49/blob/main/GLOSSARY.md).

**Detector**:
`detector`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/detector/blob/main/GLOSSARY.md).

**L0**:
`detector`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/detector/blob/main/GLOSSARY.md).

**Installation release**:
`.github`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Model tag**:
`.github`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Checked point**:
`.github`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Classifier**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Patch**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**L1**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Occupied**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Clear**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Unknown**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Drift**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Finding**:
`occupancy`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/occupancy/blob/main/GLOSSARY.md).

**Railroad**:
`control`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/control/blob/main/GLOSSARY.md).

**Box**:
The organisation's word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Door**:
The organisation's word, owned by its [GLOSSARY.md](https://github.com/rails49/.github/blob/main/GLOSSARY.md).

**Box name**:
`installation`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/installation/blob/main/GLOSSARY.md).

**Box with no certificate**:
`installation`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/installation/blob/main/GLOSSARY.md).

**UI port**:
`installation`'s word, owned by its [GLOSSARY.md](https://github.com/rails49/installation/blob/main/GLOSSARY.md).
