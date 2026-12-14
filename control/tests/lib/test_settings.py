"""Tests at `lib.settings`: the installation's scale and what it turns a
speed in scale km/h into (rails49/.github#90)."""

import pytest

from tc49.lib.payload import SettingsWanted
from tc49.lib.roster import SCALES
from tc49.lib.settings import (
    SCALE,
    SCALE_RATIOS,
    KeptInstallation,
    KeptSettings,
    kept_installation,
    kept_settings,
    mm_per_s,
    said,
    scale,
    taken,
)


def test_the_scale_ratios_are_kept_for_each_scale_a_model_may_have() -> None:
    assert tuple(SCALE_RATIOS) == SCALES


def test_the_scale_is_n_where_none_is_kept() -> None:
    assert SCALE == "N"


def test_a_speed_in_scale_km_h_is_mm_per_s_on_the_track() -> None:
    """1 km/h in N, 1:160, is 1.736 mm/s; 60 km/h in H0, 1:87, is 191.6."""
    assert mm_per_s(1, "N") == pytest.approx(1.736, abs=0.0005)
    assert mm_per_s(60, "H0") == pytest.approx(191.6, abs=0.05)


@pytest.mark.parametrize("value", ["Z", "N", "TT", "H0", "S", "0", "1", "G"])
def test_each_of_the_eight_reads_as_a_scale(value: str) -> None:
    assert scale(value) == value


@pytest.mark.parametrize("value", [0, 1, "HO", "n", "", None, True])
def test_what_is_not_one_of_the_eight_is_no_scale(value: object) -> None:
    """A number is no scale, `0` and `1` included."""
    assert scale(value) is None


def test_an_installation_document_keeps_the_scale_as_a_string() -> None:
    assert kept_installation({"scale": "0"}) == KeptInstallation(scale="0")
    assert KeptInstallation(scale="1").document()["scale"] == "1"


def test_a_scale_written_as_a_number_is_refused_naming_the_quotes() -> None:
    with pytest.raises(
        TypeError, match="'scale' is 0, not a string — write scale: \"0\""
    ):
        kept_installation({"scale": 0})


def test_a_scale_not_one_of_the_eight_is_refused_naming_them() -> None:
    with pytest.raises(
        ValueError, match="'scale' is 'HO', not one of Z, N, TT, H0, S, 0, 1, G"
    ):
        kept_installation({"scale": "HO"})


def test_a_railroad_document_with_speeds_is_refused_naming_the_field() -> None:
    """`speeds` is no field of the railroad's settings (#1666)."""
    with pytest.raises(ValueError, match="'speeds'"):
        kept_settings({"point_gap": 0.5, "speeds": {"clear": 60, "caution": 30}})


def test_a_railroad_document_without_speeds_reads() -> None:
    assert kept_settings({"point_gap": 1.0, "short_blocks": True}) == KeptSettings(
        point_gap=1.0, short_blocks=True
    )


def test_the_settings_row_says_no_speeds() -> None:
    assert "speeds" not in said(KeptSettings(), KeptInstallation())


def test_an_installation_document_keeps_its_report_delay() -> None:
    """Beside the confirm time and the clear hold, in seconds (#1847)."""
    kept = kept_installation({"report_delay": 0.25})
    assert kept == KeptInstallation(report_delay=0.25)
    assert kept.document()["report_delay"] == 0.25


def test_an_installation_without_a_report_delay_reads_at_0() -> None:
    assert kept_installation({"clear_hold": 1}).report_delay == 0.0


@pytest.mark.parametrize("value", [-0.1, 1.1, True, "0.2"])
def test_a_report_delay_outside_0_to_1_is_refused(value: object) -> None:
    with pytest.raises(ValueError, match="'report_delay'"):
        kept_installation({"report_delay": value})


def test_a_setting_a_person_changes_keeps_the_report_delay() -> None:
    """The report delay is entered by hand in `installation.yaml`, and no
    `settings_wanted` changes it (#1847)."""
    _kept, installation, _changed = taken(
        KeptSettings(), KeptInstallation(report_delay=0.3), SettingsWanted(clear_hold=0)
    )
    assert installation == KeptInstallation(clear_hold=0.0, report_delay=0.3)
