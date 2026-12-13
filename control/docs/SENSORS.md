# Sensors

How a layout owner with detectors of their own on the track, wired to hardware
of their own, gets the readings to `control`. A script of the owner's reads the
hardware and publishes each reading on the bus. The contract it meets is
[`tc49/layout/sensor` in BUS.md](../../bus/docs/BUS.md#event-inventory), which says what a
report carries and what a publisher owes. No script is kept in any repository.

## The broker

Native MQTT at the box's LAN address, port 1883, with no authentication
([DEPLOY.md](DEPLOY.md), [deploy/mosquitto.conf](../deploy/mosquitto.conf)).

## A report

One report, from a shell:

```sh
mosquitto_pub -h box -p 1883 -t tc49/layout/sensor \
  -m '{"addr": "yard_w.B", "occupancy": "occupied"}'
```

`occupancy` is `occupied`, `clear` or `unknown`. A script sends reports like
this one as often as [BUS.md](../../bus/docs/BUS.md) asks, changed or not.

## Naming

`addr` is `<block>.<end>`: the block's name on the drawing, and `A` or `B` for
the end. Mapping the hardware's own ids to block ends is the script's job, for
example a table in the script. It needs neither the drawing's `sensors` field
([Hardware ids](store/DRAWING.md#hardware-ids),
[ADR-0063](adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md))
nor `tc49/layout/state/railroad`.

Loading another railroad can change which block ends exist
([ADR-0060](adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
The owner then edits the table, or the script keeps one table per railroad
and picks it by the name on `tc49/layout/state/railroad`. A report for a block end not on
the drawing still gets a settled row, but is never listed on
`tc49/layout/state/unknown_sensors`. A misspelled `addr` is seen from the other
side: the block end it was meant for stays listed, with the reason
`no report since start`.

## One publisher per block end

Each block end gets its reports from one source
([BUS.md](../../bus/docs/BUS.md#event-inventory)). A railroad may mix sources across block
ends, for example a camera in the open and the owner's detectors in a tunnel.

The camera's publisher is [occupancy-service](../../occupancy/service/),
with its [`control` profile](../../occupancy/service/README.md#the-shipped-profiles).
Its archive is the file that places the sensors in the camera's picture. The
service reports each of them under the id the archive gives it. The block ends a
script reports get no sensor in the archive.

## Which detectors fit

[BUS.md](../../bus/docs/BUS.md) asks three things of a script. It reports each change as soon as it
sees it, with no filter in time: it holds no level and waits out no flicker.
From the moment a train's head reaches the point a sensor watches until its
tail has left it, no `clear` lasts as long as the clear hold. It sends
`unknown` when it cannot say. How late a report is, and how much that varies,
are figures of the hardware, which the owner reads off its spec sheet; the
contract sets no number.

`control` does the filtering, each by what a reading would cause, with two
durations:

- The **confirm time**: an `occupied` or `unknown` must stand this long before
  `control` ends a move, disputes a block or lists the sensor. An `occupied`
  shorter than it only slows or stops a train.
- The **clear hold**: a `clear` must stand this long before `control` acts on
  it, releasing track or giving a stopped train its speed back.

Slowing or stopping a train waits for neither. Both are set in the Sensors
section of the Settings dialog ([EDITOR.md](ui/EDITOR.md)), 0.3 s and 1 s
unless changed. A `clear` that lasts the clear hold under a train is taken for
its tail ([layout/README.md](layout/README.md#sensors),
[rails49/.github#88](https://github.com/rails49/.github/issues/88)).

How common detectors meet these rules:

- Current detection fits when every car has resistor wheelsets. A car without
  them is not seen: it reads `clear` while it passes, and is taken for the
  train's tail once that lasts the clear hold.
- A reed switch fires only while its magnet passes, and reads `clear` for the
  rest of the train. It does not fit.
- An IR beam-break drops out in the gap between two cars. That `clear` is
  `control`'s to ignore while it is shorter than the clear hold, and the script
  reports it as it sees it. A detector whose `clear` between cars can outlast
  the clear hold, on a slow train for example, does not fit, or its owner
  raises the clear hold.

## Where a sensor sits

A train stopped at a sensor rests past it, by what it runs during the
sensor's report delay and, where `layout` drives it, during the confirm time
before its arrival, at creep speed in a far stop
([layout/README.md](layout/README.md#the-traction-write)). So each
sensor sits at least that far in from where the block ends, and the block's
length is measured between its two sensor points.

## `unknown`

Send `unknown` when the script cannot say what a sensor reads: the hardware
does not answer, or the script has not read it yet. Once `unknown` has stood
for the confirm time, the sensor is listed on `state/unknown_sensors` and the
dispatcher grants nothing into, out of or through its block.

`reason` goes with `unknown` only. It is free text for a person: the page shows
it and nothing acts on what it says. Say what is wrong, such as
`no answer from the sensor board`.

A script that stops sending has its sensors listed once the sensor silence
runs out, with the reason `no report for <n> s`. The silence is set in the
Settings dialog ([EDITOR.md](ui/EDITOR.md)). Sending `unknown` for every
sensor before a clean stop lists them after the confirm time instead, with
the script's `reason`.

## The other direction

A program other than `control` that reads the camera's readings is described
in occupancy-service's
[Other programs](../../occupancy/service/README.md#other-programs).
