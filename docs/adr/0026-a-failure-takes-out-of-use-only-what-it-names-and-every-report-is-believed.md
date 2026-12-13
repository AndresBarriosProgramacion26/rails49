# A failure takes out of use only what it names, and every report is believed

Resolves [#61](https://github.com/rails49/.github/issues/61). Supersedes no
ADR.

A model railroad fails often and briefly. A sensor reads occupied and clear
again when a person leans over the layout, a camera goes away, a point
reports the wrong way, a throttle goes silent. Control drained the whole
railroad on an unexplained reading
([control ADR-0078](https://github.com/rails49/control/blob/main/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)
rule 7), and its GOALS.md assumed the hardware perfect. On 2026-11-04 #61
settled what every program that runs while trains run does instead.
[OPERATING.md](../OPERATING.md) states it: the four kinds of failure, the
rules, and what each failure takes out of use. This ADR records the decision
behind that doc and why.

What has run:

- The programs have run under OPERATING.md in daily use on an N-scale layout
  since November 2026. The layout box is a 2018 Mac mini.
- [control#1154](https://github.com/rails49/control/issues/1154) ended the
  drain on an unexplained reading.
  [control#1157](https://github.com/rails49/control/issues/1157) stops and
  reports a train that does not arrive within its allowance.
  [control#1158](https://github.com/rails49/control/issues/1158) made
  control's GOALS.md apply the doc. All three are closed as completed.
- The four checks of
  [control#1155](https://github.com/rails49/control/issues/1155) on the
  physical layout were not run, by the owner's decision of 2026-12-07 and
  2026-12-09. The cases are tested in software. Every sensor reads `unknown`
  when the power is turned off, which the owner has seen many times. Sensors
  that read occupied and clear again when a person leans over the layout have
  caused no trouble in operation. No rate of intermittent sensor failures was
  measured.

## Decision

1. **A failure takes out of use only what it names, and the rest of the
   railroad runs.** A person is told while the failure holds. Only a failure
   that leaves nothing to run on takes everything out of use.
2. **Every report is believed.** The software guards against nothing it is
   not told. It accepts the consequences of what it cannot see: collisions,
   trains a failure strands, and deadlocks among the stranded trains.
3. **Silence is observable.** An input the railroad depends on that stops
   reporting is a failure, not its last report.
4. **A failure on the railroad does not change track power.** A person and
   the hardware's own trip change it. So do the drain when control's own
   picture breaks and the cut when the controller goes silent.
5. **Use resumes with no press when the failure clears. Its consequences wait
   for a person.** The software undoes none of them by itself.
6. **A person is never refused.** A throttle and a hand work on any block
   during any failure, and the software reports what it then sees.

OPERATING.md owns the rules, the four kinds of failure, the table of what is
out of use and the accepted limits.

## Consequences

- Collision safety holds only as far as the reports are true. A failure that
  nobody reports is not guarded.
- A failure can strand trains, and the trains it strands can block each
  other until a person acts.
- Repair is a person's job. The software's job is to take out of use what
  failed and to say so.
- A repository that applies OPERATING.md writes an ADR only for the decisions
  it makes in applying it, citing this one (ADR-0025 rule 8). The ADR
  control#1155 asks for, on what `unknown` and a silent sensor do, is one.
- No org ADR changes.

## Considered

- **The prototype's guarantee of safety.** A prototype railway is built so
  that a failure leaves it on the safe side: a signal that fails shows stop.
  That needs every failure to be seen. A model railroad's sensors, points and
  decoders do not report all of theirs, and on a railroad that fails often
  and briefly the safe side is a railroad that stands still.
- **A railroad that stops on any failure.** Control did this for an
  unexplained reading until control#1154. It stops every train for a failure
  that touches one, and a person presses to start the railroad again after
  each brief failure.
- **Plausibility checks and a second detector.** Either overrules a report
  with a guess: which reading is wrong, or which train a reading belongs to.
  [Control ADR-0050](https://github.com/rails49/control/blob/main/docs/adr/0050-broken-hardware-is-reported-never-worked-around.md)
  forbids a stand-in for the answer a device gave.
- **Retries.** A retry hides a failure until it clears or comes back later.
  Control ADR-0050 rules out the queue that does the same.
- **Use resumed by a press.** Each brief failure would call a person to a UI
  with nothing to repair.
