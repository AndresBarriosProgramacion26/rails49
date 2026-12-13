# Dispatch

The dispatcher accepts requests from the scheduler — as events on the bus
([SYSTEM.md](../SYSTEM.md#dispatcher)) — and tries to satisfy them in
the shortest time possible. It is **online** — it commits to decisions without
knowing future requests — and is the research core of this project: deadlock
avoidance at high throughput. Terminology follows [GLOSSARY.md](../../GLOSSARY.md).

## Semantics

- **Three endings** — a request ends by arrival, by rejection before
  admission, or by cancellation: a person ending it outright, or a person
  saying where the train actually is and the placement retiring it under them
  ([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
- **Admission** — a request is rejected if no arrival end survives: none
  is a block the train fits, none is an end any route can enter through, or
  none is reachable from the origin — settled where the request arrives, or,
  where an earlier one of the same train is still pending, at the first launch
  attempt. A request stating a departure block its train is not standing in
  is rejected too, as is a payload the dispatcher cannot read as a request at
  all. While the railroad runs by its sensors, a request for a train listed in
  `crossing` with no request of its own is rejected `crossing`, until a
  placement or a removal ends the entry
  ([#1326](https://github.com/rails49/control/issues/1326)). All other
  requests are accepted and queued.
- **Fixed routes** — a route is chosen when the train starts moving and never
  changed; only its locks are incremental
  ([ADR-0002](../adr/0002-fixed-route-per-request.md)).
- **No reversal** — routes are strict pass-throughs; terminal blocks occur
  only as endpoints ([ADR-0001](../adr/0001-no-reversal-within-a-route.md)).
- **Simple paths** — no block or transit occurs twice in a route. So a
  reversing loop turns a train over two requests, not one: the loop needs no
  reversal, but the second leg would revisit the loop's own blocks
  ([LAYOUT.md](../store/LAYOUT.md#reading-a-layout)).
- **Event-driven** — the dispatcher reacts to bus events and never reads a
  clock — it never learns what time it is
  ([BUS.md](../../../bus/docs/BUS.md#time)) — so a simulator and a physical layout drive
  it the same way.
- **Signalled** — how far the dispatcher has locked ahead of a train is what
  the signal it faces shows. The aspect is published on the grant and on a
  last-value topic carrying every signalled end, and `layout` reads the far
  signal's aspect there, with the block's speeds, for how fast a train runs
  ([#1659](https://github.com/rails49/control/issues/1659)). A signal is at `stop` unless a block
  beyond it is locked, which follows from the locks rather than being a rule
  of its own
  ([ADR-0025](../adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)).

### Aspects

A signal shows one of three aspects, read off how far beyond its block the
dispatcher has locked for the train that will reach it; the table is in
[GOALS.md](../GOALS.md#dispatching) (ADR-0025). Every exit along a train's
locked blocks is lit, from the block the train is recorded in to the last it
holds, and a passed signal goes to `stop` once the nose is in the block
beyond, since the tail leaves a block only after that
([#1492](https://github.com/rails49/control/issues/1492),
[ADR-0093](../adr/0093-every-signal-along-a-trains-locked-blocks-shows-its-aspect-and-a-passed-signal-shows-stop.md)). Each aspect answers to an SBB
one: `stop` to Halt, `caution` to Warnung (proceed, the next signal shows
stop), `clear` to Fahrt. The panel draws them as system N and the throttle as
system L
([ADR-0094](../adr/0094-caution-is-warnung-the-panel-draws-system-n-and-the-throttle-system-l.md)).
A signal over a move into or out of a block out of use shows `stop`, and depth
counts only up to the first such block ([#1152](https://github.com/rails49/control/issues/1152)).
A disputed block counts the same way, since no train is sent into it, nor out
of it by a train that occupies it ([#1164](https://github.com/rails49/control/issues/1164),
[#1496](https://github.com/rails49/control/issues/1496)).
Depth counts only through transits on `tc49/layout/state/set`, the transits
whose points are set, so the exit of a block whose transit ahead is locked
and not yet set shows `stop`. A transit taken off that row drops its end back
to `stop` ([#1425](https://github.com/rails49/control/issues/1425)).
Every end along the route of a train refused its next move shows `stop`, since
that train is not sent on, and its signals return in the sweep that grants it
([#1160](https://github.com/rails49/control/issues/1160)). A grant reads the same
depth, so a train with a disputed block two ahead is granted at `caution`.

A move is granted only over a transit on `state/set`. A train whose next
transit is locked and not yet set waits for it with no `grant_refused`, and
the row that lists the transit sweeps (ADR-0047). Where the grant would lock
the transit newly, as when the increment ahead was refused at the previous
grant, it locks the transit and its block alone, which sends their `align`,
and the move and the increment ahead follow the row that lists it. A launch
locks its first increment the same way, and its first move follows in the
same sweep only where the transit is already set. So the grant's aspect is
always the one `state/aspects` shows at the end the train leaves by.

### Out of use

A block is **out of use** while either of its sensors is on
`tc49/layout/state/unknown_sensors`: the dispatcher treats it as if it did not
exist, and the rest of the railroad runs ([#1152](https://github.com/rails49/control/issues/1152)). No row means none.
This section covers the sensor cause; [GLOSSARY.md](../../GLOSSARY.md)'s
**Out of use** lists every cause.

- **Nothing in.** `State.obstacle` answers `held` for it, as for a block with a
  sensor reading occupied, whoever asks. The holder is `""` whoever holds its
  lock: what stops the train is a sensor, and a train standing there cannot
  move either ([#1254](https://github.com/rails49/control/issues/1254)). There is
  no refusal reason of its own.
- **Nothing out.** A train standing in one is refused `held`, naming that block
  and holder `""`, at a launch and at each grant.
- **No route through.** The route chooser leaves such routes out (*Route
  selection*).
- **A committed route stays.** A train whose route crosses the block is not
  rerouted ([ADR-0002](../adr/0002-fixed-route-per-request.md)). It waits at its
  signal with its route and its locks, and a person can cancel its request.
- **Placing does not ask.** A placement on a block out of use is accepted.

The list changing runs a sweep, so a sensor returning routes at once with no
press.

### Without sensors

While `tc49/layout/state/settings` says `without_sensors: true`, the dispatcher
ignores sensor readings, locks a request's whole route at its launch and grants
no move: a person drives the train with a throttle and says where it is
([#1314](https://github.com/rails49/control/issues/1314)). The value is `false`
until a row is heard, and a row whose field does not read leaves it held. A row
that changes it sweeps.

- **Readings are ignored.** No block is out of use, none is disputed and none
  reads occupied, so a launch is refused only on locks and transit conflicts.
  `state/disputed` reads `{"blocks": []}`. Each reading and the list of sensors
  not reporting are still recorded, for when the setting goes off.
- **Residue goes.** The value turning `true` releases every train's residue, one
  `lock_released` per train, and a removal keeps none: no reading will open it.
- **Nothing is moving.** `state/moving` reads `false`, so a drain ends at once.
- **A launch takes the whole route.** Admission, the request list, route choice,
  the fit check and `short_blocks` are as above. A waiting request is launched by
  the full-route rule, whatever strategy the dispatcher was built with, and
  `safe()` is not asked. A route that cannot be taken is refused `held` or
  `transit_conflict` naming the holder.
- **What a launch publishes:** `route_chosen`; one `lock_granted` for the route
  beyond the origin in crossing order; one `tc49/layout/align` per transit of
  the route, naming it, in route order. A transit that conflicts with an earlier
  transit of the route gets none: the route is held until the run ends, so its
  points stay as the earlier transit needs them. No `move_granted`.
- **While the run is under way** the train is recorded in its origin block and
  is not crossing. Its `occupied` list is what it held before off the route,
  then the whole route, origin first, since it may be anywhere on it. It is
  offered no move. The signals along the route show by the locks (*Aspects*)
  until the run ends: each exit shows `stop` until the transit past it is on
  `state/set`, whatever the transit before it, so one whose `align` is never
  sent stays at `stop` ([#1425](https://github.com/rails49/control/issues/1425)).
- **"Arrived"** (`tc49/dispatch/arrival_wanted`, naming the request) is a
  person saying the train is in its destination block
  ([#1320](https://github.com/rails49/control/issues/1320)). It is accepted at
  any power for a request under way. Everything the train holds but the route's
  last block is released in one `lock_released`, the request completes
  (`request_completed`), and `train_placed` names the train and that block,
  which its `occupied` list then holds alone. A request chained after it departs
  from there at the sweep that follows, by the end opposite the one the route
  came in by, or a terminal block's connected end, as after any arrival. An
  id the dispatcher does not hold, a request still waiting, and any request
  while the setting is off are dropped.
- **A cancel** ends the run at once: the train occupies its origin alone, the
  rest is released in one `lock_released`, and the request is cancelled
  `revoked`. Nothing is asked of `layout`. A request chained after it ends or
  follows as for any cancel, departing by the end the route left by.
- **A placement** cancels the request `displaced` and stands the train in the
  block named, as everywhere. One on the origin is refused `not_free`: cancel is
  the gesture for a train that has not left.
- **A removal** releases everything the train held.
- **A hand throw** on a transit of the route is dropped, as on any locked route.

**Changing the setting.** A row that changes the value the dispatcher holds,
either way, ends every request before the sweep, and the sweep after it runs
under the new value alone
([#1321](https://github.com/rails49/control/issues/1321)):

- Each request, started or waiting, is cancelled `revoked`, in list order, and
  ends with no onward end: a request submitted `after` one of them later is
  cancelled `revoked` too.
- No move is followed any more, and nothing is asked of `layout`: no
  `withdraw_wanted`.
- Each train keeps the blocks and transits on its `occupied` list, its standing
  block, and its place in `crossing` where it has one, as after a restart. What
  it held ahead is released, one `lock_released` per train. The track it keeps
  is released by its next run or by a placement. A run without sensors takes
  the train out of `crossing` as it starts, and the track stays on its
  `occupied` list until the run ends.
- Turning `false`, the readings and the sensors not reporting recorded while it
  was `true` are back in use at the sweep: the blocks out of use are worked out
  from them, and `state/disputed` lists each reading judged unexplained as it
  came and each block that reads `occupied` where no train occupies it and no
  move enters it ([GOALS.md](../GOALS.md#what-the-app-is-assumed-to-be-told)). A train left crossing counts as moving, as a
  crossing with no move behind it does, until it is placed or removed, and a
  request for it is rejected `crossing` until then.
- A row that says the value already held ends nothing.

### Requests

A request is `(train, departure end, arrival ends)`. The
train is
named explicitly — its origin block follows from where it stands — and the
departure end fixes the first transit. The **arrival ends** are a set, and any
one of them satisfies the request; the dispatcher commits to one when it
chooses the route ([ADR-0007](../adr/0007-requests-name-a-set-of-arrival-ends.md)).

Both ends name the end the train **crosses**: `station_c_1.B` as a departure
means it leaves through `B`, and `station_a_2.A` as an arrival means it enters
through `A` and comes to rest with its nose toward `B`. The arrival end
is therefore the end of the route's final transit, and constraining it is how a
scheduler says which way round the train must finish — a fact the reversing
loop makes real, since turning a train costs a second request rather than being
free.

Naming both ends of one block says "either way round" and is exactly the
looser request this model had before. Naming ends on several blocks says the
thing a station actually offers: more than one track will take this train.

**Admission is decided in two stages**, because the two halves of the old rule
need different information:

- At admission — on receipt of the request event — arrival ends are pruned if
  the block cannot fit the train, or if the end appears in no connection — a
  terminal block's dead end, which no route can ever enter through. Both are
  facts about the layout and the train, so both are decidable the moment the
  request arrives. A stated departure block is checked here too, against where
  the train actually stands: every feasibility check is the dispatcher's,
  whatever the scheduler happens to know
  ([ADR-0028](../adr/0028-the-scheduler-knows-where-trains-stand.md)).
  A disagreement rejects the request with reason `wrong_origin` rather than
  raising, since the submitter may be a stale browser
  ([ADR-0021](../adr/0021-a-bad-request-is-answered-not-raised.md)). A request
  naming no block, as a chained one does, can state no disagreement.
  The stated block is no longer a routing input — what the train leaves by is
  settled below — so this check now does one thing only: it is a **staleness
  assertion**, catching a panel that composed against an out-of-date position.
  This stage is also where the payload is **read**, rather than trusted:
  anything at all can be published on the inbound topic and after the relay
  is deleted nothing stands in front of the dispatcher, so a train the
  session does not have is answered `unknown_train`, a departure or arrival
  block the layout does not have `unknown_block`, and a payload carrying a
  readable id that is otherwise not a request `malformed`. One with no
  readable id is dropped — every rejection is addressed by id, and the frame
  is a line in the trace by virtue of having been published
  ([ADR-0034](../adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).
- Arrival ends not reachable from the origin are pruned wherever the origin
  is known, which is everywhere except behind a request of the same train
  that is **still pending**. Behind an **active** route the origin is known:
  a route is fixed once chosen
  ([ADR-0002](../adr/0002-fixed-route-per-request.md)), so the block it
  arrives at and the end it leaves the train facing are both settled and a
  drag on a moving train is answered as it is asked. Reachability is a pure
  function of layout, origin, departure end, arrival ends, train length and
  the railroad's `short_blocks`: route selection prunes only on fit, which
  that setting lifts, and on the simple-path rule, congestion enters solely
  as a sort key and `k` only caps the list. The setting is the one input
  that changes at run time: a person who turns it off between admission and
  the launch can leave an admitted request with no route, and the launch
  attempt rejects it `unreachable`. **Otherwise reachability waits for the
  launch attempt only when a predecessor is still pending** — so
  `request_rejected` can also be published at the first launch attempt, and
  rejection is not purely an admission-time answer. The departure block is
  re-checked there for the same
  reason, so `wrong_origin` is not an admission-only answer either: a request
  whose train ran no route at all — its work ahead having been degenerate, or
  refused — has only the block it stated, and one that has gone stale while
  it waited is refused rather than routed from.

Either stage rejects the request if it empties the set. The admission stage
records what it dropped, with reasons, on `request_admitted`
([BUS.md](../../../bus/docs/BUS.md#event-inventory)) — that is where an authoring
slip shows up, so a mistyped end is visible when it is made instead of
silently narrowing the experiment. The launch stage records nothing unless it rejects,
because a prune that leaves candidates standing changes nothing observable: the
chooser simply has fewer routes to order, and `route_chosen`'s `k_tried`
already says how many it examined.

**A request queued behind another does not state its own departure end.** It
was composed against the block its train stood in at the time of asking, and
where the train will really depart from is a choice the dispatcher had not
yet made — so a stated block that turns out not to be the origin is not an
authoring slip to refuse but an end to replace. The dispatcher reads the
replacement off the route the train arrives on: routes are strict
pass-throughs ([ADR-0001](../adr/0001-no-reversal-within-a-route.md)), so a
train that entered through one end leaves by the other, or by a terminal
block's one connected end where that would be a wall — `lib`'s rule, the same
one the scheduler asks of facing. A bare end letter states no block, cannot
go stale, and keeps resolving against whatever origin the launch finds.

This is not the dispatcher holding facing, which
[ADR-0019](../adr/0019-facing-is-scheduler-state.md) declined. It is the
dispatcher applying its own no-reversal rule to a route it chose itself: for
a train that arrived on a dispatcher route the departure end is a fact about
**the route**, not about **the train**. A train that has never moved is idle
and states a real end, and a reversal at rest cannot slip in between the two
— the pending scan runs in the same grant phase that applies the completion.

The departure end, not facing, is what the dispatcher routes from, and the two
may disagree ([ADR-0019](../adr/0019-facing-is-scheduler-state.md)). A
disagreement means the train is propelled: it leaves through the end its tail
stands at, and enters every block of that route tail-first
([#295](https://github.com/rails49/control/issues/295)). A stated departure
end that is a terminal block's wall is not corrected: no route leaves by it,
so the request is rejected `unreachable`. A gesture composes no such request:
where a train's nose is at a terminal block's buffer, the scheduler states the
block's one connected end
([#1489](https://github.com/rails49/control/issues/1489)), turns the train
when the move out is granted, and the train leaves nose-first
([#1518](https://github.com/rails49/control/issues/1518)).

A request naming the train's current block is accepted with an empty route,
whichever end that arrival names. Whether a request is degenerate is decided
at the **first launch attempt** — it depends on the origin block, which for a
request queued behind a pending one is unknown until the predecessor
completes, and an end in the origin block is therefore never pruned for
reachability. The launch commits an empty route and completes in the same sweep,
moving nothing and locking nothing, so the request's latency is next to
nothing. An empty route has no
final transit for the end to constrain, and the dispatcher holds no facing to
check it against — facing is scheduler state it never sees
([ADR-0019](../adr/0019-facing-is-scheduler-state.md)) — so this is the one
case where the arrival end is vacuous. Treating it as degenerate rather than as an error
keeps the admission rule free of special cases.

A request may be pending for a train that is already active on an earlier
one; chaining makes this routine. It needs no mechanism — an active train is
not idle, so its next simply cannot launch yet.

**A request with `after` starts where the train's earlier one ends**
([ADR-0080](../adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
It states no departure end, so admission settles nothing about its route: it
is admitted and listed behind the request it follows, and waits. When that
one arrives the request departs by the end of the arrival block opposite the
end the train came in through, so the train carries on the way it was going.
In a terminal block that end is the buffer, and the request departs by the
block's connected end, the one the train came in through; the scheduler turns
the train when that move is granted
([#1523](https://github.com/rails49/control/issues/1523)). Where the request
it follows arrived without moving, the request departs by the end that one
would have, or by a terminal block's connected end where that end is the
buffer. Where it is cancelled
underway and the request was chained after it once the cancel was asked, the
request departs the same way from the block the train stops in, or, where the
train never left its origin, by the end the cancelled request departed by
([#836](https://github.com/rails49/control/issues/836)). Where it ends any
other way (rejected, cancelled while it waited or before the request was
chained, or ended by a placement or a removal), the request is cancelled
`revoked`, and so is whatever follows it in turn.

### Route selection

The route chooser is a **pluggable strategy**. It began as a pure
topology ordering; #33 made it congestion-aware. The chooser:

1. Consider routes to **every** surviving arrival end, merged into one list.
   The arrival ends are unordered and equally acceptable, so the ordering below
   decides between them; the request states no preference among them.
2. Consider only routes whose every block fits the train, unless the
   railroad's settings say `short_blocks`, when a route may end in or pass
   through a shorter block
   ([#1287](https://github.com/rails49/control/issues/1287)). The tail of a
   train sent so keeps the transit it came in by until the entry sensor reads
   clear (the reading table).
3. Leave out any route with a block **out of use** beyond its origin, before
   the budget `k` is spent, so another route is found. Where that leaves none
   and step 2 found one, the launch is refused `held`, naming the first such
   block on the first of them, and the request waits: a request is rejected
   `unreachable` only where no route exists whatever the sensors say
   ([#1152](https://github.com/rails49/control/issues/1152)).
   Leave out, the same way, any route with a block beyond its origin where a
   train with no request stands, or that is on such a train's occupied list:
   that train moves only when a person gives it a request. A train between
   two of its own requests is not left out for; it moves on by itself. Where
   that leaves none, the routes through it are tried, and the refusal names
   the train ([#1684](https://github.com/rails49/control/issues/1684)).
4. Order by transit count — which under the simulator is travel time, since
   every transit costs the same fixed delays regardless of length.
5. Break ties on congestion: the number of route blocks beyond the origin that
   are locked by another train — idle holders included — lie on the
   committed remaining route of another active train, or have a sensor reading
   occupied with nobody standing in them: unheld, or residue
   ([ADR-0077](../adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)).
6. Break remaining ties on the lexicographically smallest block-id sequence,
   so repeated runs are bit-identical.

`k` is a single budget over that merged list, not a budget per arrival end, so
it keeps its plain meaning: how many alternatives a launch may try before
staying pending.

Step 5 is what keeps equidistant candidates from concentrating. Arrival ends
on parallel tracks of one station tend to tie at step 4 — a station is reached
by the same line whichever of its tracks the train ends on — and before #33
the lexicographic tie-break alone decided which `k` got tried, so every train
tried the same smallest-id tracks first. That bias was measured twice: as the
`route-blindness` counterexample (ARCHITECTURE.md, property 3) and as an
outright stall of `reversing-loops-v0/saturation` authored at `|dest| = 6`
([BENCHMARKS.md](../bench/BENCHMARKS.md#the-k-axis)).

The congestion count is a function of the dispatcher's live state, so the
ordering is `(layout, state)` and stays deterministic: the tested
byte-identical-traces property is untouched. The committed-route part of the
count is what restores to `Incremental` the signal `FullRoute`'s up-front
locks gave the next launch for free: under `FullRoute` a committed route is
locked and already counted, under `Incremental` only the first increment is.
Congestion is a tie-break, never an additive cost, so a congested shorter
route still outranks a clear longer one; steering around congestion onto
longer routes stays `k`'s job.

There is no dedupe rule. An earlier draft deduped candidates by resource set,
on the grounds that a route entering the destination at `A` and one entering at
`B` were one option spelled twice. Under arrival-end sets they are two
different answers the caller explicitly asked for — and the rule could never
have fired as written anyway, since a simple route is determined by its
resource set.

### Queue discipline

The waiting requests are **a list, in the order the dispatcher serves them**
([ADR-0080](../adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
`state/allocation` publishes it, started requests in their place, so what the
panel shows is what the dispatcher does next.

**A new request goes in after every request whose train has the same or a
higher priority**, lowest number highest and a train with none after every
train that has one
([ADR-0045](../adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).
Priority does nothing else.

**At every grant phase** the dispatcher walks the list and offers each
waiting request the first claim in turn, launching each whose conditions
hold and passing over the rest that round. An earlier request gets the
first claim on whatever is free, and a later one still starts where an
earlier one cannot. Unconditionally: the first launch of a run follows an
admission, not a release, so a scan gated on released resources would never
start the batch workload. Skipping a scan when nothing was released *and*
nothing was admitted since the previous phase is a valid optimization, not a
semantic rule.

A train's own requests run in list order: once one of them is waiting or
active, the rest of that train's wait, since a later one overtaking it would
run from the wrong origin.

**A person orders the list.** `reorder_wanted` moves a request that has not
started in front of another that has not, or to the end; it is dropped where
it would put a train's chained request before the one it follows.
`cancel_wanted` ends one request by its id. Refusals no longer reorder the
list, so a request can wait for as long as later requests keep taking the
track it needs: the person ordering the list is the bound the refusal count
was ([ADR-0012](../adr/0012-the-pending-scan-ages-by-refusal-count.md),
superseded). The order only chooses which *safe* launch is tried first, and
could change again without touching the safety core.

Starvation is thereby bounded by a person, not prevented in principle: max
per-request latency remains the detector. Starvation is not deadlock; see
[SAFETY.md](SAFETY.md).

### Launch and completion

Occupancy is a **standing lock** — every train always holds the lock on the
block it stands in, moving or parked, requested or not. Launching is therefore
not "taking a lock on the train's own block"; it is the safety layer granting
the request's first increment: the first transit plus the second block under
incremental locking, with the increment beyond it asked for as the train
starts moving, or the whole route under the full-route baseline. While the
railroad runs without sensors every launch takes the whole route and no move
follows (*Without sensors*).

**The queue does not filter on arrival occupancy.** A request whose arrival
blocks are occupied is scanned like any other; whether it launches is the
safety check's answer, not the queue's. The two cases differ: an *idle*
occupant is a permanent obstacle and the launch is refused until it leaves, an
*active* occupant that has begun moving no longer counts as holding the block
([SAFETY.md](SAFETY.md#state)). Keeping that distinction out of the queue is
what keeps the avoidance layer the single place deadlock is reasoned about.
With a set of arrival ends the refusal is rarer but unchanged in kind: the
launch waits only when *every* candidate is refused, not merely the first.

A request completes when its train is wholly in its last block, or its far sensor
reads occupied once its nose is in, or while the entry sensor is `unknown`
([GOALS.md](../GOALS.md#dispatching)). The train parks holding its
standing lock and whatever it was still seen to be on. Latency is completion time −
arrival time.

While the railroad runs without sensors no sensor says so, and a request
completes when a person says "arrived" instead: the train parks in the route's
last block holding that alone (*Without sensors*).

A request **cancelled** ends the same way and short of the arrival: what its train
holds ahead is released and what it is on is not, and the train parks wherever along
the route it had got to
([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md)).
A cancellation that lands before its newest move has ended is deferred to the
sensors that end that move — nothing on the bus retracts a `move` already
sent — and nothing further is granted in the meantime. It contributes no
latency: there is no arrival to measure to.

## Time model

The dispatcher grants on **the events that arrive**
([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)):
there is no grant beat, no sensor buffer and no clock — a simulator and a
physical railroad drive it the same way, each pacing its own sensor stream.

**A reading applies where it lands.** A sensor reports a level on
`state/settled/sensor`, so a repeated reading re-asserts what the dispatcher already
holds and is an at-least-once no-op. A changed reading is taken against each move
that expects that sensor, oldest first, as the reading table in
[GOALS.md](../GOALS.md#dispatching) says
([#1171](https://github.com/rails49/control/issues/1171)). For a move out of `X`
through `e`, over `T`, into `Y` through `f`, a long train runs through blocks
without stopping, its next move granted while its tail is behind it. A short train
reads clear behind first, which releases `X` and records it in `Y`, and holds `T`
until `Y.f` clears. Each changed reading sweeps.
Every grant is `safe()`-checked before it commits, so arrival order picks
among options that were all safe and never reaches an unsafe state; under a
future MQTT transport a straggling sensor delays a grant, conservative and
safe, never an unsafe one. After a failure leaves a train unable to finish,
only that train and those needing its blocks wait
([SAFETY.md](SAFETY.md#why-it-is-deadlock-free)).

**The sweep is the grant phase**, run where the lock table or the waiting
set changes: a request admitted, a reading releasing what a move held, the
power reading `on` again, a request cancelled or moved in the list, the list of
unknown sensors changing. A sweep covers the
active trains and the whole list, so a refused train is reconsidered exactly
when the resource it waited on frees — no backstop timer.

**It routes only while power reads `on`**
([ADR-0078](../adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
Power is one switch a person turns, `on`, `draining` or `off`, which `layout`
owns and states on `tc49/layout/state/power`. While it reads anything but `on`
a sensor still applies where it lands — an outstanding move completes and
releases its locks, since nothing on the bus retracts a `move` already sent —
and no route is chosen, no move granted and no lock taken. That includes the
next move of a train under way: a **drain** stops each moving train in the
block it is entering, keeping its route and its locks. Admission is
untouched, so the list grows and is served in its order once power reads `on`
again, which runs a sweep, so the press itself routes and every train carries
on with what it was granted. Every signalled end shows `stop` while power is
not `on`. With no value on the bus the dispatcher takes the railroad for
`off`, where it comes up, and a value that cannot be read is `off` too.

**`state/moving` is what ends a drain.** The dispatcher publishes
`tc49/dispatch/state/moving`, true while any train is crossing, so cutting
the supply now would strand it, and `layout` switches a drain off once it
reads false
([ADR-0062](../adr/0062-track-power-is-cut-only-when-nothing-is-moving-and-the-layout-checks.md)).
A crossing train counts with no request behind it: a restored hint is a train
the dispatcher believes is between two blocks. A move with both its entry and
far sensors unknown does not count where no throttle holds its train, since
`layout` has stopped it; one `tc49/layout/state/taken` names does, as `layout`
leaves it running, and the drain waits until the person lets it go or presses
the stop sign ([#1187](https://github.com/rails49/control/issues/1187)). A train `layout` lists on
`tc49/layout/state/overdue` does not count, by any move or hint: it was stopped
for not arriving within its allowance, and it stands until it arrives, a
throttle takes it, or it is placed or removed
([#1191](https://github.com/rails49/control/issues/1191)). Manual trains count by the
same rule and need no rule of their own: a train this app has granted moves on
a route it allocated whoever turns the throttle
([#207](https://github.com/rails49/control/issues/207)). A train taken in a
throttle with no request behind it is another matter — only a grant puts a
train in `crossing`, so it is never crossing and does not read as **moving**,
and the layout writes its wheels without asking for a grant. A cut under that train is not refused, and that is a user error
the app does not guard (GLOSSARY.md, **Moving**). A drain a wedged train would
hold open forever is escaped by taking the train off the layout, and the
request it was running goes with it
([ADR-0049](../adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md),
[#294](https://github.com/rails49/control/issues/294)).

**A placement is accepted at any power**, into a block that is **free** — no
lock on it and on no active train's route, which under `Incremental` are not
the same set — and that the train fits
([#821](https://github.com/rails49/control/issues/821)). A free block is one no
grant can be about to send a train into, so placing there while the
dispatcher routes races with nothing it is deciding; a block on another
train's route is refused.

That value is the one state topic the dispatcher consumes, so it is the one
place a **stamp** is compared here: a supply that went off and came back on,
delivered backwards, would otherwise leave the dispatcher routing nothing
over live track — or worse, routing over dead track. The later `at` wins and
the earlier value is ignored, quietly and with the frame on the trace like
any other (bus's [BUS.md](../../../bus/docs/BUS.md#the-bus);
[#240](https://github.com/rails49/control/issues/240)). The sensor leaves
beside it take the same guard, one stamp per sensor, and a repeat re-asserts what
the dispatcher already holds
([ADR-0047](../adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)).
A request is keyed by a unique id and a duplicate is dropped, which is the
same independence bought a different way
([ADR-0033](../adr/0033-a-request-id-is-unique-not-meaningful.md)).

**A reading no grant explains stops only what it is about**
([#1154](https://github.com/rails49/control/issues/1154), in place of the drain of
[ADR-0048](../adr/0048-an-unexplained-reading-holds-the-run.md)). The
dispatcher recovers train identity from its lock table, so a sensor reading occupied
that no train explains says the table has stopped describing the steel there — a hand
putting a locomotive down, a train driven out of its block, a detector
asserting on dirt. A block with a sensor reading occupied is an obstacle no train is sent into
([ADR-0077](../adr/0077-a-train-is-not-sent-into-a-block-that-reads-occupied-and-a-move-ends-on-both-readings.md)).
A clear reading under a train says nothing, since a short train stands between
its block's sensors, and the train is granted as any other ([#1164](https://github.com/rails49/control/issues/1164)). A person is
told and the others run. Nothing is
guessed: occupancy is anonymous, so there is no train to place. It does not
raise, a payload never being a reason to leave the bus (bus's
[BUS.md](../../../bus/docs/BUS.md), rule 4).

**A lock table that stops agreeing with itself drains the railroad**
([ADR-0076](../adr/0076-a-broken-lock-table-holds-the-run.md)), being a bug in the
software rather than a failure on the railroad. The maps
that say where each train is and what it holds keep rules between them — a
placed train holds the lock on its block, every lock is a placed train's or
residue, each entry on a train's `occupied` list is locked to it, an idle train
holds its block, its residue and its `occupied` list and nothing more, an
active train holds and is crossing what its outstanding move took, and no two
trains' locked transits conflict — and the dispatcher checks them after every
event and before every grant pass. A rule newly broken publishes
`tc49/layout/power_wanted` `{power: draining}`, the press a person makes for an
ordinary shutdown, and is written to stderr. Power reads `on` until `layout`
answers, so the dispatcher holds its grants until `state/power` reads anything
else or a person presses `on`
([#1087](https://github.com/rails49/control/issues/1087)). A rule still broken
from the last check does not drain again, so a
person turning the power on is honoured
([#811](https://github.com/rails49/control/issues/811)), and one that clears
and breaks later drains again.

**The detectors are asked at every power value** ([#1154](https://github.com/rails49/control/issues/1154)). Each reading that changes to `occupied` is
judged as it comes, and the answer is kept until the sensor reads `clear` or a
train is placed in its block, or until what explained it ends. Each block with a sensor whose reading no train
explained goes out on `tc49/dispatch/state/disputed` for a person
to walk ([#1164](https://github.com/rails49/control/issues/1164)). Judging commits nothing. They place what they find. What
explains a reading, and what a dispute stops, a train's move out of its own
block and a move taken back included, are in
[GOALS.md](../GOALS.md#what-the-app-is-assumed-to-be-told)
([#1492](https://github.com/rails49/control/issues/1492)). A clear reading
disputes nothing. Blocks nothing has reported on take no
part, so a layout binding that publishes no occupancy disputes nothing
([#153](https://github.com/rails49/control/issues/153)).

**Lock footprint.** A train moving from `X` through `T` into `Y` holds
`{X, T, Y}` for the move, and releases `X` and `T` each on its own reading. `T`
and `Y` are granted together, which is what makes a transit never held across a
wait — the premise the whole deadlock argument rests on.
A route that `short_blocks` lets into a block shorter than the train is
outside that argument until the argument is extended to such blocks: the train
occupies whatever its tail has not been seen to leave, turnouts included
([GOALS.md](../GOALS.md)).

**Grant order** — within a sweep, active trains first (by request arrival
order, tie-break train id), then waiting requests in list order, the queue
discipline above.
Draining work in progress before admitting new holders favours makespan and
mirrors the progress argument of [SAFETY.md](SAFETY.md): advancing the first
train of the witness ordering is always safe, while launching adds a resource
holder.

**Handoff follows the reading that releases.** A lock a move held is released by the
reading that shows the train off it, and the sweep that reading
triggers is where the waiting train is granted — a convoy flows as each tail clears the block
behind it, the backward-propagating start wave real trains have. Minimum
latency is the travel time of the route's transits; the degenerate request's
launch-and-complete is the zero-transit case.

**Sensors are anonymous.** The dispatcher reads only what each sensor at a block
end has settled at, `occupied` or `clear`, on `state/settled/sensor`, with no train
identity — the least a block-end sensor can be asked to produce. It recovers identity
from the moves it granted, each of which names the sensors it expects
([#1171](https://github.com/rails49/control/issues/1171)). This is what lets a
simulator and a physical layout drive the dispatcher the same way.

## Locking

A route makes two claims on the resources along it. A resource is
**committed** once the route it is on is chosen, and **locked** once it is
granted. Committed is the weaker claim and covers the stretch ahead of the
locks. A resource that is both shows as locked
([ADR-0002](../adr/0002-fixed-route-per-request.md)).

1. **Full-route locking** (baseline) — lock every block and transit of a route
   before the train moves; unlock each behind the train. Trivially
   deadlock-free, low throughput. Serves as the benchmark yardstick.
2. **Incremental locking** (research core) — lock what the train needs to
   advance, its current block plus the next transit and block, and then ask
   for the transit and block after that. It runs at **depth two**, because one
   block ahead is only enough to move slowly enough to stop at the next signal
   and two is what buys full speed, and it never asks for a third
   ([ADR-0026](../adr/0026-two-blocks-ahead-is-full-speed.md)). The second
   increment is **asked for, not required**: obstructed or unsafe, the move
   happens anyway and is granted at `caution` instead of `clear`
   ([ADR-0029](../adr/0029-a-lock-held-ahead-is-a-block-the-check-must-see.md)).
   Refusing the move on its account would leave `caution` with nothing to
   describe. A lookahead lock is an ordinary grant made early, so
   [ADR-0003](../adr/0003-route-aware-bankers-safety-check.md)'s check answers
   it unchanged — but it is told what a train holds ahead of where it stands,
   which is the one thing depth makes the safety layer's business. The
   baseline above is the same idea at unbounded depth.
   High throughput, but naive incremental locking deadlocks — e.g. two trains
   entering a section of two facing blocks with no other connections between
   them each wait forever for the other to depart. The deadlock-avoidance
   layer that prevents this is the central problem; see
   [SAFETY.md](SAFETY.md).
3. **Transit concurrency** — a connection declares which pairs of its transits
   are `concurrent`; every other pair conflicts
   ([ADR-0006](../adr/0006-conflicts-declared-by-inversion.md)). A crossing that
   declares its two straight transits concurrent therefore accepts two trains
   at once on them, but only one on either crossing transit. Transits are also
   self-exclusive, so head-on use is excluded without declaring anything. A
   grant succeeds when the transit is unlocked and no currently-locked transit
   at that connection conflicts with it — an instantaneous admissibility test
   at the grant, not part of the deadlock check. A transit locked to the train
   that asks does not refuse it, with one exception: a transit it occupies,
   while its tail is on the sensor at that transit's end in a block behind it
   ([GOALS.md](../GOALS.md#dispatching),
   [#1504](https://github.com/rails49/control/issues/1504)).

   ![Crossing connector](../image.png)

## Research

The [survey](../research/deadlock-avoidance-survey.md) assessed known theory
against this model — banker's-style safety checks (applicable because routes
are fixed), resource-allocation graphs and cycle detection, deadlock avoidance
in AGV systems, Petri-net approaches, and railway zone control. The resulting
choice is a route-aware banker's safety check
([ADR-0003](../adr/0003-route-aware-bankers-safety-check.md)); the check itself
and its deadlock-freedom argument are in [SAFETY.md](SAFETY.md).

## Metrics

Benchmarks feed the dispatcher a fixed list of requests and report the four
metrics below; the suite that produces them is [BENCHMARKS.md](../bench/BENCHMARKS.md),
and each metric is computed as a pure function of the event trace
([bench/METRICS.md](../bench/METRICS.md)).

- **Makespan** (headline) — simulated seconds from the first arrival until
  the last request completes.
- **Per-request latency** — completion − arrival; mean and max (catches
  starvation).
- **Resource utilization** — fraction of the run each block/transit is
  occupied or locked, over the whole of it (the start through the trace's
  last stamp).
- **`move` commands per simulated minute** — throughput.
