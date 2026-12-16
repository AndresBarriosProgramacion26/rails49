"""The settings a person sets from the Settings dialog: the railroad's, its
**point gap** (#1125, #1126, #1132),
`short_blocks`, whether a route may use a block shorter than the train
(#1286), and `without_sensors`, whether the railroad runs **without sensors**
(#1316), and the installation's, its **throttle silence** (#1132), **sensor silence**
(#1149), **arrival allowance** (#1188), **confirm time**, **clear hold**
(rails49/.github#88) and **scale** (rails49/.github#90) — and the shape of
`tc49/layout/state/settings`, which says them all (#1130).

Both bindings of the layout interface say them on `tc49/layout/state/settings`,
take a person's change on `tc49/layout/settings_wanted` by one rule, `taken`,
and keep each in the store (#1140). `layout` says them on `tc49/layout/state/settings`, takes a person's change
on `tc49/layout/settings_wanted`, and keeps each in the store: the railroad's
beside its other documents, `layouts/<railroad>.settings.yaml`, and the
installation's at the store root, `installation.yaml`, the same whatever
railroad is loaded. The store checks each document `layout` reads it with, so
the shapes are here and not in either app (ADR-0013).
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from tc49.lib.roster import SCALES

if TYPE_CHECKING:
    from tc49.lib.payload import SettingsWanted

POINT_GAP_S = 0.5
"""How long `layout` waits after a point command before it sends the next one
or lets go the move waiting on it, in seconds, where a railroad keeps none:
half a second, long enough for a solenoid's CDU to recharge and most of a
stall motor's travel (#1127)."""

POINT_GAP_MAX_S = 5.0
"""The longest point gap a person may set, in seconds. A point that has not
moved in five seconds has not moved."""


SPEED_MAX_KMH = 500.0
"""The fastest speed a person may set, in scale km/h: the speed a stop test
drives at, and a rate or full-power speed of a train's motion."""

THROTTLE_SILENCE_S = 5.0
"""How long a throttle holding a train may go unheard before `layout` lets go
of its trains, in seconds, where the installation keeps none
(`installation.yaml`, #1132). A throttle says `throttle_alive` once a second,
so this is five of them missed."""

THROTTLE_SILENCE_MIN_S = 2.0
"""The shortest throttle silence, in seconds. A throttle says
`throttle_alive` once a second, so anything shorter lets go of a train
between two of them from a throttle that is still there."""

THROTTLE_SILENCE_MAX_S = 60.0
"""The longest throttle silence, in seconds: a phone gone for a minute has
gone, and the train it held should not roll on unwatched."""

SENSOR_SILENCE_S = 3.0
"""How long a sensor may go unheard, in seconds, where the installation keeps
none (`installation.yaml`, #1149). A report comes at least once a second, so
one missed report is not a failure; at N-scale 60 km/h, 3 s is about 31 cm of
travel."""

SENSOR_SILENCE_MIN_S = 2.0
"""The shortest sensor silence, in seconds: anything shorter calls a sensor
unheard over one missed report."""

SENSOR_SILENCE_MAX_S = 60.0
"""The longest sensor silence, in seconds, the longest a throttle may go
unheard too."""

CONFIRM_TIME_S = 0.3
"""How long an `occupied` or `unknown` reading must stand, in seconds, where
the installation keeps none (`installation.yaml`, rails49/.github#88). The
least is `0`, no wait."""

CONFIRM_TIME_MAX_S = 5.0
"""The longest confirm time, in seconds."""

CLEAR_HOLD_S = 1.0
"""How long a `clear` reading must stand, in seconds, where the installation
keeps none (`installation.yaml`, rails49/.github#88). The least is `0`, no
wait."""

CLEAR_HOLD_MAX_S = 5.0
"""The longest clear hold, in seconds."""

REPORT_DELAY_S = 0.0
"""The average report delay of the installation's detectors (GLOSSARY.md,
**Report delay**), in seconds, where the installation keeps none
(`installation.yaml`, #1847). A centered stop moves its target back by the
run at this delay, and a far stop's count adds the run at it (#1883)."""

REPORT_DELAY_MAX_S = 1.0
"""The longest report delay, in seconds."""

ARRIVAL_ALLOWANCE_S = 60.0
"""How long a move `layout` drives may run without arriving before it stops
the train, in seconds, where the installation keeps none
(`installation.yaml`, #1188). One for each move, not each block: it covers the
transit and a whole block at its stopping speed to the far sensor, and leans long since
a false stop costs a person's attention and nothing retries it (#1157)."""

ARRIVAL_ALLOWANCE_MIN_S = 5.0
"""The shortest arrival allowance, in seconds."""

ARRIVAL_ALLOWANCE_MAX_S = 600.0
"""The longest arrival allowance, in seconds: a move ten minutes from its
destination has stopped arriving."""


SCALE = "N"
"""The installation's scale where it keeps none (`installation.yaml`,
rails49/.github#90)."""

SCALE_RATIOS: dict[str, float] = dict(
    zip(SCALES, (220.0, 160.0, 120.0, 87.0, 64.0, 45.0, 32.0, 22.5), strict=True)
)
"""Each scale a model may have, `SCALES` in order, and the `n` of its ratio
1:n: Z 1:220, N 1:160, TT 1:120, H0 1:87, S 1:64, 0 1:45, 1 1:32, G 1:22.5."""


def mm_per_s(scale_kmh: float, scale: str) -> float:
    """A speed in scale km/h as mm/s on the track at `scale`: in N, 1 km/h is
    1.736 mm/s."""
    return scale_kmh * 1_000_000 / 3600 / SCALE_RATIOS[scale]


def kmh(on_track: float, scale: str) -> float:
    """A speed in mm/s on the track at `scale` as scale km/h, the inverse of
    `mm_per_s`."""
    return on_track * 3600 * SCALE_RATIOS[scale] / 1_000_000


def speed(value: object) -> float | None:
    """`value` as a speed, or None where it is not one: a finite number of
    scale km/h above `0` and at most `SPEED_MAX_KMH` (#1131,
    rails49/.github#90)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not 0 < value <= SPEED_MAX_KMH:
        return None
    return float(value)


def throttle_silence(value: object) -> float | None:
    """`value` as a throttle silence, or None where it is not one: a finite
    number from `THROTTLE_SILENCE_MIN_S` to `THROTTLE_SILENCE_MAX_S`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not THROTTLE_SILENCE_MIN_S <= value <= THROTTLE_SILENCE_MAX_S:
        return None
    return float(value)


def sensor_silence(value: object) -> float | None:
    """`value` as a sensor silence, or None where it is not one: a finite
    number from `SENSOR_SILENCE_MIN_S` to `SENSOR_SILENCE_MAX_S`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not SENSOR_SILENCE_MIN_S <= value <= SENSOR_SILENCE_MAX_S:
        return None
    return float(value)


def confirm_time(value: object) -> float | None:
    """`value` as a confirm time, or None where it is not one: a finite
    number from `0` to `CONFIRM_TIME_MAX_S`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not 0 <= value <= CONFIRM_TIME_MAX_S:
        return None
    return float(value)


def clear_hold(value: object) -> float | None:
    """`value` as a clear hold, or None where it is not one: a finite number
    from `0` to `CLEAR_HOLD_MAX_S`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not 0 <= value <= CLEAR_HOLD_MAX_S:
        return None
    return float(value)


def report_delay(value: object) -> float | None:
    """`value` as a report delay, or None where it is not one: a finite
    number from `0` to `REPORT_DELAY_MAX_S`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not 0 <= value <= REPORT_DELAY_MAX_S:
        return None
    return float(value)


def scale(value: object) -> str | None:
    """`value` as the installation's scale, or None where it is not one: a
    string, one of `SCALE_RATIOS`. A number is no scale, `0` and `1`
    included."""
    if not isinstance(value, str) or value not in SCALE_RATIOS:
        return None
    return value


def arrival_allowance(value: object) -> float | None:
    """`value` as an arrival allowance, or None where it is not one: a finite
    number from `ARRIVAL_ALLOWANCE_MIN_S` to `ARRIVAL_ALLOWANCE_MAX_S`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not ARRIVAL_ALLOWANCE_MIN_S <= value <= ARRIVAL_ALLOWANCE_MAX_S:
        return None
    return float(value)


def point_gap(value: object) -> float | None:
    """`value` as a point gap, or None where it is not one: a finite number
    from `0` to `POINT_GAP_MAX_S`. A bool is no number, though Python counts
    it one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Written so that `nan`, which compares false with everything, fails.
    if not (math.isfinite(value) and 0 <= value <= POINT_GAP_MAX_S):
        return None
    return float(value)


def on_or_off(value: object) -> bool | None:
    """`value` as a setting that is on or off, or None where it is not one:
    `True` or `False`. A number is no bool, `0` and `1` included."""
    if not isinstance(value, bool):
        return None
    return value


short_blocks = on_or_off
"""`value` as a `short_blocks`: `on_or_off`."""

without_sensors = on_or_off
"""`value` as a `without_sensors`: `on_or_off`."""


@dataclass(frozen=True)
class KeptSettings:
    """What a railroad keeps of its settings: the point gap, in seconds
    (#1132), `short_blocks`, whether a route may end in or pass through a
    block shorter than the train (#1286), and `without_sensors`, whether
    the railroad runs without sensors (#1316)."""

    point_gap: float = POINT_GAP_S
    short_blocks: bool = False
    without_sensors: bool = False

    def document(self) -> dict[str, object]:
        """The store's document."""
        return {
            "point_gap": self.point_gap,
            "short_blocks": self.short_blocks,
            "without_sensors": self.without_sensors,
        }


_RAILROAD_FIELDS = frozenset({"point_gap", "short_blocks", "without_sensors"})


def kept_settings(doc: object) -> KeptSettings:
    """The `KeptSettings` a store document says, or `ValueError` or
    `TypeError` naming what is wrong with it: `point_gap` in range,
    `short_blocks` and `without_sensors`, where given, each a bool, and
    nothing else. A document without `short_blocks` keeps `False` (#1286),
    and one without `without_sensors` keeps `False` (#1316)."""
    if not isinstance(doc, dict):
        raise TypeError(
            "settings are a document of 'point_gap', 'short_blocks'"
            " and 'without_sensors'"
        )
    fields = cast(dict[str, Any], doc)
    if "point_gap" not in fields or not set(fields) <= _RAILROAD_FIELDS:
        raise ValueError(
            "settings have 'point_gap' and may have 'short_blocks'"
            f" and 'without_sensors', not {sorted(map(str, fields))}"
        )
    gap = point_gap(fields["point_gap"])
    if gap is None:
        raise ValueError(
            f"settings 'point_gap' is {fields['point_gap']!r},"
            f" not a number of seconds from 0 to {POINT_GAP_MAX_S:g}"
        )
    short = short_blocks(fields.get("short_blocks", False))
    if short is None:
        raise TypeError(
            f"settings 'short_blocks' is {fields['short_blocks']!r},"
            " not true or false"
        )
    without = without_sensors(fields.get("without_sensors", False))
    if without is None:
        raise TypeError(
            f"settings 'without_sensors' is {fields['without_sensors']!r},"
            " not true or false"
        )
    return KeptSettings(gap, short, without)


@dataclass(frozen=True)
class KeptInstallation:
    """What the installation keeps of its settings, `installation.yaml`: the
    throttle silence, the sensor silence, the arrival allowance, the confirm
    time and the clear hold, in seconds, the scale, one of `SCALE_RATIOS`,
    and the report delay, in seconds (#1132, #1149, #1188,
    rails49/.github#88, rails49/.github#90, #1847). The report delay is
    entered by hand: no `settings_wanted` sets it and `state/settings` does
    not say it."""

    throttle_silence: float = THROTTLE_SILENCE_S
    sensor_silence: float = SENSOR_SILENCE_S
    arrival_allowance: float = ARRIVAL_ALLOWANCE_S
    confirm_time: float = CONFIRM_TIME_S
    clear_hold: float = CLEAR_HOLD_S
    scale: str = SCALE
    report_delay: float = REPORT_DELAY_S

    def document(self) -> dict[str, float | str]:
        """The store's document."""
        return {
            "throttle_silence": self.throttle_silence,
            "sensor_silence": self.sensor_silence,
            "arrival_allowance": self.arrival_allowance,
            "confirm_time": self.confirm_time,
            "clear_hold": self.clear_hold,
            "scale": self.scale,
            "report_delay": self.report_delay,
        }


_INSTALLATION_FIELDS = frozenset(
    {
        "throttle_silence",
        "sensor_silence",
        "arrival_allowance",
        "confirm_time",
        "clear_hold",
        "scale",
        "report_delay",
    }
)


def kept_installation(doc: object) -> KeptInstallation:
    """The `KeptInstallation` a store document says, or `ValueError` or
    `TypeError` naming what is wrong with it: any of `throttle_silence`,
    `sensor_silence`, `arrival_allowance`, `confirm_time`, `clear_hold`,
    `scale` and `report_delay`, at least one, each in range, and nothing
    else. One left out is its default (#1149, #1188, rails49/.github#88,
    rails49/.github#90, #1847). YAML
    reads `scale: 0` as a number, which is refused naming the quotes rather
    than read as the scale `0`."""
    if not isinstance(doc, dict):
        raise TypeError(
            "the installation's settings are a document of 'throttle_silence',"
            " 'sensor_silence', 'arrival_allowance', 'confirm_time',"
            " 'clear_hold', 'scale' and 'report_delay'"
        )
    fields = cast(dict[str, Any], doc)
    if not fields or not set(fields) <= _INSTALLATION_FIELDS:
        raise ValueError(
            "the installation's settings have 'throttle_silence',"
            " 'sensor_silence', 'arrival_allowance', 'confirm_time',"
            " 'clear_hold', 'scale' or 'report_delay',"
            f" not {sorted(map(str, fields))}"
        )
    throttle = throttle_silence(fields.get("throttle_silence", THROTTLE_SILENCE_S))
    if throttle is None:
        raise ValueError(
            f"'throttle_silence' is {fields['throttle_silence']!r}, not a number"
            f" of seconds from {THROTTLE_SILENCE_MIN_S:g}"
            f" to {THROTTLE_SILENCE_MAX_S:g}"
        )
    sensor = sensor_silence(fields.get("sensor_silence", SENSOR_SILENCE_S))
    if sensor is None:
        raise ValueError(
            f"'sensor_silence' is {fields['sensor_silence']!r}, not a number"
            f" of seconds from {SENSOR_SILENCE_MIN_S:g}"
            f" to {SENSOR_SILENCE_MAX_S:g}"
        )
    allowance = arrival_allowance(fields.get("arrival_allowance", ARRIVAL_ALLOWANCE_S))
    if allowance is None:
        raise ValueError(
            f"'arrival_allowance' is {fields['arrival_allowance']!r}, not a"
            f" number of seconds from {ARRIVAL_ALLOWANCE_MIN_S:g}"
            f" to {ARRIVAL_ALLOWANCE_MAX_S:g}"
        )
    confirm = confirm_time(fields.get("confirm_time", CONFIRM_TIME_S))
    if confirm is None:
        raise ValueError(
            f"'confirm_time' is {fields['confirm_time']!r}, not a number"
            f" of seconds from 0 to {CONFIRM_TIME_MAX_S:g}"
        )
    hold = clear_hold(fields.get("clear_hold", CLEAR_HOLD_S))
    if hold is None:
        raise ValueError(
            f"'clear_hold' is {fields['clear_hold']!r}, not a number"
            f" of seconds from 0 to {CLEAR_HOLD_MAX_S:g}"
        )
    delay = report_delay(fields.get("report_delay", REPORT_DELAY_S))
    if delay is None:
        raise ValueError(
            f"'report_delay' is {fields['report_delay']!r}, not a number"
            f" of seconds from 0 to {REPORT_DELAY_MAX_S:g}"
        )
    stated = fields.get("scale", SCALE)
    if not isinstance(stated, str):
        raise TypeError(
            f"'scale' is {stated!r}, not a string — write scale: \"{stated}\""
        )
    if scale(stated) is None:
        raise ValueError(f"'scale' is {stated!r}, not one of {', '.join(SCALE_RATIOS)}")
    return KeptInstallation(throttle, sensor, allowance, confirm, hold, stated, delay)


def said(kept: KeptSettings, installation: KeptInstallation) -> dict[str, object]:
    """The payload of `tc49/layout/state/settings`: the railroad's point gap,
    `short_blocks` and `without_sensors`, and the installation's throttle
    silence, sensor silence, arrival allowance, confirm time, clear hold and
    scale, every field always present (#1130, #1149, #1188, #1286, #1316,
    rails49/.github#88, rails49/.github#90)."""
    return {
        "point_gap": kept.point_gap,
        "short_blocks": kept.short_blocks,
        "without_sensors": kept.without_sensors,
        "throttle_silence": installation.throttle_silence,
        "sensor_silence": installation.sensor_silence,
        "arrival_allowance": installation.arrival_allowance,
        "confirm_time": installation.confirm_time,
        "clear_hold": installation.clear_hold,
        "scale": installation.scale,
    }


def taken(
    kept: KeptSettings, installation: KeptInstallation, wanted: "SettingsWanted"
) -> tuple[KeptSettings, KeptInstallation, list[KeptSettings | KeptInstallation]]:
    """The settings as they stand once a person's `settings_wanted` is
    taken, the rule both bindings of the layout interface take it by
    (#1126, #1132, #1140, #1149, #1188, #1286, #1316, rails49/.github#88,
    rails49/.github#90): the railroad's, the installation's, and the
    documents to keep — the railroad's where the gesture set the gap,
    `short_blocks` or `without_sensors`, the installation's where it set
    either silence, the arrival allowance, the confirm time, the clear hold
    or the scale. A field left out keeps its value."""
    changed: list[KeptSettings | KeptInstallation] = []
    if (
        wanted.point_gap is not None
        or wanted.short_blocks is not None
        or wanted.without_sensors is not None
    ):
        kept = KeptSettings(
            kept.point_gap if wanted.point_gap is None else wanted.point_gap,
            kept.short_blocks if wanted.short_blocks is None else wanted.short_blocks,
            (
                kept.without_sensors
                if wanted.without_sensors is None
                else wanted.without_sensors
            ),
        )
        changed.append(kept)
    if (
        wanted.throttle_silence is not None
        or wanted.sensor_silence is not None
        or wanted.arrival_allowance is not None
        or wanted.confirm_time is not None
        or wanted.clear_hold is not None
        or wanted.scale is not None
    ):
        installation = KeptInstallation(
            (
                installation.throttle_silence
                if wanted.throttle_silence is None
                else wanted.throttle_silence
            ),
            (
                installation.sensor_silence
                if wanted.sensor_silence is None
                else wanted.sensor_silence
            ),
            (
                installation.arrival_allowance
                if wanted.arrival_allowance is None
                else wanted.arrival_allowance
            ),
            (
                installation.confirm_time
                if wanted.confirm_time is None
                else wanted.confirm_time
            ),
            (
                installation.clear_hold
                if wanted.clear_hold is None
                else wanted.clear_hold
            ),
            installation.scale if wanted.scale is None else wanted.scale,
            installation.report_delay,
        )
        changed.append(installation)
    return kept, installation, changed
