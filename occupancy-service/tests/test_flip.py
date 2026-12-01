"""Flip detection, from frames' centre brightness and a flip time to a delay."""

from occupancy_service.flip import flip_delay_ms

DARK, BRIGHT = 20.0, 220.0  # Their midpoint is 120.


def test_dark_frames_then_bright_ones_give_the_time_of_the_first_bright_one() -> None:
    frames = [(10.02, 20.0), (10.05, 24.0), (10.08, 215.0), (10.11, 220.0)]
    delay = flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=BRIGHT)
    assert delay is not None
    assert round(delay, 6) == 80


def test_a_frame_at_the_midpoint_or_short_of_it_does_not_count() -> None:
    frames = [(10.02, 119.0), (10.05, 120.0), (10.08, 120.5)]
    delay = flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=BRIGHT)
    assert delay is not None
    assert round(delay, 6) == 80


def test_frames_that_never_cross_the_midpoint_give_no_delay() -> None:
    frames = [(10.02, 20.0), (10.05, 120.0)]
    assert flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=BRIGHT) is None


def test_bright_to_dark_works_as_dark_to_bright() -> None:
    frames = [(10.02, 220.0), (10.05, 120.0), (10.08, 119.5), (10.11, 20.0)]
    delay = flip_delay_ms(frames, flipped_at=10.0, level=BRIGHT, last_level=DARK)
    assert delay is not None
    assert round(delay, 6) == 80


def test_the_first_flip_gives_no_delay() -> None:
    frames = [(10.02, 20.0), (10.05, 220.0)]
    assert flip_delay_ms(frames, flipped_at=10.0, level=DARK, last_level=None) is None
