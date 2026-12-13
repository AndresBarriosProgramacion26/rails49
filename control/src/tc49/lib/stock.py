"""The two stock documents: a catalogue's models, and a railroad's roster.

`catalogue/<model>.yaml` is one file per model, shared between railroads — a
product does not become a different product on another layout, so the
catalogue sits outside `layouts/` and every railroad reads the same models
(GLOSSARY.md, **Catalogue**). `layouts/<railroad>.roster.yaml` keeps its path
and its name and changes referent: the cars the railroad owns, with the trains
made up from them beside (ADR-0045).

**Unknown keys are ignored, not refused**, in both documents and at every
level, which is the opposite of what the drawing and the scenario do. The
difference is that stock is a person's own catalogue of physical things: a
field for the manufacturer, or for which shelf a locomotive lives on, is
worth writing down and no version of this software will ever read it. What is
required is still required, so a misspelt `model:` is a car that names none
and is refused where the mistake was made.

A car's fields are merged onto its model's here rather than by whatever reads
one, so **the merged result is what is validated** and every consumer sees a
complete car however it was written. A model's `acceleration`, `deceleration`,
`max_speed` and `full_power` are merged the same way, and where neither the
car nor its model gives one the car carries the default from
`tc49.lib.roster`.

**In `lib` and not in the store**, though the store is what keeps the files:
what validates a document is what reads one, and an app in its own process
reads its railroad's roster off the store's HTTP face and cannot import the
store to make sense of it (ADR-0013, ADR-0059 decision 5). The same place
`Layout.from_document` already was, and for the same reason.

An **entry in a train names either a car or a model**
([ADR-0061](../../../docs/adr/0061-stock-with-nothing-of-its-own-is-named-by-its-model.md)):
`cars` holds identified stock — an item with an address, or with a field
corrected on it — and an item with nothing of its own is named by its model
where it is used. Either way the entry is loaded into a `Car`, so nothing
downstream of the roster reads which shape it was written in.
"""

from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit

from tc49.lib.layout import as_mapping, check_length, check_name, check_required
from tc49.lib.roster import (
    ACCELERATION_KMH_S,
    DECELERATION_KMH_S,
    FULL_POWER_PERCENT,
    KINDS,
    MAX_SPEED_KMH,
    MODES,
    ORIENTATIONS,
    SCALES,
    Car,
    Colour,
    Coupled,
    Function,
    Model,
    Roster,
    Train,
)
from tc49.lib.settings import SPEED_MAX_KMH


def validate_model(doc: Any, name: str) -> Model:
    """One catalogue file: what a product is.

    The file names itself, as a roster does, and the name is the key every
    car refers to it by — so a file whose `model:` disagrees with its path is
    refused rather than filed under one name and referred to by the other.
    What a person reads is `name`, which is the key where it is absent
    (#975).
    """
    where = f"model '{name}'"
    spec = check_required(doc, f"{where} document", {"model", "kind", "length"})
    check_name(spec["model"], "model")
    if spec["model"] != name:
        raise ValueError(f"{where}: file names itself '{spec['model']}'")
    functions = _functions(spec.get("functions"), where)
    decoder = spec.get("decoder", bool(functions))
    if not isinstance(decoder, bool):
        raise TypeError(f"{where}: decoder must be true or false, got {decoder!r}")
    # A function is a bit on a decoder, so a product with none has nothing
    # for a number to name.
    if not decoder and functions:
        raise ValueError(f"{where} has no decoder and lists functions")
    return Model(
        name,
        _display_name(spec.get("name", name), where),
        _kind(spec["kind"], where),
        check_length(spec["length"], where),
        functions,
        _text(spec.get("manufacturer"), f"{where}: manufacturer"),
        _scale(spec.get("scale"), where),
        _text(spec.get("description"), f"{where}: description"),
        decoder,
        _notes(spec.get("notes"), where),
        *(_rate(spec.get(key), key, where) for key in MOTION),
        full_power=_rate(spec.get("full_power"), "full_power", where, 100),
    )


def validate_roster(doc: Any, catalogue: Mapping[str, Model]) -> Roster:
    """A railroad's stock: its cars, and the trains made up from them.

    The catalogue is passed in because a car is only complete against it: a
    car names a model, and a model the installation does not have is a car
    nothing can say the length of.
    """
    spec = check_required(doc, "roster document", {"roster", "trains"})
    railroad = spec["roster"]
    check_name(railroad, "roster's railroad")
    where = f"roster '{railroad}'"

    cars: dict[str, Car] = {}
    owner: dict[str, str] = {}  # decoder address -> the car wearing it
    carrier: dict[str, str] = {}  # camera -> the car carrying it
    for name, car_spec in as_mapping(spec.get("cars") or {}, f"{where}: cars").items():
        car = _car(car_spec, catalogue, f"{where}: car '{name}'")
        # One railroad, one decoder per address: two cars on one address both
        # answer the same packet, and no run can tell them apart.
        if car.addr is not None:
            if car.addr in owner:
                raise ValueError(
                    f"{where}: cars '{owner[car.addr]}' and '{name}' share"
                    f" address '{car.addr}'"
                )
            owner[car.addr] = name
        # One camera rides in one car: two naming it would put one picture
        # on two trains.
        if car.camera is not None:
            if car.camera in carrier:
                raise ValueError(
                    f"{where}: cars '{carrier[car.camera]}' and '{name}' share"
                    f" camera '{car.camera}'"
                )
            carrier[car.camera] = name
        cars[name] = car

    trains = {
        name: _train(train_spec, cars, catalogue, f"{where}: train '{name}'")
        for name, train_spec in as_mapping(spec["trains"], f"{where}: trains").items()
    }
    # One car stands in one train: two naming it would have a write for
    # either reach the train the other is running in (#1057).
    standing: dict[str, str] = {}  # car -> the first train naming it
    for name, train_spec in cast(dict[str, dict[str, Any]], spec["trains"]).items():
        for entry in cast(list[dict[str, str]], train_spec.get("cars") or []):
            car = entry.get("car")
            if car is None:
                continue  # a model entry builds its own car (ADR-0061)
            if standing.setdefault(car, name) != name:
                raise ValueError(
                    f"{where}: car '{car}' is in trains '{standing[car]}' and '{name}'"
                )
    return Roster(railroad, trains, cars)


def _car(doc: Any, catalogue: Mapping[str, Model], where: str) -> Car:
    """A car: its model with fields overridden, merged.

    Zero overrides is the ordinary case and still names a model, so there is
    one shape to read and the model is where a length is corrected once for
    every item of that product.
    """
    spec = check_required(doc, where, {"model"})
    named = spec["model"]
    model = catalogue.get(named) if isinstance(named, str) else None
    if model is None:
        raise ValueError(f"{where}: names unknown model {named!r}")
    acceleration, deceleration, max_speed, full_power = _motion(model, spec, where)
    return Car(
        model.model,
        _kind(spec["kind"], where) if "kind" in spec else model.kind,
        check_length(spec["length"], where) if "length" in spec else model.length,
        (
            _functions(spec["functions"], where)
            if "functions" in spec
            else model.functions
        ),
        _addr(spec.get("addr"), where),
        # Inherited, never overridden: what a product is stays the product's
        # (`lib.roster.Car`). A car naming these would be describing a
        # different one, so they are not read off the car's own document.
        model.manufacturer,
        model.scale,
        model.description,
        _camera(spec.get("camera"), where),
        # The car's own, kept beside the model's rather than replacing them:
        # a note about this item says nothing about the product (#975).
        _notes(spec.get("notes"), where),
        acceleration=acceleration,
        deceleration=deceleration,
        max_speed=max_speed,
        full_power=full_power,
    )


def _train(
    doc: Any, cars: Mapping[str, Car], catalogue: Mapping[str, Model], where: str
) -> Train:
    """A train: an ordered list of the stock it is made up of, head first.

    Its length and its kind are derived from those cars and are never
    authored: a train stating `length` would be two ways to know one length,
    which is the field that rots, so it is refused.

    **An empty `cars` list names no cars** and is refused in the same words as
    a train with no `cars` key: a train is the cars it is made up of, and one
    of none would be a train of no length on every run view (#412).

    `colour` is required and is one of `Colour`.

    The catalogue is here because an entry may name a model rather than a car
    (ADR-0061), and a model is what such an entry is built from.
    """
    spec = as_mapping(doc, where)
    if "length" in spec:
        raise ValueError(
            f"{where}: states a length — a train's length is the sum of its"
            " cars and is never authored"
        )
    if "cars" not in spec:
        raise ValueError(f"{where}: names no cars")
    priority = spec.get("priority")
    if priority is not None and not isinstance(priority, int):
        raise ValueError(f"{where}: priority must be an integer, got {priority!r}")

    if not isinstance(spec["cars"], list):
        raise TypeError(f"{where}: cars must be a list, head first")
    if not spec["cars"]:
        raise ValueError(f"{where}: names no cars")
    ordered = [
        _coupled(entry, cars, catalogue, where)
        for entry in cast(list[Any], spec["cars"])
    ]
    if "colour" not in spec:
        raise ValueError(f"{where}: names no colour")
    if spec["colour"] not in list(Colour):
        raise ValueError(
            f"{where}: colour must be one of {', '.join(Colour)},"
            f" got {spec['colour']!r}"
        )
    return Train(tuple(ordered), priority, colour=Colour(spec["colour"]))


def _coupled(
    entry: Any, cars: Mapping[str, Car], catalogue: Mapping[str, Model], where: str
) -> Coupled:
    """One place in a train: what stands there, and which way round it is
    coupled.

    The entry names **either a car or a model** (ADR-0061). A car is
    identified stock — an item with an address, or with a field corrected on
    that item — and anything else is named by its model here, because ten
    identical hoppers have nothing to tell one from another and a name for
    each would be a distinction the document then asks a person to maintain.
    Naming both would be two ways to say which item this is, so it is refused
    where the mistake was made.

    An entry naming a model builds a car from it with no address and nothing
    overridden: having something of its own to say is exactly what puts an
    item on `cars` instead.
    """
    held = as_mapping(entry, f"{where}: car entry")
    if ("car" in held) == ("model" in held):
        both = "car" in held
        raise ValueError(
            f"{where}: a car entry names either a car or a model, and this"
            f" names {'both' if both else 'neither'}"
        )
    if "car" in held:
        named = held["car"]
        if not isinstance(named, str) or named not in cars:
            raise ValueError(
                f"{where}: names car {named!r}, which the railroad has not"
            )
        car = cars[named]
    else:
        named = held["model"]
        model = catalogue.get(named) if isinstance(named, str) else None
        if model is None:
            raise ValueError(f"{where}: names unknown model {named!r}")
        car = _anonymous(model)
    orientation = held.get("orientation", ORIENTATIONS[0])
    if orientation not in ORIENTATIONS:
        raise ValueError(
            f"{where}: car '{named}' orientation must be"
            f" {' or '.join(repr(one) for one in ORIENTATIONS)},"
            f" got {orientation!r}"
        )
    return Coupled(car, orientation)


def _anonymous(model: Model) -> Car:
    """An item with nothing of its own: its model, entire, with no address,
    and the model's momentum, maximum speed and full-power speed or the
    defaults.

    A `Car` all the same, so length, kind and functions derive exactly as
    they do for a named one and nothing downstream of the roster can tell the
    two entries apart (ADR-0061).
    """
    acceleration, deceleration, max_speed, full_power = _motion(model, {}, "")
    return Car(
        model.model,
        model.kind,
        model.length,
        model.functions,
        None,
        model.manufacturer,
        model.scale,
        model.description,
        acceleration=acceleration,
        deceleration=deceleration,
        max_speed=max_speed,
        full_power=full_power,
    )


MOTION = ("acceleration", "deceleration", "max_speed")
"""A model's momentum and maximum speed, which a car may override."""


def _rate(value: Any, key: str, where: str, top: float = SPEED_MAX_KMH) -> float | None:
    """One of `MOTION` or `full_power`, absent where unstated: a number above
    0 and at most `top`. For `MOTION` that is `SPEED_MAX_KMH`, in scale km/h
    per second for a rate and scale km/h for the maximum speed; `full_power`
    is a percentage of the maximum speed, at most 100."""
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        # Written so that `nan`, which compares false with everything, fails.
        or not 0 < value <= top
    ):
        raise ValueError(
            f"{where}: {key} must be a number above 0 and at most {top:g},"
            f" got {value!r}"
        )
    return float(value)


def _motion(
    model: Model, spec: Mapping[str, Any], where: str
) -> tuple[float, float, float, float]:
    """A car's `MOTION` and full-power speed: its own, else its model's, else
    the default. None of the four may be 0, so `or` passes over only an absent
    one."""
    acceleration, deceleration, max_speed = (
        _rate(spec.get(key), key, where) for key in MOTION
    )
    full_power = _rate(spec.get("full_power"), "full_power", where, 100)
    return (
        acceleration or model.acceleration or ACCELERATION_KMH_S,
        deceleration or model.deceleration or DECELERATION_KMH_S,
        max_speed or model.max_speed or MAX_SPEED_KMH,
        full_power or model.full_power or FULL_POWER_PERCENT,
    )


def _kind(kind: Any, where: str) -> str:
    """A model's kind, which is one of four. A train's kind is derived and is
    never written down, so these are the only ones a document says."""
    if kind not in KINDS:
        raise ValueError(
            f"{where}: kind must be {' or '.join(repr(one) for one in KINDS)},"
            f" got {kind!r}"
        )
    return kind


def _text(value: Any, where: str) -> str | None:
    """One of a model's optional descriptive fields, absent where unstated.

    Refused rather than coerced, for `_addr`'s reason one field along: a
    `scale: 160` would read as a number where every other catalogue writes a
    word, and the two would not sort or compare as the same thing.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}: must be a non-empty string, got {value!r}")
    return value


def _display_name(named: Any, where: str) -> str:
    """A model's name as a person reads it: any characters, `Ae 6/6` among
    them, since it is not a file's name — the key is."""
    if not isinstance(named, str) or not named.strip():
        raise ValueError(f"{where}: name must be a non-empty string, got {named!r}")
    return named.strip()


def _scale(scale: Any, where: str) -> str | None:
    """A model's scale, one of eight words, absent where unstated.

    YAML reads `scale: 0` as an integer, so a number is refused naming the
    quotes, as a function number written as one is, rather than coerced.
    """
    if scale is None:
        return None
    if not isinstance(scale, str):
        raise TypeError(f'{where}: scale must be a string — write scale: "{scale}"')
    if scale not in SCALES:
        raise ValueError(
            f"{where}: scale must be one of {', '.join(SCALES)}, got {scale!r}"
        )
    return scale


def _notes(notes: Any, where: str) -> str | None:
    """Free text about a model or a car, absent where there is none."""
    if notes is None:
        return None
    if not isinstance(notes, str):
        raise TypeError(f"{where}: notes must be a string, got {notes!r}")
    return notes


def _addr(addr: Any, where: str) -> str | None:
    """A car's decoder address, absent where it has no decoder.

    A string, and not coerced to one: `addr: 460` and `addr: "460"` would
    otherwise be one address written two ways, and two cars wearing them
    would not read as the collision they are.
    """
    if addr is None:
        return None
    if not isinstance(addr, str) or not addr:
        raise ValueError(
            f"{where}: address must be a non-empty string — quote it, as"
            f' `addr: "460"` — got {addr!r}'
        )
    return addr


def _camera(camera: Any, where: str) -> str | None:
    """The URL of a car's camera's MJPEG stream, absent where it carries none.

    Scheme `http`, a host, an optional port 1–65535, and an optional path and
    query; no login, fragment or whitespace. The login is the `camera` app's
    environment, never the roster (ADR-0082). Carried as written, and a
    string, not coerced, for `_addr`'s reason.
    """
    if camera is None:
        return None
    trouble = _camera_trouble(camera)
    if trouble is not None:
        raise ValueError(
            f"{where}: camera must be the URL of its MJPEG stream, as"
            f' `camera: "http://192.0.2.58/media/?action=stream"` —'
            f" {trouble}, got {camera!r}"
        )
    return camera


def _camera_trouble(camera: Any) -> str | None:
    """What is wrong with a camera's URL, or `None`. The Stock screen says the
    same in the same order (`ui/src/model/stock.ts`, `streamTrouble`)."""
    if not isinstance(camera, str):
        return "it is not a string"
    if any(char.isspace() for char in camera):
        return "it holds whitespace"
    try:
        url = urlsplit(camera)
    except ValueError:
        return "it is not a URL"
    if url.scheme != "http":
        return "it must start http://"
    if "@" in url.netloc:
        return "leave the login out: the camera app has it"
    if not url.hostname:
        return "it names no host"
    try:
        if url.port == 0:
            return "its port must be 1–65535"
    except ValueError:
        return "its port must be 1–65535"
    if "#" in camera:
        return "leave out the # and what follows it"
    return None


def _functions(spec: Any, where: str) -> dict[str, Function]:
    """What each function number does on this product.

    The key is the number **written as a string**, because YAML integer keys
    and JSON object keys do not agree.

    A name and how its button answers are the whole of the entry: a function
    is one bit, so there is nothing a value list could say that a translator
    could send (ADR-0063).
    A `values` is an unknown key like any other here and is ignored, which is
    what `check_required` is lenient for.
    """
    functions: dict[str, Function] = {}
    for number, entry in as_mapping(spec or {}, f"{where}: functions").items():
        at = f"{where}: function {number!r}"
        if not isinstance(cast(Any, number), str):
            raise TypeError(f"{at}: the number is written as a string — quote it")
        held = check_required(entry, at, {"name"})
        name = held["name"]
        if not isinstance(name, str) or not name:
            raise ValueError(f"{at}: name must be a non-empty string, got {name!r}")
        mode = held.get("mode", MODES[0])
        if mode not in MODES:
            raise ValueError(
                f"{at}: mode must be"
                f" {', '.join(repr(one) for one in MODES[:-1])} or {MODES[-1]!r},"
                f" got {mode!r}"
            )
        functions[number] = Function(name, mode)
    return functions
