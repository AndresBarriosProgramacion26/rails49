# Fixtures

`drift.json` holds the drift cases: image pairs and the reading each should
give. `tests/sharedCases.test.ts` runs them. This is the only copy.
rails49/occupancy-service wrote the file with its `conformance/make_drift.py` at
commit `62bb0d2c82e31073181ff5e4c72ccd97c5b53d42`, and deleted its own copy when
its check became an alignment (rails49/occupancy-service#104).

| Key | Holds |
| :--- | :--- |
| `width`, `height` | The size of every image. |
| `images` | Image name to its pixels in base64: 8-bit gray, row by row, one byte per pixel. A value `v` is the luma `v / 255`. |
| `cases` | A list of `{ name, reference, frame, expected_px }`, where `reference` and `frame` are names in `images`. |

A case passes when the check reads `expected_px` within 0.000001, with
`reference` as `images[0]`.
