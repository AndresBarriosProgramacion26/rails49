# A sensor not reporting takes its block out of use, and drains nothing

Applies
[rails49/.github ADR-0026](https://github.com/rails49/.github/blob/main/docs/adr/0026-a-failure-takes-out-of-use-only-what-it-names-and-every-report-is-believed.md)
to sensors. Resolves [#1155](https://github.com/rails49/control/issues/1155),
for the design settled in [#1145](https://github.com/rails49/control/issues/1145).
Supersedes no ADR.

[#288](https://github.com/rails49/control/issues/288) read `unknown` as no
information about a block end. `layout` kept the level it last had, logged the
reason, and nothing else followed. Nothing timed a sensor, and one never heard
read as not occupied, so a stale `clear` stood (#1145). #1145 first meant to
drain the railroad when a sensor could not be seen, and have a person restart
the run. The design of 2026-11-04 replaced that, and #1147 to #1154 built it.
[#1169](https://github.com/rails49/control/issues/1169) changed which unknown
sensors stop a train, and
[#1173](https://github.com/rails49/control/issues/1173) removed the block
events the first issues were written in.

What has run:

- The behaviour has been in daily use on an N-scale layout since November
  2026.
- By the owner's decision of 2026-12-07 and 2026-12-09, the four checks of
  #1155 are not run on the layout. Check 3 had passed before, on
  2026-12-02/03: after a restart of `layout`, every sensor read `unknown`
  until reports arrived. The cases are tested in software. Every sensor reads
  `unknown` when the power is turned off, which the owner has seen many times.
  Sensors that read occupied and clear again when a person leans over the
  layout have caused no trouble in operation.
- Not measured: how far a train travels before it stops when its sensors go
  `unknown`, how often sensors fail intermittently, and whether the report
  interval and the silence limit in [BUS.md](../BUS.md) are right. The silence
  limit is a setting with a default. No measurement on a layout stands behind
  either value.

## Decision

1. **A sensor never heard since `layout` started, one silent for the silence
   limit, and one reporting `unknown` are one state: unknown.**
   `tc49/layout/state/unknown_sensors` lists it, with whether it has reported
   since the start. Reports are not retained, so after a restart every sensor
   is unknown until it reports.
2. **`unknown` is no level, and it is a failure.** `layout` writes no settled
   row for it and the level held stands, so the lock table, which follows the
   settled rows, does not move. This replaces #288's reading, under which
   `unknown` changed nothing.
3. **A block is out of use while either of its sensors is unknown.** The
   dispatcher grants nothing into it, out of it or through it. A request that
   needs it waits and is not rejected. A train on a committed route through it
   waits at its signal and keeps its route
   ([ADR-0002](0002-fixed-route-per-request.md)). A placement on it is
   accepted. When the sensor reports, the list changing sweeps and the block is
   back in use with no press.
4. **The train `layout` drives into a block stops when both of the block's
   sensors are unknown**, since nothing there would end its move. With one
   unknown, the other ends it (#1169). The train carries on by itself when one
   returns, in `automatic` with the power on or draining. A train a throttle
   holds is never stopped for this
   ([ADR-0081](0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)).
   A train stopped this way does not count on `state/moving`, so a person's off
   press can finish its drain.
5. **No sensor changes track power.** `on` is accepted with every sensor
   unknown.
6. **`safe()` judges the trains that can still finish.** When some active train
   cannot finish, the largest set that can is judged, with the rest frozen where
   they stand and holding what they hold. A grant is checked against that set
   with the train asking added. A train standing in a block out of use is
   frozen. Only the trains that cannot finish wait.

## Consequences

- After a failure, deadlock freedom holds over the trains that can still
  finish. The others may stand in a circular wait of their own until a sensor
  returns or a person moves a train
  ([SAFETY.md](../dispatcher/SAFETY.md), *Why it is deadlock-free*).
- With no failure, `safe()` over all active trains answers first, and a run
  costs what it did (#1150).
- A sensor that never returns keeps its block out of use. There is no way to
  retire a detector: `control` does not know who reports a sensor (#1145).
- With no sensors wired, every block is out of use. Such a railroad runs with
  `without_sensors` ([#1314](https://github.com/rails49/control/issues/1314)).

## Considered

- **Drain the railroad when a sensor cannot be seen, and a person restarts the
  run.** #1145's first direction. Replaced on 2026-11-04: model railroads fail
  intermittently, and one failure does not stop the railroad. A drain is no
  longer what keeps trains apart. A block out of use is an obstacle to
  `safe()` (#1152), as a block reading occupied with no train is
  ([ADR-0077](0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)),
  which #1154 gave as the reason
  [ADR-0048](0048-an-unexplained-reading-holds-the-run.md)'s drain could go.
- **Count `unknown` as occupied.** It moves the lock table on a reading no
  detector made: #1145 found it would vacate a block that still held a train's
  tail.
- **Tell one unknown sensor from a lost detector.** #1145 dropped the detector
  row of #1146, and with it the difference: `control` does not care who
  reports a sensor.
- **Stop the train when either sensor is unknown.** With one sensor reporting,
  the move still ends there (#1169), so the stop would hold a train that can
  arrive.
- **`safe()` over every active train.** One train whose route crosses an
  obstacle makes it false for every grant to every train, so one stuck train
  stops the railroad (#1150). That already happened for a block stuck reading
  occupied.
- **Reroute a train whose committed route crosses a block out of use.** A
  request keeps its route (ADR-0002). A person can cancel it.
