# The speed table lives in control

Resolves [rails49/.github#90](https://github.com/rails49/.github/issues/90), as
changed by [#1533](https://github.com/rails49/control/issues/1533) and
[#1561](https://github.com/rails49/control/issues/1561). Overtakes the ruling of
[#206](https://github.com/rails49/control/issues/206) that calibration and
speed tables are a translator's.

#206 made every speed on the bus a fraction of the locomotive's maximum, and
left any table from a speed to a decoder setting to the translator. The
decoders did the momentum. Three things showed on the layout:

- The decoders' own momentum added more to a stop at the far sensor than the
  stop was meant to reach. With it switched off, a person driving got none: a
  start lurched and a stop was abrupt.
- A fraction meant a different speed on every locomotive. `caution` crawled on
  one and ran on another, and two locomotives in one train ran at the same
  fraction and different speeds.
- A train was stopped at once at the far sensor, so each sensor sat far enough
  in from the block's end to take whatever overrun came. Braking over a set
  distance needs a speed in mm/s that `layout` can compute with.

A speed curve can only be measured from the sensors, and a translator never
sees them.

## Decision

1. **A speed above `layout` is scale km/h.** The railroad's `clear` and
   `caution`, a grant's speed and a throttle's lever are in km/h.
   `wanted/traction` stays a signed fraction per address, so a translator's
   side does not change.
2. **`layout` turns km/h into each locomotive's fraction through that
   locomotive's speed curve.** There is one curve per decoder address, for both
   directions. The installation keeps it, and every railroad whose roster has a
   car at that address shares it.
3. **A speed curve is measured as the locomotive runs.** `layout` times a pass
   of a train with one locomotive through a block at one steady speed, between
   the first reports of the block's two sensors. Both reports come through the
   same detector, so its report delay cancels, and the block's length is the
   distance. The `curves` app keeps the passes and publishes each curve. There
   is no measuring run.
4. **A speed not yet measured is approached from below.** Above the highest
   speed measured the curve is assumed fast, so the locomotive runs slower than
   asked there and never faster. Each pass moves the measured part up.
5. **Momentum is `layout`'s.** It changes a train's speed gradually towards
   what its grant or its throttle asks, at rates its locomotives' models and
   cars give. A train's maximum speed is given the same way, and caps the speed
   of a grant. Every stop `layout` makes itself, bar the braking at the far
   sensor, is at once.
6. **At the far sensor a train brakes to rest over a stopping distance.** Each
   block end in the drawing gives its own, and a train brakes over the distance
   of the end it leaves by. An end that gives none stops the train at once. The
   layout owner places each sensor at least that distance, plus a margin for
   the report delay, in from where the block ends.
7. **The decoder's own momentum is off** (CV3 and CV4 at 0).

## What has run

The change has run on a layout box since 2026-12-02: a 2018 Mac mini with a USB
camera, on an N-scale layout. The locomotives' curves were measured in use.

A stop test on 2026-12-09 ran four locomotives at a stopping distance of 50 mm,
at 20, 30 and 50 km/h asked. No train ran faster than asked. At 50 km/h the
longest stop past the sensor's point was 59 mm for three locomotives and
105 mm for the fourth, which ran on about 0.5 s longer than the others at
every speed. The owner puts that down to its decoder's own momentum settings,
which are not yet set. The figures are in the closing comments of
[rails49/occupancy-service#133](https://github.com/rails49/occupancy-service/issues/133)
and [#132](https://github.com/rails49/occupancy-service/issues/132).

The spec's stop test before the change
([rails49/occupancy-service#124](https://github.com/rails49/occupancy-service/issues/124))
and its 30-run tests
([rails49/occupancy-service#127](https://github.com/rails49/occupancy-service/issues/127))
were closed without a run.

## Consequences

- A new locomotive needs nothing but driving. Until its passes reach a speed,
  it runs slower than asked there and its stops fall short of the sensor.
- A block's length is the distance between its two sensor points, and the
  curves depend on it being measured with care.
- A decoder whose own momentum is on runs on past where `layout` stops it, and
  that adds to every stop.
- A train's speed changes in a series of writes of `wanted/traction`, where
  the decoder used to change it from one.

## Considered

- **Speed tables in the translator, as #206 ruled.** The passes are timed from
  sensors a translator never sees, and the braking needs speeds in `layout`.
- **Momentum in the decoder.** It adds a time `layout` does not know to every
  stop, and it ramps down a `0.0` that `layout` writes for a stop at once.
- **One fixed momentum rate for every train**, as the spec first had it. Trains
  felt sluggish, and a switcher and an express started and slowed alike
  (#1561).
- **A measuring run for each locomotive.** It is work a person has to do before
  a locomotive can run. A first drive on a throttle at a few speeds measures it
  as well, and is a choice.
- **Above the highest pass, the line from 0 through it**, as the spec first had
  it. Most decoders' curves bend upwards, so a locomotive ran faster than asked
  there and overran its stopping distance by the same share (#1533).
- **A curve per direction**, as the spec first had it. A locomotive that runs
  one way round a loop measures one direction only, and where both were
  measured they agree closely (#1533).
- **Hold a new locomotive to `caution` until it is measured.** It then makes
  passes at `caution` only and may never get a second speed (#1533).
