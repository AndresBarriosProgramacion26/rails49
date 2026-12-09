# Sweep: model, patch and DPT

2026-12-09, rails49/classifier#6. Each setting is trained and scored as the baseline of #4
([`2026-11-03-baseline-mobilenetv3-small.md`](2026-11-03-baseline-mobilenetv3-small.md)), with
the same folds, moves, augmentation, batch sampling and confidence intervals, and with the
threshold rule of #13. The corpus is the three `ceiling-2026-10-*` archives of rails49/r49 at
commit `eb82f73`, exported with `uv run export <the three archives> --dpt 20 --dpt 16 --dpt 13
--dpt 10`. Each setting ran as `uv run python -m classifier.sweep` with its options. The metrics
of every setting are in
[`2026-12-09-sweep-model-patch-dpt.json`](2026-12-09-sweep-model-patch-dpt.json).

The score on the 4K video archive is not here. It waits on #2.

## Result

- MobileNetV3-Small at 2× is the only model that meets both targets. At 3 × 6 G, DPT 16 and
  RGB its false occupied is 0.25% [0.15%, 0.38%] at the 0.10% false clear of the threshold rule,
  and 0.23% [0.13%, 0.37%] when trained again with another seed.
- Logistic regression on pixels, LeNet-5 and the mAlexNet-like network miss false occupied by
  far: 99.98%, 16.7% and 63.6% at 0.1% false clear. At 1% false clear they still have 99%, 3.1%
  and 5.2%.
- Across: neither 2.2 G nor 4 G does better than 3 G. False occupied is 0.35% and 0.39% against
  0.25%, and at a false clear of 0.25% or more the three are within 0.03 points of each other.
  Beside a car on another track, false occupied is 6–11% of 110 positions at all three widths:
  a narrower patch does not stop cars on the adjacent track being reported.
- Along: 5 G is worse than 6 G. False occupied is 0.92% [0.64%, 1.26%], close to the 1% target,
  and 1.8 to 3.7 times the 6 G patch's at each false clear measured. 7 G was not run.
- DPT: 13 meets the targets with 0.47% [0.28%, 0.71%] false occupied; 10 does not, with 1.18%
  [0.77%, 1.72%]. False occupied about doubles from DPT 16 to 13 and again from 13 to 10.
  DPT 13 needs 0.75 of DPT 16's compute (15.7 M against 21.0 M multiply-accumulates).
- So the settings that meet the targets are MobileNetV3-Small at 2× with a 6 G long patch,
  2.2 to 4 G across, at DPT 13 or 16. The shipped setting, 3 × 6 G at DPT 16 in RGB, is among
  them and has the lowest false occupied at 0.1% false clear.
- A setting meets the targets at DPT 16, so the fallbacks for a camera of lower DPT (native
  stills at 12–24 MP, two cameras, a USB camera on a mini PC) are not needed and not measured.

## Changes since the baseline note

- Corpus: the ceiling archives were corrected (rails49/r49#61) and resized to DPT 20
  (rails49/r49#84). The export gives 65,958 positions from 34 images in 28 placements. Occupied:
  8,675 inside a train, 1,548 near a train end. Clear: 55,471 elsewhere, 154 near a train end,
  110 beside a car on another track.
- Threshold: one threshold per setting, from the held-out scores of all three folds together
  (#13), the rule the shipped model uses. It calls at most 0.1% of the occupied positions clear.
  So every setting has a false clear of 0.10% overall, and that figure is fitted on the
  positions it is scored on. False occupied at that threshold is what tells the settings apart.
- The reference, MobileNetV3-Small at 2× with a 3 × 6 G patch at DPT 16 in RGB, was trained
  again on this corpus and scored with this rule. Compare the other settings with it, not with
  the baseline note's figures.
- No classifier is trained on all archives. A setting's rates come from its three fold
  classifiers. Its times are those of the first fold's classifier; time does not depend on the
  weights.
- r49 also holds `gotthard.r49`, 15 images from the server's 4K USB camera. It is left out: #2's
  archive from that camera is scored on and never trained on, and #2 is open.

## Settings

The grid in #6 is 4 models × 6 patch widths across (2.2–3.5 G and 4 G) × 2 lengths along ×
about 4 DPTs × RGB or gray: some 380 settings. On the M2 Max GPU one setting takes 14 to 32
minutes (3 folds of 4,000 steps), so the grid would take over 100 hours. These 10 settings,
3.5 hours of training, decide the question:

1. Each model at the baseline patch, 3 × 6 G at DPT 16 in RGB: logistic regression on pixels,
   LeNet-5, an mAlexNet-like network, and MobileNetV3-Small at 2×.
2. Patch and DPT for MobileNetV3-Small at 2× only. The other three models miss the false
   occupied target by 16× or more at the baseline patch, and a smaller patch or a lower DPT gives
   them less to go on.
3. Across: 2.2 G, the low end of the range, and 4 G, the control for neighbouring tracks. The
   comment on #6 asks whether a narrower patch stops cars on the adjacent track being reported.
4. Along: 5 G, the cheaper end. 7 G is left out: it costs more, and 6 G already meets the
   targets.
5. DPT 13 and 10. Higher DPT is left out, as DPT 16 meets the targets. The server's 4K USB
   camera is at DPT 17.5 by the calibration of `gotthard.r49`, so DPT 16 is below it.
6. Grayscale is left out. MobileNetV3-Small's ImageNet weights take RGB, and the small models,
   where gray would save cost, miss the targets in RGB.
7. The reference again with another seed, to show how much two trainings of one setting differ.

## Models

The small models train from scratch on the patch with 0.5 taken off each pixel. MobileNetV3-Small
is the baseline's.

- Logistic regression: one weight per pixel and channel, and a bias.
- LeNet-5, with ReLU and max pooling: 5 × 5 convolutions of 6 and 16 channels, each pooled
  2 × 2, then layers of 120, 84 and 1.
- mAlexNet-like: convolutions of 16 (5 × 5), 20 (5 × 5) and 30 (3 × 3) channels, each pooled
  3 × 3 with stride 2, then layers of 48 and 1. mAlexNet's first convolution is 11 × 11 with
  stride 4 on 224 × 224; the patch here is 48 × 96.

Everything else is the baseline's: moves, augmentation, 64 positions per region per batch,
4,000 steps of AdamW at 1e-3 with a one-cycle schedule, and 95% intervals from 2,000 resamples of
whole placements. Every setting scores the same positions.

## Rates at each setting's threshold

Rate [95% interval]. Multiply-accumulates (MACs) and parameters are per patch.

| Setting | Threshold | False clear | False occupied | Beside false occupied | MACs | Parameters |
|---|---|---|---|---|---|---|
| pixels-3x6-dpt16 | 0.0379 | 0.10% [0.00%, 0.33%] | 99.98% [99.96%, 100.00%] | 100.00% [100.00%, 100.00%] | 14 k | 13.8 k |
| lenet-3x6-dpt16 | 0.0047 | 0.10% [0.05%, 0.15%] | 16.74% [14.54%, 19.56%] | 32.73% [21.15%, 46.47%] | 4.62 M | 0.44 M |
| malexnet-3x6-dpt16 | 0.0005 | 0.10% [0.03%, 0.20%] | 63.55% [49.35%, 77.24%] | 74.55% [61.39%, 89.40%] | 15.62 M | 94.0 k |
| mobilenet-2x-3x6-dpt16 | 0.0868 | 0.10% [0.05%, 0.16%] | 0.25% [0.15%, 0.38%] | 10.00% [2.74%, 20.83%] | 21.05 M | 1.52 M |
| mobilenet-2x-3x6-dpt16-seed1 | 0.0987 | 0.10% [0.05%, 0.17%] | 0.23% [0.13%, 0.37%] | 8.18% [1.65%, 17.98%] | 21.05 M | 1.52 M |
| mobilenet-2x-2.2x6-dpt16 | 0.0517 | 0.10% [0.05%, 0.17%] | 0.35% [0.26%, 0.47%] | 10.00% [2.76%, 19.81%] | 18.15 M | 1.52 M |
| mobilenet-2x-4x6-dpt16 | 0.0358 | 0.10% [0.05%, 0.17%] | 0.39% [0.23%, 0.59%] | 6.36% [0.00%, 16.38%] | 27.71 M | 1.52 M |
| mobilenet-2x-3x5-dpt16 | 0.0570 | 0.10% [0.05%, 0.16%] | 0.92% [0.64%, 1.26%] | 10.91% [3.85%, 20.72%] | 17.71 M | 1.52 M |
| mobilenet-2x-3x6-dpt13 | 0.0620 | 0.10% [0.05%, 0.17%] | 0.47% [0.28%, 0.71%] | 8.18% [0.96%, 18.11%] | 15.69 M | 1.52 M |
| mobilenet-2x-3x6-dpt10 | 0.0070 | 0.10% [0.02%, 0.21%] | 1.18% [0.77%, 1.72%] | 14.55% [6.60%, 24.71%] | 9.66 M | 1.52 M |

## False occupied at other false clear

One threshold over the held-out scores of a setting, set to give the false clear in the column
head. The 0.1% column is the table above. The others show how each setting does away from the
few lowest-scored occupied positions that set the 0.1% threshold.

| Setting | 0.10% | 0.25% | 0.50% | 1.00% |
|---|---|---|---|---|
| pixels-3x6-dpt16 | 99.98% | 99.91% | 99.78% | 99.10% |
| lenet-3x6-dpt16 | 16.74% | 7.74% | 4.58% | 3.14% |
| malexnet-3x6-dpt16 | 63.55% | 52.05% | 24.17% | 5.18% |
| mobilenet-2x-3x6-dpt16 | 0.25% | 0.15% | 0.11% | 0.09% |
| mobilenet-2x-3x6-dpt16-seed1 | 0.23% | 0.15% | 0.12% | 0.08% |
| mobilenet-2x-2.2x6-dpt16 | 0.35% | 0.13% | 0.10% | 0.08% |
| mobilenet-2x-4x6-dpt16 | 0.39% | 0.16% | 0.11% | 0.09% |
| mobilenet-2x-3x5-dpt16 | 0.92% | 0.44% | 0.27% | 0.16% |
| mobilenet-2x-3x6-dpt13 | 0.47% | 0.22% | 0.12% | 0.10% |
| mobilenet-2x-3x6-dpt10 | 1.18% | 0.57% | 0.25% | 0.15% |

## Cost

Time for one batch of 50 patches on the M2 Max (12 cores), median of 50 runs after 5 warm-up
runs: native onnxruntime 1.31 on CPU, and onnxruntime-web 1.31 WASM under Node 24
(`pnpm -C bench bench <threads> runs/sweep/*/*-ceiling-2026-10-28.onnx`). The
multiply-accumulates above are a lower bound, as in the baseline.

| Setting | CPU 1 thread | CPU auto threads | WASM 1 thread | WASM default threads |
|---|---|---|---|---|
| pixels-3x6-dpt16 | 0.3 ms | 0.1 ms | 0.7 ms | 0.3 ms |
| lenet-3x6-dpt16 | 10.5 ms | 2.3 ms | 16.2 ms | 4.6 ms |
| malexnet-3x6-dpt16 | 27.0 ms | 5.6 ms | 47.9 ms | 13.4 ms |
| mobilenet-2x-3x6-dpt16 | 115.9 ms | 23.6 ms | 183.4 ms | 50.6 ms |
| mobilenet-2x-3x6-dpt16-seed1 | 113.2 ms | 23.1 ms | 183.4 ms | 49.7 ms |
| mobilenet-2x-2.2x6-dpt16 | 101.9 ms | 21.1 ms | 165.0 ms | 44.0 ms |
| mobilenet-2x-4x6-dpt16 | 136.6 ms | 27.9 ms | 220.5 ms | 60.1 ms |
| mobilenet-2x-3x5-dpt16 | 104.5 ms | 21.3 ms | 167.2 ms | 45.2 ms |
| mobilenet-2x-3x6-dpt13 | 97.6 ms | 19.6 ms | 157.1 ms | 43.2 ms |
| mobilenet-2x-3x6-dpt10 | 68.2 ms | 13.9 ms | 108.9 ms | 29.7 ms |

## Each setting

Rate (errors/positions) [95% interval], at the setting's threshold.

### `pixels-3x6-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.00% (0/2896) [0.00%, 0.00%] | 100.00% (21287/21287) [100.00%, 100.00%] |
| ceiling-2026-10-29 | 0.24% (10/4128) [0.00%, 0.77%] | 99.95% (20620/20630) [99.92%, 99.98%] |
| ceiling-2026-10-29b | 0.00% (0/3199) [0.00%, 0.00%] | 100.00% (13818/13818) [100.00%, 100.00%] |
| All | 0.10% (10/10223) [0.00%, 0.33%] | 99.98% (55725/55735) [99.96%, 100.00%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.12% (10/8675) [0.00%, 0.41%] | – |
| end | 0.00% (0/1548) [0.00%, 0.00%] | 100.00% (154/154) [100.00%, 100.00%] |
| beside | – | 100.00% (110/110) [100.00%, 100.00%] |
| elsewhere | – | 99.98% (55461/55471) [99.96%, 100.00%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.04% (1/2304) [0.00%, 0.16%] | 100.00% (12600/12600) [100.00%, 100.00%] |
| 50–75 | 0.27% (9/3330) [0.00%, 1.18%] | 100.00% (13769/13769) [100.00%, 100.00%] |
| 75–100 | 0.00% (0/3066) [0.00%, 0.00%] | 99.95% (19010/19020) [99.89%, 99.99%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 100.00% (10346/10346) [100.00%, 100.00%] |

### `lenet-3x6-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.14% (4/2896) [0.03%, 0.25%] | 13.90% (2958/21287) [13.41%, 14.41%] |
| ceiling-2026-10-29 | 0.07% (3/4128) [0.00%, 0.17%] | 22.82% (4708/20630) [19.29%, 26.40%] |
| ceiling-2026-10-29b | 0.09% (3/3199) [0.00%, 0.21%] | 12.06% (1666/13818) [11.52%, 13.61%] |
| All | 0.10% (10/10223) [0.05%, 0.15%] | 16.74% (9332/55735) [14.54%, 19.56%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.00% (0/8675) [0.00%, 0.00%] | – |
| end | 0.65% (10/1548) [0.33%, 1.01%] | 46.75% (72/154) [36.64%, 59.46%] |
| beside | – | 32.73% (36/110) [21.15%, 46.47%] |
| elsewhere | – | 16.63% (9224/55471) [14.41%, 19.32%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.17% (4/2304) [0.05%, 0.33%] | 17.93% (2259/12600) [15.42%, 21.45%] |
| 50–75 | 0.03% (1/3330) [0.00%, 0.06%] | 18.06% (2487/13769) [14.85%, 21.68%] |
| 75–100 | 0.16% (5/3066) [0.05%, 0.34%] | 15.31% (2912/19020) [13.24%, 17.99%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 16.18% (1674/10346) [14.27%, 18.39%] |

### `malexnet-3x6-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.35% (10/2896) [0.14%, 0.59%] | 70.20% (14944/21287) [67.61%, 72.47%] |
| ceiling-2026-10-29 | 0.00% (0/4128) [0.00%, 0.00%] | 86.17% (17776/20630) [79.87%, 91.13%] |
| ceiling-2026-10-29b | 0.00% (0/3199) [0.00%, 0.00%] | 19.53% (2699/13818) [17.71%, 23.30%] |
| All | 0.10% (10/10223) [0.03%, 0.20%] | 63.55% (35419/55735) [49.35%, 77.24%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.09% (8/8675) [0.02%, 0.20%] | – |
| end | 0.13% (2/1548) [0.00%, 0.36%] | 75.97% (117/154) [58.82%, 94.40%] |
| beside | – | 74.55% (82/110) [61.39%, 89.40%] |
| elsewhere | – | 63.49% (35220/55471) [49.11%, 77.26%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.04% (1/2304) [0.00%, 0.15%] | 47.82% (6025/12600) [38.38%, 58.12%] |
| 50–75 | 0.18% (6/3330) [0.00%, 0.54%] | 72.52% (9985/13769) [57.17%, 86.68%] |
| 75–100 | 0.03% (1/3066) [0.00%, 0.12%] | 68.29% (12989/19020) [52.39%, 83.28%] |
| 100 and more | 0.13% (2/1523) [0.00%, 0.34%] | 62.05% (6420/10346) [47.60%, 77.83%] |

### `mobilenet-2x-3x6-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.14% (4/2896) [0.03%, 0.25%] | 0.10% (22/21287) [0.06%, 0.15%] |
| ceiling-2026-10-29 | 0.07% (3/4128) [0.00%, 0.19%] | 0.51% (106/20630) [0.36%, 0.69%] |
| ceiling-2026-10-29b | 0.09% (3/3199) [0.00%, 0.21%] | 0.09% (13/13818) [0.03%, 0.39%] |
| All | 0.10% (10/10223) [0.05%, 0.16%] | 0.25% (141/55735) [0.15%, 0.38%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.02% (2/8675) [0.00%, 0.08%] | – |
| end | 0.52% (8/1548) [0.23%, 0.84%] | 13.64% (21/154) [9.00%, 20.18%] |
| beside | – | 10.00% (11/110) [2.74%, 20.83%] |
| elsewhere | – | 0.20% (109/55471) [0.10%, 0.32%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.13% (3/2304) [0.00%, 0.25%] | 0.42% (53/12600) [0.18%, 0.77%] |
| 50–75 | 0.09% (3/3330) [0.00%, 0.21%] | 0.25% (34/13769) [0.12%, 0.42%] |
| 75–100 | 0.13% (4/3066) [0.03%, 0.29%] | 0.11% (21/19020) [0.06%, 0.17%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 0.32% (33/10346) [0.07%, 0.72%] |

### `mobilenet-2x-3x6-dpt16-seed1`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.17% (5/2896) [0.03%, 0.32%] | 0.08% (17/21287) [0.03%, 0.13%] |
| ceiling-2026-10-29 | 0.07% (3/4128) [0.00%, 0.16%] | 0.49% (102/20630) [0.34%, 0.68%] |
| ceiling-2026-10-29b | 0.06% (2/3199) [0.00%, 0.21%] | 0.08% (11/13818) [0.02%, 0.39%] |
| All | 0.10% (10/10223) [0.05%, 0.17%] | 0.23% (130/55735) [0.13%, 0.37%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.03% (3/8675) [0.00%, 0.09%] | – |
| end | 0.45% (7/1548) [0.19%, 0.81%] | 12.99% (20/154) [8.00%, 20.00%] |
| beside | – | 8.18% (9/110) [1.65%, 17.98%] |
| elsewhere | – | 0.18% (101/55471) [0.09%, 0.29%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.13% (3/2304) [0.00%, 0.25%] | 0.30% (38/12600) [0.12%, 0.56%] |
| 50–75 | 0.06% (2/3330) [0.00%, 0.20%] | 0.28% (39/13769) [0.12%, 0.48%] |
| 75–100 | 0.13% (4/3066) [0.03%, 0.28%] | 0.09% (18/19020) [0.05%, 0.15%] |
| 100 and more | 0.07% (1/1523) [0.00%, 0.20%] | 0.34% (35/10346) [0.08%, 0.75%] |

### `mobilenet-2x-2.2x6-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.10% (3/2896) [0.00%, 0.20%] | 0.16% (34/21287) [0.12%, 0.20%] |
| ceiling-2026-10-29 | 0.12% (5/4128) [0.02%, 0.25%] | 0.62% (127/20630) [0.46%, 0.80%] |
| ceiling-2026-10-29b | 0.06% (2/3199) [0.00%, 0.21%] | 0.25% (34/13818) [0.13%, 0.47%] |
| All | 0.10% (10/10223) [0.05%, 0.17%] | 0.35% (195/55735) [0.26%, 0.47%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.01% (1/8675) [0.00%, 0.04%] | – |
| end | 0.58% (9/1548) [0.26%, 1.06%] | 22.73% (35/154) [18.00%, 30.17%] |
| beside | – | 10.00% (11/110) [2.76%, 19.81%] |
| elsewhere | – | 0.27% (149/55471) [0.18%, 0.37%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.17% (4/2304) [0.00%, 0.42%] | 0.40% (51/12600) [0.20%, 0.69%] |
| 50–75 | 0.09% (3/3330) [0.00%, 0.21%] | 0.42% (58/13769) [0.26%, 0.62%] |
| 75–100 | 0.10% (3/3066) [0.00%, 0.24%] | 0.08% (15/19020) [0.05%, 0.11%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 0.69% (71/10346) [0.29%, 1.20%] |

### `mobilenet-2x-4x6-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.10% (3/2896) [0.00%, 0.21%] | 0.10% (21/21287) [0.05%, 0.15%] |
| ceiling-2026-10-29 | 0.12% (5/4128) [0.02%, 0.25%] | 0.88% (182/20630) [0.72%, 1.07%] |
| ceiling-2026-10-29b | 0.06% (2/3199) [0.00%, 0.21%] | 0.09% (13/13818) [0.00%, 0.44%] |
| All | 0.10% (10/10223) [0.05%, 0.17%] | 0.39% (216/55735) [0.23%, 0.59%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.03% (3/8675) [0.00%, 0.09%] | – |
| end | 0.45% (7/1548) [0.20%, 0.81%] | 20.78% (32/154) [12.93%, 31.03%] |
| beside | – | 6.36% (7/110) [0.00%, 16.38%] |
| elsewhere | – | 0.32% (177/55471) [0.18%, 0.49%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.17% (4/2304) [0.04%, 0.33%] | 0.63% (80/12600) [0.33%, 1.07%] |
| 50–75 | 0.09% (3/3330) [0.00%, 0.31%] | 0.48% (66/13769) [0.25%, 0.75%] |
| 75–100 | 0.10% (3/3066) [0.00%, 0.24%] | 0.17% (33/19020) [0.08%, 0.29%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 0.36% (37/10346) [0.10%, 0.77%] |

### `mobilenet-2x-3x5-dpt16`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.14% (4/2896) [0.03%, 0.25%] | 0.56% (119/21287) [0.46%, 0.66%] |
| ceiling-2026-10-29 | 0.10% (4/4128) [0.02%, 0.19%] | 1.73% (357/20630) [1.37%, 2.10%] |
| ceiling-2026-10-29b | 0.06% (2/3199) [0.00%, 0.21%] | 0.26% (36/13818) [0.16%, 0.57%] |
| All | 0.10% (10/10223) [0.05%, 0.16%] | 0.92% (512/55735) [0.64%, 1.26%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.01% (1/8675) [0.00%, 0.04%] | – |
| end | 0.58% (9/1548) [0.29%, 1.01%] | 15.58% (24/154) [9.60%, 23.85%] |
| beside | – | 10.91% (12/110) [3.85%, 20.72%] |
| elsewhere | – | 0.86% (476/55471) [0.58%, 1.19%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.13% (3/2304) [0.00%, 0.25%] | 1.31% (165/12600) [0.69%, 2.20%] |
| 50–75 | 0.09% (3/3330) [0.00%, 0.27%] | 1.34% (184/13769) [0.97%, 1.76%] |
| 75–100 | 0.13% (4/3066) [0.03%, 0.29%] | 0.57% (109/19020) [0.38%, 0.82%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 0.52% (54/10346) [0.23%, 0.96%] |

### `mobilenet-2x-3x6-dpt13`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.14% (4/2896) [0.03%, 0.25%] | 0.12% (25/21287) [0.07%, 0.17%] |
| ceiling-2026-10-29 | 0.10% (4/4128) [0.00%, 0.18%] | 1.08% (223/20630) [0.87%, 1.32%] |
| ceiling-2026-10-29b | 0.06% (2/3199) [0.00%, 0.21%] | 0.12% (16/13818) [0.05%, 0.45%] |
| All | 0.10% (10/10223) [0.05%, 0.17%] | 0.47% (264/55735) [0.28%, 0.71%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.02% (2/8675) [0.00%, 0.06%] | – |
| end | 0.52% (8/1548) [0.25%, 0.88%] | 12.99% (20/154) [8.04%, 20.31%] |
| beside | – | 8.18% (9/110) [0.96%, 18.11%] |
| elsewhere | – | 0.42% (235/55471) [0.25%, 0.65%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.13% (3/2304) [0.00%, 0.25%] | 0.75% (94/12600) [0.37%, 1.28%] |
| 50–75 | 0.06% (2/3330) [0.00%, 0.20%] | 0.52% (72/13769) [0.31%, 0.79%] |
| 75–100 | 0.16% (5/3066) [0.03%, 0.34%] | 0.24% (46/19020) [0.11%, 0.43%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 0.50% (52/10346) [0.20%, 0.97%] |

### `mobilenet-2x-3x6-dpt10`

| Held out | False clear | False occupied |
|---|---|---|
| ceiling-2026-10-28 | 0.03% (1/2896) [0.00%, 0.11%] | 0.23% (49/21287) [0.18%, 0.28%] |
| ceiling-2026-10-29 | 0.19% (8/4128) [0.02%, 0.44%] | 2.67% (551/20630) [2.32%, 3.02%] |
| ceiling-2026-10-29b | 0.03% (1/3199) [0.00%, 0.21%] | 0.43% (60/13818) [0.37%, 0.73%] |
| All | 0.10% (10/10223) [0.02%, 0.21%] | 1.18% (660/55735) [0.77%, 1.72%] |

| Region | False clear | False occupied |
|---|---|---|
| inside | 0.06% (5/8675) [0.00%, 0.15%] | – |
| end | 0.32% (5/1548) [0.08%, 0.67%] | 30.52% (47/154) [19.90%, 43.81%] |
| beside | – | 14.55% (16/110) [6.60%, 24.71%] |
| elsewhere | – | 1.08% (597/55471) [0.67%, 1.54%] |

| From image center (G) | False clear | False occupied |
|---|---|---|
| 0–50 | 0.13% (3/2304) [0.00%, 0.29%] | 1.52% (191/12600) [0.91%, 2.33%] |
| 50–75 | 0.09% (3/3330) [0.00%, 0.31%] | 1.69% (233/13769) [1.04%, 2.51%] |
| 75–100 | 0.13% (4/3066) [0.00%, 0.33%] | 0.77% (146/19020) [0.50%, 1.13%] |
| 100 and more | 0.00% (0/1523) [0.00%, 0.00%] | 0.87% (90/10346) [0.43%, 1.47%] |

## Caveats

- The corpus is one layout and one set of stock. The results hold for this layout only.
- It has 28 placements. Images of one placement differ only in light, so the independent cases
  near train ends, where most false clears are, are too few to confirm a false clear of 0.1%.
- The 0.10% false clear is fitted: the threshold is set on the same held-out scores it is
  measured on.
- One training per setting, except the reference. Its two trainings give 0.25% and 0.23% false
  occupied at 0.1% false clear. One pair does not bound the training noise of the others; a
  difference of 0.1 points at 0.1% false clear, as between the three widths across, may be
  noise.
- Beside has 110 positions and clear near a train end 154, so their rates have wide intervals.
- Positions near a turnout are left out by a rule set for a patch 6 G long. The 5 G setting is
  scored on the same positions.
- The score on the 4K video archive waits on #2.
