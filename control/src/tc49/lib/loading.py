"""Which railroad the apps are running, and what an app does when it moves.

One broker runs one railroad (ADR-0059, decision 2) and
[ADR-0060](../../../docs/adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)
makes which one a choice a person makes **while the apps run**: the layout
interface answers `tc49/layout/railroad_wanted` and publishes
`tc49/layout/state/railroad`, and every other app follows that state row and
never the gesture behind it.

Loading a railroad is a cold start that happens without a restart. An app
that hears another name on the row **clears the retained rows it owns and
rebuilds**. Dropping what it holds is not enough: the broker keeps retained
values while it runs, so the last railroad's rows — a desired speed per
locomotive, occupancy per block end — would still be handed to whatever
subscribes next, keyed to addresses and blocks the new railroad may not have,
and nothing republishes a row for a block that no longer exists. One writing
role (ADR-0035) is what lets each app say exactly which rows are its own.

An app started on a railroad the store cannot give **stands**: it stays up
with no railroad, watches the bus and is built on the first one named that
the store can give. The binding that writes the row says so on it, naming
no railroad, and every other app standing publishes nothing (#727). A name a process was started on is a starting point and
not a binding, so an app that exited over one was treating it as binding —
and on a box whose store is empty, which is an ordinary state and not a fault
(docs/DEPLOY.md), that was four containers in a restart loop (#564).

This module is the seam the apps share: the two topics, the follower that
watches the row (the scheduler and the dispatcher), the
**answerer** that watches the gesture behind it (`layout` or `simulator`,
whichever binding of the layout interface is running), the documents an app
comes up on and the ones it is rebuilt on, and the clearing.
The rebuild loop is here too, run for whichever layout binding is running
(`rebuilding`), and not for the followers, which keep their own (ADR-0086).
An app's `__main__` names the filters it owns and what it reads, and nothing
else here knows either — what a row is about is the app's business, and the
rule is only that it is the row's owner who drops it.
"""

import threading
from collections.abc import Callable, Sequence
from typing import Protocol

from tc49.lib.bus import Bus, Payload, matches
from tc49.lib.documents import Documents
from tc49.lib.fast_clock import FastClock
from tc49.lib.inventory import AT, OFF, POWERS
from tc49.lib.layout import Layout

RAILROAD = "tc49/layout/state/railroad"
"""The row every app follows: the railroad this broker runs, as the store
lists it. Published by whichever binding of the layout interface is running
(BUS.md, the inventory), which is the one app bound to a railroad."""

BUILT = "built"
"""The row's say on whether anything was built from the railroad it names
(ADR-0085, decision 4). `false` is a railroad named and recorded as loaded
whose drawing is not a valid drawing, so nothing was built from it, and
`true` is the railroad built from its drawing. A row naming a railroad
without one is malformed and dropped (#889, #1263)."""

RAILROAD_WANTED = "tc49/layout/railroad_wanted"
"""The gesture behind that row: a person choosing which railroad the apps
run, while they run (ADR-0060). One responder — the binding of the layout
interface that is running, which is the row's writer — and every other app
follows the state row and never this, as the scheduler follows `train_placed`
and never `placement_wanted`."""

POWER = "tc49/layout/state/power"
"""The precondition, read as the one retained row it is. Nothing here
commands the supply: turning the power off is a gesture a person already has
and is already two steps, and the layout interface "never writes `off` of its
own accord" (ADR-0060, ADR-0051)."""

NO_RAILROAD = ""
"""No railroad: the name an app holds while none is running under it.

Every app starts holding it — nothing on a command line names a railroad
(ADR-0072, decision 5): the binding of the layout interface starts on the
one the store records, which a new box records none of, an empty store being
an ordinary state and the fixtures in this repository being on no box (#564)
— and `standing` puts it back where the one that was named is a railroad the
store cannot give. It is not a railroad called nothing: an app holding it
has nothing to be built on and is **standing**, waiting for the bus to name
one (ADR-0060, as amended)."""


class Loaded:
    """The railroad an app is running, and whether the bus has named another.

    A value rather than a callback, so that an app's loop reads it where it
    is convenient and a reload happens between two turns of that loop rather
    than inside a handler — the app being rebuilt is the one whose handler
    would be running.
    """

    def __init__(self, name: str) -> None:
        """`name` is what the process was started on. `NO_RAILROAD` from
        every app's `main`, nothing on a command line naming a railroad
        (ADR-0072, decision 5): an app that comes up **standing** and is
        built on whatever the bus names next (#564). A name is where a
        railroad with no row on the broker yet comes from — the store's
        record, for the binding of the layout interface, and a suite
        starting an app on one."""
        self._name = name
        self._moved = False
        self._took: tuple[str, object] = (name, None)
        self._refused: tuple[str, object] | None = None

    @property
    def name(self) -> str:
        """The railroad to build on: the one named last, whoever named it."""
        return self._name

    @property
    def moved(self) -> bool:
        """Whether the row has named a railroad other than the one built."""
        return self._moved

    def follow(self, bus: Bus) -> None:
        """Watch the row, from now: a subscription this app made after the
        last one was forgotten, and the move that is being answered marked as
        answered. Called once per railroad, as the app on it is built."""
        self._moved = False
        bus.subscribe(RAILROAD, self._said)

    def stands(self, bus: Bus) -> None:
        """Say on the bus that this app is standing, which a follower does
        not: the row is the binding's (ADR-0035), and a follower standing
        leaves it as the binding left it."""

    def _said(self, topic: str, payload: Payload) -> None:
        """A railroad named on the row. A payload naming nothing readable is
        dropped: anything at all can arrive on a topic (BUS.md, rule 4).

        **A build is the name and the stamp**, and this app rebuilds where
        either differs from the build it runs. The binding that owns the row
        publishes it once per build, from its constructor, and a retained
        value is handed over again with the stamp it had — so the same stamp
        is the same build, handed over again on every subscription this app
        makes, and is not a move. A new stamp on the same name is that
        railroad built again from the store, after a restore wrote it, and
        an app still running what it read before would route over a drawing
        the store no longer holds (#688).

        An app started on a name knows no stamp for it, and the first row
        naming its own railroad is taken as the build it is running rather
        than as a move: it has just read the store. A row on the same name
        that carries no readable stamp says nothing about a build.

        **The row that was refused is not tried again.** A retained value is
        handed over afresh every time this app subscribes, and subscribing is
        what a rebuild does, so a railroad the store cannot give would
        otherwise be attempted, refused and attempted again for as long as
        the row stood — an app spending its life rebuilding and answering
        nothing. What is remembered is the row and not the name: a person who
        fixes the drawing and picks it again publishes a value with a later
        stamp, and that one is taken (#240).

        **A row saying nothing was built is dropped** (ADR-0085, decision 4).
        The railroad it names has a drawing that is not a valid drawing, so
        there is nothing to build: this app keeps what it holds, and clears
        none of its rows, so the placements stand on the broker for the build
        that comes once the drawing is fixed (ADR-0071). That build is a row
        on the same name with a new stamp, or on another name, and is taken
        as any other (#889). A row with no `built` is malformed, and dropped
        as one with no name is (#1263).
        """
        name = payload.get("name")
        if not isinstance(name, str) or not name or payload.get(BUILT) is not True:
            return
        row = (name, payload.get(AT))
        if name == self._name:
            if row == self._took or row[1] is None:
                return
            if self._took[0] != name or self._took[1] is None:
                self._took = row
                return
        self._take(name, row)

    def _take(self, name: str, row: tuple[str, object]) -> None:
        """Load `name` next: the row that named it is remembered so that a
        refusal has something to be about, and the loop that owns this reads
        `moved` between two of its turns."""
        if row == self._refused:
            return
        self._took = row
        self._name = name
        self._moved = True

    def keep(self, name: str) -> None:
        """Go back to running `name`: the railroad just named cannot be
        built — the store does not have it, or its drawing does not derive —
        and an app with nothing to run on is worse than one still running the
        railroad it had (ADR-0050).

        `NO_RAILROAD` where there is nothing to go back to, which is a cold
        start refused rather than a reload: the app stands (`standing`)."""
        self._refused = self._took
        self._name = name
        self._moved = False


class Answering(Loaded):
    """The railroad the app that **answers** `tc49/layout/railroad_wanted` is
    running: the binding of the layout interface, which is the one app bound
    to a railroad and the writer of the state row (ADR-0060).

    It follows `tc49/layout/railroad_wanted` where the scheduler and the
    dispatcher follow the state row. Loading is the same cold
    start either way — the rows this app owns go and it is built again — so
    everything below `moved` is `Loaded`'s and only what moves it differs.

    **Track power off is the precondition.** The gesture is answered where
    `tc49/layout/state/power` reads `off` and dropped otherwise: with the
    power off nothing moves and no turnout throws, and the person who turns
    it back on is the one confirming the rails match the drawing just loaded
    (ADR-0051, the operator as the backstop). It is a precondition and not a
    sequence — nothing here commands a shutdown, and this app never writes
    `off` of its own accord.

    **It binds every binding**, the one that drives no hardware too
    (ADR-0070, withdrawing ADR-0060's 2026-09-05 amendment). The simulator
    answers the band's power presses as the layout interface does and comes
    up `off`, so a simulated box reaches `off` the way a real one does, and
    nothing here asks which kind of binding is running — nothing on the bus
    says, and ADR-0030 keeps simulation out of every other app's fields,
    topics and branches.
    """

    def __init__(self, name: str) -> None:
        super().__init__(name)
        # What the supply was last observed to be, and `None` until it says.
        # Not `off`: an app that has heard nothing has no evidence that the
        # rails are dead, and the gesture waits rather than being answered on
        # a guess.
        self._power: str | None = None

    @classmethod
    def recorded(
        cls, documents: Documents, railroad: str, log: Callable[[str], None]
    ) -> "Answering":
        """The binding as it starts, on the railroad the store records as
        loaded last, and on `railroad` where it records none.

        The record is the railroad the binding was last built on, written
        each time it builds (ADR-0072, decision 5). `railroad` is where a box
        with an empty record starts: `NO_RAILROAD` from a deployment, a name
        from a suite.
        """
        record = documents.loaded()
        if record:
            log(f"the store records '{record}' as loaded")
        return cls(record or railroad)

    def follow(self, bus: Bus) -> None:
        """Watch the gesture and the supply it is conditional on.

        **Before this app's opening rows**, unlike the followers': a state
        row is retained and a subscription made after it was published is
        handed it anyway, but a gesture is an event and there is no second
        delivery of one. A press landing between the rows and the
        subscription would simply be gone (ADR-0059, decision 5).
        """
        self._moved = False
        bus.subscribe(POWER, self._powered)
        bus.subscribe(RAILROAD_WANTED, self._wanted)

    def stands(self, bus: Bus) -> None:
        """Name no railroad on the row this app writes: a page tells "no
        railroad loaded" from "layout not running" by it, and a follower
        drops it (`_said`), so one standing keeps standing and one built on a
        railroad keeps running it (#727). The next build's constructor
        replaces it with that railroad's name."""
        bus.publish(RAILROAD, {"name": NO_RAILROAD})

    def _powered(self, topic: str, payload: Payload) -> None:
        """What the supply is doing, as this app publishes it. A payload
        naming nothing readable leaves the last observation standing: rule 4
        is that anything at all can arrive on a topic, and an unreadable
        frame is not news about the rails.

        **Readable is the closed set and not merely a string.** Power is three
        values (`lib/inventory.py`), and a frame naming a fourth says nothing
        about the rails — but adopted, it is a value that is not `off`, and
        `_wanted` below then refuses every railroad a person picks until the
        next true frame lands. Falling to `off` instead is not the answer
        either: that would answer `tc49/layout/railroad_wanted` on a frame
        nobody could read. The unreadable frame is dropped, which is what the
        paragraph above says and what the check makes true.

        The opposite direction from `payload.power`, deliberately, and for the
        reason that reader gives: it hands a value to the dispatcher, which
        branches on "not `on`" and must hold when the frame cannot be read.
        Nothing here is held by a value that never arrived."""
        power = payload.get("power")
        if isinstance(power, str) and power in POWERS:
            self._power = power

    def _wanted(self, topic: str, payload: Payload) -> None:
        """A railroad asked for. Dropped where the payload names nothing
        readable, or where the supply does not read `off` — a refusal with
        nowhere to go, this app answering nothing (ADR-0034), and the UI's
        settings dialog is what says why while the track has power.

        **The railroad already running is answered like any other** (#688).
        Naming a railroad means "run what the store holds", and after a
        restore the store holds something other than what this app was built
        from: it is built again, under the same precondition, and the row it
        publishes from its constructor carries a new stamp, which is what
        every app following the row rebuilds on.

        **The precondition binds a railroad that is loaded.** An app that is
        standing holds `NO_RAILROAD`: nothing is bound to the steel, no
        turnout can throw under it, and there is no drawing for the rails in
        front of a person to disagree with — which is the whole of what the
        precondition asks them to confirm. Waiting for `off` there would
        refuse the first railroad a box ever loads, leaving a redeploy as the
        only way to name one, which is what ADR-0060 says choosing a railroad
        is not (#564).
        """
        railroad = payload.get("railroad")
        if not isinstance(railroad, str) or not railroad:
            return
        if self._name and self._power != OFF:
            return
        self._take(railroad, (railroad, None))

    def keep(self, name: str) -> None:
        """Go back to running `name`, and remember nothing.

        A gesture is an event: nothing hands it over a second time, so there
        is no row standing that would be attempted, refused and attempted
        again. A person who fixes the drawing and picks it again is picking
        again, and it is tried again — which is what `Loaded` gets from the
        later stamp on a republished row and this gets for free.
        """
        self._name = name
        self._moved = False


class Running(Protocol):
    """A layout binding built on a railroad, as the rebuild loop runs it."""

    @property
    def position(self) -> dict[str, str]:
        """Where each train stands, which a rebuild under the same name
        carries into the next build (ADR-0071)."""
        ...

    @property
    def fast_clock(self) -> FastClock:
        """The fast clock standing at what it reads now, which a rebuild
        under the same name starts the next build's at (#1372)."""
        ...

    def run(self, until: Callable[[], bool]) -> None:
        """The binding's inner loop, returning once `until()` is true."""
        ...


class LayoutBinding[Read](Protocol):
    """What a layout binding hands the rebuild loop (ADR-0086): how it reads
    a railroad, what it runs on where the drawing is not a valid drawing, the
    `Layout` in what it read, how it builds, and the rows it owns.

    `Read` is that binding's documents — a layout and a roster for `layout`,
    a layout for the simulator — and comes back to `build` as it read them.
    """

    owned: Sequence[str]
    """The filters of the retained rows the binding writes (`dropped`)."""

    def read(self, railroad: str) -> Read:
        """`railroad`'s documents, raising as `Documents` does."""
        ...

    def nothing(self, railroad: str) -> Read:
        """What the binding runs on where `railroad`'s drawing is not a valid
        drawing and there is no build to keep (ADR-0085, decision 4)."""
        ...

    def layout(self, read: Read) -> Layout:
        """The `Layout` inside what `read` gave."""
        ...

    def build(
        self,
        read: Read,
        position: dict[str, str],
        built: bool,
        fast_clock: FastClock | None,
    ) -> Running:
        """The app built on `read`, with its own `Clock`, ready to run: the
        trains standing at `position`, the fast clock at `fast_clock`, or
        where it is None at the start the railroad keeps, and `built` false
        where nothing was built from the drawing. A step only this binding
        needs before it is constructed happens here (ADR-0086, decision 2)."""
        ...


def standing[Read](
    bus: Bus,
    loaded: Loaded,
    stop: threading.Event,
    log: Callable[[str], None],
    reading: Callable[[str], Read],
    period_s: float,
    *,
    wait: Callable[[float], object] | None = None,
) -> Read | None:
    """The documents an app comes up on, waited for: what a **cold start**
    does where `taken` is what a reload does.

    An app is started on no railroad, or on one the store may not have —
    nothing on a command line names one (ADR-0072, decision 5), the store's
    record names one since deleted, or the store is empty because nothing
    seeds it and nobody has drawn yet (docs/DEPLOY.md, #564).
    A railroad is a starting point rather than a binding (ADR-0060), so an
    app in that state **stands**: it stays up, holds `NO_RAILROAD`, watches
    the bus, and is built on the first railroad named that the store can
    give. The binding of the layout interface publishes `NO_RAILROAD` on the
    row each time it comes to stand (`Answering.stands`, #727). Exiting
    instead put four of the six containers on a fresh box into a restart loop
    that this repository's own deploy page calls an ordinary state.

    It is the same rule `taken` states, with nothing to fall back on: an app
    still running the railroad it had is worth more than one running none
    (ADR-0050), and where it never had one, standing is what is left. A store
    that is not answering at all is waited for rather than refused, which is
    `lib/documents.py`'s own retry and not a case here.

    **The broker comes before this**, which is why `bus` is an argument: an
    app that cannot hear the row has nothing to stand for. `lib/startup.py`
    states that order.

    What is watched is `loaded`'s own: the row for the scheduler and the
    dispatcher, which follow it, and the gesture for the
    binding of the layout interface that answers it — neither of which is
    this function's business. The subscription is dropped at the top of each
    turn and before the documents are read, so that the app built next
    subscribes once and on its own terms — and so that a railroad named while
    the store is being read cannot leave this returning one railroad's
    documents under another's name.

    The line saying the app stands is said **after** it is listening: a
    gesture is an event, and one sent by whoever read the line — a person
    with a shell, or the system suite naming a railroad to a process it
    started — is heard rather than gone.

    Each turn drains and then waits `period_s` on `wait`, which is
    `stop.wait` when none is given. An app on `MqttBus` passes `bus.wait`, so
    it takes a message when it arrives, and `stop` is checked once a turn.
    """
    if wait is None:
        wait = stop.wait
    while not stop.is_set():
        bus.forget()
        if loaded.name:
            try:
                return reading(loaded.name)
            except (OSError, ValueError, TypeError) as refused:
                log(f"'{loaded.name}': {refused}")
                loaded.keep(NO_RAILROAD)
        loaded.stands(bus)
        loaded.follow(bus)
        log("standing: no railroad to come up on, waiting for one to be named")
        while not stop.is_set() and not loaded.moved:
            bus.drain()
            wait(period_s)
    return None


def _drawn[Read](
    reading: Callable[[str], Read],
    nothing: Callable[[str], Read],
    log: Callable[[str], None],
) -> Callable[[str], tuple[Read, bool]]:
    """What a binding of the layout interface reads a railroad with: its
    documents and `True`, or `nothing` under its name and `False` where its
    drawing is not a valid drawing (ADR-0085, decision 4).

    A railroad whose drawing does not derive **stays named**. The binding
    records it and says on the row that nothing was built, so the page opens
    the drawing for the fix rather than losing it (#885). `nothing` is what
    the binding runs on where there is nothing else — after a restart, or a
    pick while it stands — so that it still answers the power, which a person
    driving the station by hand presses (rails49/dccex#329).

    A railroad the store does not have is raised as before: there is no
    drawing to open, and the binding stands (`standing`) or stays on the one
    it runs (`_answered`).
    """

    def read(railroad: str) -> tuple[Read, bool]:
        try:
            return reading(railroad), True
        except (ValueError, TypeError) as refused:
            log(f"'{railroad}': {refused} — named, and nothing built")
            return nothing(railroad), False

    return read


def _answered[Read](
    bus: Bus,
    documents: Documents,
    loaded: Answering,
    built: str,
    held: tuple[Read, bool],
    log: Callable[[str], None],
    reading: Callable[[str], tuple[Read, bool]],
) -> tuple[Read, bool] | None:
    """The documents to build next, or `None` where the binding builds
    nothing and goes on running what it holds: what `taken` is for a
    follower, for the binding that answers the pick.

    `reading` is `_drawn`'s. A drawing that is not a valid drawing **names
    the railroad without building it** (ADR-0085, decision 4): the store
    records it as loaded, so a restart comes up on it, and the row says
    `built: false` with a new stamp. After a save of the loaded railroad
    that is the same name; after a pick, another. Either way this app keeps
    the build it runs — the last one in memory, ON still answered — and
    clears none of its rows (#889).

    A railroad the store does not have is said and not taken, as `taken`
    says it: `held`, the documents of the railroad still built and whether
    anything was built from them, come back to be built again.
    """
    try:
        read = reading(loaded.name)
    except OSError as refused:
        log(f"'{loaded.name}': {refused} — staying on '{built}'")
        loaded.keep(built)
        return held
    if read[1]:
        return read
    documents.put_loaded(loaded.name)
    bus.publish(RAILROAD, {"name": loaded.name, BUILT: False})
    loaded.keep(built)
    return None


def named(railroad: str) -> str:
    """A railroad as an app's log names it: quoted, or said to be absent.

    One spelling for the sentence every app prints when it is up.
    """
    return f"'{railroad}'" if railroad else "no railroad"


def taken[Read](
    loaded: Loaded,
    built: str,
    held: Read,
    log: Callable[[str], None],
    reading: Callable[[str], Read],
) -> Read:
    """The documents of the railroad just named, or `held`, the ones the app
    is running, where the store has no such railroad or its documents do not
    load.

    A railroad the store cannot give is **said and not taken**: it is
    reported against the railroad still built, `keep` puts that one back, and
    what comes back are the documents the app already had — an app still
    running the last railroad being worth more than one running none
    (ADR-0050). They are not read again: under the same name the store now
    holds what was just refused — a saved drawing that does not derive — and
    reading `built` raised out of the app, which came back standing (#883).
    A store that is not answering at all is waited for rather
    than refused, which is `lib/documents.py`'s own retry and not a case
    here.

    Here rather than in `lib/startup.py` beside `connected` and `retained`:
    those are the shape a process comes up in, and this is what an app does
    when the railroad **moves under it**, which is this module's whole
    subject. Here rather than in each app because it is one rule about the
    whole system — written once in each app that reads documents, it could
    be fixed in one place and left wrong in another (#502).

    The followers that read documents call this: the scheduler and the
    dispatcher. A row saying `built: false` never reaches it, being dropped
    on arrival (`Loaded._said`); what it still catches is a railroad the
    store refuses on a row that said it was built. The two bindings call
    `_answered`, which also names a railroad its drawing cannot build.

    `reading` is the one thing those apps differ in: a railroad's name to
    what that app reads, which is one document for the scheduler and two for
    the dispatcher. Generic in what it answers — `Read` is that app's
    documents and never the store's face they came off — so each comes back
    as the app wrote it rather than through a cast.
    """
    try:
        return reading(loaded.name)
    except (OSError, ValueError, TypeError) as refused:
        log(f"'{loaded.name}': {refused} — staying on '{built}'")
        loaded.keep(built)
        return held


def _still_standing(position: dict[str, str], layout: Layout) -> dict[str, str]:
    """Where each train stood under the last build, less any train whose
    block `layout` lacks: what a binding of the layout interface carries into
    a rebuild under the same railroad name (ADR-0071).

    With track power off a restore or a saved edit changes the drawing and
    not the track, so a train stands where it stood. Only a block that has
    gone takes a train with it, there being nowhere left in the drawing to
    say it stands. A train longer than its block stays: that is where the
    steel has it, and fitting is the dispatcher's question, not the
    binding's.
    """
    return {train: block for train, block in position.items() if block in layout.blocks}


def rebuilding[Read](
    bus: Bus,
    documents: Documents,
    railroad: str,
    stop: threading.Event,
    binding: LayoutBinding[Read],
    log: Callable[[str], None],
    period_s: float,
    retained_s: float,
    *,
    wait: Callable[[float], object] | None = None,
) -> None:
    """A layout binding's life on the bus, from the store's record to the
    rows it clears on each move: the loop `layout` and the simulator share
    (ADR-0086). Each hands over its `binding`; everything else is here.

    **The record first** (`Answering.recorded`), and the cold start on it,
    standing where the store cannot give it (`standing`). A drawing that is
    not a valid drawing builds on `binding.nothing` and is named with
    `built: false` (`_drawn`).

    Then one railroad each time round. **`follow` comes first**: what this
    app watches is a gesture, and an event is not retained, so a press landing
    before the subscription — in the build, or between the app's opening rows
    and its own handlers — would simply be gone (ADR-0059, decision 5). The
    railroad is **recorded** before the build, so the next start comes up on
    it. The build runs until another railroad is picked or `stop` is set, and
    a stop returns. A pick whose drawing is not a valid drawing is named and
    this build goes on running, its rows kept (`_answered`, ADR-0085,
    decision 4). One that builds takes the trains with it **under the same
    name**, less any whose block the new drawing lacks (ADR-0071), and the
    fast clock where it stood (#1372), and neither under another; then the
    rows the binding owns go (`dropped`). A cold start is handed no train
    and no clock.

    `wait` is what `standing` waits on, `stop.wait` when none is given.
    """
    loaded = Answering.recorded(documents, railroad, log)
    reading = _drawn(binding.read, binding.nothing, log)
    came = standing(bus, loaded, stop, log, reading, period_s, wait=wait)
    if came is None:
        return
    read, derived = came
    log(f"'{loaded.name}': {len(binding.layout(read).blocks)} blocks")
    position: dict[str, str] = {}
    fast_clock: FastClock | None = None
    while not stop.is_set():
        loaded.follow(bus)
        documents.put_loaded(loaded.name)
        running = binding.build(read, position, derived, fast_clock)
        built = loaded.name
        log(f"up on {named(built)}")
        picked: tuple[Read, bool] | None = None
        while picked is None:
            running.run(until=lambda: stop.is_set() or loaded.moved)
            if not loaded.moved:
                return
            picked = _answered(
                bus, documents, loaded, built, (read, derived), log, reading
            )
        read, derived = picked
        same = loaded.name == built
        position = (
            _still_standing(running.position, binding.layout(read)) if same else {}
        )
        fast_clock = running.fast_clock if same else None
        gone = dropped(bus, binding.owned, stop, retained_s)
        log(f"loading '{loaded.name}': {len(gone)} rows of '{built}' cleared")


def dropped(
    bus: Bus,
    filters: Sequence[str],
    stop: threading.Event,
    retained_s: float,
    keep: Sequence[str] = (),
) -> list[str]:
    """The railroad that was running, left: the app built on it stops
    answering and the rows it owns go, so that what is built next starts on a
    broker holding nothing of the last one (ADR-0060).

    The filters are subscribed here and dropped again as soon as they have
    been read. Subscribing is how a broker hands over what it holds, and what
    has to be found is precisely the row **this process never wrote** — a
    desired speed for a locomotive the new railroad does not have, occupancy
    for a block end it does not have — which no rebuild republishes and
    nothing else would ever drop. A cold start has nothing to hand over, so
    an app coming up alone does none of this and comes up exactly as it did
    before there was a reload (ADR-0059, decision 5).

    `retained_s` is that moment, waited on `stop` so a signal arriving in it
    ends the process rather than being sat on.

    **A rebuild under the same name keeps what a person told the apps about
    the steel** (ADR-0071). With track power off a restore or a saved edit
    changes the drawing and not the track, and every train stands where it
    stood, so the app hands over `keep` — topics, not filters — and those
    rows stay on the broker for the app built next to adopt, as it would
    after a restart. Under another name nothing is kept: a block's name in
    one railroad says nothing about the steel of another.
    """
    bus.forget()
    for owned in filters:
        bus.subscribe(owned, _nothing)
    stop.wait(retained_s)
    gone = cleared(bus, filters, keep)
    bus.forget()
    return gone


def _nothing(topic: str, payload: Payload) -> None:
    """What an app's own rows are subscribed with while they are being found.
    Nothing reads them: a row has one writing role and the app doing the
    subscribing is it (ADR-0035)."""


def cleared(bus: Bus, filters: Sequence[str], keep: Sequence[str] = ()) -> list[str]:
    """Every retained row the bus holds under `filters`, dropped, and their
    topics in the order they were held — but for the topics in `keep`, which
    stay (`dropped`).

    What the bus holds and not what this process published: the rows that
    matter are the ones a **previous** railroad left — one per address, one
    per block end — which no rebuild republishes and nothing else drops. An
    app subscribes the filters it owns so that the broker hands them over,
    and then this drops whatever came (ADR-0060).
    """
    gone = [
        topic
        for topic in bus.last_values
        if topic not in keep and any(matches(one, topic) for one in filters)
    ]
    for topic in gone:
        bus.clear(topic)
    return gone
