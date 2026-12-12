# `control` filters by what a reading would cause

*Decision 2's far sensor clause superseded in part by [#1687](https://github.com/rails49/control/issues/1687): the far sensor's first `occupied` report does not brake a train `layout` drives. That train is written `0.0` once the `occupied` has stood for the confirm time, at the arrival ([layout/README.md](../layout/README.md#arrival)). A train a throttle holds is stopped on the first report.*

Resolves [rails49/.github#88](https://github.com/rails49/.github/issues/88).

Two filters in time stood between a sensor and the track. occupancy-service
held each `clear` for 1 s before it published it. `layout` then waited a
settling time of 0.3 s before it acted on any new level, `occupied` or `clear`
([#288](https://github.com/rails49/control/issues/288)). Every action waited
for it: the stop at the far sensor, the arrival, a release and a dispute.

- The 0.3 s was a guess for an older detector that read 2 to 8 times a second.
  Nobody measured it.
- A train stopping at its far sensor ran on for the whole of it, about 16 mm at
  30 scale km/h in N.
- It was `control`'s only guard against a false `occupied`. A hand over the
  layout lasts longer than 0.3 s, so the guard did not stop the case it was
  there for.

A reading that turns out false costs different things, depending on what was
done with it. A train slowed or stopped for it stands for a while and runs on.
A move ended, a block disputed or track released for it changes the lock table,
and track released under a train is not given back by the next reading. A stop
that waits costs millimetres past the sensor on every stop.

## Decision

1. **A publisher of `tc49/layout/sensor` reports each change as soon as it sees
   it, with no filter in time.** occupancy-service's clear hold is deleted
   ([rails49/occupancy-service#116](https://github.com/rails49/occupancy-service/issues/116)).
   The contract states what a train's pass must look like instead: from the
   head reaching the point a sensor watches until the tail has left it, no
   `clear` lasts as long as the clear hold.
2. **`control` decides how long a reading must stand, by what acting on it
   would cause.** Two installation settings set the times: the **confirm time**
   and the **clear hold**.
   - An action that slows or stops a train acts on the first report. The far
     sensor's first `occupied` report brakes the train of an outstanding move,
     whether `layout` drives it or a throttle holds it. The entry sensor's first
     `occupied` report lowers a train to `caution` where the drop applies.
   - Ending a move, disputing a block and listing a sensor as `unknown` wait
     until the reading has stood for the confirm time.
   - An action on `clear` waits until the `clear` has stood for the clear hold:
     releasing track, and giving a train braked for its far sensor its speed
     back where the `occupied` did not stand.
3. **What a first report did is undone only by a `clear` that stands.** A
   lowered speed is not given back. A train `layout` drives gets its speed back
   once the far sensor's `clear` has stood for the clear hold. A train a
   throttle holds gets nothing back, and stands until its throttle sends `0`.
4. **A first report counts only in the order the train reaches the move's
   sensors** ([#1492](https://github.com/rails49/control/issues/1492)). A report
   out of that order slows or stops nothing.
5. **The settling time is deleted.** `state/settled/sensor` keeps its name and
   its meaning, a level that has stood, and the dispatcher reads it as before.
6. **No millimetre or millisecond target goes in code, a contract or an ADR.**
   How late a report is, and how much that varies, are figures of the
   publisher's hardware. A layout owner reads them off its spec sheet and turns
   them into millimetres at their own scale and speeds.

## What has run

The change has run on a layout box since 2026-12-02: a 2018 Mac mini with a USB
camera, on an N-scale layout, with a confirm time of 0.3 s and a clear hold of
1 s. No measurement stands behind either value. False `occupied` on empty track
([rails49/occupancy-service#126](https://github.com/rails49/occupancy-service/issues/126))
and false `clear` under a moving train
([rails49/occupancy-service#18](https://github.com/rails49/occupancy-service/issues/18))
were closed without a run.

A stop test on 2026-12-09 measured 26 stops of four locomotives, each braked
from the far sensor's first `occupied` report. The results are in the closing
comments of
[rails49/occupancy-service#133](https://github.com/rails49/occupancy-service/issues/133)
and [#132](https://github.com/rails49/occupancy-service/issues/132).

## Consequences

- An `occupied` shorter than the confirm time only slows or stops a train. It
  ends no move, disputes no block and releases nothing.
- A hand over the far sensor of the block a train's head is in stops that
  train. The train runs on once the sensor has read `clear` for the clear hold,
  and nobody places it again. A hand that stays for the confirm time ends the
  move where the train stands, a case GOALS.md lists as unguarded.
- A short train whose tail clears its entry sensor before the confirm time keeps
  the lowered speed.
- `layout` acts on a first report and the dispatcher on a level that has stood,
  so the two can read one sensor differently. GOALS.md lists where that leaves a
  case unguarded.
- A layout owner who writes a sensor script filters nothing in time. The
  script owes the contract's rule on `clear`, which `control` does not check.

## Considered

- **A filter in the publisher.** A publisher does not know what a reading would
  cause, so it holds every reading for the case that costs most, and each
  publisher a layout owner writes has to hold it the same way.
- **One settling time for every reading, as before.** Every stop waits for it.
  To keep a hand out it would have to outlast a hand, and every stop would grow
  by that much.
- **Give the lowered speed back when the entry reading does not stand.** A
  short train whose tail clears the entry sensor early would be sent on at full
  speed with only a stopping distance left.
- **Give a stopped train its speed back on the first `clear`.** A reading that
  comes and goes as the head arrives would start the train again over the
  sensor.
- **Stop a train a throttle holds only at the arrival.** The person's train
  would run on for the confirm time past the sensor.
- **A target in millimetres or milliseconds in code.** It holds for one
  camera, one computer and one scale, and the next setup breaks it.
