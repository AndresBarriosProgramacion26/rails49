"""The settings a person sets from the Settings dialog on
`tc49/layout/settings_wanted`: the railroad's point gap (#1126, #1132),
`short_blocks` (#1286) and `without_sensors` (#1316), and the installation's throttle silence (#1132) and sensor silence
(#1149).

`layout` takes the gesture whatever track power and the run are doing, says
the settings at once on `state/settings`, and hands each to be kept in its
document: the gap with the railroad, the silence with the installation.
Nothing is rebuilt: the gap is used from the next `align`, the silence from
the next check of who has gone silent.
"""

from pathlib import Path
from typing import cast

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock
from bus.inventory import MANUAL

from tc49.layout.interface import LayoutInterface
from tc49.lib.settings import (
    POINT_GAP_S,
    KeptInstallation,
    KeptSettings,
    kept_installation,
)
from tc49.store import AssetStore
from tests.layout.railroad import (
    NEVER_SILENT_S,
    SETTINGS,
    SETTINGS_WANTED,
    TAKEN,
    align,
    arrives,
    build,
    commanded,
    energised,
    faces,
    heard,
    move,
    railroad,
    reads,
    runs,
    settings_row,
    settle,
    speeds,
    stand,
    stock,
    takes,
    wired,
)

type Kept = KeptSettings | KeptInstallation


def sets(bus: InProcessBus, payload: object) -> None:
    """A person setting the railroad's settings from the Settings dialog."""
    bus.publish(SETTINGS_WANTED, payload)  # type: ignore[arg-type]
    bus.drain()


def kept_by_app() -> tuple[InProcessBus, LayoutInterface, list[Kept]]:
    """An app whose kept settings are recorded rather than written."""
    clock = Clock()
    bus = InProcessBus(clock)
    kept: list[Kept] = []
    app = LayoutInterface(bus, railroad(), stock(), clock, keep=kept.append)
    bus.drain()
    return bus, app, kept


def test_a_gap_set_is_said_at_once_and_kept() -> None:
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    sets(bus, {"point_gap": 1.5})
    assert said[-1] == (SETTINGS, {"at": 0.0, **settings_row(1.5)})
    assert app.point_gap == 1.5
    assert kept == [KeptSettings(1.5)]


def test_a_gap_is_taken_whatever_the_track_power() -> None:
    bus, app = build()
    sets(bus, {"point_gap": 2})
    assert app.point_gap == 2.0
    energised(bus)
    sets(bus, {"point_gap": 0})
    assert app.point_gap == 0.0
    assert bus.last_values[SETTINGS] == {"at": 0.0, **settings_row(0.0)}


def test_the_ends_of_the_range_are_taken() -> None:
    bus, app, kept = kept_by_app()
    sets(bus, {"point_gap": 5})
    sets(bus, {"point_gap": 0.0})
    assert kept == [KeptSettings(5.0), KeptSettings(0.0)]
    assert app.point_gap == 0.0


def test_a_gesture_that_cannot_be_read_is_dropped() -> None:
    """No `point_gap`, one out of range or no number at all: dropped as any
    malformed gesture is, nothing said and nothing kept (ADR-0034)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    unreadable: list[object] = [
        {},
        {"gap": 1},
        {"point_gap": -0.5},
        {"point_gap": 5.5},
        {"point_gap": "1"},
        {"point_gap": True},
        {"point_gap": None},
        {"point_gap": float("nan")},
        {"point_gap": float("inf")},
        [1],
    ]
    for payload in unreadable:
        sets(bus, payload)
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_an_app_built_with_a_kept_gap_starts_at_it() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    app = LayoutInterface(bus, railroad(), stock(), clock, point_gap=3.0)
    bus.drain()
    assert app.point_gap == 3.0
    payload: Payload = bus.last_values[SETTINGS]
    assert payload == {"at": 0.0, **settings_row(3.0)}


def test_a_gap_set_says_the_throttle_silence_with_it() -> None:
    """Every field is always on the row, the ones nobody changed at what
    they were (#1130), and no `speeds` (#1666)."""
    bus, _app, _kept = kept_by_app()
    sets(bus, {"point_gap": 1.5})
    assert "speeds" not in bus.last_values[SETTINGS]
    assert bus.last_values[SETTINGS]["throttle_silence"] == 5.0


def test_a_gap_beside_a_field_the_contract_does_not_read_is_dropped() -> None:
    """An unknown field, or another field out of range, drops the gesture
    whole: the gap beside it is not half taken (#1131)."""
    bus, app, kept = kept_by_app()
    sets(bus, {"point_gap": 1.5, "colour": "red"})
    sets(bus, {"point_gap": 1.5, "throttle_silence": 100})
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_a_gap_beside_a_good_silence_is_taken_with_it() -> None:
    bus, app, kept = kept_by_app()
    sets(bus, {"point_gap": 2, "throttle_silence": 10})
    assert kept == [KeptSettings(2.0), KeptInstallation(10.0)]
    assert app.point_gap == 2.0
    assert bus.last_values[SETTINGS] == {
        "at": 0.0,
        "point_gap": 2.0,
        "short_blocks": False,
        "without_sensors": False,
        "throttle_silence": 10.0,
        "sensor_silence": 3.0,
        "arrival_allowance": 60.0,
        "confirm_time": 0.3,
        "clear_hold": 1.0,
        "scale": "N",
    }


def test_an_app_that_keeps_no_settings_says_no_speeds_and_the_default_silence() -> None:
    """A railroad without a settings document and an installation without
    one: five seconds, and no `speeds` (#1132, #1666)."""
    _bus, _app, _kept = kept_by_app()
    row = _bus.last_values[SETTINGS]
    assert "speeds" not in row
    assert row["throttle_silence"] == 5.0


def test_a_gesture_with_speeds_changes_nothing_and_says_no_row() -> None:
    """`speeds` is no field since #1666: dropped as any unknown field is,
    the gap beside it included."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, {"point_gap": 1.5, "speeds": {"clear": 60, "caution": 30}})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_a_throttle_silence_set_is_kept_with_the_installation() -> None:
    """And not with the railroad, whose document it is no part of (#1132)."""
    bus, _app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    sets(bus, {"throttle_silence": 10})
    assert kept == [KeptInstallation(10.0)]
    assert said[-1] == (SETTINGS, {"at": 0.0, **settings_row(throttle_silence=10)})


def test_a_sensor_silence_set_is_said_at_once_and_kept_with_the_installation() -> None:
    """Beside the throttle silence as it stands, which is the same document,
    and not with the railroad (#1149)."""
    bus, _app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    sets(bus, {"throttle_silence": 8})
    sets(bus, {"sensor_silence": 10})
    assert kept[-1] == KeptInstallation(8.0, 10.0)
    assert said[-1] == (
        SETTINGS,
        {"at": 0.0, **settings_row(throttle_silence=8, sensor_silence=10)},
    )


def test_a_throttle_silence_set_keeps_the_sensor_silence_as_it_stands() -> None:
    """Either one set writes the whole document, so the other survives
    (#1149)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"sensor_silence": 10})
    sets(bus, {"throttle_silence": 8})
    assert kept[-1] == KeptInstallation(8.0, 10.0)


def test_a_sensor_silence_kept_is_the_one_a_layout_built_afterwards_says(
    tmp_path: Path,
) -> None:
    """Through `installation.yaml` and the store's own check, as `__main__`
    carries it (#1149)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"sensor_silence": 10})
    store = AssetStore(tmp_path)
    store.put_installation(cast(KeptInstallation, kept[-1]).document())
    assert (tmp_path / "installation.yaml").exists()

    read = kept_installation(store.installation())
    clock = Clock()
    later = InProcessBus(clock)
    LayoutInterface(
        later, railroad(), stock(), clock, sensor_silence_s=read.sensor_silence
    )
    later.drain()
    assert later.last_values[SETTINGS]["sensor_silence"] == 10.0


def test_a_layout_built_with_no_sensor_silence_says_three_seconds() -> None:
    """A report comes at least once a second, so one missed is no failure
    (#1149)."""
    bus, _app, _kept = kept_by_app()
    assert bus.last_values[SETTINGS]["sensor_silence"] == 3.0


@pytest.mark.parametrize("silence", [1, 61])
def test_a_sensor_silence_out_of_range_changes_nothing(silence: int) -> None:
    """Dropped whole: nothing said and nothing kept, a good field beside it
    included (#1149)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, {"sensor_silence": silence})
    sets(bus, {"point_gap": 2, "sensor_silence": silence})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_an_arrival_allowance_set_is_said_at_once_and_kept_with_the_installation() -> (
    None
):
    """Beside the two silences as they stand, which are the same document,
    and not with the railroad (#1188)."""
    bus, _app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    sets(bus, {"throttle_silence": 8, "sensor_silence": 10})
    sets(bus, {"arrival_allowance": 120})
    assert kept[-1] == KeptInstallation(8.0, 10.0, 120.0)
    assert said[-1] == (
        SETTINGS,
        {
            "at": 0.0,
            **settings_row(
                throttle_silence=8, sensor_silence=10, arrival_allowance=120
            ),
        },
    )


def test_a_layout_built_with_no_arrival_allowance_says_sixty_seconds() -> None:
    """One allowance a move, leaning long (#1157, #1188)."""
    bus, _app, _kept = kept_by_app()
    assert bus.last_values[SETTINGS]["arrival_allowance"] == 60.0


@pytest.mark.parametrize("allowance", [4, 601])
def test_an_arrival_allowance_out_of_range_changes_nothing(allowance: int) -> None:
    """Dropped whole: nothing said and nothing kept, a good field beside it
    included (#1188)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, {"arrival_allowance": allowance})
    sets(bus, {"point_gap": 2, "arrival_allowance": allowance})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


@pytest.mark.parametrize(
    ("wanted", "confirm", "hold"),
    [({"confirm_time": 2}, 2.0, 1.0), ({"clear_hold": 0}, 0.3, 0.0)],
)
def test_a_confirm_time_or_clear_hold_set_is_said_at_once_and_kept_with_the_installation(
    wanted: Payload, confirm: float, hold: float
) -> None:
    """Beside the other installation settings as they stand, which are the
    same document, and not with the railroad (rails49/.github#88)."""
    bus, _app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    sets(bus, {"throttle_silence": 8, "arrival_allowance": 120})
    sets(bus, wanted)
    assert kept[-1] == KeptInstallation(
        8.0, arrival_allowance=120.0, confirm_time=confirm, clear_hold=hold
    )
    assert said[-1] == (
        SETTINGS,
        {
            "at": 0.0,
            **settings_row(
                throttle_silence=8,
                arrival_allowance=120,
                confirm_time=confirm,
                clear_hold=hold,
            ),
        },
    )


def test_a_throttle_silence_set_keeps_the_confirm_time_and_clear_hold() -> None:
    """Any installation setting set writes the whole document, so the
    others survive (rails49/.github#88)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"confirm_time": 2, "clear_hold": 0})
    sets(bus, {"throttle_silence": 8})
    assert kept[-1] == KeptInstallation(8.0, confirm_time=2.0, clear_hold=0.0)


def test_a_setting_set_keeps_the_report_delay_and_does_not_say_it() -> None:
    """The report delay is entered by hand in `installation.yaml` (#1847)."""
    clock = Clock()
    bus = InProcessBus(clock)
    kept: list[Kept] = []
    LayoutInterface(
        bus, railroad(), stock(), clock, keep=kept.append, report_delay_s=0.3
    )
    bus.drain()
    sets(bus, {"throttle_silence": 8})
    assert kept[-1] == KeptInstallation(8.0, report_delay=0.3)
    assert "report_delay" not in bus.last_values[SETTINGS]


def test_a_confirm_time_and_clear_hold_kept_are_the_ones_a_layout_built_afterwards_says(
    tmp_path: Path,
) -> None:
    """Through `installation.yaml` and the store's own check, as `__main__`
    carries them (rails49/.github#88)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"confirm_time": 2, "clear_hold": 0})
    store = AssetStore(tmp_path)
    store.put_installation(cast(KeptInstallation, kept[-1]).document())

    read = kept_installation(store.installation())
    clock = Clock()
    later = InProcessBus(clock)
    LayoutInterface(
        later,
        railroad(),
        stock(),
        clock,
        confirm_time_s=read.confirm_time,
        clear_hold_s=read.clear_hold,
    )
    later.drain()
    assert later.last_values[SETTINGS]["confirm_time"] == 2.0
    assert later.last_values[SETTINGS]["clear_hold"] == 0.0


def test_a_layout_built_with_no_confirm_time_or_clear_hold_says_the_defaults() -> None:
    """0.3 s and 1 s (rails49/.github#88)."""
    bus, _app, _kept = kept_by_app()
    assert bus.last_values[SETTINGS]["confirm_time"] == 0.3
    assert bus.last_values[SETTINGS]["clear_hold"] == 1.0


@pytest.mark.parametrize(
    "wanted", [{"confirm_time": 5.1}, {"clear_hold": -0.1}, {"confirm_time": True}]
)
def test_a_confirm_time_or_clear_hold_out_of_range_changes_nothing(
    wanted: dict[str, object],
) -> None:
    """Dropped whole: nothing said and nothing kept, a good field beside it
    included (rails49/.github#88)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, wanted)
    sets(bus, {"point_gap": 2, **wanted})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_a_scale_set_is_said_at_once_and_kept_with_the_installation() -> None:
    """Beside the other installation settings as they stand, which are the
    same document, and the railroad's settings left as they stand
    (rails49/.github#90)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    sets(bus, {"point_gap": 2})
    sets(bus, {"throttle_silence": 8, "clear_hold": 0})
    sets(bus, {"scale": "H0"})
    assert kept[-1] == KeptInstallation(8.0, clear_hold=0.0, scale="H0")
    assert [doc for doc in kept if isinstance(doc, KeptSettings)] == [KeptSettings(2.0)]
    assert app.point_gap == 2.0
    assert said[-1] == (
        SETTINGS,
        {
            "at": 0.0,
            **settings_row(2.0, throttle_silence=8, clear_hold=0, scale="H0"),
        },
    )


def test_a_throttle_silence_set_keeps_the_scale() -> None:
    """Any installation setting set writes the whole document, so the scale
    survives (rails49/.github#90)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"scale": "0"})
    sets(bus, {"throttle_silence": 8})
    assert kept[-1] == KeptInstallation(8.0, scale="0")


def test_a_scale_kept_is_the_one_a_layout_built_afterwards_says(
    tmp_path: Path,
) -> None:
    """Through `installation.yaml` and the store's own check, as `__main__`
    carries it, `0` still a string (rails49/.github#90)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"scale": "0"})
    store = AssetStore(tmp_path)
    store.put_installation(cast(KeptInstallation, kept[-1]).document())

    read = kept_installation(store.installation())
    clock = Clock()
    later = InProcessBus(clock)
    LayoutInterface(later, railroad(), stock(), clock, scale=read.scale)
    later.drain()
    assert later.last_values[SETTINGS]["scale"] == "0"


def test_a_layout_built_with_no_scale_says_n() -> None:
    """rails49/.github#90."""
    bus, _app, _kept = kept_by_app()
    assert bus.last_values[SETTINGS]["scale"] == "N"


@pytest.mark.parametrize("value", [0, 1, "HO", "tt", None, True])
def test_a_scale_not_one_of_the_eight_changes_nothing(value: object) -> None:
    """Dropped whole: nothing said and nothing kept, a good field beside it
    included (rails49/.github#90)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, {"scale": value})
    sets(bus, {"point_gap": 2, "scale": value})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_a_move_writes_the_same_traction_whatever_the_scale() -> None:
    """A speed is written as the same fraction in every scale: a layout in G
    drives a move as one in N does (rails49/.github#90). How far the train
    has run into its block is on the track at the scale, so the far stop in
    `dn_e` slows it from 30 km/h at a rate of its own in each scale (#1662,
    #1885): 0.755 km/h per second in N and 5.37 in G, to 29.21 and 24.36
    km/h a second after the entry report. The speed it reached before that
    report and the stop at the arrival are the same."""

    def driven(scale: str) -> list[tuple[str, float]]:
        """The speeds the train reached, each after its steps, and its stop
        at the arrival."""
        bus, app, clock = wired(scale=scale, sensor_silence_s=NEVER_SILENT_S)
        energised(bus)
        stand(bus, "topped", "up_w")
        faces(bus, topped="up_w.A-to-B")
        align(bus, "crossover", "to_dn")
        written = commanded(bus)
        move(bus, "topped", "crossover", "to_dn", "dn_e", last=True)
        runs(bus, app, clock, 15.0)
        reached = speeds(written)[-2:]
        reads(bus, "dn_e.A", "occupied")
        runs(bus, app, clock, 1.0)
        reached += speeds(written)[-2:]
        reads(bus, "dn_e.B", "occupied")
        arrives(bus, app, clock)
        return reached + speeds(written)[-2:]

    assert driven("N") == [
        ("8", 0.12),
        ("4", -0.12),
        ("8", 0.11683),
        ("4", -0.11683),
        ("8", 0.0),
        ("4", 0.0),
    ]
    assert driven("G") == [
        ("8", 0.12),
        ("4", -0.12),
        ("8", 0.097456),
        ("4", -0.097456),
        ("8", 0.0),
        ("4", 0.0),
    ]


def test_a_throttle_silence_set_is_the_one_trains_are_let_go_of_on() -> None:
    """Set to ten seconds: a throttle unheard for six still holds its train,
    and one unheard for ten lets go (#1132)."""
    bus, app, clock = wired(driving=MANUAL)
    sets(bus, {"throttle_silence": 10})
    energised(bus)
    stand(bus, "single", "up_w")
    faces(bus, single="up_w.A-to-B")
    takes(bus, "single")
    taken = heard(bus, TAKEN)

    settle(bus, app, clock, after=6.0)
    assert dict(taken[-1][1]["taken"]) == {"single": "t-1"}

    settle(bus, app, clock, after=4.0)
    assert dict(taken[-1][1]["taken"]) == {}


def test_a_gesture_out_of_range_or_with_an_unknown_field_changes_nothing() -> None:
    """A silence of a second, a field the contract does not read: each dropped, nothing said and nothing kept (#1132)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    for payload in (
        {"throttle_silence": 1},
        {"throttle_silence": 10, "colour": "red"},
    ):
        sets(bus, payload)
    assert said == before
    assert kept == []
    assert bus.last_values[SETTINGS] == {"at": 0.0, **settings_row()}
    assert app.point_gap == POINT_GAP_S


def test_short_blocks_set_is_said_at_once_and_kept_with_the_railroad() -> None:
    """Alone: the gap stays as it stood, and the row says it at once
    (#1286)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"point_gap": 1.5})
    said = heard(bus, SETTINGS)
    sets(bus, {"short_blocks": True})
    assert kept[-1] == KeptSettings(1.5, True)
    assert said[-1][1]["short_blocks"] is True
    assert said[-1][1]["point_gap"] == 1.5
    sets(bus, {"short_blocks": False})
    assert kept[-1] == KeptSettings(1.5, False)
    assert bus.last_values[SETTINGS]["short_blocks"] is False


def test_a_layout_built_without_short_blocks_says_false() -> None:
    """The length check on, as before there was the setting (#1286)."""
    bus, _app, _kept = kept_by_app()
    assert bus.last_values[SETTINGS]["short_blocks"] is False


def test_an_app_built_with_kept_short_blocks_says_it() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    LayoutInterface(bus, railroad(), stock(), clock, short_blocks=True)
    bus.drain()
    assert bus.last_values[SETTINGS] == {
        "at": 0.0,
        **settings_row(short_blocks=True),
    }


@pytest.mark.parametrize("stated", [0, 1, "true", None])
def test_short_blocks_that_is_no_bool_changes_nothing(stated: object) -> None:
    """Dropped whole: nothing said and nothing kept, a good field beside it
    included (#1286)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, {"short_blocks": stated})
    sets(bus, {"point_gap": 2, "short_blocks": stated})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S


def test_without_sensors_set_is_said_at_once_and_kept_with_the_railroad() -> None:
    """Alone: the gap and `short_blocks` stay as they stood, and the row
    says it at once (#1316)."""
    bus, _app, kept = kept_by_app()
    sets(bus, {"point_gap": 1.5, "short_blocks": True})
    said = heard(bus, SETTINGS)
    sets(bus, {"without_sensors": True})
    assert kept[-1] == KeptSettings(1.5, True, True)
    assert said[-1][1]["without_sensors"] is True
    assert said[-1][1]["point_gap"] == 1.5
    assert said[-1][1]["short_blocks"] is True
    sets(bus, {"without_sensors": False})
    assert kept[-1] == KeptSettings(1.5, True, False)
    assert bus.last_values[SETTINGS]["without_sensors"] is False


def test_a_layout_built_without_without_sensors_says_false() -> None:
    """The railroad runs by its sensors (#1316)."""
    bus, _app, _kept = kept_by_app()
    assert bus.last_values[SETTINGS]["without_sensors"] is False


def test_an_app_built_with_kept_without_sensors_says_it() -> None:
    clock = Clock()
    bus = InProcessBus(clock)
    LayoutInterface(bus, railroad(), stock(), clock, without_sensors=True)
    bus.drain()
    assert bus.last_values[SETTINGS] == {
        "at": 0.0,
        **settings_row(without_sensors=True),
    }


@pytest.mark.parametrize("stated", [0, 1, "true", None])
def test_without_sensors_that_is_no_bool_changes_nothing(stated: object) -> None:
    """Dropped whole: nothing said and nothing kept, a good field beside it
    included (#1316)."""
    bus, app, kept = kept_by_app()
    said = heard(bus, SETTINGS)
    bus.drain()
    before = list(said)
    sets(bus, {"without_sensors": stated})
    sets(bus, {"point_gap": 2, "without_sensors": stated})
    assert said == before
    assert kept == []
    assert app.point_gap == POINT_GAP_S
