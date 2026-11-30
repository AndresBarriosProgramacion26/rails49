# Correcting camera drift with a homography

Research note, written 2026-11-30, from a design session. Measurements were made the same day.

Question: tolerances in the camera mount let it drift by about one gauge (1 G, one DPT in pixels). Today the service refuses past 0.5 G ([rails49/occupancy ADR 0020](https://github.com/rails49/occupancy/blob/main/docs/adr/0020-only-the-live-view-measures-drift.md)). What transform takes a frame back to the pose of the archive's first image, how can it be estimated, how accurately, at what cost per frame, and where does it fail?

Tags: [REPO] read from a rails49 repository, [MEAS] measured here, [DER] derived here, [EST] an assumption, not measured, [INF] inferred or still open.

G is one track gauge. DPT is pixels per G. The worked numbers use a camera with an 86° diagonal field of view at 3840 × 2160, 1.33 m above an N-scale layout at DPT 19.5. That gives a focal length f ≈ 2360 px. [REPO] [DER]

## Answer

1. A fixed lens that tilts, pans, rolls or slides over a near-flat layout moves the image by a homography: 8 parameters, with no camera data needed. Shift, similarity and affine transforms all miss the projective terms. Fitting any of them leaves about 0.5–0.6 G at the corners for 1 G of tilt or pan. [DER]
2. Phase correlation per block, given sub-pixel peaks and a robust homography fit, extends the existing check. It needs no new dependency. It reaches well under the 0.1 G the classifier needs (2 px at DPT 19.5). The things that make it fail are blocks holding only parallel rails, moving trains, and blank table, not accuracy. [DER]
3. Estimation runs on the drift thread every 3 s, off the frame's path. Applying the result by mapping sensors and detections costs about 0 ms per frame. Warping each 4K frame costs 21 ms with OpenCV on one thread and 110 ms with Pillow. [MEAS]
4. Not yet measured: the error left on real frames from the box's camera with a train running, and the lens's distortion. A bench answers both before the tolerance is set. [INF]

## Why a homography

A camera that turns by a rotation R moves a pixel x to x' ~ K R K⁻¹ x, where K holds the focal length and the image centre. That is a homography, for any scene depth. A camera that slides over a flat layout also gives a homography. The lens does not change, so nothing else changes. [DER]

A turn still moves different parts of the image by different amounts. For a small pan by θ, a point at (x, y) from the image centre moves by

- dx = fθ (1 + x²/f²)
- dy = fθ · xy/f²

On the camera above, a point at the left or right edge moves 1.66 × as far as the centre. A corner also moves 0.37 × sideways. Tilt is the same with x and y swapped. Roll moves the corners and leaves the centre in place: 0.2° moves each corner 7.7 px, 0.39 G. [DER]

Sizes on the camera above [DER]:

| Change | Movement in the image |
|---|---|
| 0.1° of tilt or pan | 4.1 px at the centre, 0.21 G |
| 1 G at the centre | about 0.47° of tilt or pan |
| 1 mm sideways | 0.11 G |
| 1 mm lower or higher | 0.07 G at the left and right edges (scale changes by 0.075%) |

So tilt and pan dominate.

### What each model leaves

Each model leaves this error when it is fitted by least squares over the frame, for a pan or tilt that moves the centre by 1 G. [DER]

| Model | Parameters | Error left, centre / edge / corner | Notes |
|---|---|---|---|
| Shift | 2 | 0.22 / 0.44 / 0.58 G | Roll is left too: 0.39 G at the corners for 0.2° |
| Similarity (shift, roll, scale) | 4 | 0.22 / 0.44 / 0.58 G | x² and xy cannot be fitted by a linear map |
| Affine | 6 | 0.22 / 0.44 / 0.58 G | As for similarity |
| Rotation with known K | 3 | about 0 | Needs f and the image centre, which change with the camera's field-of-view mode and zoom. Leaves out sliding. |
| Homography | 8 | about 0 | Needs no camera data |

A shift that matches the centre leaves 0.76 G at the corners, not 0.58 G.

### What the lens adds

The relation x' ~ K R K⁻¹ x holds for an undistorted image. The distortion is fixed, but it bends the mapping: the pixels follow D ∘ H ∘ D⁻¹, which is not a homography. With 5% barrel distortion at the corners [EST], the local scale at a corner differs from the centre's by about 15%. Part of that the fitted homography takes up. The rest is about 0.1 G or less at the extreme corners for 1 G of drift. That is under the 0.25 G where the classifier's errors start to grow ([rails49/occupancy `drift-tolerance-basis.md`](https://github.com/rails49/occupancy/blob/main/docs/research/drift-tolerance-basis.md)). [DER]

The parallax of scenery 50 mm above the railhead is under 0.01 G for 1 mm of sliding. [DER]

## Ways to estimate it

A single correlation over the whole frame measures one shift. Under a homography the shift varies by 1.66 × across the frame and changes direction under roll. The peak spreads, and 2 of the 8 numbers come back.

To recover all 8, a method has two choices. It can measure the shift at many places and fit the homography to them, using blocks or keypoints. Or it can solve for the 8 numbers from all pixels at once, the direct methods. Measuring at many places also lets a robust fit drop the places a train moved. [DER]

| Method | Accuracy when it works | For | Against |
|---|---|---|---|
| A. Phase correlation per block, sub-pixel, then a robust homography fit | 0.05–0.2 px per block. The fit is well under 1 px. | Extends `drift.py`. Whitening makes lighting drop out. Numpy only. Blocks a train moved are dropped as outliers. `conformance/drift.json` already keeps a browser port in step. | A block with only parallel rails measures only across them, and blank table measures nothing, so blocks need weighting by how sharp their peak is. Needs about half the blocks free of moving cars. Shifts are limited to ±64 px at the working width of 960, so ±256 px at 4K, about 13 G at DPT 19.5. |
| B. Keypoints (ORB, AKAZE, SIFT), matched, then RANSAC | 0.3–1 px | Large motions. Copes with a covered part of the frame. | Rails and sleepers repeat, which causes wrong matches. Lighting changes which points are found. Needs OpenCV (opencv.js is about 8 MB in a browser). |
| C. Direct alignment over the whole image (ECC, Lucas–Kanade) | 0.01–0.1 px | Uses every pixel, including rails along their length. ECC copes with a change in gain and offset. | Needs a start within a few px, which an image pyramid gives for 1 G. Moving trains bias it unless masked, and L0 runs at only about 0.6 fps to supply a mask. Local shadows are not handled. Iterative. |
| D. Fourier–Mellin | Similarity only | One transform over the whole image, no blocks | Leaves the same 0.58 G at the corners as a similarity |
| E. Learned matchers (SuperPoint + LightGlue, LoFTR) | Under 1 px, very robust | | Heavy ONNX models, far beyond what the problem needs |
| F. Markers on the layout (ArUco, AprilTag) | About 0.1 px per corner | Deterministic | Markers must be placed on the layout and stay uncovered |

The classifier needs about 0.1 G, 2 px at DPT 19.5. A, B and C all do better than that when they work, so the choice rests on how they fail and on how much code they add. C is the fallback if A leaves too much on real frames. [DER]

## Cost

Timed on an Apple-silicon Mac, on one 3840 × 2160 RGB frame of blurred noise. The 2018 Mac mini, Ubuntu 26.04, the service runs on, will be slower. [MEAS]

| Step | Time |
|---|---|
| JPEG decode, Pillow / OpenCV | 17.4 / 12.9 ms |
| Perspective warp, Pillow, bilinear | 110 ms |
| Perspective warp, OpenCV, 1 thread / 4 threads | 20.9 / 2.8 ms |
| Remap with a precomputed fixed-point map, OpenCV, 1 thread | 36 ms |
| Today's drift check, one reading with its decode | 63 ms |

ORB and ECC were timed too, at 31 ms and 25 ms. The test image was noise, and ECC was aligning a frame with itself, so those two times say little.

Where the time is spent:

- Estimation runs every `drift_every` (3 s) on the drift thread, so it adds nothing to a frame's latency. It takes about 2% of one core. Fitting the homography to a few dozen block shifts takes under 1 ms. [DER]
- The example in `LIVE.md` shows the classifier path at about 45 ms per frame (decode 11, cut 1.25, classify 30) and the detector at 640 ms. These are example values, not measurements. The box's own come from `timings` in `GET /live/latest`. [REPO]
- Warping each frame would add 21 ms to the classifier path with OpenCV on one thread, or 110 ms with Pillow. [MEAS]
- Mapping geometry instead adds about 0 ms. The classifier already resamples each patch when it cuts it, so a sensor's position and track direction can go through the homography first. Detections come back through its inverse, which is a handful of points. [DER]
- A captured image is warped once per press, where 110 ms in Pillow does not matter. [DER]

## What is not known

- The alignment error on real frames from the box's camera, with and without a train running. A bench that warps such frames by known homographies measures it, and it sets the drift tolerance and the smallest number of usable blocks. [INF]
- The lens's distortion. The bench's corner error shows whether it matters. [INF]
- How often a bump happens, and whether the mount also drifts slowly. Each new fit replaces the last, so either is followed within 3 s. [INF]
