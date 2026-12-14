"""What the simulator says on `state/settings` (#1133), and how it takes
`settings_wanted` (#1140).

The binding of the layout interface that is running says the row: `layout` on steel, and this one on a simulated
railroad, stated from its constructor as `state/power` is.
"""

import pytest
from bus.bus import InProcessBus, Payload
from bus.clock import Clock

from tc49.lib.settings import (
    ARRIVAL_ALLOWANCE_S,
    CLEAR_HOLD_S,
    CONFIRM_TIME_S,
    REPORT_DELAY_S,
    SCALE,
    SENSOR_SILENCE_S,
    THROTTLE_SILENCE_S,
    KeptInstallation,
    KeptSettings,
)
from tc49.simulator import Simulator
from tests.harness import load

SETTINGS = "tc49/layout/state/settings"


def said_on_build(settings: KeptSettings | None) -> Payload:
    """The row a simulator built with `settings` leaves retained."""
    layout, _roster, _scenario = load("crossover-yard/meet")
    clock = Clock()
    bus = InProcessBus(clock)
    Simulator(bus, layout, clock, settings=settings)
    bus.drain()
    row = dict(bus.last_values[SETTINGS])
    row.pop("at")
    return row


def test_a_railroad_that_keeps_no_settings_says_the_defaults() -> None:
    """The point gap and the throttle silence, every field present as
    `layout` says it, and no `speeds` (#1666)."""
    assert said_on_build(None) == {
        "point_gap": 0.5,
        "short_blocks": False,
        "without_sensors": False,
        "throttle_silence": THROTTLE_SILENCE_S,
        "sensor_silence": SENSOR_SILENCE_S,
        "arrival_allowance": ARRIVAL_ALLOWANCE_S,
        "confirm_time": CONFIRM_TIME_S,
        "clear_hold": CLEAR_HOLD_S,
        "scale": SCALE,
    }


def test_a_railroad_that_keeps_its_gap_says_it() -> None:
    """The gap the railroad keeps is the one it says."""
    assert said_on_build(KeptSettings(1.0)) == {
        "point_gap": 1.0,
        "short_blocks": False,
        "without_sensors": False,
        "throttle_silence": THROTTLE_SILENCE_S,
        "sensor_silence": SENSOR_SILENCE_S,
        "arrival_allowance": ARRIVAL_ALLOWANCE_S,
        "confirm_time": CONFIRM_TIME_S,
        "clear_hold": CLEAR_HOLD_S,
        "scale": SCALE,
    }


SETTINGS_WANTED = "tc49/layout/settings_wanted"


class Built:
    """A simulator on the bench railroad, and every document it was handed
    to keep (#1140)."""

    def __init__(
        self,
        throttle_silence_s: float = THROTTLE_SILENCE_S,
        sensor_silence_s: float = SENSOR_SILENCE_S,
        arrival_allowance_s: float = ARRIVAL_ALLOWANCE_S,
        confirm_time_s: float = CONFIRM_TIME_S,
        clear_hold_s: float = CLEAR_HOLD_S,
        scale: str = SCALE,
        report_delay_s: float = REPORT_DELAY_S,
    ) -> None:
        layout, _roster, _scenario = load("crossover-yard/meet")
        clock = Clock()
        self.bus = InProcessBus(clock)
        self.kept: list[KeptSettings | KeptInstallation] = []
        Simulator(
            self.bus,
            layout,
            clock,
            throttle_silence_s=throttle_silence_s,
            keep=self.kept.append,
            sensor_silence_s=sensor_silence_s,
            arrival_allowance_s=arrival_allowance_s,
            confirm_time_s=confirm_time_s,
            clear_hold_s=clear_hold_s,
            scale=scale,
            report_delay_s=report_delay_s,
        )
        self.bus.drain()

    def wanted(self, payload: Payload) -> None:
        self.bus.publish(SETTINGS_WANTED, payload)
        self.bus.drain()

    @property
    def said(self) -> Payload:
        row = dict(self.bus.last_values[SETTINGS])
        row.pop("at")
        return row


def test_a_gap_a_person_sets_is_said_at_once_and_kept_with_the_railroad() -> None:
    """The railroad's settings handed to keep, as `layout` takes it
    (#1140)."""
    built = Built()
    built.wanted({"point_gap": 1.5})
    assert built.said == {
        "point_gap": 1.5,
        "short_blocks": False,
        "without_sensors": False,
        "throttle_silence": THROTTLE_SILENCE_S,
        "sensor_silence": SENSOR_SILENCE_S,
        "arrival_allowance": ARRIVAL_ALLOWANCE_S,
        "confirm_time": CONFIRM_TIME_S,
        "clear_hold": CLEAR_HOLD_S,
        "scale": SCALE,
    }
    assert built.kept == [KeptSettings(1.5)]


def test_short_blocks_a_person_sets_is_said_at_once_and_kept_with_the_railroad() -> (
    None
):
    """Said with the gap as it was, and the railroad's
    settings handed to keep, as `layout` takes it: this binding routes
    nothing, so it keeps and says it and runs on nothing (#1286)."""
    built = Built()
    built.wanted({"point_gap": 1.5})
    built.wanted({"short_blocks": True})
    assert built.said == {
        "point_gap": 1.5,
        "short_blocks": True,
        "without_sensors": False,
        "throttle_silence": THROTTLE_SILENCE_S,
        "sensor_silence": SENSOR_SILENCE_S,
        "arrival_allowance": ARRIVAL_ALLOWANCE_S,
        "confirm_time": CONFIRM_TIME_S,
        "clear_hold": CLEAR_HOLD_S,
        "scale": SCALE,
    }
    assert built.kept[-1] == KeptSettings(1.5, True)
    built.wanted({"short_blocks": 1})
    assert built.said["short_blocks"] is True
    assert len(built.kept) == 2


def test_a_railroad_that_keeps_short_blocks_says_it() -> None:
    assert said_on_build(KeptSettings(short_blocks=True))["short_blocks"] is True


def test_without_sensors_a_person_sets_is_said_at_once_and_kept_with_the_railroad() -> (
    None
):
    """Said with the gap and `short_blocks` as they were, and the
    railroad's settings handed to keep, as `layout` takes it: this binding
    keeps and says it and runs on nothing (#1316)."""
    built = Built()
    built.wanted({"point_gap": 1.5, "short_blocks": True})
    built.wanted({"without_sensors": True})
    assert built.said == {
        "point_gap": 1.5,
        "short_blocks": True,
        "without_sensors": True,
        "throttle_silence": THROTTLE_SILENCE_S,
        "sensor_silence": SENSOR_SILENCE_S,
        "arrival_allowance": ARRIVAL_ALLOWANCE_S,
        "confirm_time": CONFIRM_TIME_S,
        "clear_hold": CLEAR_HOLD_S,
        "scale": SCALE,
    }
    assert built.kept[-1] == KeptSettings(1.5, True, True)
    built.wanted({"without_sensors": 1})
    assert built.said["without_sensors"] is True
    assert len(built.kept) == 2


def test_a_railroad_that_keeps_without_sensors_says_it() -> None:
    assert said_on_build(KeptSettings(without_sensors=True))["without_sensors"] is True


def test_a_throttle_silence_a_person_sets_is_said_and_kept_with_the_installation() -> (
    None
):
    """Kept as the installation's and not the railroad's: this binding holds
    no throttle, so it keeps and says the silence and runs on nothing."""
    built = Built()
    built.wanted({"throttle_silence": 10})
    assert built.said["throttle_silence"] == 10.0
    assert built.kept == [KeptInstallation(10.0)]


def test_a_simulator_says_the_throttle_silence_it_is_built_with() -> None:
    assert Built(throttle_silence_s=10.0).said["throttle_silence"] == 10.0


def test_a_sensor_silence_a_person_sets_is_said_and_kept_with_the_installation() -> (
    None
):
    """Beside the throttle silence as it stands: this binding reads no sensor
    report, so it keeps and says the silence and runs on nothing (#1149)."""
    built = Built()
    built.wanted({"throttle_silence": 8})
    built.wanted({"sensor_silence": 10})
    assert built.said["sensor_silence"] == 10.0
    assert built.kept[-1] == KeptInstallation(8.0, 10.0)


def test_a_simulator_says_the_sensor_silence_it_is_built_with() -> None:
    assert Built(sensor_silence_s=10.0).said["sensor_silence"] == 10.0


def test_an_arrival_allowance_a_person_sets_is_said_and_kept_with_the_installation() -> (
    None
):
    """Beside the two silences as they stand: this binding times no move, so
    it keeps and says the allowance and runs on nothing (#1188)."""
    built = Built()
    built.wanted({"throttle_silence": 8, "sensor_silence": 10})
    built.wanted({"arrival_allowance": 120})
    assert built.said["arrival_allowance"] == 120.0
    assert built.kept[-1] == KeptInstallation(8.0, 10.0, 120.0)


def test_a_simulator_says_the_arrival_allowance_it_is_built_with() -> None:
    assert Built(arrival_allowance_s=120.0).said["arrival_allowance"] == 120.0


def test_a_confirm_time_and_clear_hold_a_person_sets_are_said_and_kept_with_the_installation() -> (
    None
):
    """Beside the other installation settings as they stand: this binding
    reads no sensor report, so it keeps and says the two and runs on neither
    (rails49/.github#88)."""
    built = Built()
    built.wanted({"throttle_silence": 8, "arrival_allowance": 120})
    built.wanted({"confirm_time": 2})
    built.wanted({"clear_hold": 0})
    assert built.said["confirm_time"] == 2.0
    assert built.said["clear_hold"] == 0.0
    assert built.kept[-1] == KeptInstallation(
        8.0, arrival_allowance=120.0, confirm_time=2.0, clear_hold=0.0
    )


def test_a_simulator_says_the_confirm_time_and_clear_hold_it_is_built_with() -> None:
    said = Built(confirm_time_s=2.0, clear_hold_s=0.0).said
    assert (said["confirm_time"], said["clear_hold"]) == (2.0, 0.0)


def test_a_scale_a_person_sets_is_said_and_kept_with_the_installation() -> None:
    """Beside the other installation settings as they stand, the railroad's
    left as they stand: this binding keeps and says the scale and runs on
    nothing by it (rails49/.github#90)."""
    built = Built()
    built.wanted({"throttle_silence": 8, "clear_hold": 0})
    built.wanted({"scale": "H0"})
    assert built.said["scale"] == "H0"
    assert built.kept[-1] == KeptInstallation(8.0, clear_hold=0.0, scale="H0")
    assert not any(isinstance(doc, KeptSettings) for doc in built.kept)


def test_a_simulator_says_the_scale_it_is_built_with() -> None:
    assert Built(scale="0").said["scale"] == "0"


def test_a_simulator_built_with_no_scale_says_n() -> None:
    assert Built().said["scale"] == "N"


@pytest.mark.parametrize(
    "payload",
    [
        {"speeds": {"clear": 60, "caution": 30}},
        {"point_gap": 1.0, "speeds": {"clear": 125}},
        {"point_gap": 1.0, "colour": "red"},
        {"point_gap": 1.0, "throttle_silence": 1},
        {"sensor_silence": 1},
        {"sensor_silence": 61},
        {"arrival_allowance": 4},
        {"arrival_allowance": 601},
        {"confirm_time": 5.1},
        {"clear_hold": -0.1},
        {"scale": 0},
        {"scale": "HO"},
        {},
        "clear",
    ],
)
def test_a_gesture_the_contract_does_not_read_changes_nothing(
    payload: object,
) -> None:
    """Dropped whole, as `layout` drops it (ADR-0034): nothing said and
    nothing kept."""
    built = Built()
    before = built.said
    built.bus.publish(SETTINGS_WANTED, payload)  # type: ignore[arg-type]
    built.bus.drain()
    assert built.said == before
    assert built.kept == []


def test_a_setting_a_person_sets_keeps_the_report_delay_and_does_not_say_it() -> None:
    """The report delay is entered by hand in `installation.yaml` (#1847)."""
    built = Built(report_delay_s=0.3)
    built.wanted({"throttle_silence": 8})
    assert built.kept == [KeptInstallation(8.0, report_delay=0.3)]
    assert "report_delay" not in built.said
