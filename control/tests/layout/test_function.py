"""A throttle switching one of its train's functions by the name the
catalogue gives it (#849).

The name is the train's, as a throttle shows it (`Train.functions`), and
which decoders and which function numbers it reaches is `layout`'s: every car
in the train that has an address and declares the name, each on its first
number for it (#1097). The press is the holding throttle's alone, and is
accepted at any power and in either driving mode. Nothing else writes a
function row bar a train let go of having its momentary functions that are on
written off (#998) and the build writing each `off` function off
(rails49/.github#116), and `state/functions` says which of each train's functions are
on, read back off the rows themselves so a light a decoder still has on shows
on after a restart: a name is on where any of its rows is.
"""

from dataclasses import replace

from tc49.layout import LayoutInterface
from tc49.layout.interface import THROTTLE_SILENCE_S
from tc49.lib.bus import InProcessBus, Payload
from tc49.lib.clock import Clock
from tc49.lib.inventory import MANUAL
from tc49.lib.roster import Colour, Coupled, Function, Roster, Train
from tests.layout.railroad import (
    FUNCTIONS,
    WANTED_FUNCTION,
    build,
    gives,
    heard,
    lit,
    railroad,
    removed,
    settle,
    stand,
    stock,
    switches_function,
    takes,
    wired,
)


def rows(written: list[tuple[str, Payload]]) -> list[tuple[str, Payload]]:
    """Function rows as topic and the fields this app wrote, the stamp being
    the row's shape rather than this write's news."""
    return [
        (topic, {key: value for key, value in payload.items() if key != "at"})
        for topic, payload in written
    ]


def on(said: list[tuple[str, Payload]]) -> object:
    """What `state/functions` last carried."""
    return said[-1][1]["functions"]


def held(train: str = "lit") -> tuple[InProcessBus, list[tuple[str, Payload]]]:
    """A fresh app with the suite's throttle holding `train`, and every
    function row written from here on."""
    bus, _app = build()
    takes(bus, train)
    return bus, heard(bus, WANTED_FUNCTION + "/#")


def test_a_press_writes_the_row_of_every_addressed_car_declaring_the_name() -> None:
    """The coach ahead declares headlights and has no decoder, so the two
    locomotives behind it are the ones that answer, in the train's order: a
    second locomotive is not left dark (#1097)."""
    bus, written = held()
    switches_function(bus, "lit", "headlights", True)

    assert rows(written) == [
        (f"{WANTED_FUNCTION}/5/0", {"addr": "5", "function": "0", "value": True}),
        (f"{WANTED_FUNCTION}/6/0", {"addr": "6", "function": "0", "value": True}),
    ]


def test_a_press_with_on_false_writes_value_false() -> None:
    bus, written = held()
    switches_function(bus, "lit", "headlights", False)

    assert rows(written) == [
        (f"{WANTED_FUNCTION}/5/0", {"addr": "5", "function": "0", "value": False}),
        (f"{WANTED_FUNCTION}/6/0", {"addr": "6", "function": "0", "value": False}),
    ]


def test_a_name_on_two_numbers_is_the_first_the_car_declares() -> None:
    bus, written = held()
    switches_function(bus, "lit", "horn", True)

    assert rows(written) == [
        (f"{WANTED_FUNCTION}/5/3", {"addr": "5", "function": "3", "value": True})
    ]


def test_a_name_only_a_later_car_declares_reaches_that_car() -> None:
    bus, written = held()
    switches_function(bus, "lit", "bell", True)

    assert rows(written) == [
        (f"{WANTED_FUNCTION}/6/1", {"addr": "6", "function": "1", "value": True})
    ]


def test_a_press_from_a_throttle_not_holding_the_train_writes_nothing() -> None:
    bus, written = held()
    switches_function(bus, "lit", "headlights", True, throttle="t-2")
    switches_function(bus, "lit", "headlights", True, throttle=None)

    assert written == []


def test_a_press_on_a_train_no_throttle_holds_writes_nothing() -> None:
    bus, _app = build()
    written = heard(bus, WANTED_FUNCTION + "/#")
    switches_function(bus, "lit", "headlights", True)

    assert written == []


def test_a_name_the_train_does_not_declare_writes_nothing() -> None:
    bus, written = held()
    switches_function(bus, "lit", "smoke", True)

    assert written == []


def test_a_train_with_no_function_writes_nothing() -> None:
    bus, written = held("single")
    switches_function(bus, "single", "headlights", True)

    assert written == []


def test_a_press_while_the_power_is_off_is_written() -> None:
    """The app comes up `off`, and a light is not a wheel: a person turns the
    headlights on before the supply, and the row waits for it (ADR-0054)."""
    bus, written = held()
    assert bus.last_values["tc49/layout/state/power"]["power"] == "off"
    switches_function(bus, "lit", "headlights", True)

    assert len(written) == 2


def test_a_press_in_manual_is_written() -> None:
    bus, _app = build(driving=MANUAL)
    takes(bus, "lit")
    written = heard(bus, WANTED_FUNCTION + "/#")
    switches_function(bus, "lit", "headlights", True)

    assert len(written) == 2


def test_a_release_writes_no_function_row() -> None:
    """The headlights stay as the person left them: a release takes the
    lever out of a hand, and a light is nobody's to put out."""
    bus, written = held()
    switches_function(bus, "lit", "headlights", True)
    gives(bus, "lit")

    assert len(written) == 2


HORN_OFF = (f"{WANTED_FUNCTION}/5/3", {"addr": "5", "function": "3", "value": False})
"""The off row a press of the horn writes."""


def test_a_release_writes_a_momentary_function_that_is_on_off() -> None:
    """Nobody holds the horn's button once the train is let go, so the off
    its throttle would send is dropped as not the holder's: `layout` writes
    it, or the real locomotive keeps sounding (#998)."""
    bus, written = held()
    switches_function(bus, "lit", "horn", True)
    gives(bus, "lit")

    assert rows(written)[1:] == [HORN_OFF]


def test_a_release_before_another_throttle_takes_writes_the_off_once() -> None:
    """A panel's release before its take (#971): the off is written at the
    release, and the take after it writes nothing."""
    bus, written = held()
    switches_function(bus, "lit", "horn", True)
    gives(bus, "lit")
    takes(bus, "lit", throttle="t-2")

    assert rows(written)[1:] == [HORN_OFF]


def test_a_silent_throttle_writes_a_momentary_function_that_is_on_off() -> None:
    bus, app, clock = wired()
    takes(bus, "lit")
    written = heard(bus, WANTED_FUNCTION + "/#")
    switches_function(bus, "lit", "horn", True)
    settle(bus, app, clock, after=THROTTLE_SILENCE_S)

    assert rows(written)[1:] == [HORN_OFF]


def test_a_release_with_the_momentary_function_off_writes_no_row() -> None:
    bus, written = held()
    switches_function(bus, "lit", "horn", True)
    switches_function(bus, "lit", "horn", False)
    gives(bus, "lit")

    assert len(written) == 2


def test_a_release_with_the_momentary_function_never_pressed_writes_no_row() -> None:
    bus, written = held()
    gives(bus, "lit")

    assert written == []


def test_a_release_states_the_momentary_function_off() -> None:
    bus, _written = held()
    said = heard(bus, FUNCTIONS)
    switches_function(bus, "lit", "horn", True)
    gives(bus, "lit")

    assert on(said) == {"lit": {"horn": False}}


def test_a_train_taken_off_writes_no_function_row() -> None:
    bus, written = held()
    stand(bus, "lit", "up_w")
    switches_function(bus, "lit", "headlights", True)
    removed(bus, "lit")

    assert len(written) == 2


# -- which functions are on ----------------------------------------------------


def test_the_app_comes_up_saying_no_function_is_on() -> None:
    bus, _app = build()

    assert bus.last_values[FUNCTIONS]["functions"] == {}


def test_a_press_on_is_stated_on() -> None:
    bus, _written = held()
    said = heard(bus, FUNCTIONS)
    switches_function(bus, "lit", "headlights", True)

    assert on(said) == {"lit": {"headlights": True}}


def test_a_press_off_is_stated_off() -> None:
    bus, _written = held()
    said = heard(bus, FUNCTIONS)
    switches_function(bus, "lit", "headlights", True)
    switches_function(bus, "lit", "bell", True)
    switches_function(bus, "lit", "headlights", False)

    assert on(said) == {"lit": {"headlights": False, "bell": True}}


def restarted(
    *retained: tuple[str, Payload], roster: Roster | None = None
) -> InProcessBus:
    """A bus that outlived the app, holding the rows given, and a fresh app
    started on it, with `roster`, else `stock()`."""
    clock = Clock()
    bus = InProcessBus(clock)
    for topic, payload in retained:
        bus.publish(topic, payload)
    bus.drain()
    LayoutInterface(bus, railroad(), stock() if roster is None else roster, clock)
    bus.drain()
    return bus


def test_a_light_a_decoder_still_has_on_shows_on_after_a_restart() -> None:
    bus = restarted(
        (f"{WANTED_FUNCTION}/5/0", {"addr": "5", "function": "0", "value": True})
    )

    assert bus.last_values[FUNCTIONS]["functions"] == {"lit": {"headlights": True}}


def test_a_retained_row_no_name_sits_on_is_left_out() -> None:
    """A car no train holds, a number the car names nothing on, a number a
    press of that name would not reach — the horn's second — and a row that
    cannot be read."""
    bus = restarted(
        (f"{WANTED_FUNCTION}/99/0", {"addr": "99", "function": "0", "value": True}),
        (f"{WANTED_FUNCTION}/5/7", {"addr": "5", "function": "7", "value": True}),
        (f"{WANTED_FUNCTION}/5/2", {"addr": "5", "function": "2", "value": True}),
        (f"{WANTED_FUNCTION}/6/1", {"addr": "6", "function": "1", "value": "on"}),
    )

    assert bus.last_values[FUNCTIONS]["functions"] == {}


def test_a_name_is_on_where_any_of_its_rows_is_on() -> None:
    """The second locomotive's headlights still on after a restart, the
    first's off: the train's headlights show on (#1097)."""
    bus = restarted(
        (f"{WANTED_FUNCTION}/5/0", {"addr": "5", "function": "0", "value": False}),
        (f"{WANTED_FUNCTION}/6/0", {"addr": "6", "function": "0", "value": True}),
    )

    assert bus.last_values[FUNCTIONS]["functions"] == {"lit": {"headlights": True}}


def test_a_name_is_off_where_every_known_row_is_off() -> None:
    bus = restarted(
        (f"{WANTED_FUNCTION}/5/0", {"addr": "5", "function": "0", "value": False}),
    )

    assert bus.last_values[FUNCTIONS]["functions"] == {"lit": {"headlights": False}}


# -- functions kept off ---------------------------------------------------------


def kept_off() -> Roster:
    """Stock whose shunting is `off` (rails49/.github#116): a train `lit` of a
    coach with no address, a locomotive that also has headlights, and one
    whose shunting is latching; a train `solo` of one locomotive; and a car
    `spare` in no train, its shunting on two numbers."""
    return Roster(
        "bench",
        {
            "lit": Train(
                (
                    Coupled(lit(None, {"4": "shunting"})),
                    Coupled(lit("5", {"0": "headlights", "4": "shunting"})),
                    Coupled(
                        replace(
                            lit("6", {"4": "shunting"}),
                            functions={"4": Function("shunting")},
                        )
                    ),
                ),
                colour=Colour.ORANGE,
            ),
            "solo": Train(
                (Coupled(lit("8", {"4": "shunting"})),), colour=Colour.ORANGE
            ),
        },
        cars={"spare": lit("7", {"3": "shunting", "9": "shunting"})},
    )


def built(bus: InProcessBus, clock: Clock) -> list[tuple[str, Payload]]:
    """The function rows an app built on `bus` with `kept_off()` writes."""
    written = heard(bus, WANTED_FUNCTION + "/#")
    LayoutInterface(bus, railroad(), kept_off(), clock)
    bus.drain()
    return rows(written)


KEPT = [
    (
        f"{WANTED_FUNCTION}/{addr}/{number}",
        {"addr": addr, "function": number, "value": False},
    )
    for addr, number in (("5", "4"), ("7", "3"), ("7", "9"), ("8", "4"))
]
"""What the build writes for `kept_off()`: every addressed car's `off`
numbers, the spare car's two included, sorted by address and number."""


def test_the_build_writes_every_off_function_off() -> None:
    """None for the coach with no address, the latching shunting on 6 or the
    headlights on 5."""
    clock = Clock()

    assert built(InProcessBus(clock), clock) == KEPT


def test_a_row_a_bus_hands_back_on_is_written_off_at_the_build() -> None:
    bus = restarted(
        (f"{WANTED_FUNCTION}/5/4", {"addr": "5", "function": "4", "value": True}),
        roster=kept_off(),
    )

    assert bus.last_values[f"{WANTED_FUNCTION}/5/4"]["value"] is False
    assert bus.last_values[FUNCTIONS]["functions"] == {}


def test_each_build_writes_them_again() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    LayoutInterface(bus, railroad(), kept_off(), clock)
    bus.drain()
    written = heard(bus, WANTED_FUNCTION + "/#")
    bus.drain()
    written.clear()
    LayoutInterface(bus, railroad(), kept_off(), clock)
    bus.drain()

    assert rows(written) == KEPT


def kept_off_held(train: str) -> tuple[InProcessBus, list[tuple[str, Payload]]]:
    """An app built with `kept_off()`, the suite's throttle holding `train`,
    and every function row written from here on, the build's handed back on
    subscribing left out."""
    clock = Clock()
    bus = InProcessBus(clock)
    LayoutInterface(bus, railroad(), kept_off(), clock)
    bus.drain()
    takes(bus, train)
    written = heard(bus, WANTED_FUNCTION + "/#")
    bus.drain()
    written.clear()
    return bus, written


def test_a_press_reaches_only_a_car_whose_function_is_not_off() -> None:
    bus, written = kept_off_held("lit")
    said = heard(bus, FUNCTIONS)
    switches_function(bus, "lit", "shunting", True)

    assert rows(written) == [
        (f"{WANTED_FUNCTION}/6/4", {"addr": "6", "function": "4", "value": True})
    ]
    assert on(said) == {"lit": {"shunting": True}}


def test_a_press_of_a_function_only_off_writes_nothing() -> None:
    bus, written = kept_off_held("solo")
    switches_function(bus, "solo", "shunting", True)

    assert written == []
