# Bus

The contract the components meet over: what the bus promises, every topic and
every payload, the stamp that orders a state topic, and the device vocabulary
the hardware under the layout interface speaks. This page is normative. A
component is implemented from it and from [SYSTEM.md](../../control/docs/SYSTEM.md), which holds
the overview, the store's CRUD contract, each component's footprint and the
trace.

Every topic here names a `control` component as its writer, so `control`
defines what is on the bus; a project that shares the bus is a client of this
railroad rather than a co-owner of the contract
([org ADR-0006](../../docs/adr/0006-the-bus-contract-is-controls-and-travels-when-something-reads-it.md)).
The contract and the code that carries it are this folder's, `bus`. `control`
and `dccex` take it as a package
([its ADR-0014](../../dccex/docs/adr/0014-the-translator-is-on-the-bus-through-controls-package.md)).
The inventory below is machine-readable as `bus.inventory`, which it
reads.

`bus.bus` and `bus.mqtt` are the Python binding of the page —
the interface an app is handed, and its two transports. A binding in another
language implements this page rather than porting Python:
`control/ui/src/model/trace.ts` already is one. The decisions behind the
contract are
[control's control's ADR-0008](../../control/docs/adr/0008-bus-contract-is-the-mqtt-safe-intersection.md) and
[control's control's ADR-0009](../../control/docs/adr/0009-layout-interface-owns-time.md). Terminology follows
[GLOSSARY.md](../../control/GLOSSARY.md).

## The bus

Components talk to each other by publishing JSON events on named topics and
subscribing to the topics they care about. The bus has **two bindings and
neither supersedes the other**: a deployed app is a client of an MQTT broker,
one broker to a railroad, and the bench harness wires its apps on a Python
object inside one process. Each exists for one use — the broker because an app
is its own container and hardware speaks the bus from off the box, the
in-process object because byte-identical replay is what the harness is for
([control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 1).

That both are one bus rests on the contract promising only what MQTT also
promises, even where the in-process binding could easily do more
([control's control's ADR-0008](../../control/docs/adr/0008-bus-contract-is-the-mqtt-safe-intersection.md)). Nothing
below distinguishes the two; where a binding shows through, it is named.

The bus promises:

- **Order from one publisher** — events that one writer sends on one topic
  are delivered in the order it sent them. Nothing more is promised: no order
  between two writers, and none between two topics. Each topic has a single
  writer, below. MQTT promises no more either, and rather less than it looks:
  a broker keeps a topic ordered per publisher and per QoS while it is
  configured to, and not across that publisher's reconnect or a
  retransmission with more than one message in flight.
- **Fan-out** — every subscriber whose subscription matches the topic gets the
  event, independently of the others.
- **At-least-once delivery** — the bus may deliver the same event twice, so a
  consumer must handle a repeat without changing its answer.
- **State topics keep their last value** — a subscriber that connects late is
  given the most recent value published on a state topic. MQTT calls these
  retained messages.
- **MQTT topic names** — levels separated by `/`, with `+` and `#` as
  wildcards in a subscription.

The bus does not offer the following. Each would be easy to add in process,
and is left out because code that came to depend on it would break the day
MQTT arrives:

- no request that returns an answer,
- no confirmation that an event was delivered,
- no ordering between one topic and another,
- no replay of past events to a late subscriber, apart from the last value on
  a state topic,
- no queue that grows without limit.

A component that needs an answer to a question does not use the bus. The asset
store answers questions, and exists for that reason.

**A state topic does not depend on that order.** A state topic keeps the last
message published on it, so a pair the wire hands over backwards would leave
the *older* value standing for good — the track reading dead while it is
live, or a signal showing aspects the railroad has moved on from. Every state
payload therefore carries a **stamp**, `at`, the run clock's reading when the
value was published, and every consumer of one keeps the later stamp and
ignores the earlier, whoever published it: equal replaces, and an unstamped
value is accepted and clears the held stamp so that ordering restarts from
the next stamped one. Nothing is raised either way.

The **binding stamps, not the app**: the thing that publishes reads the clock,
so no app component reads one (control's ADR-0009), and an `at` a caller supplied is
replaced by the one publishing it. No event payload carries a stamp and none
needs one — a detector reports a level, so a repeat re-asserts what a consumer
holds, and a request is keyed by a unique id, so duplicates drop.

`at` orders messages **within one run and says nothing across a restart**. On
the in-process binding the clock is seconds since the run started and resets
to zero every time, so a stamp carried out of the last run would beat every
genuine report the new one makes for as long as the old run was long; on the
broker it is wall time, processes sharing no run clock (control's ADR-0059 decision 1).
Either way what a restart adopts is a starting assumption, and the first real
report supersedes it (control's ADR-0030).

**Four rules govern the topics listed in the next section.**

1. **Single writer.** For the events a component emits and its state topics,
   the component the topic names is the only writer — `layout`, `schedule`,
   `dispatch` or `occupancy`, a component rather than a particular process. With a single
   writer, that writer's own order is the topic's order, and a reader can see
   which component is responsible for a topic by reading the topic's name.

   A topic that carries **requests to** its component is the other way
   around: one responder, any number of writers — that is what it is for.
   Two browser tabs both send gestures, and the scheduler and a page both
   submit requests. Several writers may publish on an event topic, as long
   as no consumer depends on which of them published first. They must not
   publish on a state topic. A state topic keeps only the last message, and
   a publisher has to supply the whole value, so a writer that knows about
   one train replaces what another knew about the rest
   ([control's control's ADR-0035](../../control/docs/adr/0035-a-topic-has-one-writing-role.md)).

   A widget's state row under `ui` is the exception: any writer may publish
   on it. A widget row is always the whole value, so no writer supplies only
   part of it, and the last one written is the right one
   ([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md) decision 3).
2. **A topic is either an event topic or a state topic, never both.** An event
   topic reports something that happened, and is never replayed. A state topic
   holds a current value, of which only the last one published survives. Every
   topic is declared as one or the other, and a state topic says so in its name
   (`tc49/<component>/state/<name>[/<address>…]`). The mark is where it is
   rather than where the name ends, because a name may go on past it: a device
   row carries its address as trailing levels
   ([control's control's ADR-0043](../../control/docs/adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)),
   and `tc49/layout/state/wanted/point/<addr>` is a state topic like
   any other.
3. **Prefix-filter consumption.** Each consumer subscribes with a small fixed
   set of prefix filters under `tc49/`, written with `+` and `#`, rather than
   naming individual topics.
4. **Any source.** The bus does not authenticate a publisher: a topic's name
   says who answers it, not who can write it. A request addressed to a
   component discloses its source nowhere — not in the topic, not in the
   payload — so a responder never reads, infers, or depends on who sent one.
   A consumer therefore validates
   every payload it reads and never raises on one — a payload proves nothing
   about its sender
   ([control's control's ADR-0034](../../control/docs/adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md),
   [control's control's ADR-0035](../../control/docs/adr/0035-a-topic-has-one-writing-role.md)). What a failed read
   is worth is the consumer's own rule: an answer where the payload carries an
   id, a drop where it does not, and `state/power` failing towards `off`
   ([#181](https://github.com/rails49/control/issues/181)).

   **A recorder on a bus where every publisher is in the same process may
   fail loudly.** The rule exists because anything at all can publish on a
   shared bus, so a consumer cannot trust what arrives. An instrument reading
   a bus inside one process has no such publishers: everything on it is our
   own code, a payload outside the inventory there is our own bug, and
   failing on it is an assertion rather than a fault. That is the trace tap
   (`lib/trace.py`), which runs in `bench` and in the suite and nowhere else
   ([#421](https://github.com/rails49/control/issues/421)).

   **A recorder that watches a broker may not**, and must record what it can.
   The moment an instrument reads a bus anything can publish on, the reason
   for the exception is gone and the rule binds it like every other consumer.

**The inventory is open.** A new topic, a new *optional* field on an existing
payload, or a new value in an enum whose readers declare a fallback
([Payload schemas](#payload-schemas)) is a compatible change: one
communication issue (docs/agents/issue-tracker.md), and a consumer built
before it keeps working, because a consumer ignores fields it does not
recognize. Removing, renaming or repurposing a field or a topic, or making an
optional field required, breaks consumers and needs the stronger argument. A
field can leave and come back the same way: `at` was dropped from the request
and returns, if it does, as one communication issue once its requirements are
understood — a different field from the stamp every state payload carries,
which says when a value was published rather than when a request wants its
train to run. An added field still changes the trace, so recorded fixtures
regenerate — a cost each addition pays, not breakage.

**How the in-process binding works.** One thread and one queue. `publish()`
adds the event to the queue and returns. A loop takes events off the front and
delivers each one to its subscribers, in the order they subscribed. An event
published inside a handler goes to the back of the queue, so it is delivered
after everything already waiting.

Delivery order therefore depends only on the order of publishes and
subscribes, which is what makes a replayed run produce a byte-identical trace
([ARCHITECTURE.md](../../control/docs/ARCHITECTURE.md#tests)). It also means an event published
while another is being handled is never delivered before that handling has
finished: MQTT would never deliver it any sooner.

**The last value of a state topic survives one app's restart.** It is the
broker that holds it: a state topic is published retained, so an app coming
back up finds its own last value waiting on its own topic. Whether to use it
is each app's own decision, and they differ: the dispatcher takes back its
train placement and the scheduler its facing, the dispatcher's queue is not
restored, and no request id ever resumes
([control's control's ADR-0033](../../control/docs/adr/0033-a-request-id-is-unique-not-meaningful.md)).

Nothing survives the **broker's** own restart but the two rows the
MQTT binding saves, below. `persistence false`
(`deploy/mosquitto.conf`) is deliberate: a retained speed that outlived a
power cut is a train that moves when the broker comes back, and the railroad
comes up at rest instead
([control's control's ADR-0054](../../control/docs/adr/0054-the-railroad-comes-up-at-rest-and-points-replay.md),
[control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 3). The in-process binding keeps its retained values in memory and
loses them with the process, which is what leaves `bench` and `sweep`
unaffected.

So an app does not rejoin a broker that restarted under it. Each app publishes
a row only when its value moves, and a rejoined app would leave its rows
missing for good. It ends instead, and its container's restart brings it up
again against the empty broker (`bus.mqtt`, `rejoin`;
[#1210](https://github.com/rails49/control/issues/1210)).

**Where the trains stand is saved outside the broker.** Given a directory, the
MQTT binding (`bus.mqtt`) keeps a copy of two rows in it:
`tc49/dispatch/state/allocation` and `tc49/schedule/state/facing`. A publish
of either replaces its copy in one step, a clear deletes it, and `last_values`
returns the copy when the broker holds nothing on that topic. When the broker
holds a value, the broker's value wins. A copy that is missing or does not
parse counts as no value. The dispatcher, the scheduler and the layout
interface take the directory as `--saved`, and `deploy/compose.yaml` gives
them the volume `saved`; only the dispatcher and the scheduler, each the
publisher of its row, write to it. So after the broker or the box restarts,
each train comes back in its blocks, facing the same way, with the same
leading end, as after one app's restart. Every other row stays the broker's
alone: no speed, point or function is saved, and the railroad still comes up
at rest. Loading another railroad clears both rows, and with them the copy
([#1586](https://github.com/rails49/control/issues/1586)).

**Reaching the bus from a browser.** A page is a client of the broker like
any other, over the broker's own WebSocket listener, reached on the app's own
origin as `/mqtt` through the proxy in front of it
([ui/PANEL.md](../../control/docs/ui/PANEL.md#implementation), [DEPLOY.md](../../control/docs/DEPLOY.md)). It
subscribes `tc49/#` and publishes the browser-writable rows. There is no
relay, no frame format of its own and no railroad in a path: one broker runs
one railroad, and a view reads which from `tc49/layout/state/railroad`
([control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 4).

**A socket from a page on another origin is refused.** A handshake carrying an
`Origin` header is answered 403 before the upgrade, and no socket exists,
unless the origin's host is the router's own host. A handshake with no
`Origin` is a native client and goes through, as it does at the store's face,
and a native client on 1883 does not pass this way at all. A WebSocket has no
preflight, so this check is the whole of what stands between a page somebody's
browser visits and the gestures above. Mosquitto has no `Origin` setting, so
the rule is stated in front of it as a router and middleware on `/mqtt` rather
than in an app
([control's control's ADR-0056](../../control/docs/adr/0056-the-browsers-way-onto-the-bus-refuses-a-foreign-origin.md),
[control's control's ADR-0042](../../control/docs/adr/0042-the-edge-terminates-tls-and-the-lan-is-the-trust-boundary.md)):
as labels on the broker's own container, which the door in front of the box
reads ([DEPLOY.md](../../control/docs/DEPLOY.md#what-the-containers-declare)).

**Which topics a page publishes on is convention, not enforcement.** With
anonymous clients a broker cannot tell a page from an app, and the LAN is
already the trust boundary, so nothing checks the topic of an inbound publish.
What a page may write is the inventory's browser mark, and what a page must
not write it does not: `tc49/dispatch/request_submitted` is the scheduler's,
so "only the scheduler writes requests" rests on the app boundary rather than
on a check
([control's control's ADR-0036](../../control/docs/adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md),
[control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 4). Payload checking is unchanged and belongs where it always did:
the dispatcher, when it admits a request, which never raises on anything that
arrives from the bus
([control's control's ADR-0034](../../control/docs/adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md)).

## Event inventory

A topic is named `tc49/<component>/<leaf>`: `layout`, `schedule`,
`dispatch`, `curves`, `occupancy` or `ui`. A command sits under the component that
answers it, not the one that sends it. `curves` holds two rows per decoder address, a
locomotive's speed curve and how the last action on its decoder stands, the
row listing the decoder makes, and the request that starts an action on a
decoder. `occupancy` is the occupancy service, and holds one row: each
block's measured length. The component comes first because it is the component that
**declares** the topic — the events it emits, and the requests it responds
to. Naming topics this way means rule 1 can be checked by reading the name,
`tc49/layout/*` keeps its meaning when hardware replaces the simulator, and a
UI that wants everything the dispatcher says subscribes to `tc49/dispatch/#`.

A leaf names something that has happened, in the past tense. The two
commands, `align` and `move`, are the exception: they are imperative, because
a command is sent before what it asks for happens. They sit under `layout`
because the layout interface is what responds to them; setting the route is
still the dispatcher's job, and so is commanding each move: it sends both —
a fact the names no longer carry (rule 4,
[control's control's ADR-0022](../../control/docs/adr/0022-a-symbol-carries-its-hardware-address.md)).

**A row marked `browser` is one any page may publish on.** The list of
topics a client may publish on is read off this table's mark rather than
written down a second time, so marking a row widens the browser's write
surface the day the mark lands, and the mark is the permission a broker's ACL
would carry were one built
([control's control's ADR-0034](../../control/docs/adr/0034-the-bridge-enforces-the-topic-the-dispatcher-the-payload.md),
[control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
decision 4).
Today the mark sits on exactly the twenty-six gesture rows. The throttle a
person
drives with ([#207](https://github.com/rails49/control/issues/207),
[control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)),
the railroad's driving mode, the
track power a person commands
([control's control's ADR-0051](../../control/docs/adr/0051-the-panel-commands-track-power-and-the-operator-is-the-backstop.md))
the railroad a person loads
([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)),
the fast clock and the railroad's settings a person sets
([control's control's ADR-0090](../../control/docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md),
[#1126](https://github.com/rails49/control/issues/1126))
and a CV request ([rails49/.github#116](https://github.com/rails49/.github/issues/116))
are eleven of them, under `layout`, which is the component that responds to
them. One is under `curves`: `decoder_wanted`, a person asking for a decoder
to be set up or adjusted. Beyond them, one state row carries the mark: a toggle's,
`tc49/ui/state/toggle/<name>`, which a page writes when a person presses the
toggle. It is rule 1's widget exception: concurrent pages do it no harm,
because the row is always the whole value and the last one written is the
right one
([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)
decision 3). A button's event row, `tc49/ui/button/<name>`, carries it too,
because a page publishes it when a person presses the button. Whether a row
carries the mark is an ACL decision, made when the row lands.

**Writer** is the component the name already states for everything a
component emits. On a request row it is `any`: one responder, any number of
writers (rule 1), and `any (browser)` is the mark above.

A row ending in `<name>` is a **pattern**: one topic per widget on the loaded
drawing, the widget's name as the last level. `ui` declares these rows. A
page writes the toggle and button rows when a person presses one; nothing in
control writes the text row ([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)).

A row ending in `<addr>` is one topic per decoder address, the address as the
last level and repeated in the payload as `addr`, as on the device rows below.
`curves` declares the two such rows.

| Topic | Kind | Writer | Meaning |
| --- | --- | --- | --- |
| `tc49/layout/state/railroad` | state | layout | the railroad this broker runs, `""` while the binding stands ([control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)), and whether anything was built from it ([control's control's ADR-0085](../../control/docs/adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md)) |
| `tc49/layout/railroad_wanted` | event | any (browser) | load this railroad, the apps staying up ([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)) |
| `tc49/layout/alive_confirmed` | event | layout | `layout` is up and built on a railroad, said once a second ([#716](https://github.com/rails49/control/issues/716), [#1113](https://github.com/rails49/control/issues/1113)) |
| `tc49/schedule/scheduler_alive_confirmed` | event | scheduler | the scheduler is up and built on a railroad, said once a second ([#1113](https://github.com/rails49/control/issues/1113)) |
| `tc49/dispatch/dispatcher_alive_confirmed` | event | dispatcher | the dispatcher is up and built on a railroad, said once a second ([#1113](https://github.com/rails49/control/issues/1113)) |
| `tc49/layout/sensor` | event | any | what one sensor reads, from whatever watches it, at least once a second ([#1147](https://github.com/rails49/control/issues/1147)) |
| `tc49/layout/state/unknown_sensors` | state | layout, simulator | the sensors that are not reporting ([#1148](https://github.com/rails49/control/issues/1148)) |
| `tc49/layout/state/overdue` | state | layout, simulator | the trains `layout` stopped because a move did not arrive within the arrival allowance ([#1189](https://github.com/rails49/control/issues/1189)) |
| `tc49/layout/state/set` | state | layout, simulator | the transits whose points are set ([#1425](https://github.com/rails49/control/issues/1425)) |
| `tc49/layout/state/settled/sensor/<block>.<end>` | state | layout, simulator | the level one sensor has read for long enough, `occupied` for the confirm time and `clear` for the clear hold ([#1168](https://github.com/rails49/control/issues/1168), [#1170](https://github.com/rails49/control/issues/1170), [rails49/.github#88](https://github.com/rails49/.github/issues/88)) |
| `tc49/layout/power_wanted` | event | any (browser) | give the track power, drain the railroad, or remove the supply at once ([control's control's ADR-0051](../../control/docs/adr/0051-the-panel-commands-track-power-and-the-operator-is-the-backstop.md), [control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)) |
| `tc49/layout/state/power` | state | layout | on, draining or off: whether a train may move at all ([control's control's ADR-0041](../../control/docs/adr/0041-the-layout-says-whether-a-train-may-move-and-the-run-holds-when-it-may-not.md), [control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)) |
| `tc49/layout/align` | command | any | throw these points, and authorise the transit it names, if any |
| `tc49/layout/move` | command | dispatcher | take the train across, right after its grant at `caution` or `clear` ([#1664](https://github.com/rails49/control/issues/1664)) |
| `tc49/layout/withdraw_wanted` | event | dispatcher | take back this move where the train is still in its block: nothing has driven it since the move was acted on, or it runs short of its own block's far sensor ([#1068](https://github.com/rails49/control/issues/1068), [#1076](https://github.com/rails49/control/issues/1076), [#1495](https://github.com/rails49/control/issues/1495)) |
| `tc49/layout/move_withdrawn` | event | layout | the move was taken back: the train is still in its block ([#1068](https://github.com/rails49/control/issues/1068), [#1495](https://github.com/rails49/control/issues/1495)) |
| `tc49/layout/pass_timed` | event | layout | a train with one locomotive passed through a block at one steady speed, and how long its nose took ([rails49/.github#90](https://github.com/rails49/.github/issues/90)) |
| `tc49/layout/throttle_wanted` | event | any (browser) | how fast a person is driving a train |
| `tc49/layout/momentum_wanted` | event | any (browser) | the throttle holding a train tunes its acceleration, deceleration and full-power speed until it is released ([#1566](https://github.com/rails49/control/issues/1566), [#1577](https://github.com/rails49/control/issues/1577)) |
| `tc49/layout/state/speeds` | state | layout | each train's speed now, its maximum speed and throttle maximum, the rates in force, its full-power speed, its speed limit, whether it shunts and the shunting speed ([#1565](https://github.com/rails49/control/issues/1565), [#1576](https://github.com/rails49/control/issues/1576), [#1660](https://github.com/rails49/control/issues/1660), [#1914](https://github.com/rails49/rails49/issues/1914)) |
| `tc49/occupancy/state/block_lengths` | state | occupancy | each block's length the occupancy service measures on its archive, by block name ([#1898](https://github.com/rails49/rails49/issues/1898)) |
| `tc49/layout/driving_wanted` | event | any (browser) | switch the railroad's driving mode ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)) |
| `tc49/layout/state/driving` | state | layout | manual or automatic: who drives the trains ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)) |
| `tc49/layout/state/clock` | state | layout, simulator | the fast clock: the railroad's time of day and its speed-up ([control's control's ADR-0090](../../control/docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)) |
| `tc49/layout/clock_wanted` | event | any (browser) | set the fast clock: a time of day, a speed-up, or both; the scheduler writes it to start a timetable and when a stopped one goes on ([control's control's ADR-0090](../../control/docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)) |
| `tc49/layout/take_wanted` | event | any (browser) | a throttle takes a train, or the train is released ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)) |
| `tc49/layout/throttle_alive` | event | any (browser) | a throttle holding a train is still there ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)) |
| `tc49/layout/state/taken` | state | layout | which throttle holds each train ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)) |
| `tc49/layout/function_wanted` | event | any (browser) | a throttle switches one of its train's functions ([#849](https://github.com/rails49/control/issues/849)) |
| `tc49/layout/state/functions` | state | layout | which of each train's functions are on ([#849](https://github.com/rails49/control/issues/849)) |
| `tc49/layout/state/settings` | state | layout, simulator | the railroad's settings, the point gap, `short_blocks`, whether a route may use a block shorter than the train, and `without_sensors`, whether the railroad runs without sensors, and the installation's throttle silence, sensor silence, arrival allowance, confirm time, clear hold and scale; the dispatcher reads `short_blocks` ([#1287](https://github.com/rails49/control/issues/1287), [#1286](https://github.com/rails49/control/issues/1286), [#1125](https://github.com/rails49/control/issues/1125), [#1130](https://github.com/rails49/control/issues/1130), [#1133](https://github.com/rails49/control/issues/1133), [#1149](https://github.com/rails49/control/issues/1149), [#1188](https://github.com/rails49/control/issues/1188), [#1316](https://github.com/rails49/control/issues/1316), [rails49/.github#88](https://github.com/rails49/.github/issues/88), [rails49/.github#90](https://github.com/rails49/.github/issues/90)) |
| `tc49/layout/settings_wanted` | event | any (browser) | set the point gap, `short_blocks`, `without_sensors`, the throttle silence, the sensor silence, the arrival allowance, the confirm time, the clear hold or the scale, each optional; taken by `layout` or the simulator in its place ([#1126](https://github.com/rails49/control/issues/1126), [#1131](https://github.com/rails49/control/issues/1131), [#1140](https://github.com/rails49/control/issues/1140), [#1149](https://github.com/rails49/control/issues/1149), [#1188](https://github.com/rails49/control/issues/1188), [#1286](https://github.com/rails49/control/issues/1286), [#1316](https://github.com/rails49/control/issues/1316), [rails49/.github#88](https://github.com/rails49/.github/issues/88), [rails49/.github#90](https://github.com/rails49/.github/issues/90)) |
| `tc49/layout/cv_wanted` | event | any (browser) | read or write one CV of a decoder, on the main or on the programming track ([rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/layout/cv_asked` | event | layout | a CV request `layout` passed on to the hardware ([rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/layout/cv_answered` | event | any | the answer to a CV request: the value, or why it failed ([rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/schedule/request_wanted` | event | any (browser) | a gesture: the request minus the id and depart the scheduler owns |
| `tc49/schedule/reversal_wanted` | event | any (browser) | turn a train around where it stands: its facing becomes the other run and its leading end the other value ([#1515](https://github.com/rails49/control/issues/1515)) |
| `tc49/schedule/leading_end_wanted` | event | any (browser) | change a train's leading end where it stands |
| `tc49/schedule/state/exhausted` | state | scheduler | the scenario's requests have all gone out |
| `tc49/schedule/state/facing` | state | scheduler | the run each train would make across its block, and its leading end |
| `tc49/schedule/timetable_wanted` | event | any (browser) | load the timetable of this name, or make a new one ([#1345](https://github.com/rails49/control/issues/1345)) |
| `tc49/schedule/timetable_record_wanted` | event | any (browser) | switch Record on or off ([#1345](https://github.com/rails49/control/issues/1345)) |
| `tc49/schedule/timetable_rename_wanted` | event | any (browser) | rename the loaded timetable ([#1354](https://github.com/rails49/control/issues/1354)) |
| `tc49/schedule/timetable_repeat_wanted` | event | any (browser) | set the loaded timetable's repeat ([#1368](https://github.com/rails49/control/issues/1368)) |
| `tc49/schedule/entry_wanted` | event | any (browser) | change or delete one entry of the loaded timetable ([#1354](https://github.com/rails49/control/issues/1354)) |
| `tc49/schedule/timetable_start_wanted` | event | any (browser) | start the loaded timetable, or a stopped one again ([#1353](https://github.com/rails49/control/issues/1353), [#1674](https://github.com/rails49/control/issues/1674)) |
| `tc49/schedule/timetable_stop_wanted` | event | any (browser) | stop the running timetable ([#1673](https://github.com/rails49/control/issues/1673)) |
| `tc49/schedule/state/timetable` | state | scheduler | the loaded timetable: its phase, Record and each entry's state ([#1345](https://github.com/rails49/control/issues/1345)) |
| `tc49/dispatch/request_submitted` | event | any | a request, composed and released |
| `tc49/dispatch/placement_wanted` | event | any (browser) | where a train actually is ([control's control's ADR-0039](../../control/docs/adr/0039-a-train-may-be-off-the-layout.md)) |
| `tc49/dispatch/cancel_wanted` | event | any (browser) | end one request without arriving ([control's control's ADR-0049](../../control/docs/adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md), [control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)) |
| `tc49/dispatch/arrival_wanted` | event | any (browser) | the train of an underway request is in its destination block, on a railroad run without sensors ([#1320](https://github.com/rails49/control/issues/1320)) |
| `tc49/dispatch/reorder_wanted` | event | any (browser) | move one request in the list the dispatcher serves ([control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)) |
| `tc49/dispatch/point_wanted` | event | any (browser) | a person asks for a point's position ([control's control's ADR-0068](../../control/docs/adr/0068-a-person-throws-a-point-and-the-dispatcher-drops-it-on-a-lit-road.md)) |
| `tc49/dispatch/request_admitted` | event | dispatcher | admission accepted it, with what survived pruning |
| `tc49/dispatch/request_rejected` | event | dispatcher | admission refused it, and why |
| `tc49/dispatch/request_completed` | event | dispatcher | the train arrived |
| `tc49/dispatch/request_cancelled` | event | dispatcher | the request ended without arriving, and why |
| `tc49/dispatch/route_chosen` | event | dispatcher | the route a launch fixed |
| `tc49/dispatch/move_granted` | event | dispatcher | one transit authorised |
| `tc49/dispatch/grant_refused` | event | dispatcher | a grant blocked, and by what |
| `tc49/dispatch/lock_granted` | event | dispatcher | resources claimed for a train |
| `tc49/dispatch/lock_released` | event | dispatcher | resources released |
| `tc49/dispatch/train_placed` | event | dispatcher | a placement accepted, the standing lock moved with it |
| `tc49/dispatch/placement_refused` | event | dispatcher | a placement not accepted, and why ([control's control's ADR-0092](../../control/docs/adr/0092-an-app-reads-the-roster-again-for-a-train-it-has-not-got.md)) |
| `tc49/dispatch/train_removed` | event | dispatcher | a train taken off the layout |
| `tc49/dispatch/state/moving` | state | dispatcher | whether any train has a move not yet ended, other than one no throttle holds stopped with both its sensors unknown or one on `state/overdue`, which `layout` reads to end a drain ([control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)) |
| `tc49/dispatch/state/aspects` | state | dispatcher | every signalled end's aspect |
| `tc49/dispatch/state/allocation` | state | dispatcher | the run's whole picture |
| `tc49/dispatch/state/disputed` | state | dispatcher | the blocks with a sensor whose `occupied` reading no train explained when it came ([#153](https://github.com/rails49/control/issues/153), [#1164](https://github.com/rails49/control/issues/1164), [#1492](https://github.com/rails49/control/issues/1492)) |
| `tc49/dispatch/state/unfit` | state | dispatcher | the trains the last rebuild under the same name took off the layout, and why ([#709](https://github.com/rails49/control/issues/709)) |
| `tc49/dispatch/state/broken` | state | dispatcher | the lock table's rules it found broken ([#1118](https://github.com/rails49/control/issues/1118)) |
| `tc49/curves/state/curve/<addr>` | state | curves | the speed curve of the locomotive at one address, the same both ways, the highest speed measured and its top speed, and the top speed estimated from the passes since its decoder was last set ([rails49/.github#90](https://github.com/rails49/.github/issues/90), [#1534](https://github.com/rails49/control/issues/1534), [rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/curves/decoder_wanted` | event | any (browser) | set up or adjust the decoder at one address ([rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/curves/state/setup/<addr>` | state | curves | how the last setup or adjust of the decoder at one address stands ([rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/curves/state/makes` | state | curves | the decoder makes control ships, and the CV writes refused for each ([rails49/.github#116](https://github.com/rails49/.github/issues/116)) |
| `tc49/ui/state/text/<name>` | state | any | the text a text widget shows ([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)) |
| `tc49/ui/state/toggle/<name>` | state | any (browser) | a toggle's position ([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)) |
| `tc49/ui/button/<name>` | event | any (browser) | a button was pressed ([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)) |

| Consumer | Filter(s) |
| --- | --- |
| Scheduler | `tc49/dispatch/#` **and** `tc49/schedule/#`, **and** `tc49/layout/state/clock` and `tc49/layout/state/power` where it keeps timetables |
| Dispatcher | `tc49/layout/#` **and** `tc49/dispatch/#` |
| Curves | `tc49/layout/pass_timed`, `tc49/layout/state/settings`, `tc49/curves/decoder_wanted` **and** `tc49/layout/cv_answered` |
| Layout interface | `tc49/layout/sensor`, `tc49/layout/align`, `tc49/layout/move`, `tc49/layout/withdraw_wanted`, `tc49/layout/power_wanted`, `tc49/layout/railroad_wanted`, `tc49/layout/driving_wanted`, `tc49/layout/clock_wanted`, `tc49/layout/take_wanted`, `tc49/layout/throttle_alive`, `tc49/layout/throttle_wanted`, `tc49/layout/momentum_wanted`, `tc49/layout/function_wanted`, `tc49/layout/cv_wanted`, `tc49/layout/settings_wanted`, `tc49/layout/state/power`, `tc49/dispatch/train_placed` / `train_removed`, `tc49/dispatch/state/aspects`, `tc49/dispatch/state/moving`, `tc49/dispatch/state/allocation`, `tc49/schedule/state/facing`, `tc49/curves/state/curve/+`, `tc49/occupancy/state/block_lengths`, `tc49/layout/state/device/#` **and** `tc49/layout/state/wanted/function/#` |
| Translator | `tc49/layout/state/wanted/#`, **and** `tc49/layout/cv_asked` where it serves CV requests, **and** `tc49/layout/state/railroad` where it publishes sensors, **and** `tc49/layout/state/clock` where it passes the fast clock to its hardware |
| Trace tap | `tc49/#` |

Every app but the layout interface also subscribes
`tc49/layout/state/railroad`, and acts on one thing only: a name or a stamp
other than the build it is running, which is a railroad being loaded under it
(control's ADR-0060, #688, above) — and never on a row saying `built: false`, from which
nothing was built (control's ADR-0085). A translator does so where it reads the store: one publishing
`tc49/layout/sensor` reads the names the hardware knows those sensors by out of
the drawing, and those are a railroad's (control's ADR-0063, below). One that reads
nothing does not, hardware needing no layout. The layout interface does not
either, being the row's writer: it follows
`tc49/layout/railroad_wanted` instead, which is the gesture it answers. Every
binding of it reads back its own `tc49/layout/state/power` for the
precondition on that gesture and waits for `off`, the one that drives no
hardware included: the simulator answers the band's power presses as the
layout does and comes up `off` (control's ADR-0070). Every binding reads it back for
the fast clock too, which stands while it reads `off`
([#1350](https://github.com/rails49/control/issues/1350)).

Two things the inventory has to keep true:

- **A leaf name is unique across all topics.** The trace records the leaf
  alone in its `event` field, so two topics sharing a leaf could not be told
  apart there. A row ending in `<addr>` is recorded by the leaf of the topic
  above the address, `curve` or `setup`, which is unique the same way.
- **A consumer subscribes by prefix filter, not by list** (rule 3), and
  ignores what a filter brings that it does not answer. A component's own
  filter now matches its own announcements: the dispatcher's `tc49/layout/#`
  brings it the two commands, its `tc49/dispatch/#` everything it publishes
  itself, and the scheduler's `tc49/dispatch/#` brings `request_submitted`,
  its own included. Ignoring an unrecognized leaf is rule 4 doing its
  ordinary work. The layout interface is the one exception to the
  prefix-filter shape and stays the only one. It names the topics it acts
  on — the two commands, the power a person presses, the two placement facts
  and the dispatcher's aspects — because a `tc49/layout/#` filter would hand
  it back its own sensors and its own device writes, and subscribing to the
  whole of `dispatch` would mean discarding most of what it heard. Its one
  prefix filter is `tc49/layout/state/device/#`, the observed half of the
  vocabulary below, which is a filter of the ordinary shape: the addresses
  under it are a railroad's wiring and cannot be listed. Beside it,
  `tc49/curves/state/curve/+` is one level of addresses for the same reason:
  the addresses under it are a roster's.

**What a payload carries.** Events are tied together by the request id, and
no event repeats what another has already said. An event in a request's life
carries the id and only what is *new*: `request_rejected` leaves out `depart`
and `dest`, which a reader can take from `request_submitted`, while
`request_admitted` carries the surviving ends and `pruned`, which are new.

`lock_granted` and `lock_released` carry `train` rather than the id, because
the utilization metric groups by resource. `request_completed` carries no
latency: the dispatcher has no clock to measure one, so metrics works it out
from the time stamps the trace carries. `grant_refused` carries one
`{resource, holder}` entry for each candidate route that was blocked, which is
one entry when a fixed route advances and up to `k` at a launch. That is what
lets the stall report of
[BENCHMARKS.md](../../control/docs/bench/BENCHMARKS.md#termination) be derived from the trace
rather than stored.

### Payload schemas

Every payload is a JSON object, except a widget's: that payload is raw
(`ui` below). The listings give each topic's fields in the
trace's canonical key order, which `bus.inventory` fixes. Every **state**
topic's payload leads with `at`, the stamp the bus above describes, and no
event payload carries one; it is stated once here rather than repeated on
every state row below, a widget's excepted. Every field is
**required unless marked *optional***; an enum's values are the field's whole
vocabulary, and which way an unreadable one falls is declared with it. Names
are strings throughout: a **train** as the roster names it, a **block** as the
layout names it, a **block end** as `<block>.<A|B>`, and a **transit** either
qualified as `<connection>.<transit>` or split into its two names, as each
topic states.

An **enum** is a field whose values are a closed set the contract names.
Each set has one home:

| field | home in `tc49.lib` |
| --- | --- |
| `driving` | `inventory`, `DRIVINGS` |
| `power` | `inventory`, `POWERS` |
| `power` on `device/track` | `inventory`, `SUPPLY` |
| `occupancy` | `inventory`, `OCCUPIED`, `CLEAR`, `UNKNOWN` |
| `position` | `inventory`, `CLOSED`, `THROWN` |
| `track` on a CV request | `inventory`, `CV_TRACKS` |
| `action` on `decoder_wanted` and on `state/setup` | `inventory`, `DecoderAction` |
| `state` on `state/setup` | `inventory`, `SetupState` |
| `aspect` | `inventory`, `Aspect` |
| `link` | `inventory`, `Link` |
| `reason` on `grant_refused` | `inventory`, `Refusal` |
| `reason` on `request_rejected`, and on `request_admitted`'s `pruned` | `rejection` |
| `reason` on `placement_refused` | `rejection`, `PlacementRefusal` |
| `reason` on `request_cancelled` | `cancellation` |

The closed set goes wherever the field goes: `power` is an enum on
`tc49/layout/state/power` and on the `power_wanted` gesture that asks to move
it. So a new value is a change to the contract, not a payload a reader
tolerates. Which way an unreadable value falls is the reader's choice, made by
what a drop would cost:

- An unreadable `power` on `state/power` reads as `off`, and the dispatcher
  routes nothing. Dropping it would leave the dispatcher committing over
  track whose state could not be read. An unreadable supply on `device/track`
  reads as `off` too. On `power_wanted` an unreadable `power` is dropped, and
  nothing is set ([#175](https://github.com/rails49/control/issues/175)).
- An unreadable `driving` on `state/driving` reads as `manual`, where the
  railroad comes up and under which a train no throttle holds stands; on
  `driving_wanted` it is dropped.
- An unreadable `occupancy` reads as `unknown`: the level last held stands, and
  the report counts as hearing from the sensor.
- A `point_wanted` whose `position` is neither value is dropped.
- A CV request whose `track` is neither value cannot be read: `layout` answers
  it `failed` where its `id` can be read and drops it where it cannot.
- A `decoder_wanted` whose `action` is none of the three is dropped. A setup
  row whose `action` or `state` is none of its three is dropped, and the row
  read last for that address stands.
- Any `link` but `up` reads as not up, and the railroad's power folds to
  `off`.
- An unreadable `state/moving` reads as `true`, so it never ends a drain:
  cutting the supply under a train strands it.
- The reasons on `request_rejected`, `request_cancelled`, `grant_refused`
  and `placement_refused` are read only for what a person is shown. The UI shows a reason it has no
  words for as it came.

#### `layout`

- `tc49/layout/state/railroad` — `name`: the railroad, as the store lists it;
  `built`: whether anything was built from it (below).
  One broker runs one railroad, so every other row here is about that one and
  a view reads this to know which
  ([control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)
  decision 2, as amended by
  [control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
  Written by whichever binding of the layout interface is running, from its
  constructor, that being the one app bound to a railroad: the name is the
  layout's own, and a drawing is filed under the name it declares, so there is
  no second place for it to be told from. A view reads it, loads that railroad
  from the store and subscribes the flat topic tree.
  **Every app follows it.** A name other than the one an app is running is a
  railroad being loaded while the apps run: the app built on the last one
  stops answering, the retained rows it owns are **cleared**, and it is built
  again on the new one — a cold start that happens without a restart
  (control's ADR-0060, `lib/loading.py`). **So is the same name with another stamp**
  ([#688](https://github.com/rails49/control/issues/688)): the binding
  publishes the row once per build, from its constructor, so `at` says when
  this railroad was built and is unchanged when the broker hands the row over
  again. A new `at` on the running railroad's name is that railroad built
  again from the store — after a restore wrote it — and every app following
  the row rebuilds on it, translators reading sensor names from the drawing
  and the UI among them. An app started on a railroad knows no stamp for it,
  and takes the first row naming it as the build it runs. A build under the
  same name keeps `tc49/dispatch/state/allocation` and
  `tc49/schedule/state/facing`, which say where the trains stand on steel a
  rebuild has not moved ([control's control's ADR-0071](../../control/docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).
  It keeps `tc49/schedule/state/timetable` too, so the timetable stays
  loaded ([#1352](https://github.com/rails49/control/issues/1352)). Clearing rather than republishing, because a
  desired speed for a locomotive the new railroad does not have, or occupancy
  for a block end it does not have, is a row nothing would ever republish and
  a page opened afterwards would read as current. A railroad the store cannot
  give is said on stderr and not taken: the app goes on running the one it
  has (control's ADR-0050). `tests/system/test_reload.py` holds this for every app.
  **`""` is no railroad** ([#727](https://github.com/rails49/control/issues/727)):
  a binding that **stands** publishes `{"name": ""}` each time it comes to
  stand, before it waits for a pick, and the next build's constructor
  replaces it. So a page tells "no railroad loaded" from "layout not
  running". A follower drops a row naming `""`: one standing keeps standing,
  one built on a railroad keeps running it.
  **`built: false` is a railroad named and not built**
  ([control's control's ADR-0085](../../control/docs/adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md)
  decision 4, [#889](https://github.com/rails49/control/issues/889)). `built`
  is `true` where the railroad named was built from its drawing, and a row
  naming a railroad with no `built` is malformed and dropped. `false` is a railroad whose drawing is not a **valid
  drawing**: the binding records it in the store as loaded and publishes it
  with a new `at` — after a restart on it, after a save of the loaded
  railroad, and after a pick under another name. On the steel that is a
  track plan being rebuilt, and no train should run on the last build. The
  binding goes on running what it holds — the last build in memory, or
  nothing under that name after a restart — and still answers power presses,
  so a person can drive the station by hand to test. A follower drops the
  row: it builds nothing, keeps what it holds and clears none of its rows, so
  `tc49/dispatch/state/allocation` and `tc49/schedule/state/facing` stand
  until a build under that name adopts them (control's ADR-0071). That build is the
  same name with `built: true` and a new `at`, as any rebuild is. A
  railroad the store does not have at all is still refused, as above.
- `tc49/layout/railroad_wanted` — browser-writable — `railroad`: the railroad
  to load, as the store lists it. The gesture behind the row above: a person
  chooses which railroad the apps run **while they run**, so creating one
  from the app is possible and a box wired to steel can carry more than one
  track plan over its life
  ([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
  Whichever binding of the layout interface is running answers it, that being
  the one app bound to a railroad and the writer of the state row; every other
  app follows the **state** row and never this, as the scheduler follows
  `train_placed` and never `placement_wanted`. One writing role (control's ADR-0035),
  one responder (rule 4).
  **Naming the railroad already loaded is answered like naming another**
  ([#688](https://github.com/rails49/control/issues/688)): it means "run
  what the store holds", so the binding builds it again from the store under
  the same precondition and republishes the state row with a new `at`. The
  UI publishes it after a restore, for that reason.
  **Track power off is the precondition.** It is answered only where
  `tc49/layout/state/power` reads `off`, and dropped otherwise — a refusal
  with nowhere to go, this app answering nothing, and the UI's settings dialog
  is what says why while the track has power (control's ADR-0034, control's ADR-0072).
  With the power off nothing moves and no turnout throws, and the
  person who turns it back on is the one confirming the rails match the
  drawing just loaded (control's ADR-0051, the operator as the backstop). Nothing here
  orchestrates a shutdown — turning the power off is a gesture a person
  already has, and the layout interface never writes `off` of its own accord.
  A railroad the store cannot give is refused the same way and the running
  one is unchanged.
- `tc49/layout/sensor` — `addr`, the sensor, `<block>.<end>`; `occupancy`,
  `occupied`, `clear` or `unknown`; `reason` *optional*, free text, only with
  `unknown`. Each sensor is reported at least once a second, changed or not,
  and at once on a change. An event and not retained, so after a restart
  nothing old waits on the broker and the next report says the level. Anything
  may publish it, and nothing says who sent a report or asks: `control` does not
  care which detector watches a sensor. What it asks of any publisher: it
  reports each change as soon as it sees it, with no filter in time. From the
  moment a train's nose reaches the point a sensor watches until its tail has
  left it, no `clear` lasts as long as the clear hold. `control` acts on an
  `occupied` that lasts the confirm time; a shorter one only slows or stops a
  train. A publisher sends `unknown` when it cannot say. How late a report is,
  and how much that varies, are figures of the publisher's hardware, which a
  layout owner reads off its spec sheet; the contract sets no number. `control`
  does not guard the rule on `clear`: one that lasts the clear hold under a
  train is taken for its tail
  ([rails49/.github#88](https://github.com/rails49/.github/issues/88)). A sensor
  has one publisher. `layout` does not know the sender, so a camera's `clear`
  between two `occupied` reports from another detector counts as a `clear`
  under the train. Nothing enforces this. A railroad may mix detectors across
  sensors, and [SENSORS.md](../../control/docs/SENSORS.md) is how a layout owner publishes their
  own. `layout` believes every report, dropping one whose `addr` is
  unreadable, and the page shows it, a repeat of the level already shown
  adding no line and causing no redraw.
- `tc49/layout/state/unknown_sensors` — `sensors`: a list sorted by `sensor`,
  each `{sensor, reason, reported}`. `sensor` is `<block>.<end>`. `reason` is
  free text for a person: no consumer acts on what the text says, and the page
  groups sensors whose text is equal. `reported` is a boolean, true where this sensor has reported `occupied` or `clear` since this
  `layout` started, which separates a sensor that stopped reporting from one
  never heard. Published from the constructor, so a client that joins is served
  a value ([control's control's ADR-0032](../../control/docs/adr/0032-a-joining-client-is-served-the-runs-retained-state.md)),
  and whenever the list changes. The simulator, in its place, publishes it empty
  and never changes it: it publishes the settled row,
  `tc49/layout/state/settled/sensor/<block>.<end>`, itself, and no report reaches it. Its
  consumers are the dispatcher, which takes the block of each listed sensor out
  of use, and the page, which tells a person. A dispatcher with no row yet treats
  no sensor as unknown, and a payload that cannot be read is dropped and the last
  value stands ([#1148](https://github.com/rails49/control/issues/1148)).
  `layout` lists every sensor of the drawing as it starts, a sensor reporting
  `unknown` for the confirm time, a level within that time cancelling the
  listing, and one with no report of any kind for
  `sensor_silence`, and takes off one whose `occupied` has stood for the
  confirm time or whose `clear` has stood for the clear hold; a sensor not on
  the drawing is never listed
  ([#1151](https://github.com/rails49/control/issues/1151),
  [rails49/.github#88](https://github.com/rails49/.github/issues/88)). A row that lists
  nothing new sweeps nothing, and a change sweeps
  ([#1152](https://github.com/rails49/control/issues/1152)). The page shows it
  ([#1153](https://github.com/rails49/control/issues/1153)).
- `tc49/layout/state/overdue` — `trains`: a list sorted by `train`, each
  `{train, into, reason}`. `train` is the train `layout` stopped; `into` is the
  block the move was entering, as `move` names it; `reason` is
  `no arrival for <n> s`, `<n>` the arrival allowance in force when the train
  was stopped, written as `no report for <n> s` is (`60`, not `60.0`): free text
  for a person, and no consumer branches on it. Published from the
  constructor, so a client that joins is served a value
  ([control's control's ADR-0032](../../control/docs/adr/0032-a-joining-client-is-served-the-runs-retained-state.md)),
  and whenever the list changes. The constructor runs at each build, as the app
  starts and each time a railroad is loaded, after the load has cleared the row
  with the others the binding owns
  ([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)),
  so every build starts at `trains: []`. `layout` lists the trains; the
  simulator, in its place, publishes it empty and never changes it: it keeps
  the arrival allowance and times no move. Its consumers are the dispatcher,
  which leaves a listed train out of `state/moving` and reads the row for
  nothing else, and the page, which names each listed train on the band and
  says `no arrival` under each block that names it
  ([#1192](https://github.com/rails49/control/issues/1192)). A consumer with no row yet treats no train as
  overdue, and a payload that cannot be read is dropped and the last value
  stands ([#1189](https://github.com/rails49/control/issues/1189)).
- `tc49/layout/state/set` — `transits`: a sorted list of transit ids
  (`<connection>.<transit>`), the transits whose points are **set**: every
  point the transit needs written at the position it needs, past its point gap
  since that write, and, where the point is reported (control's ADR-0097), reporting that
  position on `device/point`
  ([#1425](https://github.com/rails49/control/issues/1425)). A transit is
  listed once an `align` names it and it is set. It stays listed while every
  point that `align` asked for still lies as asked, and comes off when a later
  `align`, one naming no transit included, gives one of those points another
  position, or a reported point of it reports another position. A write of the
  position a point's last `wanted/point` row already shows moves nothing: it
  takes no transit off and starts no gap for this. Leaving the list is not tied
  to a train's crossing. Published from the constructor as `transits: []`, so a
  client that joins is served a value
  ([control's control's ADR-0032](../../control/docs/adr/0032-a-joining-client-is-served-the-runs-retained-state.md)),
  and whenever the list changes. The simulator throws no points and lists a
  transit as soon as an `align` naming it arrives. Its consumer is the
  dispatcher, which counts an aspect's depth only through listed transits and
  grants a move only over one. A consumer with no row yet treats no transit as
  set, and a payload that cannot be read is dropped and the last value stands.
- `tc49/layout/state/settled/sensor/<block>.<end>` — `addr`: the sensor,
  `<block>.<end>`, as on the topic. `occupancy`: `occupied` or `clear`. `layout`
  publishes it each time a level has stood, `occupied` for the confirm time and
  `clear` for the clear hold, the installation's two durations on
  `state/settings`
  ([rails49/.github#88](https://github.com/rails49/.github/issues/88)): a new
  level, or one that takes the sensor off `state/unknown_sensors`, which may
  equal the last and which a consumer treats as a repeat. A level has stood
  when every report of the sensor since the first report of that level said
  that level and the time has passed on `layout`'s clock; `unknown` neither
  restarts the count nor counts toward it. A flip that goes back inside its
  time publishes nothing. `unknown` is not a value of this row: while a
  sensor is listed its row stands at the last settled level, and a sensor that has
  settled no level since `layout` started has no row. A sensor not on the drawing
  gets a row like any other, judging it being the reader's, bar a name holding `+`
  or `#`, which no topic can carry. Two sensors due together publish in the
  order they came due, and nothing may depend on that order: the bus promises none
  between two topics. A cold start clears the rows, on the way up and on each load
  of a railroad, including a rebuild under the same name, so no reading from the
  last run is read as current. A row with an unreadable payload is dropped by
  whoever reads it and the last value stands
  ([#1168](https://github.com/rails49/control/issues/1168)). The simulator
  publishes what those sensors would read on steel, on its own fixed delays, a
  reading equal to its last for that sensor publishing nothing, and clears the
  rows as `layout` does; a sensor of a block a drawing names with `+` or `#` has
  no row there either
  ([#1170](https://github.com/rails49/control/issues/1170)).
- `tc49/layout/alive_confirmed` — payload `{}`. `layout` publishes it once a
  second, by the monotonic clock and not once a turn, from its loop
  while it is built on a railroad; a `layout` that is standing, or reloading
  for another railroad, publishes none, and loading needs the power off, so a
  cut then changes nothing. Something off the box watches it and **cuts track
  power when it stops**: each translator that drives trains
  ([rails49/dccex#236](https://github.com/rails49/dccex/issues/236)) and any
  device on the bus that cuts track power
  ([rails49/.github#29](https://github.com/rails49/.github/issues/29)); what
  a consumer does then is theirs. **Not retained**: a retained value would be
  handed to a late subscriber after the box had stopped. The simulator
  publishes it in `layout`'s place, because the page needs it on a simulated
  railroad too; the devices that cut track power on it are on steel boxes
  only, so there it cuts nothing. It is not a detector's event, so the
  rule below that a detector publishes no heartbeat does not reach it
  ([#716](https://github.com/rails49/control/issues/716),
  [#1113](https://github.com/rails49/control/issues/1113)).
- `tc49/schedule/scheduler_alive_confirmed`,
  `tc49/dispatch/dispatcher_alive_confirmed` — payload `{}`. Each app
  publishes its own as `layout` publishes `alive_confirmed`: once a second
  by the monotonic clock from its loop, while it is built on a railroad,
  and none while it stands. **Not retained**, for the same reason. **Not marked `browser`**:
  every page already reads `tc49/#`, and the mark would let a page say an app
  is up when it is not. Each leaf names its app, a leaf being unique across
  the inventory. The consumer is the page: while the loaded railroad is
  built, it expects both of these and `layout`'s, and names on the band
  each app it has not heard for 3 s, one never heard since the page
  connected included, until that app is heard again. With no railroad
  loaded, or one not built, it judges none. This is the one place that
  handles an app being down
  ([#1113](https://github.com/rails49/control/issues/1113)).
- `tc49/layout/power_wanted` — browser-writable — `power`: enum `on`,
  `draining` or `off`, the same closed set `state/power` below carries; any
  other value is dropped ([control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)). `layout` is what answers it, and it answers
  by writing `tc49/layout/state/wanted/track` — never by a page reaching a
  translator directly (control's ADR-0051).
  - `on`: the supply on. From `draining` it ends the drain.
  - `draining`: from `on` only, and dropped otherwise. `layout` publishes
    `state/power: draining` and keeps the supply on until
    `tc49/dispatch/state/moving` reads `false`, then writes
    `wanted/track: off`, zeroes every retained `wanted/traction` row, and
    publishes `off`.
  - `off`: the emergency stop. Applied at once in every state, with no
    guard: `wanted/track: off`, and every `wanted/traction` row zeroed.

  Whichever binding of the layout interface is running answers it, the
  simulator included: it has no translator to write to, so it states the word
  on `state/power` itself, under the same rules. While the power is not `on`
  it starts no move, and a move under way advances only while the supply is
  on, so it runs to its sensors through a drain and waits through `off`
  ([control's control's ADR-0070](../../control/docs/adr/0070-the-simulator-obeys-the-bands-power-presses.md),
  [#832](https://github.com/rails49/control/issues/832)).
- `tc49/layout/state/power` — `power`: enum `on`, `draining` or `off`
  ([control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)). An unreadable payload reads as `off`: dropping it would leave the
  dispatcher routing over track whose state could not be read. `on` and `off`
  are folded from `device/track` and the links — `off` where `device/track`
  reads `off` or a link reads `down`; `draining` is `layout`'s own, published
  on answering `power_wanted: draining` and held over the fold until the
  drain ends, no hardware being able to report one (control's ADR-0063). The simulator
  publishes `off` from its constructor, as `layout` does, and then the word
  each answered `power_wanted` commanded (control's ADR-0070). `stopped`, the emergency
  stop with the track live that [control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md) retires, is outside the set and reads
  as `off` ([#834](https://github.com/rails49/control/issues/834)).
- `tc49/layout/align` — `connection`; `transit`: bare name within the
  connection; `points`: list of `{addr, position, reported}`, `position` enum
  `closed` or `thrown`, `reported` a boolean, always present: whether the
  hardware reports where the point at that address lies, so `layout`, which
  holds no table of points, knows which points to wait for before it lists
  the transit on `tc49/layout/state/set` and which to stop a crossing train
  for. It holds no `move` for them
  ([control's control's ADR-0097](../../control/docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md),
  [#1432](https://github.com/rails49/control/issues/1432)).
  A point without `reported`, or with one that is not a boolean, fails the
  whole frame, as any other unreadable point does. `points` is `[]` where
  nothing needs throwing. The dispatcher sends one when it locks a transit to
  a train, naming it, and holds it back while the transit conflicts with an
  earlier transit of the same route that the train still holds, until the
  train releases the last of those
  ([#1430](https://github.com/rails49/control/issues/1430)). It sends one
  again, naming the same transit, when it grants a move again after `layout`
  took that move back (`move_withdrawn`). The train kept the lock, and the
  first grant's `move` used up the first `align`. `layout` waits again for
  every reported point to lie as asked before the train moves
  ([#1499](https://github.com/rails49/control/issues/1499)). A route launched
  while the railroad runs without sensors locks every transit at once, so it
  gets one per transit, in route order. `connection` and `transit`
  may both be `null`, for a throw by hand: the frame names no transit and
  `points` carries the points to set, any number of them. A frame with only
  one of the two `null` is unreadable and dropped whole
  ([control's control's ADR-0068](../../control/docs/adr/0068-a-person-throws-a-point-and-the-dispatcher-drops-it-on-a-lit-road.md)).
- `tc49/layout/move` — `train`; `connection`; `transit`: bare name, the
  grant's qualified transit split at the first `.`; `into`: the block
  entered; `last`: boolean, whether `into` is the last block of the route of
  the train's request, so that the request ends with this move
  ([#1681](https://github.com/rails49/control/issues/1681)). No speed. A frame
  whose `last` is not a boolean is unreadable and dropped whole, as a frame
  with no `into` is. The dispatcher publishes one right after each
  `move_granted` whose `aspect` is `caution` or `clear`, with that grant's
  `train` and `into`; a grant made again after `move_withdrawn` gets
  another, with the same `last`, and a grant at `stop` gets none
  ([#1664](https://github.com/rails49/control/issues/1664)). `layout` ends a
  move in a centered stop where `last` is true, the block's stop position is
  `centered`, the roster names the train and the train is shorter than the
  block. Every other move takes the far stop and arrives at the far sensor,
  so a train whose route goes on waits for its way out at the far signal of
  every block. The simulator reads `last` and does nothing with it: its
  trains reach the far sensor in every block. `layout` runs
  the train at its speed limit where its front is, from the block's fields and the far
  signal's aspect, and works out which way it goes along the track from the
  geometry and the way round each locomotive stands
  ([#1659](https://github.com/rails49/control/issues/1659),
  [docs/layout](../../control/docs/layout/README.md#the-traction-write)).
  `layout` holds a `move` that goes back out by the end its train came in at, a
  train it is driving, until that train's arrival. Where the train still
  brakes for the target of a centered stop after its arrival, `layout` holds
  the move until the `0.0` that ends that braking. It then acts on the move
  ([#1169](https://github.com/rails49/control/issues/1169),
  [rails49/.github#90](https://github.com/rails49/.github/issues/90),
  [#1663](https://github.com/rails49/control/issues/1663)).
- `tc49/layout/withdraw_wanted` — `train`; `transit`: qualified,
  `<connection>.<transit>`, the transit the train's outstanding move crosses;
  `into`: the block that move enters, as `move` names it. A transit names the
  way and not the direction, so `into` is what tells a move back over a
  transit from the one that just crossed it. Not browser-writable. The
  dispatcher publishes it in two cases, in either driving mode, and `layout`
  answers it. One: a `cancel_wanted` lands on a request with a move
  outstanding. Two: a reading on the entry sensor or the far sensor of the
  block an outstanding move enters is unexplained, and the train's nose is
  known to be short of the sensor it leaves its own block by. It is published
  once for the move: a further such reading before `layout` answers publishes
  nothing. When the nose is known to be short is in
  [GOALS.md](../../control/docs/GOALS.md#dispatching)
  ([#1499](https://github.com/rails49/control/issues/1499)). A train is driven if it was running when the move
  was acted on — the last speed `layout` wrote on some addressed car not
  `0.0`, which a decoder keeps — or if `layout` has written a non-zero speed
  to any of its addressed cars since, from the move or from a throttle. A
  running train gives a move back in two cases. One is a move held for that
  train's arrival: the ask is kept, and at the
  arrival the train is told `0.0`, the move never starts and `move_withdrawn`
  answers ([#1176](https://github.com/rails49/control/issues/1176)). Where the
  train still brakes for a centered stop's target, that is at the `0.0` its
  braking ends with. A running train also gives back a move out of block X by X's far
  sensor while its nose is short of that sensor: the train stops there, and
  `move_withdrawn` answers at once. When and how `layout` takes such a move
  back is in [layout/README.md](../../control/docs/layout/README.md)
  ([#1495](https://github.com/rails49/control/issues/1495)). Otherwise
  a move `layout` holds for an `align`, a facing, the power or
  the arrival before it
  has not been acted on and is taken back where its `into` matches too, and
  one acted on is taken back
  where the train has not been driven: the train is put back in the block it
  stood in and, unless a throttle holds it, told `0.0`. A move not there yet
  is answered at once and the train's next `move` dropped if it names that
  transit and `into`; a `train_placed` or `train_removed` clears that.
  Dropped, with no answer, where the train is running in neither of the two
  cases above, where it has been
  driven since the move was acted on, where its entry sensor has read occupied, and where
  the train already stands in the block the move enters. A frame without a
  string `into` is unreadable and dropped. The simulator answers none: it
  drives every move at once
  ([#1068](https://github.com/rails49/control/issues/1068),
  [#1076](https://github.com/rails49/control/issues/1076),
  [#1080](https://github.com/rails49/control/issues/1080)).
- `tc49/layout/move_withdrawn` — `train`, `transit`, `into`: as asked.
  Published once per withdrawal taken: the train is still in its block,
  standing or running on to that block's far sensor. Read by the dispatcher,
  which puts the train back in its block with no move. A cancelled request
  retires `revoked`. A request not cancelled, whose move the dispatcher asked
  back for an unexplained reading, stays underway and keeps its locks. The
  block the move enters is disputed, so the move is granted again once that
  block is no longer disputed, with an `align` for its transit. The dispatcher
  drops an answer that does not name the transit and `into` of an outstanding
  move, and one for a move of a request not cancelled that it did not ask back
  ([#1068](https://github.com/rails49/control/issues/1068),
  [#1080](https://github.com/rails49/control/issues/1080),
  [#1495](https://github.com/rails49/control/issues/1495),
  [#1499](https://github.com/rails49/control/issues/1499)).
- `tc49/layout/pass_timed` — `train`; `block`: the block the train passed
  through; `entry`: the end it entered by, `<block>.<A|B>`; `seconds`: a number
  above 0, the time from the entry sensor's first `occupied` report in the
  order of the move's sensors to the far sensor's first, on `layout`'s run
  clock; `length`: whole mm above 0, the
  block's length as the layout document gives it; `cars`: a whole number from
  1, how many cars the train has; `addr`: the address of the train's one
  locomotive; `fraction`: a number from −1 to 1 and not 0, the speed `layout`
  last wrote to that address, signed as written. Published by `layout` once per
  move it acted on, at the far sensor's first `occupied` report in order since
  then and before anything that report writes, where the train is on a move
  `layout` drives or whose train a throttle holds, the train has exactly one car
  of kind `locomotive` with an address, the entry sensor reported `occupied`
  first, in order, and
  the speed written to that locomotive did not change between the two reports
  and `state/power` did not read `off` between them.
  Both readings come through the same detector, so its report delay cancels,
  and the block's length is the distance between its two sensors (GLOSSARY.md,
  **Block**). The simulator publishes none: it ignores speeds.
  `tc49.lib.payload.timed_pass` reads it, and a frame it cannot read is dropped
  ([rails49/.github#90](https://github.com/rails49/.github/issues/90)). The
  `curves` app turns each into a measurement of that locomotive's speed curve.
  The stop test (`stop-test`) records the speed of the pass into the block it
  stops in.
- `tc49/layout/throttle_wanted` — browser-writable — `train`; `speed`: a
  number, scale km/h, `0` being
  stop, signed for which way the train runs — positive the way the train
  faces; `throttle`: the id of the throttle turning the lever. Applied
  where that throttle holds the train, granted move or not, while
  `state/power` reads `on` or `draining`; dropped at `off`, for a train
  `layout` holds no facing or no position for, and from any other throttle
  ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md),
  [control's control's ADR-0081](../../control/docs/adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md)).
  Which locomotive the speed reaches, and which way round it stands, is
  `layout`'s, which reads the roster: a train led by its rear is written the
  reverse speed. `tc49.lib.payload.wanted_throttle` reads
  `throttle` as a field that may be absent, and `layout` drops a frame without
  one. `at_once`: a boolean, optional, `false` where absent; a value other
  than a boolean drops the frame. Each frame says it for itself, and nothing
  is held for the frames after it
  ([#1851](https://github.com/rails49/rails49/issues/1851)). Without it the
  lever's speed is reached under momentum, `0` included: `layout`
  writes `wanted/traction` every 0.1 s while the train's speed changes, at
  the train's acceleration up, the lowest of its locomotives', and at the
  coasting rate down, the same for every train: a lowered lever coasts
  ([layout/README.md](../../control/docs/layout/README.md#the-traction-write),
  [rails49/.github#90](https://github.com/rails49/.github/issues/90),
  [#1564](https://github.com/rails49/control/issues/1564),
  [#1912](https://github.com/rails49/rails49/issues/1912)). With
  `at_once` true the speed is written at once: a `0` is `layout`'s own stop,
  `0.0` to every address of the train in that turn, in either driving mode,
  ending any change of speed under way, a braking for a centered stop's
  target included, dropping the sign held against a reversing lever and
  ending the wait for a `0` below; another speed is written in one write and
  held, with no steps. The reverser rule below holds `at_once` or not. The
  throttle's stop button sends `0` with `at_once` true; the slider never
  sends it. `braking`: a boolean, optional, `false` where absent; a value
  other than a boolean drops the frame. It says the throttle's brake is held,
  and each frame says it for itself. While it is held the train slows at its
  deceleration, the lowest of its locomotives', towards 0, whatever `speed`
  asks, and gains no speed. After a frame with `braking` false the train goes
  from the speed it has to `speed`, up at its acceleration or down at the
  coasting rate. A train braked to a stand stands as after a lever's `0`: a
  `0` writes nothing, and a lever of either sign is taken. A frame with
  `at_once` true is written at once whatever `braking` says
  ([#1913](https://github.com/rails49/rails49/issues/1913)). `shunting`: a
  boolean, optional, `false` where absent; a value other than a boolean drops
  the frame. Each frame states it. `true` puts the train in shunting where the
  magnitude of the speed `layout` last wrote for it is at or below the
  shunting speed, or where the train is already shunting;
  elsewhere it is ignored and the rest of the frame is acted on. `false` takes
  the train out of shunting at any speed. While a train shunts, `speed` is
  held to the shunting speed in magnitude, `at_once` or not; the train gains
  speed at shunting's acceleration, more slowly above its full-power speed,
  and loses speed at shunting's deceleration, with no coasting
  ([layout/README.md](../../control/docs/layout/README.md#the-traction-write));
  and `braking` has no effect. Out of
  shunting it goes on from the speed it has, at its own rates. A take starts
  with shunting off, and a release ends it. Shunting works in both driving
  modes ([#1914](https://github.com/rails49/rails49/issues/1914)). On
  the first `occupied` report from the far sensor of a granted move
  `layout` writes the train `0.0` at once, in that turn
  ([layout/README.md](../../control/docs/layout/README.md#the-traction-write)); the far sensor
  is the one at the end
  the train leaves the block by. That holds too after a move with `last`
  true into a `centered` block by a shorter train has ended with the whole
  train in, where the person drives the train on to that sensor
  ([#1663](https://github.com/rails49/control/issues/1663),
  [#1681](https://github.com/rails49/control/issues/1681)). A
  train that was running at that report then stands until the throttle sends
  `0`: until then
  each nonzero frame writes `0.0`, and the frame after the `0` drives the train
  either way. A train taken while `layout` brakes it for the target of a
  centered stop brakes on: each nonzero frame writes nothing until its `0.0`, one of the
  other sign included, and after a `0` the speed falls from the braking's
  next step at the higher of the braking's own rate and the train's
  deceleration. A take, a release, `train_placed` or `train_removed` for the
  train, and `state/power` reading `off` end the wait without a `0`
  ([#1421](https://github.com/rails49/control/issues/1421)). A frame whose
  sign is opposite to the last nonzero speed `layout` wrote for the train writes `0.0` instead, at once, and so does
  every later frame of that sign until the throttle sends `0` or `layout`
  stops the train itself. A train slowing to the lever's `0` is still running
  the way it was, so a frame of the other sign in that time is refused too
  ([control's control's ADR-0084](../../control/docs/adr/0084-a-reverser-moves-only-with-the-lever-at-0.md),
  [control's control's ADR-0088](../../control/docs/adr/0088-a-stop-the-layout-writes-frees-the-reverser-as-the-throttles-0-does.md)).
- `tc49/layout/momentum_wanted` — browser-writable — `train`; `throttle`: the
  id of the throttle holding the train; `acceleration` and `deceleration`:
  each a number above 0 and at most 500, in scale km/h per second;
  `full_power_speed`: a number above 0 and at most 500, in scale km/h.
  `layout` applies it where that throttle holds the train, and drops a frame
  that `tc49.lib.payload.wanted_momentum` cannot read, one without
  `full_power_speed`, a value out of range, and one from any other throttle,
  as it drops a `throttle_wanted` frame. Applied, the three replace the
  train's acceleration, deceleration and full-power speed until the train is
  released by anybody or the railroad is built again; then the train is back
  to its locomotives' values. Nothing saves them. A change applies from the
  next step, to a change of speed under way included, and a `0` during a
  centered stop's braking uses the higher of the braking's rate and the tuned
  deceleration ([#1566](https://github.com/rails49/control/issues/1566),
  [#1577](https://github.com/rails49/control/issues/1577)).
- `tc49/layout/state/speeds` — `speeds`: map of train to `{speed, maximum,
  throttle_maximum, acceleration, deceleration, full_power_speed, limit,
  shunting, shunting_speed}`, one entry for each train
  `layout` holds a position for and no other, `{}` where it holds none.
  `speed` is the speed `layout` last wrote for the train, in scale km/h
  rounded to 0.1, signed as `throttle_wanted` signs it: positive the way the
  train faces. 0 for a train standing. `maximum` is the train's maximum speed, in scale km/h.
  `throttle_maximum` is how fast a throttle may run the train, in scale
  km/h: 120% of `maximum` rounded up to a multiple of 5 km/h. A throttle's
  slider runs to it; `layout` caps a command only at the train's top speed
  ([#1852](https://github.com/rails49/rails49/issues/1852)).
  `acceleration` and `deceleration` are the rates in force, in scale km/h per
  second: the lowest of the train's locomotives', as `throttle_wanted` says,
  or a throttle's tuned rates while they hold (`momentum_wanted`), or
  shunting's while the train shunts, tuned or not.
  `full_power_speed` is the train's full-power speed in force, in scale
  km/h: the speed up to which it gains speed at `acceleration`, worked out
  from its locomotives' as [layout/README.md](../../control/docs/layout/README.md#the-traction-write)
  says, or a throttle's tuned one while it holds (`momentum_wanted`). It may
  be above `maximum`
  ([#1576](https://github.com/rails49/control/issues/1576),
  [#1577](https://github.com/rails49/control/issues/1577)).
  `limit` is the train's speed limit (GLOSSARY.md, **Speed limit**), in
  scale km/h rounded to 0.1: the limit `layout` drives a train to, by where
  its front is ([layout/README.md](../../control/docs/layout/README.md#the-traction-write),
  *The speed limit*). In a
  block, short of its far sensor, the block's passing speed where that
  block's far signal shows `caution` or `clear`, and its stopping speed where
  it shows `stop`. Past the far sensor, until the next block's entry sensor
  reports, the train's maximum speed. A train standing in a block with no
  move out of it has the block's stopping speed. Every value is held to
  `maximum`; a block that gives no passing speed gives `maximum`, and so does
  a train `layout` holds no block for. It is said for every train, whoever
  drives it; a train a throttle holds is not held to it
  ([#1660](https://github.com/rails49/control/issues/1660)).
  `shunting` is a boolean, whether `layout` holds the train in shunting
  (`throttle_wanted`), and `shunting_speed` the shunting speed, in scale km/h,
  the same for every train
  ([#1914](https://github.com/rails49/rails49/issues/1914)).
  Published from the constructor, so a client that joins is served a value
  ([control's control's ADR-0032](../../control/docs/adr/0032-a-joining-client-is-served-the-runs-retained-state.md)),
  and whenever a value in it changes: each step of a change of speed, a stop,
  a change of `limit` or `shunting` alone, a placement, a removal, a roster read again.
  Only `layout` publishes it; the simulator does not. No consumer is obliged
  to read it ([#1565](https://github.com/rails49/control/issues/1565)).
- `tc49/layout/driving_wanted` — browser-writable — `driving`: enum `manual`
  or `automatic`, the same closed set `state/driving` below carries; any
  other value is dropped. Accepted at any power
  ([control's control's ADR-0079](../../control/docs/adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
  `layout` answers it.
- `tc49/layout/state/driving` — `driving`: enum `manual` or `automatic`, the
  railroad's driving mode. `layout` publishes `manual` when it starts. An
  unreadable payload reads as `manual`. In `manual`, a granted move of a train
  no throttle holds writes no traction: it stands at its signal until a
  throttle takes it. In `automatic`, `layout` writes the train's speed limit
  for it. Switching to `manual`, a train `layout` is driving finishes its
  outstanding move and then stands; switching to `automatic`, each train with
  a move outstanding and no throttle is given its speed limit.
- `tc49/layout/state/clock` — `time`: integer, fast-clock seconds since
  midnight of day 0, 0 or more, with no upper limit; `speed_up`: number greater than 0, fast seconds
  per real second. `layout` publishes it once a real second, by the monotonic
  clock and at the beat of `alive_confirmed`, while a railroad is loaded, and
  none while it stands, and at once after it takes a `clock_wanted`. The
  simulator, in its place, publishes it when it is given a fast clock, read
  off its run clock once a second of that run clock: a real second live. A
  batch run (`bench`) gives it none, so no benchmark run publishes a clock and
  a replay stays byte-identical. Loading a railroad clears it with the other `layout` rows
  ([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
  A rebuild under the same name starts the new build's clock at the time the
  last build's read, day included, at its speed-up
  ([#1372](https://github.com/rails49/control/issues/1372)). A start of
  `layout` or the simulator, and a load of another railroad, start the clock
  on day 0 at the start time and speed-up the
  railroad keeps in the store, `layouts/<layout>.clock.yaml`
  ([LAYOUT.md](../../control/docs/store/LAYOUT.md)), or at the box's wall time of day at a
  speed-up of 1 where it keeps none. It counts on past midnight
  ([#1363](https://github.com/rails49/control/issues/1363)).
  **The clock stands while `tc49/layout/state/power` reads `off`** and runs
  while it reads `on` or `draining`. While it stands the row is still
  published once a second and repeats the same `time`. A railroad comes up
  `off`, so a loaded railroad's clock stands where it starts until power
  first reads `on`. When power reads `on` again the clock runs on from the
  time it stood at. Both bindings take the rule from `lib/clock_row.py`
  ([#1350](https://github.com/rails49/control/issues/1350)). The page reads it, the
  scheduler reads it for the loaded timetable's time ([#1352](https://github.com/rails49/control/issues/1352)), and a
  translator may pass it on to its hardware without acting on it; no other app
  does, and nothing in the control path may
  ([control's control's ADR-0044](../../control/docs/adr/0044-the-boundary-period-is-real-time-and-the-fast-clock-is-out-of-the-control-path.md),
  [control's control's ADR-0090](../../control/docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).
- `tc49/layout/clock_wanted` — browser-writable — at least one of `time`:
  integer, seconds since midnight of day 0, 0 or more, with no upper limit,
  which the clock takes at once; and `speed_up`: number greater than 0, which the clock runs at from
  now. A field left out leaves that part of the clock as it is. A payload with
  neither, or with a value out of range, is dropped whole, as any malformed
  gesture is. It is taken at any power. Taken while the clock stands, a `time`
  sets the time it stands at, and a `speed_up` is the rate it runs at once it
  runs ([#1350](https://github.com/rails49/control/issues/1350)). `layout`, or
  the simulator in its place, answers it, publishes `state/clock` at once and
  keeps the setting with the railroad: a new `time` as its start, rounded down
  to the minute, and the speed-up the clock now runs at. The scheduler
  writes it too, with `time` and no `speed_up`, so the clock reads on day 0
  as the timetable does: at a timetable's start time on day 0 when it
  starts one, so that time is kept as the railroad's clock start
  ([#1353](https://github.com/rails49/control/issues/1353)), at the
  clock's time of day to the second on day 0 when it makes one
  ([#1367](https://github.com/rails49/control/issues/1367)), and at the
  row's `stop.at` when a stopped timetable goes on
  ([#1674](https://github.com/rails49/control/issues/1674))
  ([control's control's ADR-0090](../../control/docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).
- `tc49/layout/take_wanted` — browser-writable — `train`; `throttle`: a
  non-empty string, the id the throttle's page minted when it opened, or
  `null` to release the train. A take of a train no throttle holds is
  applied; a take of a train another throttle holds is dropped. A take by a
  throttle already holding another train releases that train first, as `null`
  would. `null`
  releases the train whoever holds it, which is also the force release a
  panel makes. A missing `throttle` is not a release: the frame is dropped.
  Released in `manual`, the train's traction is written `0.0`. In
  `automatic` with a move outstanding and `state/power` reading `on` or
  `draining`, a running train keeps its speed where that is at or below its
  speed limit and nothing is written, and is brought down to the limit where
  it is above; where the last speed written for it is `0.0` or none, it is
  given its speed limit; a train braking for the target of a centered stop
  brakes on; otherwise
  `0.0`
  ([control's control's ADR-0081](../../control/docs/adr/0081-a-throttle-drives-outside-a-grant-and-a-release-keeps-its-speed.md),
  [control's control's ADR-0083](../../control/docs/adr/0083-a-train-released-standing-mid-move-is-given-its-grants-speed.md)).
  The id names the throttle that holds a train, not who sent a frame: any
  client may send any of these rows.
- `tc49/layout/throttle_alive` — browser-writable — `throttle`: the id. A
  throttle publishes it once a second while it holds a train. `layout`
  releases every train of a throttle it has not heard for 5 s by default,
  set per installation (`throttle_silence` on `settings_wanted`), as
  `take_wanted` with `null` would.
- `tc49/layout/state/taken` — `taken`: map of train to throttle id. A train
  the map does not name, no throttle holds. Empty when `layout` starts. Read
  an entry at a time: an unreadable entry leaves its train held by nobody,
  and an unreadable payload holds nothing.
- `tc49/layout/function_wanted` — browser-writable — `train`; `throttle`: the
  id of the throttle holding the train, a non-empty string, where missing,
  `null` or empty fails the read; `function`: a function's name as the
  catalogue gives it, a non-empty string; `on`: a boolean, any other value
  failing the read. A frame whose `throttle` does not hold the train is
  dropped. Otherwise `layout` writes the `wanted/function` row of every car
  in the train that has an address and declares a function of that name that
  is not `off`, in the train's order, each on the car's number for it — the
  first in the car's declared order where it has two — with `value` set to
  `on` ([#1097](https://github.com/rails49/control/issues/1097)). A train the
  roster does not name, or a name no addressed car of the train declares
  other than as `off`, is dropped with a log line. Accepted at any power and
  in either driving mode. Nothing else writes a function row, with two
  exceptions. When `layout` lets go of a train (a release, `take_wanted` with
  `throttle: null`, a silent throttle), each of the train's **momentary**
  functions that `state/functions` says is on is written off, on each row a
  press of its name writes that is on
  ([#998](https://github.com/rails49/control/issues/998)). Each time the
  railroad is built, each function that is `off` (GLOSSARY.md, **Function**)
  on a car of the roster that has an address, in a train or not, is written
  off on each number it is `off` on
  ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
  Otherwise the rows of latching and momentary functions stay as they are
  through `train_removed`, a cut and a restart
  ([#849](https://github.com/rails49/control/issues/849)).
- `tc49/layout/state/functions` — `functions`: map of train to a map of
  function name to boolean, `true` where any `wanted/function` row a press
  of that name writes has `value` `true`. A train or name with no such row is
  absent, which reads off. Empty when `layout` starts, and published again whenever a
  `wanted/function` row it knows of changes: its own writes, and the retained
  rows a bus that outlived it hands back at start, so a light a decoder still
  has on shows on after a restart. An unreadable row is skipped.
- `tc49/layout/state/settings` — every field always present, a value nobody
  has set being its default:
  - `point_gap`: number, seconds, `0` to `5`, the time `layout` waits after
    a point command before it sends the next point command or lets go the
    move waiting on it; `0` is no wait. The gap the railroad keeps in the
    store, `layouts/<layout>.settings.yaml` ([LAYOUT.md](../../control/docs/store/LAYOUT.md)),
    or `0.5` where it keeps none.
  - `short_blocks`: boolean, the railroad's: whether a route may end in or
    pass through a block shorter than the train. A train sent so stands with
    its tail outside the block, over the points behind it, and holds the
    transit it came in by, and any block its tail still covers, until its
    tail is seen to clear the entry sensor. A placement is refused on a
    shorter block whatever this says. Kept in
    `layouts/<layout>.settings.yaml`, or `false` where it keeps none
    ([#1286](https://github.com/rails49/control/issues/1286)). `layout` and
    the simulator keep and say it and run on nothing; the dispatcher routes
    and admits on it, and a row whose `short_blocks` does not read leaves the
    value it held
    ([#1287](https://github.com/rails49/control/issues/1287)).
  - `without_sensors`: boolean, the railroad's: whether the railroad runs
    without sensors. While `true` the dispatcher ignores sensor readings,
    locks a request's whole route and sets its points when the request
    starts, and grants no move. A person drives each train with a throttle
    and says where it is. Kept in `layouts/<layout>.settings.yaml`, or
    `false` where it keeps none
    ([#1316](https://github.com/rails49/control/issues/1316)). A change of
    the value the dispatcher holds, either way, ends every request
    `revoked`; each train keeps what it occupies
    ([#1321](https://github.com/rails49/control/issues/1321)).
  - `throttle_silence`: number, seconds, `2` to `60`, how long a throttle
    holding a train may go unheard before `layout` lets go of its trains.
    The installation's, kept in `installation.yaml` at the store root, or 5
    where it keeps none: it does not change with the railroad, though like
    the rest it is on the row only while one is loaded
    ([#1130](https://github.com/rails49/control/issues/1130),
    [#1132](https://github.com/rails49/control/issues/1132)).
  - `sensor_silence`: number, seconds, `2` to `60`, how long a sensor may go
    unheard. The installation's as the throttle silence is, kept beside it in
    `installation.yaml`, or 3 where it keeps none: a report comes at least
    once a second, so one missed report is not a failure. `layout` lists a
    sensor on `state/unknown_sensors` once it has been unheard this long
    ([#1149](https://github.com/rails49/control/issues/1149),
    [#1151](https://github.com/rails49/control/issues/1151)).
  - `confirm_time`: number, seconds, `0` to `5`, how long an `occupied` or
    `unknown` reading must stand before `layout` ends a move on it, publishes
    it on `state/settled/sensor` or lists the sensor on
    `state/unknown_sensors`. Slowing or stopping a train does not wait for
    it. The installation's as the sensor silence is, kept beside it in
    `installation.yaml`, or 0.3 where it keeps none. `0` is no wait
    ([rails49/.github#88](https://github.com/rails49/.github/issues/88)).
  - `clear_hold`: number, seconds, `0` to `5`, how long a `clear` reading
    must stand before `layout` acts on it. The installation's too, or 1 where
    it keeps none. `0` is no wait.
  - `arrival_allowance`: number, seconds, `5` to `600`, how long a move
    `layout` drives may run without arriving before it stops the train. One
    for each move, not each block. The installation's, kept beside the two
    silences in `installation.yaml`, or 60 where it keeps none: it covers the
    transit and a whole block at its stopping speed to the far sensor, and leans long
    since nothing retries a false stop
    ([#1157](https://github.com/rails49/control/issues/1157),
    [#1188](https://github.com/rails49/control/issues/1188)). `layout` stops
    and lists on `state/overdue` a train that has run this long without
    arriving, the allowance in force read at each check
    ([#1190](https://github.com/rails49/control/issues/1190)).
  - `scale`: string, one of `Z`, `N`, `TT`, `H0`, `S`, `0`, `1`, `G`, the
    installation's scale: Z 1:220, N 1:160, TT 1:120, H0 1:87, S 1:64, 0
    1:45, 1 1:32, G 1:22.5. It turns a speed in scale km/h into mm/s on the
    track. The installation's as the sensor silence is, kept beside it in
    `installation.yaml`, or `N` where it keeps none. A model's own `scale` in
    the catalogue is not read for this
    ([rails49/.github#90](https://github.com/rails49/.github/issues/90)).

  `layout` publishes it as a railroad is loaded; at once after it takes a
  `settings_wanted`; and none while it stands. The simulator, in its place,
  publishes it the same way, from the same documents and at the same
  defaults ([#1140](https://github.com/rails49/control/issues/1140)).
  Loading a railroad clears it with the other `layout` rows
  ([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
  The page shows the gap in the Settings
  dialog's Points section, the throttle silence in its Throttles section and the sensor silence, the arrival
  allowance, the confirm time and the clear hold in its Sensors section, and
  the scale in its Scale section
  ([#1134](https://github.com/rails49/control/issues/1134),
  [#1142](https://github.com/rails49/control/issues/1142),
  [#1149](https://github.com/rails49/control/issues/1149),
  [#1192](https://github.com/rails49/control/issues/1192),
  [rails49/.github#88](https://github.com/rails49/.github/issues/88),
  [rails49/.github#90](https://github.com/rails49/.github/issues/90));
  `layout` holds the gap and the silence it says
  ([#1125](https://github.com/rails49/control/issues/1125),
  [#1127](https://github.com/rails49/control/issues/1127)).
- `tc49/layout/settings_wanted` — browser-writable — any of these fields, at
  least one:
  - `point_gap`: number, seconds, `0` to `5`.
  - `short_blocks`: boolean, `true` or `false` and nothing like them: `0`,
    `1`, `"true"` and `null` are not
    ([#1286](https://github.com/rails49/control/issues/1286)).
  - `without_sensors`: boolean, `true` or `false` and nothing like them, as
    `short_blocks` ([#1316](https://github.com/rails49/control/issues/1316)).
    A change ends every request `revoked`
    ([#1321](https://github.com/rails49/control/issues/1321)).
  - `throttle_silence`: number, seconds, `2` to `60`.
  - `sensor_silence`: number, seconds, `2` to `60`.
  - `arrival_allowance`: number, seconds, `5` to `600`.
  - `confirm_time`: number, seconds, `0` to `5`.
  - `clear_hold`: number, seconds, `0` to `5`.
  - `scale`: string, one of `Z`, `N`, `TT`, `H0`, `S`, `0`, `1`, `G`.

  A field left out keeps its value. A payload with none of the nine, with
  an unknown field, or with
  any value out of range is dropped whole, as any malformed gesture is. It
  is also dropped while no railroad is loaded. Taken whatever track power
  and the run are doing, and a change needs no rebuild. `layout` uses the
  gap from the next `align` and the silence from its next check of who has
  gone silent, publishes `state/settings` at once, and keeps the gap,
  `short_blocks` and `without_sensors` with the railroad and the two
  silences, the arrival allowance, the confirm time, the clear hold and the
  scale with the installation
  ([#1132](https://github.com/rails49/control/issues/1132),
  [#1149](https://github.com/rails49/control/issues/1149),
  [#1188](https://github.com/rails49/control/issues/1188),
  [rails49/.github#88](https://github.com/rails49/.github/issues/88),
  [rails49/.github#90](https://github.com/rails49/.github/issues/90)). The
  simulator, in its place, takes it by the same rule, says `state/settings`
  at once and keeps each where `layout` keeps it, and runs on none of the
  gap, the silences, the allowance, the confirm time, the clear hold and the
  scale: it sends no point command, holds no throttle and times no move
  ([#1140](https://github.com/rails49/control/issues/1140)). The page
  publishes the gap from the Settings dialog's Points section, the throttle
  silence from its Throttles section and the sensor silence, the arrival allowance, the confirm time and
  the clear hold from its Sensors section, and the scale from its Scale
  section, each commit carrying the one field committed
  ([#1126](https://github.com/rails49/control/issues/1126),
  [#1131](https://github.com/rails49/control/issues/1131),
  [#1134](https://github.com/rails49/control/issues/1134),
  [#1149](https://github.com/rails49/control/issues/1149),
  [#1192](https://github.com/rails49/control/issues/1192),
  [rails49/.github#88](https://github.com/rails49/.github/issues/88),
  [rails49/.github#90](https://github.com/rails49/.github/issues/90)).
- `tc49/layout/cv_wanted` — browser-writable — a request to read or write one
  CV of a decoder (GLOSSARY.md, **CV**). `id`: a non-empty string the asker
  makes, unique among its own requests and with a random part, so that no two
  askers make the same one; `track`: enum `main` or `programming`
  (GLOSSARY.md, **Programming track**); `addr`: *optional*, the decoder's
  address as a car's `addr` gives it, a non-empty string, given with `main`
  and never with `programming`; `cv`: a whole number from 1 to 1024; `value`:
  *optional*, a whole number from 0 to 255. With `value` the request is a
  write, and without it a read. A field that is present and is not as stated
  makes the request unreadable: `true` and `5.0` are not whole numbers, and
  `null` is no value. `layout` is the one responder. It publishes a request
  it can read as `cv_asked`. It answers these itself on `cv_answered` with
  `failed`, and publishes no `cv_asked`: a read with `track` `main`; a write
  with `track` `main` and no `addr`; a request with `track` `programming` and
  an `addr`; a write with `track` `main` while `state/power` does not read
  `on`; and a write with `track` `main` to an address it last wrote a
  `wanted/traction` other than `0.0` for, an address it has written none for
  counting as standing. A request it cannot read it answers `failed`, with no
  `cv`, where the `id` can be read, and drops where it cannot. It keeps
  nothing about a request after passing it on. Under the simulator nothing
  reads a request, and no answer comes. The stock view and `curves` publish
  it ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
  `tc49.lib.cv_request.cv_request` reads it.
- `tc49/layout/cv_asked` — what `layout` asks of the hardware: a `cv_wanted`
  it passed on. `id`, `track`, `addr`, `cv`, `value`: as the request gave
  them, and no other field. Not browser-writable. `layout` is its only
  writer. A translator subscribes it, does what it asks and answers on
  `cv_answered`. It is an event and not a row of the device vocabulary:
  nothing is retained, a translator that connects later is not handed it,
  and one that reconnects does not do it again
  ([Device vocabulary](#device-vocabulary)). What a translator does with one,
  and how long it waits for its hardware, is in that translator's own
  repository. `tc49.lib.cv_request.cv_request` reads it.
- `tc49/layout/cv_answered` — the answer to one CV request. `id`: the
  request's; `cv`: the request's, left out only of a `failed` answer to a
  request that could not be read; `value`: *optional*, a whole number from 0
  to 255, absent on a failure; `failed`: *optional*, free text for a person,
  a non-empty string, present on a failure only. An answer has `value` or
  `failed`, never both and never neither. Not browser-writable. Its writers
  are whatever serves the request and `layout` for a request it refuses, and
  no consumer depends on which of them wrote one. On the programming track
  `value` is what the decoder acknowledged: the value read, or the value
  written and verified. On the main `value` is the value sent, and nothing
  says the decoder took it. No answer is promised: an asker that has none
  within 15 s of publishing a request counts the request failed
  (`tc49.lib.cv_request.ANSWER_LIMIT_S`). An asker takes the answer whose
  `id` it is waiting for and ignores every other: another asker's, a repeat,
  and one that comes after its 15 s. An answer that cannot be read is
  dropped. `tc49.lib.cv_request.cv_answer` reads it.

#### `schedule`

The twenty-six browser-writable rows — the nine here, the five under
`dispatch`, the eleven under `layout` above and the one under `curves`
below — are where rule 4 bites hardest: each
payload is read defensively, and one that fails the read is dropped.

- `tc49/schedule/request_wanted` — browser-writable — `train`; `dest`: list,
  each entry a block or a block end, a bare block meaning either end. The
  request the scheduler submits names both ends of a bare block.
- `tc49/schedule/reversal_wanted` — browser-writable — `train`. The
  scheduler turns that train's facing to the other run across its block and
  changes its leading end to the other value, in one message on the facing
  topic (GLOSSARY.md, **Facing**, **Leading end**). It applies in every
  block, a terminal block included. Dropped for a train the scheduler holds
  no facing for, for one with a request in flight, and for one with a
  granted move it has not yet been recorded at the end of. One that was
  applied is recorded in a timetable as a turn-round.
- `tc49/schedule/leading_end_wanted` — browser-writable — `train`. The
  scheduler changes that train's leading end to the other value and leaves
  its facing (GLOSSARY.md, **Leading end**). It is for a train put on the
  track the other way round. Dropped where `reversal_wanted` is dropped: for
  a train the scheduler holds no facing for, for one with a request in
  flight, and for one with a granted move it has not yet been recorded at
  the end of. It is not recorded in a timetable.
- `tc49/schedule/state/exhausted` — `exhausted`: boolean, `true` once the
  scenario's requests have all gone out.
- `tc49/schedule/state/facing` — `facing`: map of train to the run it would
  make across its block, `<block>.A-to-B` or `<block>.B-to-A`; a train facing
  `<block>.A-to-B` would depart through that block's B end (GLOSSARY.md,
  **Facing**). `leading`: map of train to its leading end, `head` or `rear`
  (GLOSSARY.md, **Leading end**). The two maps name the same trains and
  change in one message. A reader takes a train named in one map and not the
  other, or whose leading end is neither word, as a train with no facing. A
  move changes the facing when the dispatcher records the train in the block
  entered, not at the grant, and never changes the leading end. The one change
  at a grant is a turn: a train whose nose is at the buffer of a terminal
  block, granted a move out of it, gets the other run and the other leading
  end ([#1518](https://github.com/rails49/control/issues/1518)). A bare end
  letter is refused rather than read, the row losing that train's facing
  rather than turning it round. Kept through a rebuild under the same
  railroad name and adopted as after a restart; cleared when another railroad
  is loaded ([control's control's ADR-0071](../../control/docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).
- `tc49/schedule/timetable_wanted` — browser-writable — `timetable`: a name,
  text and not empty; `new`: `true`, or left out. With `new` the scheduler
  makes a new timetable of that name, in place of the one loaded and of a
  stored one of that name, and publishes `tc49/layout/clock_wanted` with the
  clock's time of day on day 0. It is dropped unless `tc49/layout/state/power`
  reads `off`, and until the scheduler has read a clock row and an
  allocation row. A name the timetable document does not take, one with a
  `/` or a leading `.`, is dropped. Without `new` the scheduler loads the
  timetable of that name from the store, in place of the one loaded. A
  load is dropped unless power reads `off`, and until the scheduler has
  read an allocation row. A name the store has no document for, and a
  document that does not read, drop the gesture and leave what was
  loaded. A load cancels no request. After the `state/timetable` row that
  names the loaded timetable, each train its `trains` name that stands in
  its start block facing the other run than recorded, with no request in
  flight, is turned: one `state/facing` row changes its facing and its
  leading end, as `reversal_wanted` does. The turn adds no entry
  ([#1345](https://github.com/rails49/control/issues/1345), [#1352](https://github.com/rails49/control/issues/1352), [#1353](https://github.com/rails49/control/issues/1353), [#1517](https://github.com/rails49/control/issues/1517)).
- `tc49/schedule/timetable_record_wanted` — browser-writable — `record`:
  boolean. Switches Record of the loaded timetable. Dropped where none is
  loaded ([#1345](https://github.com/rails49/control/issues/1345)).
- `tc49/schedule/timetable_rename_wanted` — browser-writable — `to`: a name,
  text and not empty. The scheduler writes the loaded timetable's document
  under that name, then deletes the one under the old name, and
  `state/timetable` names the new one. Dropped where no timetable is loaded,
  where the name is one the timetable document does not take, and where the
  store has a timetable of that name, the loaded one's own name included
  ([#1345](https://github.com/rails49/control/issues/1345), [#1354](https://github.com/rails49/control/issues/1354)).
- `tc49/schedule/timetable_repeat_wanted` — browser-writable — `repeat`:
  text, a length in the time form
  ([LAYOUT.md](../../control/docs/store/LAYOUT.md#timetable-schema)), greater than 0: `03:00`,
  `1d00:00`. Not retained. The scheduler sets the loaded timetable's
  `repeat` and writes the document to the store, and `state/timetable` shows
  the new `repeat`. Taken in `starting`, `running` and `stopped`. In
  `running`, every entry's `round` moves by the same number, _r_ − _R_:
  _R_ is the clock's round under the old repeat and _r_ under the new one,
  each the whole repeats from `start` to the clock, 0 with the clock
  before `start`. Where that would put an entry below round 0, every entry
  moves by minus the lowest `round` instead. An entry's `state`, `request`
  and `ended` stay. In `stopped` the rounds move the same way, with
  `stop.at` read in place of the clock
  ([#1673](https://github.com/rails49/control/issues/1673)). In `starting`
  after a load the rounds stay. Dropped unless `tc49/layout/state/power`
  reads `off`, where no timetable is loaded, and where an entry would fall
  at or after `start` plus `repeat`
  ([#1368](https://github.com/rails49/control/issues/1368), [#1373](https://github.com/rails49/control/issues/1373)).
- `tc49/schedule/entry_wanted` — browser-writable — `was`: an entry as
  `state/timetable` lists it, with the document's fields only: `at`, `train`,
  `to` or `turn`, and `dwell` and `description` where it has them. `now`: an
  entry in the same form, or `null` to delete. Entries carry no id, so `was`
  names the entry by what it reads now.
  - The scheduler changes the first entry equal to `was` in every field, a
    `dwell` left out being 0 and a `description` left out being empty.
  - `at` in `was` and `now` is text in the time form
    ([LAYOUT.md](../../control/docs/store/LAYOUT.md#timetable-schema)).
  - A changed `at` moves the entry to its place in the order, after the last
    entry at or before its new time.
  - The entry keeps its `state`, `request` and `ended`. An entry that has
    gone out is changed or deleted in the timetable and its request is left
    alone: nothing is cancelled or submitted. An entry not yet out is due at
    its new time.
  - It is taken in every phase, with Record on or off and at any power
    value. A changed `to` or `train` is not refused.
  - Dropped where no entry equals `was`, where `was` or `now` is no entry the
    timetable document takes ([LAYOUT.md](../../control/docs/store/LAYOUT.md#timetable-schema)),
    which a `state`, `request` or `ended` field makes it, where `now` is
    left out, and where the `at` of `now` is outside the repeat: before
    `start`, or at or after `start` plus `repeat`
    ([#1345](https://github.com/rails49/control/issues/1345), [#1354](https://github.com/rails49/control/issues/1354), [#1365](https://github.com/rails49/control/issues/1365)).
- `tc49/schedule/timetable_start_wanted` — browser-writable — no fields.
  Starts the loaded timetable while its phase is `starting`, whatever power
  reads, whether or not a request to a start block is still out, and
  wherever its trains stand: the scheduler publishes
  `tc49/layout/clock_wanted` with the timetable's start time on day 0, or
  with `stop.at` where the row has `stop`, and the phase is `running`.
  Before that, and before any entry is released, each train in its start
  block facing the other run than recorded is turned, as at a load. Where
  the row has `stop`, the requests to start blocks still out leave
  `positioning` and stay in flight, and nothing follows their ending. In
  `stopped` the phase becomes `starting`, `stop` stays in the row, and
  each train that stands in another block than its start block is sent
  there, as at a load
  ([#1674](https://github.com/rails49/control/issues/1674)). Dropped in
  `running`, where none is loaded, and in `stopped` before the scheduler
  has read an allocation row
  ([#1353](https://github.com/rails49/control/issues/1353), [#1517](https://github.com/rails49/control/issues/1517), [#1674](https://github.com/rails49/control/issues/1674)).
- `tc49/schedule/timetable_stop_wanted` — browser-writable — no fields: a
  page sends `{}`. Not retained. Stops the loaded timetable while its phase
  is `running`: the phase is `stopped` and `state/timetable` has `stop`.
  Nothing is cancelled and nothing is written to the store. The requests
  to start blocks still out after a load leave `positioning` and stay in
  flight, and nothing follows their ending
  ([#1670](https://github.com/rails49/control/issues/1670)). Dropped in any
  other phase, where none is loaded, and after a restart of the scheduler
  until it has read a clock row and an allocation row
  ([#1673](https://github.com/rails49/control/issues/1673), [#1670](https://github.com/rails49/control/issues/1670)).
- `tc49/schedule/state/timetable` — the loaded timetable. The scheduler
  publishes it when it changes, not each second, and only where it keeps
  timetables: a run of the test harness or the bench has no such row.
  - `timetable`: the loaded timetable's name, or `null`, in which case no
    other field is present.
  - `phase`: `starting`, `running` or `stopped`. A new timetable is
    `running` at once. A timetable a person loads is `starting` until it
    starts: when power reads `on`, `positioning` is empty and each train
    that has a start block and is on the layout stands in it, or at
    `timetable_start_wanted`. The row that reads `running` goes out before
    the frames of any entry released then
    ([#1670](https://github.com/rails49/control/issues/1670)). A train's
    start block is the one `stop.trains` gives it where the row has `stop`,
    and the one `trains` gives it otherwise. A train `stop.trains` does not
    name has none while the row has `stop`. A train stands in the block
    `tc49/dispatch/state/allocation` names for it, whichever way it faces.
    A train that row's `crossing` names stands in no block, and a train off
    the layout is not waited for. So a train whose request to its start
    block was rejected or cancelled holds the start until a person drags or
    places it there. A running timetable repeats every `repeat` and never
    ends. It stays loaded until another is loaded or made.
    A `running` timetable is `stopped` at `timetable_stop_wanted`. While
    `stopped` no entry is released, and a clock row moves no entry to
    `held` or to its next round. A drag adds no entry and a turn-round none,
    whatever `record` reads, and no train is added to `trains`.
    `timetable_record_wanted`, `entry_wanted` and `timetable_rename_wanted`
    are taken, and `timetable_repeat_wanted` with power `off`, its rounds
    moving as in `running` with `stop.at` read in place of the clock. A load
    or a new timetable, with power `off`, replaces it. Power `on` changes
    nothing ([#1673](https://github.com/rails49/control/issues/1673)).
    A `stopped` timetable is `starting` at `timetable_start_wanted`, and
    what holds in `stopped` holds until it goes on. Where no train is to be
    sent back and power reads `on`, it goes on in the same message, and no
    row reads `starting`. When it goes on the clock is set to `stop.at`,
    every entry keeps its round, state, request and ending, and `stop`
    leaves the row. A train `stop.trains` did not yet name is not added
    ([#1674](https://github.com/rails49/control/issues/1674)).
  - `record`: boolean, whether a drag or a turn-round adds an entry. Off
    after a load.
  - `start`: `"HH:MM"`, a time on day 0: the clock's time when the timetable
    was made, rounded down to the minute.
  - `repeat`: text, a length in the time form
    ([LAYOUT.md](../../control/docs/store/LAYOUT.md#timetable-schema)), greater than 0: the time
    from `start` to where the timetable begins again. A new timetable has
    `1d00:00`. A restart takes it from the row.
  - `trains`: map of train to `{at, facing}`, the block each train stood in
    when the timetable was made and `A-to-B` or `B-to-A`. A train off the
    layout is left out.
  - `positioning`: the ids of the requests to start blocks not yet ended.
    At a load, and at `timetable_start_wanted` in `stopped`, the scheduler
    submits one for each train that has a start block and stands in
    another block: an ordinary `request_submitted`, composed as
    a drag is, whose `dest` is `<block>.A` where its start block's facing
    is `A-to-B` and `<block>.B` for `B-to-A`. Where the dispatcher
    rejects it as `unreachable`, the scheduler submits a second to both
    ends of the block. Where that is rejected as `unreachable` too, the
    scheduler turns the train, in one facing row, and then submits a third
    to both ends of the block, which departs by the end the turned facing
    gives. Where the third is rejected as `unreachable`, the scheduler
    turns the train back and submits nothing more. Any other rejection,
    and a cancellation, is followed by nothing. A second or a third id is
    listed before the one rejected leaves the list
    ([#1675](https://github.com/rails49/control/issues/1675)). A train in
    its start block, whatever its facing, and a train off the layout get
    none. An id leaves the list when its request ends, however it ends.
    Where the train then stands in its start block facing the other run
    than recorded, it is turned, as at a load. At a stop, and when the
    timetable goes on after a stop, every id leaves the list. Those
    requests stay in flight, and nothing follows their ending: no turn, and
    no further request after an `unreachable` rejection. So the list is
    empty in `stopped`. After a load an id stays listed when the timetable
    goes on, and is followed as above
    ([#1674](https://github.com/rails49/control/issues/1674), [#1670](https://github.com/rails49/control/issues/1670)).
  - `entries`: the entries in order of `at`, each with the document's fields
    ([LAYOUT.md](../../control/docs/store/LAYOUT.md#timetable-schema)): `at`, text in the time
    form, `train`, `to` or `turn`, and `dwell` and `description` where it has
    them. A recorded drag at clock time _c_ is at `start` plus
    ((_c_ − `start`) mod `repeat`), rounded down to the minute: `1d00:01`
    with a start of 23:58 and the clock at 00:01. Each also has
    - `state`: `later`, `held`, `out`, `ended`, `rejected`, `cancelled` or
      `skipped`. A recorded drag is `out` and follows its request: `ended`
      at `request_completed`, `rejected` at `request_rejected`, `cancelled`
      at `request_cancelled`. A recorded turn-round is `ended`. In a
      `running` timetable an entry is `later` while the clock has not
      reached its due time in its round, `at` plus `round` × `repeat`, and
      `held` while it is due and waits on an entry of its train before it
      in (round, position) order, the dwell of the train's entry before it,
      or, for a turn-round, a request in flight. Released, an entry with
      `to` is `out` as an ordinary `request_submitted`, chained `after` the
      train's latest request in flight where it has one, and a turn-round
      is `ended`. An entry for a train off the layout is `skipped`. While
      the row has `stop`, an entry's state is ruled with `stop.at` read in
      place of the clock, so a stop changes no entry's state and a clock
      row changes nothing. An entry due at `stop.at` that only the stop
      keeps back is `held`, also where the request it waited on ends while
      stopped ([#1673](https://github.com/rails49/control/issues/1673)).
    - `round`: integer from 0, the round its `state` is for
      ([#1367](https://github.com/rails49/control/issues/1367)). An entry
      that has `ended`, `rejected`, `cancelled` or `skipped` is `later` in
      the next round once the clock reaches the start of that round,
      `start` plus (`round` + 1) × `repeat`. One in another state stays in
      its round until it is in one of those, and moves at once where the
      next round has begun. A recorded drag is `out` in round
      ⌊(_c_ − `start`) / `repeat`⌋, 0 with the clock before `start`.
    - `request`: the id of the request it went out as, on an entry with `to`
      that has gone out.
    - `ended`: the clock's time at the arrival, in seconds since midnight
      of day 0, where it ended by arrival. It is kept when the entry moves
      to its next round, until it goes out again, as the dwell before the
      train's next entry runs from it. An entry that ends by arrival while
      the row has `stop` has `stop.at` here.
  - `stop`: where the timetable was stopped. In the row from a stop until
    the timetable next goes on, and left out in `running` and in `starting`
    after a load. An object of
    - `at`: text in the time form, day included
      ([LAYOUT.md](../../control/docs/store/LAYOUT.md#timetable-schema)): the clock's time at
      the stop, rounded down to the minute.
    - `trains`: map of train to `{at, facing}`, as `trains` has them: where
      each train stood at the stop. At the stop it names each train
      `trains` names that is on the layout and has no request in flight,
      in the block `tc49/dispatch/state/allocation` names and the facing
      `state/facing` holds. A train with requests in flight, whoever
      submitted them, is added when the last of them ends, however it ends,
      in the block and facing `state/facing` then holds. A request
      submitted after the stop does not hold it back. A train off the
      layout is left out ([#1673](https://github.com/rails49/control/issues/1673)).

  Kept through a rebuild under the same railroad name, and cleared when
  another railroad is loaded, as `state/facing` is. After a restart the
  scheduler adopts the row and reads the document from the store. Where the
  two differ the row's entries are kept, each with its round and state. A
  row it cannot read, or a name the store has no document for, leaves no
  timetable loaded. An entry that is
  `out` whose request the first `tc49/dispatch/state/allocation` row does
  not list in `requests` becomes `ended`, with no `ended` time, and an id
  in `positioning` that row does not list is dropped from it
  ([#1345](https://github.com/rails49/control/issues/1345), [#1352](https://github.com/rails49/control/issues/1352), [#1353](https://github.com/rails49/control/issues/1353)).
  The phase and `stop` are the row's, so a `stopped` timetable stays
  stopped, and a `starting` one waits as it did. A `stopped` row without
  `stop`, and a `running` row with one, leave no timetable loaded. A train
  `stop.trains` did not yet name is not added after a restart
  ([#1673](https://github.com/rails49/control/issues/1673)).

#### `dispatch`

- `tc49/dispatch/request_submitted` — `id`: opaque unique string
  ([control's control's ADR-0033](../../control/docs/adr/0033-a-request-id-is-unique-not-meaningful.md)); `train`;
  `depart`: the block end the train departs through, or `null` with `after`;
  `dest`: list of arrival block ends, at least one; `after` *optional*: the
  id of the train's request this one follows, so that it starts where that
  one ends. A request with `after` is admitted and goes in the list, and is
  not routed until the request it follows has arrived. Its departure end is
  then the end of the arrival block opposite the end the train came in
  through, so the train carries on the way it was going. In a terminal
  block that end is the buffer, and the request departs by the block's
  connected end, the one the train came in through; the scheduler turns
  the train when that move is granted
  ([#1523](https://github.com/rails49/control/issues/1523)). Where
  the request it follows is cancelled underway and this one was chained
  after it once the cancel was asked, it departs the same way from the block
  the train stops in, or by the end the cancelled request departed by where
  the train never left its origin. Where the request it follows ends any
  other way, by rejection, by cancellation while it waited or underway
  before this one was chained, or by a placement or a removal, it is
  cancelled `revoked`
  ([#836](https://github.com/rails49/control/issues/836),
  [control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
  An `after` that names no request of the same train the dispatcher has
  admitted or answered, or that comes with a `depart`, is rejected
  `malformed`; one naming a request that has already ended is settled at
  admission as above. The scheduler composes a drag with `after` wherever
  the train has a request in flight, naming the latest of them
  ([#827](https://github.com/rails49/control/issues/827)).
- `tc49/dispatch/placement_wanted` — browser-writable — `train`; `block`:
  block name, or `null` for off the layout. The key's presence is
  load-bearing: a payload without `block` fails the read, while an explicit
  `null` is a positive statement
  ([control's control's ADR-0039](../../control/docs/adr/0039-a-train-may-be-off-the-layout.md)). A block is
  accepted at any power where it is **free**: no other train's lock on it,
  and on no other active train's remaining route (`DispatchState.free()`).
  The placed train's own route is no claim, since an accepted placement
  cancels it first. Nor is the block it stands in: placed there, the train's
  requests are cancelled `displaced`, the active one releasing everything
  but that block, and `train_placed` names the train and that block. The
  block's lock, the train's facing and its leading end do not change
  ([#1440](https://github.com/rails49/control/issues/1440)). Length is not
  judged: the person says where the train stands, and a train longer than
  the block is placed there
  ([#1597](https://github.com/rails49/control/issues/1597)).
  A placement not accepted is answered on `placement_refused`, below, and
  changes nothing; one
  that cannot be read as a placement names no train and is dropped with no
  answer. `null` is accepted at any power
  ([control's control's ADR-0069](../../control/docs/adr/0069-a-train-comes-off-while-running-and-its-track-opens-when-it-reads-clear.md),
  [control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
  A block on `state/disputed` leaves it when the drag places a train there
  ([#1154](https://github.com/rails49/control/issues/1154),
  [#1492](https://github.com/rails49/control/issues/1492)).
- `tc49/dispatch/cancel_wanted` — browser-writable — `id`: the request to
  end. A request waiting is cancelled at once, and so is one underway with no
  move outstanding. One with a move outstanding is granted nothing further
  and asks `layout` for the move back on `withdraw_wanted`: it is cancelled
  at once on the `move_withdrawn` that answers it, where the train is still
  in its block (`withdraw_wanted` says what that is), and otherwise when the
  move ends at its sensor. A train running through its block with its nose
  short of that block's far sensor gives its move back, and runs on to stop
  at that sensor after the request is cancelled
  ([control's control's ADR-0049](../../control/docs/adr/0049-a-request-ends-by-cancellation-as-well-as-by-arrival.md),
  [#1068](https://github.com/rails49/control/issues/1068),
  [#1495](https://github.com/rails49/control/issues/1495)).
  The requests of the same train chained after it before the cancel was
  asked are cancelled with it, each with its own `request_cancelled`, reason
  `revoked`. One chained after it once the cancel was asked departs from the
  block the train stops in, as after an arrival
  ([#836](https://github.com/rails49/control/issues/836)). An id the
  dispatcher does not hold is dropped like any other gesture it cannot act on
  ([control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
- `tc49/dispatch/arrival_wanted` — browser-writable — `id`: the request whose
  train is in its destination block, said by a person on a railroad run
  without sensors. The dispatcher accepts it for a request that is underway
  while `without_sensors` reads `true`, at any power, and drops anything else
  with no reply. It publishes `lock_released` for everything the train holds
  but the route's last block, then `request_completed`, then `train_placed`
  naming the train and that block, and a request chained after it starts
  from there
  ([#1320](https://github.com/rails49/control/issues/1320)).
- `tc49/dispatch/reorder_wanted` — browser-writable — `id`: the request to
  move; `before`: the id of the request it is to go in front of, or `null`
  for the end of the list. The key's presence is load-bearing: a payload
  without `before` fails the read, while an explicit `null` is a positive
  statement. Dropped where either request has started, where either is
  unknown, or where it would put a train's chained request before the one it
  follows
  ([control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)).
  `tc49.lib.payload.wanted_reorder` is the reader.
- `tc49/dispatch/point_wanted` — browser-writable — `addr`: the point's
  address, a non-empty string; `position`: enum `closed` or `thrown`, the
  position wanted. The dispatcher drops it with no reply when `addr` is not
  a non-empty string or `position` is neither enum value, when no point on
  the loaded railroad wears `addr`, or when any point wearing `addr` lies on
  the way of a transit that is locked or committed. Otherwise it publishes
  `tc49/layout/align` with `connection` and `transit` `null` and the one
  point `{addr, position, reported}`, `reported` `true` where any point
  wearing `addr` is reported. It is accepted in every run state and with track
  power on or off
  ([control's control's ADR-0068](../../control/docs/adr/0068-a-person-throws-a-point-and-the-dispatcher-drops-it-on-a-lit-road.md)).
- `tc49/dispatch/request_admitted` — `id`; `dest`: the arrival ends that
  survived pruning; `pruned`: list of `{end, reason}`, `reason` enum
  `no_fit`, `no_entry` or `unreachable`, from `tc49.lib.rejection`.
- `tc49/dispatch/request_rejected` — `id`; `reason`: enum `malformed`,
  `unknown_train`, `unknown_block`, `no_origin`, `crossing`, `wrong_origin`,
  `no_fit`, `no_entry`, `unreachable` — the set is `tc49.lib.rejection`, and
  the UI's copy of it is generated. `crossing` names a train listed in
  `crossing` on `state/allocation` with no request of its own, as a restart or
  a change of `without_sensors` leaves it. It is sent only while the railroad
  runs by its sensors, until a placement or a removal ends the entry
  ([#1326](https://github.com/rails49/control/issues/1326)).
- `tc49/dispatch/request_completed` — `id`. Published when the train
  arrives, and also after an `arrival_wanted` the dispatcher accepts.
- `tc49/dispatch/request_cancelled` — `id`; `reason`: enum `revoked`,
  `removed`, `displaced` — the set is `tc49.lib.cancellation`. `revoked` is
  the gesture that names the request's own end, or the end of the request
  it follows, or a change of `without_sensors` on `tc49/layout/state/settings`,
  which ends every request
  ([#1321](https://github.com/rails49/control/issues/1321)), or a restart of
  the dispatcher, which ends each request its kept `state/allocation` row
  lists, in the row's order, after the standing locks and before the first
  `state/allocation` row it publishes
  ([#1528](https://github.com/rails49/control/issues/1528)); the other two
  are the two directions of a placement that retired it.
- `tc49/dispatch/route_chosen` — `id`; `route`: list alternating block and
  transit names, starting and ending on a block, a single block for the
  degenerate already-there case; `k_tried`: integer, candidate routes
  examined, `0` for the degenerate case.
- `tc49/dispatch/move_granted` — `id`; `train`; `transit`: qualified
  `<connection>.<transit>`; `into`: the block entered; `aspect`: enum `stop`,
  `caution` or `clear`
  ([control's control's ADR-0025](../../control/docs/adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)).
  The dispatcher publishes `tc49/layout/move` right after each grant at
  `caution` or `clear`
  ([#1664](https://github.com/rails49/control/issues/1664)).
- `tc49/dispatch/grant_refused` — `id`; `reason`: enum `unsafe`, `held` or
  `transit_conflict`, the set `bus.inventory.Refusal`; `obstacles`: list
  of `{resource, holder}` — the block or transit that blocked a candidate, and
  the train holding it. `held` is a block or transit held by another train
  (`Refusal.HELD`), never the run. `holder` is `""` for a block on
  `state/disputed` or a block out of use (either of its sensors on
  `state/unknown_sensors`), whoever holds its lock ([#1164](https://github.com/rails49/control/issues/1164), [#1254](https://github.com/rails49/control/issues/1254)),
  the block the train stands in among them: a train in a disputed block is
  refused its move out, naming that block
  ([#1496](https://github.com/rails49/control/issues/1496)). It is `""` too
  for a block the asking train occupies behind it whose sensor reads
  `occupied` ([GOALS.md](../../control/docs/GOALS.md#dispatching),
  [#1504](https://github.com/rails49/control/issues/1504)). It is never the
  train the refusal is for. A grant not made because power is not `on`
  is not announced here
  ([control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
- `tc49/dispatch/lock_granted`, `tc49/dispatch/lock_released` — `train`;
  `resources`: list of blocks and transits.
- `tc49/dispatch/train_placed` — `train`; `block`. Published for a placement
  accepted, and also after an `arrival_wanted` the dispatcher accepts, naming
  the route's last block.
- `tc49/dispatch/placement_refused` — `train`: the train the
  `placement_wanted` named; `block`: the block it named, or `null` for a
  removal; `reason`: enum `unknown_train` (on neither the dispatcher's roster
  nor the store's, read again), `unknown_block`, `not_free` — the
  set is `tc49.lib.rejection.PlacementRefusal`, and the UI's copy of it is
  generated. It names what the gesture named and so carries no id
  ([control's control's ADR-0092](../../control/docs/adr/0092-an-app-reads-the-roster-again-for-a-train-it-has-not-got.md)). Read by the run
  view's roster pane, which says it under the train's row
  ([#1011](https://github.com/rails49/control/issues/1011)).
- `tc49/dispatch/train_removed` — `train`.
- `tc49/dispatch/state/moving` — `moving`: boolean, true from the grant of a move
  until its entry sensor clears or its far sensor reads occupied, and while a
  restored crossing hint names a train
  ([#123](https://github.com/rails49/control/issues/123),
  [#1171](https://github.com/rails49/control/issues/1171)). A train standing in a
  block, at a signal partway along its route or anywhere else, is not moving
  ([#844](https://github.com/rails49/control/issues/844)). A move with both those
  sensors on `state/unknown_sensors` does not count, `layout` having stopped that
  train; one with only one of them listed does
  ([#1152](https://github.com/rails49/control/issues/1152)). Nor is it left out
  where `tc49/layout/state/taken` names its train: `layout` stops no train a
  throttle holds
  ([#1187](https://github.com/rails49/control/issues/1187)). A train on
  `tc49/layout/state/overdue` does not count, by any move or restored hint:
  it stands until it arrives, a throttle takes it, or it is placed or removed
  ([#1191](https://github.com/rails49/control/issues/1191)). While
  `without_sensors` is `true` it reads `false`: no move is granted or followed
  ([#1319](https://github.com/rails49/control/issues/1319)).
  Republished when it changes. A
  reader takes an unreadable value as `true`
  ([Payload schemas](#payload-schemas)). `layout` reads it to end a drain
  ([control's control's ADR-0078](../../control/docs/adr/0078-power-is-on-draining-or-off-and-replaces-go-and-hold.md)).
- `tc49/dispatch/state/aspects` — `aspects`: map of signalled block end to
  aspect. An end nothing ever leaves does not appear.
- `tc49/dispatch/state/disputed` — `blocks`: sorted list of blocks with a
  sensor whose `occupied` reading no train explained when it came, computed at
  every power value
  ([#1154](https://github.com/rails49/control/issues/1154), [#1164](https://github.com/rails49/control/issues/1164)).
  What explains a reading is in
  [GOALS.md](../../control/docs/GOALS.md#what-the-app-is-assumed-to-be-told), and a clear
  reading disputes nothing. A block stays listed until that sensor reads
  `clear` or a train is placed in it, and it can be a block a train occupies
  ([#1492](https://github.com/rails49/control/issues/1492)).
  Nothing is granted into a block on the list, the holder's own move included,
  and nothing out of it to a train that occupies it
  ([#1496](https://github.com/rails49/control/issues/1496)). A reading that
  disputes the block an outstanding move enters can ask that move back
  (`withdraw_wanted`). The page shows each block on the band and on the
  drawing. While `without_sensors`
  is `true` it reads `{"blocks": []}`: readings are ignored
  ([#1319](https://github.com/rails49/control/issues/1319)).
- `tc49/dispatch/state/unfit` — `trains`: list of `{train, block, why}`, in
  train order: each train the last rebuild under the same railroad name took
  off the layout, the block it stood in, and `why` — `gone` where the new
  drawing has no such block. A block shorter than the train keeps it
  ([#1597](https://github.com/rails49/control/issues/1597)). Published from the constructor, `[]` when nothing came off, so a
  joining client is served a value
  ([control's control's ADR-0032](../../control/docs/adr/0032-a-joining-client-is-served-the-runs-retained-state.md));
  republished without a listed train once it is placed (`train_placed`).
  The next rebuild replaces it, and loading another railroad clears it with
  the rest of the dispatcher's rows
  ([control's control's ADR-0071](../../control/docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md),
  [#709](https://github.com/rails49/control/issues/709)). Read by the run
  view.
- `tc49/dispatch/state/broken` — `rules`: sorted list of strings, one per
  lock-table rule the dispatcher's last check found broken, the same line it
  writes to stderr ([control's control's ADR-0076](../../control/docs/adr/0076-a-broken-lock-table-holds-the-run.md)).
  Published from the constructor, `[]` when nothing is broken, and again
  whenever the list changes, back to `[]` once the tables agree again. A
  broken rule is a bug; the run view shows each as `dispatcher: <rule>` on the
  band, so a drain the dispatcher asked for itself says why
  ([#1118](https://github.com/rails49/control/issues/1118)).
- `tc49/dispatch/state/allocation` — `trains`: map of train to standing
  block; `crossing`: map of crossing train to its transit, from the grant until
  the nose is in; `locks`: map of resource to holding train; `occupied`: map of
  train to the blocks and transits it occupies, tail to nose; a lock on no
  train's list is held ahead. While `without_sensors` is `true`, a train
  running a route occupies all of it, origin first, after what it held before
  off the route, and is recorded in its origin and not crossing
  ([#1319](https://github.com/rails49/control/issues/1319)); `requests`: list of
  `{id, train, depart, dest, after, route, refused, cancelling}` in **list order**, the order the
  dispatcher serves them
  ([control's control's ADR-0080](../../control/docs/adr/0080-the-waiting-requests-are-a-list-a-person-orders.md)),
  `after` *optional* — present where the request follows an earlier one,
  as on `request_submitted`; `route` *optional* — present once the route is
  committed, which is when the request has started; `depart` is `null` on a
  request with `after` until the one it follows has arrived;
  `refused` *optional* — `{reason, obstacles}` as the latest `grant_refused`
  for the request carried them, at a launch or for the next move of one
  underway, and gone once a launch or a move is granted it; `cancelling`
  *optional* — the block the outstanding move enters, as `withdraw_wanted`
  names it in `into`, from the `cancel_wanted` held for that move until the
  request leaves the list. Both are here so a page that connects after the
  event shows what one open at the time did
  ([#1117](https://github.com/rails49/control/issues/1117)); the restart
  reader ignores them. Kept through a rebuild under the
  same railroad name, then republished by the new build: each train is placed
  again where its block still exists, whatever its length, and the run comes up
  held. Cleared when another railroad is loaded
  ([control's control's ADR-0071](../../control/docs/adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).

#### `curves`

- `tc49/curves/state/curve/<addr>` — the speed curve of the locomotive at one
  decoder address, one curve for both ways the decoder runs (GLOSSARY.md,
  **Speed curve**). Retained. `addr`: the address, as the topic's last level
  gives it. `points`: a list of `[fraction, speed]` points, `fraction` above 0
  and at most 1, `speed` in mm/s above 0, both rising strictly from each point
  to the next, and the last point at fraction 1. `measured`: the speed in mm/s
  of the highest point fitted from measurements, above 0 and at most `top`;
  absent where the decoder has no measurement. Above it the curve is assumed.
  A locomotive slower than 250 km/h at full runs slower than asked there, and
  its stops fall short of the sensor. One faster than that runs faster than
  asked there until its first pass. `measurements`: a whole number from 0, how many
  measurements the curve was fitted from. `top`: mm/s at fraction 1.
  `estimated`: *optional*, mm/s at fraction 1 on the straight line from the
  origin through the highest point fitted to the passes made since the
  decoder's top-speed CV was last written, and to all its passes for a decoder
  control has not set; that point's speed where it is at fraction 1; above 0.
  It is bound to no other field: it is fitted from other passes than `top` and
  `measured` are, and can be above `top`. Absent where there are no such
  passes. The stock view judges a decoder by it, and `curves` computes the
  next top-speed CV from the same passes
  ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
  Fraction 0 is speed 0; between two points, and between the origin and the first
  point, the speed is on the straight line joining them. Nothing is read above
  the last point, since it is at fraction 1. A payload whose points do not end
  at fraction 1 is no row. An address with no row reads as the assumed curve:
  one point at fraction 1 and 250 km/h at the installation's scale, and
  `measurements` 0. A row that cannot be read is dropped, and the row read
  last for that address stands. `layout` turns a speed in km/h into each
  car's fraction through the curve for its address, whichever way the car
  runs, and the way it runs sets only the sign.
  A row takes effect on a train at the next speed asked of it, never at a
  step of a change of speed or of a braking under way
  ([layout/README.md](../../control/docs/layout/README.md#the-traction-write)). The throttle
  runs its lever to the lower of the train's maximum speed and its top
  speed, the lowest `top` of its locomotives
  ([rails49/.github#90](https://github.com/rails49/.github/issues/90),
  [#1534](https://github.com/rails49/control/issues/1534)).
  `tc49.lib.speed_curve` reads it.
- `tc49/curves/decoder_wanted` — browser-writable — `addr`: a decoder
  address, a non-empty string; `action`: enum `setup` or `adjust`; `make`:
  *optional*, with `setup` only, a non-empty string, the `make` of an entry
  of `state/makes`. A frame with a missing or empty `addr`, any other
  `action`, a `make` that is not a non-empty string, or a `make` beside
  `adjust` is dropped. `setup` is the first press of decoder setup, on the
  programming track, and with no `make` `curves` recognises the make from
  what it reads. `adjust` is a later press, on the main (GLOSSARY.md,
  **Decoder setup**). `curves` runs one action at a time: a frame that arrives
  while one runs is dropped, and so is one whose `addr` is not a locomotive
  car of the railroad. Nothing answers a frame; how its action stands is on
  `state/setup/<addr>`
  ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
  `tc49.lib.decoder_setup` reads it.
- `tc49/curves/state/setup/<addr>` — how the last action on the decoder at
  one address stands. Retained. `addr`: the address, as the topic's last level
  gives it. `action`: enum `setup` or `adjust`. `state`: enum
  `running`, `done` or `failed`. `detail`: *optional*, free text for a person:
  the step a failed action ended at and why, or what a done one changed, such
  as "CV 5 from 255 to 84"; no consumer acts on what it says. The rows are
  cleared at each build, the first after `curves` starts included, so a
  `running` row left by a process that died does not stand, and an address
  with no row has had no action since the last build. A row that cannot be
  read is dropped, and the row read last for that address stands. The stock
  view shows the row, and disables its decoder buttons while any row says
  `running`
  ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
  `tc49.lib.decoder_setup` reads it.
- `tc49/curves/state/makes` — the decoder makes control ships (GLOSSARY.md,
  **Decoder make**). Retained, published at each build. `makes`: a list
  sorted by `make`, each `{make, name, never}`. `make`: the make file's name,
  a non-empty string, which a decoder's record and `decoder_wanted` name it
  by. `name`: the make as a person reads it, a non-empty string. `never`: a
  list, which may be empty, of the CV writes refused for a decoder of this
  make: `{cv}` is every write of that CV and `{cv, value}` a write of that
  value, `cv` a whole number from 1 to 1024 and `value` from 0 to 255. One
  entry that does not read makes the whole row unreadable; a row that cannot
  be read is dropped, and the row read last stands. The stock view offers the
  makes for the next setup and refuses a CV write a make lists
  ([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
  `tc49.lib.decoder_setup` reads it.

#### `occupancy`

- `tc49/occupancy/state/block_lengths` — `lengths`: map of block name to its
  length, a whole number of mm, one entry for each block the occupancy
  service's archive lists that has a length, `{}` with no archive. The length
  is measured along the block's track between its two sensors, `<block>.A`
  and `<block>.B`. A block whose sensors are on different tracks, or on an
  archive with no calibration, has no length and no entry. Two sensors named
  as a block's that the archive does not list as a block get none. The
  occupancy service publishes it through its `control` profile
  ([occupancy's service README](../../occupancy/service/README.md#block-lengths)),
  with `at` its own wall time in seconds: on each connect, and when the
  lengths change. After the service opens another archive, the old lengths
  stand until the first frame scored against the new one, as the sensors'
  readings do, and that frame's result replaces them; with no frame scored,
  as with the camera lost, the open archive's lengths go out. It stays
  on the broker when the service stops
  ([#1898](https://github.com/rails49/rails49/issues/1898)). For example:
  `{"at": 1797420777.1, "lengths": {"Main": 1240, "Siding": 2380}}`.

#### `ui`

A widget payload is **raw**: not JSON, no `at`, and no field control defines.
Control carries it without reading it
([control's control's ADR-0087](../../control/docs/adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md) decision 4).

- `tc49/ui/state/text/<name>` — UTF-8 text, shown as it arrives. ANSI SGR
  codes are kept in the row as written; the page renders bold, red, amber and
  green, and removes any other code
  ([#929](https://github.com/rails49/control/issues/929)). Retained, so a page
  opened later shows the current text. Two writers of one row overwrite each
  other, and a deleted widget's row stays on the broker.
- `tc49/ui/state/toggle/<name>` — browser-writable — the toggle's on payload
  or its off payload, as typed in the drawing. A page reads the toggle's
  position by comparing the row with the two payloads; a row matching neither,
  or no row, shows neither position. Retained, so a page opened later and a
  listener that restarts both find the position. No app of control reads it;
  a listener outside control does.
- `tc49/ui/button/<name>` — browser-writable — the button's payload, as typed
  in the drawing. One press publishes once, whatever the track power. An
  event, not retained, so a page opened later and a listener that restarts
  find no press. No app of control reads it; a listener outside control does.

## Time

**The layout interface owns time**
([control's control's ADR-0009](../../control/docs/adr/0009-layout-interface-owns-time.md),
[control's control's ADR-0047](../../control/docs/adr/0047-the-dispatcher-grants-on-events-and-the-boundary-leaves-the-contract.md)):
the run clock advances on the events it publishes, and the app components
stay clock-free — the dispatcher grants on the events that arrive, never on
a beat, and never learns what time it is.

**Time is the scheduler's responsibility.** A schedule says "this train,
every workday at 7:00"; the scheduler posts the request that morning. The
dispatcher's contract carries no time, and a simulator that wants timed
submissions owns that timing itself, inside the `simulator` app
(control's ADR-0047). A loaded timetable is how it does that: the scheduler reads the
fast clock and submits each entry as an ordinary request when the clock
reaches its time ([#1353](https://github.com/rails49/control/issues/1353)). The scenario's requests
still go in whole at the start of a run, and the queue does the staggering.

**No event payload carries a timestamp.** Time on the record is observation:
the trace tap stamps each line with `time`, seconds since the run started
— simulated in batch, wall live — and no event, request or grant carries one,
so no app can read one or come to depend on it. A **state** payload carries
`at`, and does not breach that rule: it is stamped by the binding that
publishes rather than by an app, it says the order two values of one topic
were published in and nothing about the hour of the day, and it is read by
that comparison alone.

**`layout` publishes the fast clock** on `tc49/layout/state/clock`, once a
real second while a railroad is loaded: the railroad's time of day and its
speed-up. The simulator, when it is given one, publishes the same row off its
run clock; a batch run gives it none. The clock stands while track power
reads `off`, repeating the same time each second, and runs on from there when
power reads `on` again
([#1350](https://github.com/rails49/control/issues/1350)). A person sets it from any page with
`tc49/layout/clock_wanted`, and every page is told at once. The scheduler
sets it the same way to a timetable's start time on day 0 when the timetable
starts, and to the time of day on day 0 when it makes one. The railroad keeps
the start time and speed-up it is loaded at, saved when a person sets them and
never as the clock runs. Every page draws the time it is sent and reads no wall
clock of its own, so two tablets whose clocks disagree still show one time
([control's control's ADR-0090](../../control/docs/adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).
Nothing in the control path reads it — it feeds scheduling and scenery, never
dispatch and never safety, so a train that is late is late and nothing follows
from it
([control's control's ADR-0044](../../control/docs/adr/0044-the-boundary-period-is-real-time-and-the-fast-clock-is-out-of-the-control-path.md)).

## Device vocabulary

What passes between `layout` and the hardware under it, in two halves: one
retained state topic per device naming what that device should do, and one
naming what it is observed to do. Every row has a single writer (rule 1) —
`layout` for a desired row, and for an observed one the one thing that answers
for that address — and whatever recognises an address acts on it while
everything else ignores it, so no ownership table exists anywhere and an
address nothing answers to does no harm, as a packet nobody picks up does
([control's control's ADR-0043](../../control/docs/adr/0043-the-layout-interface-is-a-core-app-and-hardware-hangs-under-it-by-address.md)).
The rows are `bus.inventory.DEVICE_TOPICS`. What a translator does
with them, and where it cannot, is in that translator's own repository.

**What `layout` asks of the hardware.** `wanted/point` is written on each
`align`, `wanted/signal` on each aspect the dispatcher shows, `wanted/track` on
each press of the power (#287), `wanted/traction` on each `move` it acts on,
on each change of its speed limit (#1659) and again at the far sensor, where
it stops the train, its sign composed from the train's facing,
its leading end and the way round each car is coupled
([#296](https://github.com/rails49/control/issues/296)) and its fraction each
car's own, read off the speed curve for its address
([rails49/.github#90](https://github.com/rails49/.github/issues/90)).
`wanted/traction` is also written every 0.1 s while a train's speed changes:
a speed `layout` gives a train is reached under momentum, at the train's
acceleration up and its deceleration down, and a lowered lever's at the
coasting rate, or at the deceleration while the throttle's brake is held, and
at shunting's two rates while a throttle's train shunts. At the far sensor of its move, the
one at the end it leaves the block by, whichever end it came in at, a train
`layout` drives with no further move is written `0.0` at once at the arrival
([layout/README.md](../../control/docs/layout/README.md#the-traction-write)). A train a throttle
holds is written `0.0` there at once on the sensor's first `occupied` report.
Every other stop `layout` makes of its own is written at once, bar the
braking to a centered stop's target.
`wanted/function` is written on each `function_wanted` it applies
([#849](https://github.com/rails49/control/issues/849)), off for each
momentary function on when it lets go of a train
([#998](https://github.com/rails49/control/issues/998)), and off for each
`off` function of every car with an address each time the railroad is built
([rails49/.github#116](https://github.com/rails49/.github/issues/116)).
`wanted/function`'s
`value` is a **boolean** and not a word out of a catalogue:
a function is one bit on the wire wherever it was checked, and setting a
volume or a brightness is decoder configuration, a different capability: a CV
request, below
([control's control's ADR-0063](../../control/docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md)). All five are **subscribed** by a translator, which acts on the
addresses it recognises and holds no table of the ones it does not
([#289](https://github.com/rails49/control/issues/289)).

| Topic | Payload | Values |
| --- | --- | --- |
| `tc49/layout/state/wanted/traction/<addr>` | `addr`, `speed` | `speed` a number in −1.0 … 1.0, a fraction of that decoder's maximum: each car's own, through the speed curve for its address |
| `tc49/layout/state/wanted/function/<addr>/<number>` | `addr`, `function`, `value` | `function` the function number as a string; `value` a **boolean** |
| `tc49/layout/state/wanted/point/<addr>` | `addr`, `position` | `position` `closed` or `thrown` |
| `tc49/layout/state/wanted/signal/<addr>` | `addr`, `aspect` | `aspect` `stop`, `caution` or `clear` |
| `tc49/layout/state/wanted/track` | `power` | `power` `on` or `off` |

The address is **trailing levels rather than a leaf**, so a row is named by the
topic above it and the payload repeats the address as `addr`, which is what
lets a trace line read on its own. The trace's `event` for one of these is that
key past `tc49/layout/state/` — `wanted/traction`, `wanted/point` — two levels
where every other row's name is one, because the observed half of the
vocabulary answers for the same devices and `point` alone would not say which
half a line records.

**An address names no system.** It is the string the drawing carries and the
hardware answers to, and the topic carries it as trailing levels with nothing
in front of them — a decoder answers to the number it was programmed with
whoever sends the packet, and a turnout answers to the accessory number it is
wired to
([control's control's ADR-0045](../../control/docs/adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md),
[control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md)).
Whatever is wired subscribes these rows and acts on the addresses it
recognises, holding no table of the ones it does not, and an address nobody
answers to does no harm. Two systems that number a point alike both act, and
that is the deployer's addressing to fix and not a topic level.

**`track` carries no address.** Power districts are a hardware-level fact and
do not reach the bus: there is one railroad-wide desired power, and a
translator maps it onto however many districts its hardware has. Above the
layout interface the railroad-wide answer stays `tc49/layout/state/power`,
unchanged; `device/track` below it is what one translator reads off its own
hardware, and how the two meet is `layout`'s.

**Speed is a fraction, never a decoder step.** The sign is direction along the
track and the magnitude is the fraction of that locomotive's maximum; `0.0` is
stop. Steps, speed tables and every wire protocol stay inside a translator
(control's ADR-0043). Above `layout` a speed is scale km/h; `layout` turns it into each
locomotive's fraction through that locomotive's speed curve
([rails49/.github#90](https://github.com/rails49/.github/issues/90)).

**What the hardware reports back.** The observed half, written by whatever
drives the thing addressed — a translator for the addresses it drives — and
never by `layout`, which reads these rows rather than writing them. A sensor is
not among them: its reports are an event, `tc49/layout/sensor`
([event inventory](#event-inventory)).

| Topic | Payload | Values |
| --- | --- | --- |
| `tc49/layout/state/device/point/<addr>` | `addr`, `position` | `position` `closed` or `thrown` |
| `tc49/layout/state/device/track` | `power`, `reason` | `power` `on` or `off`; `reason` *optional*, free text |
| `tc49/layout/state/device/link/<id>` | `id`, `link`, `detail` | `link` `up` or `down`; `detail` *optional*, free text |
| `tc49/layout/state/device/refused/<id>` | `id`, `addr`, `detail` | `addr` *optional*, absent where the refusal had no address; `detail` free text |

The address rules are the desired half's, and `link` and `refused` are the two
rows whose address comes back under a name of its own: each is keyed by
whatever the publisher calls itself, and the payload repeats that as `id`
rather than as `addr`, there being no device at the far end of it.

**The link's `id` is the publisher's own.** It appears in no drawing, no
configuration and no list of ours, and nothing but `layout` reads the row. It
is a key rather than nothing at all because one railroad may have several
participants, and the second's `up` would otherwise erase the first's `down`.
`layout` folds `state/power` to `off` for any id it has heard say `down` and
never waits for an id it has not heard, so nothing must announce itself for
the railroad to come up
([control's control's ADR-0058](../../control/docs/adr/0058-hardware-meets-the-bus-and-a-translator-is-only-for-hardware-that-cannot.md)).
A publisher may set an MQTT last will of `down` on its own row, which
[control's control's ADR-0040](../../control/docs/adr/0040-a-cross-expires-and-an-unfinished-one-stops-the-train.md)
permits as a faster signal no safety property depends on (control's ADR-0059).

**The supply is `on` or `off`.** The observed row carries no drain, and
that asymmetry is the vocabulary's own: what the railroad is doing with its
supply is not bounded by what a sensor can answer. A drain keeps the rails
live until nothing is moving, so under one the supply reads `on`, and that is
the truth about the supply rather than a gap in what a publisher can report
([control's control's ADR-0063](../../control/docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md)).
Whether the railroad is draining is `tc49/layout/state/power`, which gets that
value from `layout`'s own answer rather than from this row. A `device/track`
frame stating any third value is refused like any other value outside the
closed set, and reads `off` with them.

**`reason` on the supply is for the participant that cannot reach it**:
`{power: off, reason: "…"}`, so a person reads why the railroad is dark
without a second row to find. Free text and optional, on the same terms as
the sensor's — nothing branches on it, and a supply that reads `off` with no
reason is no less `off`.

**It also names a district the hardware cut itself.** A district reaches no
topic, so a trip the publisher can see has nowhere else to be said: while one
is tripped the `reason` names it, `{power: on, reason: "district B tripped"}`
where another district is still powered and `power` `off` where none is
([`dccex`](../../dccex/) ADR-0016,
[#601](https://github.com/rails49/control/issues/601)). The `on` case is why
the row carries it at all: the supply really is on, so without the reason that
frame reads exactly like a railroad with nothing wrong with it, which is the
one failure nobody can act on
([control's control's ADR-0050](../../control/docs/adr/0050-broken-hardware-is-reported-never-worked-around.md)).
`power` does not change with it and neither does the fold — `layout` reads
`power` alone, so a trip holds no run and `tc49/layout/state/power` goes on
saying what the rails carry. The reader of the reason is a person: the band
shows it as a fault, whichever way `power` stands, and nothing branches on it
([ui/EDITOR.md](../../control/docs/ui/EDITOR.md#the-band),
[#602](https://github.com/rails49/control/issues/602)).

**A reason about the link takes precedence.** One free-text field and two
conditions that can hold at once, so what it says is the participant that
cannot reach the supply: a publisher that has lost its station cannot see
which district tripped either, and naming one it can no longer observe is the
stand-in control's ADR-0050 refuses. The trip is named again once the link is back, the
row being a retained level and a trip a condition that holds until somebody
resets it.

**A sensor is addressed by the block end it watches**, `<block>.<end>`, one
topic per sensor, and never by a camera's own identifier
([#194](https://github.com/rails49/control/issues/194)). The topic is that on
every railroad, so a trace is comparable between installations. **The drawing
carries the name the hardware knows each sensor by**, one per block end and
defaulting to `<block>.<end>`, and whoever publishes the row reads it from the
store: a camera can be told what to call itself, and a system whose sensors
are named by that system and whose protocol requires the name cannot be
([control's control's ADR-0022](../../control/docs/adr/0022-a-symbol-carries-its-hardware-address.md),
[control's control's ADR-0063](../../control/docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md)).
The name stays out of the payload: the row is retained, so a name published
before a drawing edit would sit on the broker contradicting the drawing, and
one place for it is what keeps it from drifting. Nothing above the layout
interface learns detector geometry either way (control's ADR-0043). Never a
whole-railroad map either: a map would make one camera the single writer of
every sensor on the railroad, and a second camera could then not join without
overwriting the first one's view, which is the reason
[control's control's ADR-0035](../../control/docs/adr/0035-a-topic-has-one-writing-role.md) gives for one writing
role per state topic.

**A publisher that reads the store follows the railroad.** The names are a
railroad's, so it subscribes `tc49/layout/state/railroad` and builds them
again when another railroad is named, like every other app that reads the
store
([control's control's ADR-0060](../../control/docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
It remains a translator — no ownership table, acting on the addresses it
recognises, importing no app but `tc49.lib` and itself — and it now has a
railroad identity, where a translator was configured by its command line
alone. One that reads nothing still does not follow the row, hardware needing
no layout
([control's control's ADR-0059](../../control/docs/adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md),
decision 5): the rule narrows rather than gaining an exception.

**A detector reports each sensor at least once a second, changed or not, and
at once on a change.** Nothing is retained, so the next repeat is what a late
subscriber gets, and there is **no state-inquiry request**, the same answer the
topics above give and for the same reason: a feature nothing needs is overhead.
`unknown` is a value and not an absence. The camera knows *why* it cannot say
— no model, not calibrated, drift — and `reason` carries that for a person to
read. A consumer takes no level from it: `layout` holds the level last said and
writes no row, lists the sensor on `state/unknown_sensors` once `unknown` has
stood for the confirm time, and stops the train it is driving towards a block
with both sensors listed
([#1151](https://github.com/rails49/control/issues/1151)). A train `layout`
drives, with a move outstanding towards a far sensor, is written `0.0` once
that sensor's `occupied` has stood for the confirm time, and a train a
throttle holds is written `0.0` at once on its first `occupied` report.
`unknown` after that report changes neither the stop nor the time the
`occupied` has to stand
([rails49/.github#88](https://github.com/rails49/.github/issues/88),
[rails49/.github#90](https://github.com/rails49/.github/issues/90)). The
arrival is at that sensor, bar a move whose `last` is true into a block
whose stop position is `centered`, by a train the roster names and that is
shorter than the block:
that move ends when the entry sensor has settled `occupied` and then
`clear`, the reading the dispatcher ends its request at, and `layout` stops
the train with its middle near the block's middle, short of the far sensor,
counting where it is from the speeds it wrote and correcting that count at
the `clear` ([#1663](https://github.com/rails49/control/issues/1663),
[#1681](https://github.com/rails49/control/issues/1681),
[#1688](https://github.com/rails49/control/issues/1688),
[layout/README.md](../../control/docs/layout/README.md#arrival)).

**`link` is where a broken link becomes observable.** A participant that knows
it cannot reach its hardware says so as observed state like any other, so a UI
can say the command station is unreachable instead of the railroad merely
looking idle, and goes on saying so while the failure lasts
([control's control's ADR-0050](../../control/docs/adr/0050-broken-hardware-is-reported-never-worked-around.md)).
That is where verifying the link belongs: at runtime, with a person present
who can act on it, and not in a test suite that would need a powered layout to
pass. For an address the drawing lists as `reported`, `device/point` is where
the point lies: the translator that drives it publishes the position the
hardware measured, or, where it measures none, the position it last put the
hardware in, whether from `wanted/point` or from its own logic
([control's control's ADR-0097](../../control/docs/adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).
For any other address a translator publishes `device/point` only where its
hardware actually reports a position, a commanded one never being echoed back
as a measured one (control's ADR-0043), and `wanted/point` stands for where the point
lies; turnouts without feedback
([control's control's ADR-0022](../../control/docs/adr/0022-a-symbol-carries-its-hardware-address.md)) get none, a
faked reply being worse than silence. `layout` and the Run view read
`device/point`; the dispatcher does not.

**`refused` is the publisher's report on its own last exchange**, and not a
state of any device: the hardware refused a command or could not parse it, and
whoever sent that command says so, keyed by whatever it calls itself. It
carries the `addr` the command named where it had one and free text for the
reason, and each refusal overwrites the last, so nothing remembers which
addresses are refusing — that is the table no translator holds, and a UI that
wants a per-device view builds it from the stream. What it catches is
misconfiguration: an address the hardware does not have, a value out of range,
an aspect a mast will not accept, which is common and otherwise entirely
silent. What it misses is hardware that answers and does not obey, which no
protocol reports and this row does not pretend to
([control's control's ADR-0063](../../control/docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md),
[#463](https://github.com/rails49/control/issues/463)). A refusal that is
published happened, and one that is not published is no evidence that none
occurred: where a participant cannot attribute a refusal to its own command it
publishes nothing, and each translator's own doc says which those are.
`layout` does not subscribe it.
It is for a UI, for a person to read, and nothing branches on it.

Two of the observed rows are published today, both by a translator:
`device/track` and `device/link`, the two `state/power` is folded from. What
`layout` takes readings from is `tc49/layout/sensor`, whose publisher is a
detector and lives outside this repository — until one does, a person supplies the readings a
physical run has no other source of, typing them a line at a time at a client
of the broker like the camera that will replace it, which repeats each typed
level once a second
([#315](https://github.com/rails49/control/issues/315),
[#379](https://github.com/rails49/control/issues/379),
[bench/detector.py](../../control/src/tc49/bench/detector.py)); `device/point` and
`device/refused` are declared and written by nobody, the second being each
translator's own implementation issue. How long
a new level is held before it is acted on is `layout`'s own work: an
`occupied` for the installation's confirm time and a `clear` for its clear
hold, both on `state/settings`. What a reader above the layout interface gets
is the settled row
([layout/README.md](../../control/docs/layout/README.md)).

Every row of both halves is state rather than command because that is what
makes the extra hop safe under at-least-once delivery: a replayed message
carries the value that is already current, and a translator coming up finds
the retained value waiting (control's ADR-0043).

**A CV request is a command and not a state, so it is a row of neither half.**
Reading or writing a CV is done once. A retained row would be written to the
decoder again by every translator that connects. So what `layout` asks is an
event beside the two halves, `tc49/layout/cv_asked`, which a translator
subscribes, and the answer is an event too, `tc49/layout/cv_answered`. Neither
is retained and neither is ever replayed. A request made while nothing serves
it is lost, and its asker counts it failed after 15 s
([event inventory](#event-inventory),
[rails49/.github#116](https://github.com/rails49/.github/issues/116)).

