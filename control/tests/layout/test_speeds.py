"""`tc49/layout/state/speeds`: each train's speed now, its maximum speed and
throttle maximum, the rates in force, its full-power speed, its speed limit,
whether it shunts and the shunting speed, one entry for each train `layout`
holds a position for (#1565, #1576, #1660, #1852, #1914).

Run on the line of `test_arrival.py`, a throttle holding the train `rated`
standing in `w` with its nose to `w.B`, its locomotive's rates and maximum
speed as each test gives them (`test_momentum.py`). The speed limit is read
on the line of `test_block_speeds.py`, where `express` has maximum speed 80.
"""

import pytest
from bus.bus import Payload
from bus.inventory import MANUAL

from tc49.lib.top_speed import throttle_maximum
from tests.layout import test_block_speeds as block_speeds
from tests.layout.railroad import (
    BENCH_DOWN_KMH_S,
    BENCH_MAX_KMH,
    BENCH_UP_KMH_S,
    NEVER_SILENT_S,
    SPEEDS,
    gives,
    heard,
    leads,
    removed,
    stand,
    takes,
    turns,
    wired,
)
from tests.layout.test_arrival import Rig
from tests.layout.test_momentum import car, passes, rated, rated_roster


def now(rig: Rig) -> Payload:
    """The row as retained now, its stamp left out."""
    return rig.bus.last_values[SPEEDS]["speeds"]  # type: ignore[return-value]


def test_a_standing_train_has_speed_0_its_maximum_speed_rates_and_full_power() -> None:
    """Its locomotive's full-power speed is 25 % of 80 km/h, and a throttle
    may run it at 100 km/h, 120 % of 80 rounded up to a multiple of 5."""
    rig = rated(car("3", up=20, down=40, maximum=80, full_power=25))

    assert now(rig) == {
        "rated": {
            "speed": 0.0,
            "maximum": 80,
            "throttle_maximum": 100,
            "acceleration": 20,
            "deceleration": 40,
            "full_power_speed": 20,
            "limit": 30,
            "shunting": False,
            "shunting_speed": 30,
        }
    }


def test_each_step_of_a_change_of_speed_is_said_rounded_to_a_tenth() -> None:
    """At 12.3 km/h per second the steps are 0.615, 1.845 and 3.075 km/h."""
    rig = rated(car("3", up=12.3))
    seen = heard(rig.bus, SPEEDS)

    turns(rig.bus, rig.train, 60)
    passes(rig, 0.2)

    assert [row["speeds"]["rated"]["speed"] for _topic, row in seen] == [
        0.0,
        0.6,
        1.8,
        3.1,
    ]


def test_the_speed_is_positive_the_way_the_train_faces_whichever_end_leads() -> None:
    """A lever's speed, signed as the lever signs it: the train leading with
    its rear runs positive with its lever positive, and the other way."""
    for leading in ("head", "rear"):
        for lever in (20, -20):
            rig = rated(car("3"))
            leads(rig.bus, {"rated": "w.A-to-B"}, {"rated": leading})

            turns(rig.bus, rig.train, lever)
            passes(rig, 2.0)

            assert now(rig)["rated"]["speed"] == lever


def test_a_train_of_two_locomotives_has_the_lower_of_each() -> None:
    """Car 3 gains 30 km/h per second up to 20 km/h, 25 % of 80, and car 4
    20 up to 60 km/h, 50 % of 120: the train gains 20 up to 30 km/h."""
    rig = rated(
        car("3", up=30, down=40, maximum=80, full_power=25),
        car("4", up=20, down=60, maximum=120, full_power=50),
    )

    assert now(rig)["rated"] == {
        "speed": 0.0,
        "maximum": 80,
        "throttle_maximum": 100,
        "acceleration": 20,
        "deceleration": 40,
        "full_power_speed": 30,
        "limit": 30,
        "shunting": False,
        "shunting_speed": 30,
    }


def test_a_train_with_no_locomotive_has_the_default_full_power_speed() -> None:
    """33 % of 60 km/h. Its car's stated full-power speed is not a
    locomotive's, and counts for nothing."""
    rig = rated(car("3", "passenger", maximum=80, full_power=25))

    assert now(rig)["rated"]["full_power_speed"] == 19.8


def test_a_roster_read_again_says_the_full_power_speed_it_reads() -> None:
    """The train was made in the stock view after the build, its locomotive
    at 50 % of 80 km/h: its placement says 40, not the 26.4 km/h of the
    default 33 %."""
    bus, _app, _clock = wired(
        driving=MANUAL,
        reread=lambda: rated_roster(car("3", maximum=80, full_power=50)),
        sensor_silence_s=NEVER_SILENT_S,
    )

    stand(bus, "rated", "up_w")

    speeds: Payload = bus.last_values[SPEEDS]["speeds"]  # type: ignore[assignment]
    assert speeds["rated"]["full_power_speed"] == 40


def test_a_stop_at_once_says_0_at_once() -> None:
    rig = rated(car("3", full_power=100))
    turns(rig.bus, rig.train, 60)
    passes(rig, 1.0)
    assert now(rig)["rated"]["speed"] == 31.5

    gives(rig.bus, rig.train)

    assert now(rig)["rated"]["speed"] == 0.0


def test_a_train_placed_has_an_entry_and_a_train_removed_has_none() -> None:
    """The bench's `single` stands in `w`; its `topped` is placed in `y`."""
    rig = Rig(MANUAL)
    bench = {
        "speed": 0.0,
        "maximum": BENCH_MAX_KMH,
        "throttle_maximum": throttle_maximum(BENCH_MAX_KMH),
        "acceleration": BENCH_UP_KMH_S,
        "deceleration": BENCH_DOWN_KMH_S,
        "full_power_speed": BENCH_MAX_KMH,
        "limit": 30,
        "shunting": False,
        "shunting_speed": 30,
    }

    stand(rig.bus, "topped", "y")
    assert now(rig) == {"single": bench, "topped": bench}

    removed(rig.bus, "single")
    assert now(rig) == {"topped": bench}

    removed(rig.bus, "topped")
    assert now(rig) == {}


def test_a_shunting_trains_row_says_shunting_and_shuntings_rates() -> None:
    """The frame that puts a standing train in shunting changes its row with
    its speed at 0. The one that takes it out gives its own rates back."""
    rig = rated(car("3", up=20, down=40, maximum=80, full_power=25))
    own = now(rig)["rated"]

    turns(rig.bus, rig.train, 0, shunting=True)
    assert now(rig)["rated"] == {
        **own,  # type: ignore[dict-item]
        "acceleration": 30,
        "deceleration": 45,
        "shunting": True,
    }

    turns(rig.bus, rig.train, 0, shunting=False)
    assert now(rig)["rated"] == own


# -- the speed limit -----------------------------------------------------------


def limit(rig: block_speeds.Rig) -> float:
    """`express`'s `limit` as retained now."""
    row: Payload = rig.bus.last_values[SPEEDS]["speeds"]  # type: ignore[assignment]
    return row[block_speeds.TRAIN]["limit"]  # type: ignore[index, return-value]


def test_a_train_standing_with_no_move_has_the_blocks_stopping_speed() -> None:
    """On the line of `test_block_speeds.py`, `express` standing in `a` with
    maximum speed 80. A block that gives no stopping speed has 30."""
    assert limit(block_speeds.Rig()) == 30.0
    assert limit(block_speeds.Rig(a={"stopping_speed": 25})) == 25.0


def on_a_move(held: bool, **fields: dict[str, float]) -> block_speeds.Rig:
    """`express` on its move from `a` into `b`, its front short of `a.B`,
    a throttle holding it where `held` says so."""
    rig = block_speeds.Rig(**fields)
    if held:
        takes(rig.bus, block_speeds.TRAIN)
    rig.moves("b")
    return rig


@pytest.mark.parametrize("held", [False, True])
def test_on_a_move_it_is_the_passing_speed_and_the_stopping_speed_at_stop(
    held: bool,
) -> None:
    rig = on_a_move(held, a={"passing_speed": 40})
    rig.shows(a="clear")
    assert limit(rig) == 40.0

    rig.shows()
    assert limit(rig) == 30.0


@pytest.mark.parametrize("held", [False, True])
def test_a_block_that_gives_no_passing_speed_has_the_maximum_speed(
    held: bool,
) -> None:
    rig = on_a_move(held)
    rig.shows(a="caution")

    assert limit(rig) == 80.0


@pytest.mark.parametrize("held", [False, True])
def test_a_passing_speed_above_the_maximum_speed_is_held_to_it(held: bool) -> None:
    rig = on_a_move(held, a={"passing_speed": 120})
    rig.shows(a="clear")

    assert limit(rig) == 80.0


@pytest.mark.parametrize("held", [False, True])
def test_past_the_far_sensor_and_in_a_block_at_stop_it_is_the_maximum_speed(
    held: bool,
) -> None:
    """`b` gives no passing speed and a stopping speed of 25, and `b.B`
    shows `stop`: the stopping speed does not limit a train that enters `b`
    at 40 km/h, above creep speed (#1885)."""
    rig = on_a_move(held, a={"passing_speed": 40}, b={"stopping_speed": 25})
    rig.shows(a="clear")
    if held:
        turns(rig.bus, block_speeds.TRAIN, 40)
    rig.runs(5.0)

    rig.reads("a.B")
    assert limit(rig) == 80.0

    rig.reads("b.A")
    assert limit(rig) == 80.0


def test_a_passing_speed_is_said_rounded_to_a_tenth() -> None:
    rig = on_a_move(False, a={"passing_speed": 33.33})
    rig.shows(a="clear")

    assert limit(rig) == 33.3


def test_a_change_of_the_limit_alone_publishes_a_row() -> None:
    """The throttle holds `express` standing, so its speed stays 0. The first
    row heard is the one retained."""
    rig = on_a_move(True, a={"passing_speed": 40})
    seen = heard(rig.bus, SPEEDS)

    rig.shows(a="clear")

    before, after = (row["speeds"][block_speeds.TRAIN] for _topic, row in seen)
    assert (before["limit"], after["limit"]) == (30.0, 40.0)
    assert {**before, "limit": 40.0} == after
