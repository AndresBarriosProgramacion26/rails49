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
