"""The mapping, a row at a time: a desired value in, the exact bytes out.

Every row of the table in docs/dccex/README.md is here, asserted on the byte
string and not on a shape, because the byte string is the whole of what this
app promises the command station. Pure functions, so none of it needs a
socket, a bus or hardware (control#289).
"""

from dccex import commands


def test_a_speed_is_scaled_and_its_sign_is_the_direction() -> None:
    assert commands.traction("3", 1.0) == b"<t 3 126 1>"
    assert commands.traction("3", -1.0) == b"<t 3 126 0>"
    assert commands.traction("3", 0.5) == b"<t 3 63 1>"
    assert commands.traction("460", -0.25) == b"<t 460 32 0>"


def test_full_speed_either_way_is_one_step_and_two_directions() -> None:
    """The acceptance criterion, stated as the two commands differing in one
    field: the magnitude is the fraction of the locomotive's maximum and the
    sign is which way it runs along the track."""
    forward = commands.traction("3", 1.0)
    backward = commands.traction("3", -1.0)
    assert forward == b"<t 3 126 1>"
    assert backward == b"<t 3 126 0>"
    assert forward[:-2] == backward[:-2]


def test_a_speed_of_zero_is_step_zero() -> None:
    assert commands.traction("3", 0.0) == b"<t 3 0 1>"


def test_a_fraction_past_the_maximum_is_the_maximum() -> None:
    """There is nothing above a locomotive's maximum to ask for, so a
    fraction past the range is full speed and never more."""
    assert commands.traction("3", 4.0) == b"<t 3 126 1>"
    assert commands.traction("3", -4.0) == b"<t 3 126 0>"


def test_a_function_is_the_switch_the_station_has() -> None:
    """The bit the row carries, and the same bytes the words `on` and `off`
    reached the wire as before the row carried a boolean (control ADR-0063)."""
    assert commands.function("3", "2", True) == b"<F 3 2 1>"
    assert commands.function("3", "2", False) == b"<F 3 2 0>"


def test_a_point_is_a_stateless_accessory_packet() -> None:
    """The drawing types the accessory number a throttle shows, and the
    packet wants a decoder address and a sub-address: four to a decoder."""
    assert commands.point("1", "closed") == b"<a 1 0 0>"
    assert commands.point("4", "thrown") == b"<a 1 3 1>"
    assert commands.point("5", "closed") == b"<a 2 0 0>"
    assert commands.point("2044", "thrown") == b"<a 511 3 1>"


def test_a_point_position_the_contract_does_not_name_sends_nothing() -> None:
    assert commands.point("5", "middle") is None


def test_an_address_that_is_no_accessory_number_sends_nothing() -> None:
    assert commands.point("LT3", "closed") is None
    assert commands.point("0", "closed") is None
    assert commands.point("2045", "closed") is None


def test_a_signal_is_an_extended_accessory_packet() -> None:
    assert commands.signal("40", "stop") == b"<A 40 0>"
    assert commands.signal("40", "caution") == b"<A 40 1>"
    assert commands.signal("40", "clear") == b"<A 40 2>"


def test_the_last_signal_address_is_the_one_the_station_takes() -> None:
    """The station adds the RCN-213 offset of 3 to the address it is given,
    so the eleven-bit packet address runs out at `2044` and `<A 2045 0>` is
    answered `<X>`, checked on the layout (#252)."""
    assert commands.signal("2044", "stop") == b"<A 2044 0>"
    assert commands.signal("2045", "stop") is None


def test_an_aspect_no_head_here_is_wired_for_sends_nothing() -> None:
    """An aspect is a name and not an enum, so what a head shows is wiring:
    one this translator has no packet for is silence rather than a guess."""
    assert commands.signal("40", "approach medium") is None


def test_the_track_takes_the_word_the_whole_railroad_shares() -> None:
    assert commands.track("on") == b"<1>"
    assert commands.track("off") == b"<0>"


def test_a_poll_asks_for_the_status_and_for_the_stash() -> None:
    """The two questions a poll is made of, and both only ask. A poll runs
    for as long as the link, so anything in it a station acts on rather than
    answers is acted on for as long as the railroad is up: the lock query
    this once held was an emergency stop on a station whose `!` takes no
    suffix, once a second, for ever (#463)."""
    assert commands.STATUS == b"<s>"
    assert commands.STASH == b"<JM 32000>"
    assert not [
        name
        for name, value in vars(commands).items()
        if isinstance(value, bytes) and value.startswith(b"<!") and value != b"<!>"
    ]


def test_the_mark_is_what_a_boot_clears() -> None:
    """A stash entry is held in the station's RAM, so one this app set and
    finds empty is a station that has restarted (ADR-0021 d.1). The value is
    a locomotive id to the station and names nothing here."""
    assert commands.MARK == b"<JM 32000 1>"
    assert commands.STASH_ID == 32000


def test_the_fast_clock_is_the_minute_of_the_day_and_the_rate() -> None:
    """`time` is fast seconds since midnight and the station takes minutes;
    23400 s is 06:30."""
    assert commands.clock(23400, 4) == b"<JC 390 4>"
    assert commands.clock(23459, 4) == b"<JC 390 4>"


def test_the_fast_clock_rate_is_rounded_into_what_the_station_holds() -> None:
    """Rounded, and held to 1..63."""
    assert commands.clock(0, 0.4) == b"<JC 0 1>"
    assert commands.clock(0, 100) == b"<JC 0 63>"
    assert commands.clock(0, 2.6) == b"<JC 0 3>"


# -- CV requests (#431) ---------------------------------------------------


def test_a_cv_command_carries_the_two_numbers_the_station_repeats() -> None:
    """A read and a write on the programming track carry `32000` and a
    second number, which the reply repeats. A write on the main has no
    reply and carries neither."""
    assert commands.cv_read(8, 1) == b"<R 8 32000 1>"
    assert commands.cv_write(5, 84, 2) == b"<W 5 84 32000 2>"
    assert commands.cv_write_main("11", 5, 84) == b"<w 11 5 84>"


def test_the_edges_of_a_cv_command_build() -> None:
    assert commands.cv_read(1024, 32767) == b"<R 1024 32000 32767>"
    assert commands.cv_write(1, 0, 1) == b"<W 1 0 32000 1>"
    assert commands.cv_write(1, 255, 1) == b"<W 1 255 32000 1>"
    assert commands.cv_write_main("1", 1, 0) == b"<w 1 1 0>"
    assert commands.cv_write_main("10239", 1024, 255) == b"<w 10239 1024 255>"


def test_a_number_the_station_cannot_take_sends_nothing() -> None:
    """A CV outside 1 to 1024, a value outside 0 to 255, a second number
    outside 1 to 32767, and an address that is not a decimal number from 1
    to 10239."""
    assert commands.cv_read(0, 1) is None
    assert commands.cv_read(1025, 1) is None
    assert commands.cv_read(8, 0) is None
    assert commands.cv_read(8, 32768) is None
    assert commands.cv_write(5, -1, 1) is None
    assert commands.cv_write(5, 256, 1) is None
    assert commands.cv_write(0, 1, 1) is None
    assert commands.cv_write_main("0", 5, 84) is None
    assert commands.cv_write_main("10240", 5, 84) is None
    assert commands.cv_write_main("LT3", 5, 84) is None
    assert commands.cv_write_main("3/2", 5, 84) is None
    assert commands.cv_write_main("", 5, 84) is None
    assert commands.cv_write_main("11", 5, 256) is None
    assert commands.cv_write_main("11", 1025, 1) is None


def test_the_second_number_counts_from_1_to_32767_and_starts_again() -> None:
    assert commands.cv_number_after(0) == 1
    assert commands.cv_number_after(1) == 2
    assert commands.cv_number_after(32767) == 1
