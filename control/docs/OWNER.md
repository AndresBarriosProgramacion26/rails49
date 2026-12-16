# Owner's guide

What the owner of a layout does that takes more than one view. Each view's
page says what its controls do. This page gives the order.

## Decoder setup

control changes a train's speed gradually itself, and turns a speed in km/h
into a fraction through the locomotive's speed curve (GLOSSARY.md,
**Momentum**, **Speed curve**). A decoder with momentum, a curve or a switched
mode of its own works against both. Decoder setup writes the CVs that switch
those off, and brings the decoder's top speed to 120% of the locomotive's
maximum speed, rounded up to a multiple of 5 km/h, so the decoder's whole
range is used below it and a throttle can run the locomotive that fast
(GLOSSARY.md, **Decoder setup**, **Maximum speed**).

Setup is a choice. A locomotive whose decoder was never set up runs as it did.

### Before a decoder is set up

- The locomotive's maximum speed is entered, in its model or on its car
  ([the stock view](ui/STOCK.md#the-decoder-section)).
- Each function key that changes how the decoder drives is marked "Off", in
  the model, or on the car where this decoder's mapping differs from the
  maker's. control keeps such a key off and no throttle shows it. The makers'
  defaults:

  | Decoder | Keys to mark "Off" |
  |---|---|
  | Döhler & Haass DH05C | F4 shunting, F9 deceleration off |
  | Lenz Silver+ mini | F3 shunting, F4 delay off |
  | ESU LokPilot 5 family | F3 shunting, F4 delay off |
  | Kato EM13 | F6 switching speed |

- For the first press the locomotive stands on the programming track, and
  nothing else does.

### The first press

On the locomotive's car in the stock view, "Set up decoder", under Setup in
its Decoder section. control reads the address off the decoder and refuses
where it is not the car's. It recognises the decoder's make from what it
reads; where it cannot, choose the make under "Make", beside the button, and
press again. It writes the
CVs that give straight-through running, and sets the top speed to the
decoder's highest. It reads no CV back after a write: on the programming
track whatever serves the request verifies each write, and its answer carries
the value written (bus's [BUS.md](../../bus/docs/BUS.md),
`tc49/layout/cv_answered`). The decoder's
measurements start again.

### Later presses

Run the locomotive in ordinary use until Top speed shows an estimated top
speed. Then "Adjust top speed", with power on and the locomotive standing
anywhere on the railroad. control computes the top-speed CV from the speed
curve. Under the button and its hint, the line "Adjustment on the main:
done" appears, and the
line under it says the change, such as "CV 5 from 255 to 84". The
measurements are rescaled, so the locomotive runs at about the right speeds
straight away.

A decoder is judged only by the passes made since its top speed was last
written. So after a press that writes the top-speed CV the line under the
numbers reads "No pass since the top speed was last written. Run the
locomotive." until the locomotive has run again. A press that ends "CV 5
stays at 255" writes nothing and leaves that line as it was, and so does a
press that failed. The numbers say how many passes there are since then, and
"Adjust top speed" is disabled, "Run the locomotive first.", until there is
one. A
first estimate from slow passes is rough. Press again after more passes. The
line under the numbers reads "Within 75 to 99 km/h." for a locomotive with a
maximum speed of 75 km/h once the estimated top speed is in that band: from
the maximum speed to 10% above the speed the press aims for. A locomotive whose motor cannot
reach its maximum speed stays at the decoder's highest setting, and the line
says nothing was changed.

### Checking a decoder

"Set up again" runs the first press again, for a decoder that was changed
with another tool.

The CV part of the Decoder section reads a single CV by number on the
programming track.

## A run that looked wrong

When a train's speed changed abruptly, the recorder's file says what came
before. The recorder runs on a box with the `steel` profile and appends every
message on the bus to `bus.jsonl` in its volume
([DEPLOY.md](DEPLOY.md#the-layout-server)). Copy the file out of the
recorder to the box, then from the box to your machine, and list the jumps
in it from a checkout of control:

```
ssh box docker cp tc49-recorder-1:/var/lib/tc49/bus.jsonl bus.jsonl
scp box:bus.jsonl .
uv run python -m tc49.recorder.jumps bus.jsonl
```

A jump is a change of a train's speed on `tc49/layout/state/speeds`, from one
row to the next, by more than one step of 0.1 s at the rates that row gives,
and 0.1 km/h for the rounding. A fall is judged by the higher of the row's
deceleration and the coasting rate ([GLOSSARY.md](../GLOSSARY.md), **Coasting
rate**). A stop to 0 from creep speed or less is no
jump. Consecutive jumps of one train are listed as one: a row where its
speed stays the same does not part them, and a change within its rates
does. For each the command prints the time of the first, the train, the
speed before the run and the speed after it, and how many steps it took,
then the messages of the 2 s before the first that bear on the train, each
at its time in seconds before it: sensor reports that changed and aspects
that changed in the blocks it holds, its moves, throttle frames and timed
passes, and every curve row. `--before` sets the seconds. A file with no
jump prints `no jump`. `--help` says the same. A jump as a train starts:

```
2026-12-16T10:00:01.400+00:00  express  0.0 to 30.0 km/h in 1 step, a step at most 2.0
     -0.900  tc49/layout/sensor {"addr":"a.B","occupancy":"occupied"}
     -0.200  tc49/dispatch/state/aspects {"a.B":"clear","b.B":"clear"}
     -0.100  tc49/layout/move {"train":"express","connection":"ab","transit":"1","into":"b","last":true}
```

Three steps in a row, each faster than the train's deceleration, after its
far signal went to `stop`:

```
2026-12-16T10:00:05.400+00:00  express  40.0 to 26.5 km/h in 3 steps, a step at most 2.0
     -0.100  tc49/dispatch/state/aspects {"b.B":"stop"}
```

Past 50 MB the recorder drops the oldest lines, so copy the file soon after
the run.
