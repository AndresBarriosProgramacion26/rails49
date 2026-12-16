"""The stock documents: the models a catalogue holds, and the cars and trains
a railroad owns.

A **model** is what a product is — a length, a **kind**, and what each
function does on it — and it is a fact about the product rather than about any
railroad, so two railroads owning the same item read one entry (GLOSSARY.md,
**Model**). A **car** is one item a railroad owns: that model with zero or
more fields overridden, plus its own address where it has a decoder. A
**train** is an ordered list of cars, each recording which way round it is
coupled, and its length and its kind are derived from them
([ADR-0045](../../../docs/adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)).

A railroad's roster is the cars it owns, with the trains made up from them
alongside (GLOSSARY.md, **Roster**). Being on it is what makes stock **known**,
which is separate from a train being **placed** — a railroad at rest says what
stock it has without saying where any of it stands
([ADR-0039](../../../docs/adr/0039-a-train-may-be-off-the-layout.md)).

The types live here beside :mod:`tc49.lib.scenario` for the same reason that
one does: they are the shared vocabulary every app reads. The store owns the
YAML binding they are kept in; the **validator** is :mod:`tc49.lib.stock`,
beside them, because an app in its own process reads a roster off the store's
HTTP face and has no store to import (ADR-0013, ADR-0059 decision 5).

Nothing here is live state and nothing commands a function: a model records
what a function *means*, and a press reaches the device vocabulary through
`layout`, which finds the car and the number a name sits on (ADR-0045, #849).
"""

from dataclasses import dataclass, field
from enum import StrEnum

LOCOMOTIVE = "locomotive"
KINDS = (LOCOMOTIVE, "passenger", "freight", "special")
"""What a model may be. A train's kind is derived and is not one of these
(GLOSSARY.md, **Kind**): the two lists differ."""

ACCELERATION_KMH_S = 30.0
"""How fast a locomotive's speed rises, in scale km/h per second, where
neither its car nor its model gives an acceleration."""

DECELERATION_KMH_S = 45.0
"""How fast a locomotive's speed falls, in scale km/h per second, where
neither its car nor its model gives a deceleration."""

MAX_SPEED_KMH = 60.0
"""How fast a locomotive may run, in scale km/h, where neither its car nor its
model gives a maximum speed."""

FULL_POWER_PERCENT = 33.0
"""A locomotive's full-power speed, as a percentage of its maximum speed,
where neither its car nor its model gives one (GLOSSARY.md, **Full-power
speed**)."""

STEP_S = 0.1
"""How long after one step of a speed changing under momentum the next is
due, in seconds of the run clock (`tc49.layout.momentum`)."""

MIXED = "mixed"
LIGHT_ENGINE = "light engine"

SCALES = ("Z", "N", "TT", "H0", "S", "0", "1", "G")
"""What a model's scale may be: strings, `0` and `1` among them."""

LATCHING = "latching"
MOMENTARY = "momentary"
KEPT_OFF = "off"
MODES = (LATCHING, MOMENTARY, KEPT_OFF)
"""How a function answers its button: on at one press and off at the next, on
only while the button is held, or kept off by control and shown on no throttle
(GLOSSARY.md, **Function**)."""

FORWARD = "forward"
REVERSE = "reverse"
ORIENTATIONS = (FORWARD, REVERSE)


class Colour(StrEnum):
    """What a train's route and marks wear on the panel (GLOSSARY.md, **Train
    colour**), in the order a new train is given one in (docs/store/LAYOUT.md).
    The UI's copy is generated from this (`colour.generated.ts`, written by
    `tc49 generate`), as the rejection reasons' is (`tc49.lib.rejection`)."""

    ORANGE = "orange"
    PURPLE = "purple"
    BROWN = "brown"
    PINK = "pink"
    OLIVE = "olive"
    TEAL = "teal"
    NAVY = "navy"
    MAGENTA = "magenta"
    GOLD = "gold"
    MAROON = "maroon"


COLOUR_PATH = "ui/src/colour.generated.ts"


def render_colours() -> str:
    """The whole of `ui/src/colour.generated.ts`."""
    names = "\n".join(f'  | "{colour}"' for colour in Colour)
    order = "\n".join(f'  "{colour}",' for colour in Colour)
    return f"""\
// Generated from src/tc49/lib/roster.py. Run `tc49 generate` to update.

/** A train colour, as a train document names it. */
export type TrainColour =
{names};

/** Every train colour, in the order a new train is given one in. */
export const TRAIN_COLOURS: readonly TrainColour[] = [
{order}
];
"""


@dataclass(frozen=True)
class Function:
    """What one function number does on a product: a **name on a number**,
    and nothing else.

    A function is one bit wherever it was checked, so there is nothing for a
    value list to say: the desired row carries a boolean, and a model naming
    `low` and `high` would be naming states no translator could ever send
    ([ADR-0063](../../../docs/adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md)).
    What people mean by a range — volume, brightness, momentum — is written
    as decoder configuration, which is a different capability and would be a
    different row.

    `mode` is how a person drives that bit, latching, momentary or off, and a
    function that does not say is latching: what every function was before
    the mode could be written (#975).
    """

    name: str
    mode: str = LATCHING


@dataclass(frozen=True)
class Model:
    """What a product is, independent of any railroad that owns one.

    Shared between railroads, which is why it is keyed by its own name and
    not by the railroad's (GLOSSARY.md, **Catalogue**).

    `manufacturer`, `scale` and `description` are what a real product needs
    beyond a synthetic one, and all three are **plain data**: nothing filters,
    indexes or branches on them. They were already legal as unknown keys —
    `check_required` is lenient for stock documents precisely because "an
    unknown key there is a field someone added for a manufacturer or a shelf
    number" (#285) — so this promotes three of them from ignored to read.

    `scale` is a property of the product and not of the installation: the same
    prototype is made in N and H0. It affects no arithmetic, since `length` is
    millimetres of actual model track either way.

    `description` is free text, and it earns a field rather than a comment
    because comments do not survive a save (DRAWING.md): once a roster is
    written by anything but a person, a note in the YAML is lost. `notes` is
    free text too, the longer kind the stock view edits.

    `model` is the key — the file's name, what every car names — and `name` is
    what a person reads, which may hold any character and is the key where
    the document states none (#975). `decoder` is whether the product has
    one; a document that does not say has one where it lists functions.

    `acceleration` and `deceleration`, in scale km/h per second, and
    `max_speed`, in scale km/h, are the product's momentum and the speed it
    runs at, absent where the document gives none. `full_power` is its
    full-power speed as a percentage of `max_speed`, above 0 and at most 100,
    absent where the document gives none. Any kind may carry these; only a
    locomotive's are read.
    """

    model: str
    name: str
    kind: str
    length: int
    functions: dict[str, Function] = field(default_factory=dict[str, Function])
    manufacturer: str | None = None
    scale: str | None = None
    description: str | None = None
    decoder: bool = False
    notes: str | None = None
    acceleration: float | None = None
    deceleration: float | None = None
    max_speed: float | None = None
    full_power: float | None = None


@dataclass(frozen=True)
class Car:
    """One item a railroad owns: its **model with fields overridden**.

    The merged result, so a car is complete however it was written and one
    rule reads it — the model's every field, with anything the car said
    instead. `model` is kept because it is what the car *is*, and a car
    always names one.

    `addr` is the number programmed into its decoder, **bare** — no system
    prefix, unlike a point's (ADR-0045) — and absent where the car has no
    decoder.

    `manufacturer`, `scale` and `description` are carried so that "the model's
    every field" stays true of a car, but they are **inherited and never
    overridden**: who made a product and what scale it is are facts about the
    product, so a car saying otherwise would be describing a different one.

    `camera` is the URL of the MJPEG stream of the camera this car carries
    (`http://192.0.2.58/media/?action=stream`), absent where it carries
    none. It is the item's and never the model's: two cars of one product, one
    with a camera fitted, are still one product
    ([ADR-0082](../../../docs/adr/0082-the-camera-cars-picture-is-relayed-by-the-camera-app.md)).
    Last, so the positional constructions in `lib.stock` still hold.

    `notes` are the car's own, about this item rather than the product, and
    are kept beside the model's rather than overriding them (#975).

    `acceleration`, `deceleration`, `max_speed` and `full_power` are always
    set: the car's, else the model's, else `ACCELERATION_KMH_S`,
    `DECELERATION_KMH_S`, `MAX_SPEED_KMH` and `FULL_POWER_PERCENT`.
    """

    model: str
    kind: str
    length: int
    functions: dict[str, Function] = field(default_factory=dict[str, Function])
    addr: str | None = None
    manufacturer: str | None = None
    scale: str | None = None
    description: str | None = None
    camera: str | None = None
    notes: str | None = None
    acceleration: float = ACCELERATION_KMH_S
    deceleration: float = DECELERATION_KMH_S
    max_speed: float = MAX_SPEED_KMH
    full_power: float = FULL_POWER_PERCENT


@dataclass(frozen=True)
class Coupled:
    """A car's place in a train: which car, and which way round it is coupled.

    `reverse` says the car's nose points toward the tail, which is what makes
    a top-and-tail set a reversed locomotive at the end (GLOSSARY.md,
    **Orientation**).
    """

    car: Car
    orientation: str = FORWARD


@dataclass(frozen=True)
class Train:
    """A train the railroad has made up: an ordered list of cars, head first.

    Its length and its kind are **derived, never authored** — a length is one
    fact and the roster's whole job is that it stays one.

    `colour` is what its route wears on the panel. Nothing in the dispatcher,
    scheduler or layout reads it.
    """

    cars: tuple[Coupled, ...] = ()
    priority: int | None = None
    colour: Colour = field(kw_only=True)

    @property
    def length(self) -> int:
        """The sum of the train's cars, which is the whole of what the
        dispatcher's fit check reads a roster for."""
        return sum(coupled.car.length for coupled in self.cars)

    @property
    def kind(self) -> str:
        """What the train is, from **the cars it hauls, ignoring
        locomotives**: every hauled train has one, so counting them would
        make every train *mixed* and the classification would say nothing.
        Exactly one sort hauled gives that sort, more than one gives `mixed`,
        and nothing but locomotives is a `light engine` (GLOSSARY.md,
        **Kind**).
        """
        hauled = {
            coupled.car.kind for coupled in self.cars if coupled.car.kind != LOCOMOTIVE
        }
        if not hauled:
            return LIGHT_ENGINE
        return hauled.pop() if len(hauled) == 1 else MIXED

    @property
    def functions(self) -> tuple[Function, ...]:
        """What a person driving this train can switch: the functions its cars
        declare, **by name**, first car first and each name once.

        In the train's frame like everything else a throttle works in
        (GLOSSARY.md, **Throttle**): a set with a locomotive at each end has one
        headlight to press, not two, and which car — which address, which
        orientation — a press reaches is `layout`'s, the same composition it
        does for a speed. So the name is the whole of the entry, and the
        first car declaring one is the one that stands.

        No number: which function number a name sits on is what a model records
        for the translator to use, and it is a decoder detail no view shows
        (ADR-0045).

        An `off` function is no one's to switch, so it is not among a train's
        functions.
        """
        by_name: dict[str, Function] = {}
        for coupled in self.cars:
            for function in coupled.car.functions.values():
                if function.mode == KEPT_OFF:
                    continue
                by_name.setdefault(function.name, function)
        return tuple(by_name.values())

    @property
    def locomotive(self) -> str | None:
        """The model of the train's first locomotive, head first, else `None`
        — which a train of wagons only is. A car's kind is its own where it
        states one, so it is `Car.kind` that is read, not the model's. What the throttle draws the
        train as (ui/THROTTLE.md); a model name is not a decoder detail.
        """
        for coupled in self.cars:
            if coupled.car.kind == LOCOMOTIVE:
                return coupled.car.model
        return None

    @property
    def locomotives(self) -> tuple[str, ...]:
        """The address of each of the train's cars whose kind is locomotive
        and that has an address, head first: the cars a speed curve is kept
        for (GLOSSARY.md, **Speed curve**). A car's own kind is read where it
        states one, as `locomotive` reads it."""
        return tuple(
            coupled.car.addr
            for coupled in self.cars
            if coupled.car.kind == LOCOMOTIVE and coupled.car.addr is not None
        )

    @property
    def camera(self) -> str | None:
        """The URL of the train's camera's stream: the first car, head first,
        that carries one, else `None`. The `camera` app reads it to relay the
        picture (ADR-0082); no view does, since it is an address on the LAN.
        """
        for coupled in self.cars:
            if coupled.car.camera is not None:
                return coupled.car.camera
        return None

    @property
    def addresses(self) -> tuple[str, ...]:
        """The address of every car that has one, head first: the cars
        `layout` writes the train's speed to. The throttle shows them for a
        person to drive the train from another throttle, and never writes one
        (ui/THROTTLE.md, #1032).
        """
        return tuple(
            coupled.car.addr for coupled in self.cars if coupled.car.addr is not None
        )

    @property
    def priority_key(self) -> tuple[int, int]:
        """Where the train sorts against another: lowest number highest, and
        **a train with no priority after every train that has one**
        (GLOSSARY.md, **Priority**).

        Absent is not a number and is not written as one, so it cannot be
        confused with a number a document authored. Two trains at one
        priority compare equal and the caller's own order stands.
        """
        return (1, 0) if self.priority is None else (0, self.priority)


@dataclass(frozen=True)
class Roster:
    """A railroad's stock: the **cars** it owns, and the trains made up from
    them.

    Owned by the railroad rather than by a run, so one roster serves every
    scenario over that railroad — which is what makes a train's length one
    fact rather than one per scenario. A scenario says where a train starts;
    how long it is, is here.

    `trains` comes first because it came first and every
    caller already passes it positionally; the cars a train is made of are
    resolved at load, so a train answers for its own length without the
    roster in hand.
    """

    railroad: str
    trains: dict[str, Train]
    cars: dict[str, Car] = field(default_factory=dict[str, Car])

    def lengths(self) -> dict[str, int]:
        """Train to length, which is the whole of what the dispatcher's fit
        check and its `unknown_train` answer read a roster for."""
        return {name: train.length for name, train in self.trains.items()}
