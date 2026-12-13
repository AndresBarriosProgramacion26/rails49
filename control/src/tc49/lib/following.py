"""What a sensor's reading says about a move whose readings are still
expected (#1171, #1333).

For a move out of block X through end `exit`, over a transit, into block Y
through end `entry`, with `far` the end of Y opposite `entry`, the readings
say four things (GOALS.md):

- the head is in Y: `entry` read occupied, or `far` where `entry` was
  `unknown` as the train passed;
- the tail has left X: `exit` read occupied, at the grant or since, then
  clear, and the head is in Y, at whichever comes last (#1492). So a reading
  on `exit` that the train did not make, with its head still in X, says
  nothing, and a train shorter than the run from `exit` to `entry` has left X
  only at `entry`;
- the whole train is in Y: `entry` read clear after the head is in;
- the head is at the far sensor: `far` read occupied.

Any other reading says nothing about the move: a short train stands between
its block's sensors and both read clear. A reading is occupied or clear; an
`unknown` sensor is the caller's to handle.

The train reaches the move's sensors in order: `exit`, then `entry`, then
`far` (#1492). An occupied reading that comes out of that order is not the
train, gives no fact but `out_of_order`, and leaves what was read as it was:

- `entry` while the head is known to be short of `exit`;
- `far` before the head is in, unless `entry` is `unknown`.

The caller says which holds, by `short_of_exit` and `entry_unknown`.

`follow` gives the facts and nothing else. What a fact comes to, releasing
track or stopping a train, is the app's that asked. The dispatcher's
`Following` extends `Seen`.
"""

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Seen:
    """What has been read of a move so far. The flags are keyword-only."""

    exit_read: bool = field(default=False, kw_only=True)  # `exit` read occupied
    # `exit` read occupied and then clear, and not occupied since
    exit_clear: bool = field(default=False, kw_only=True)
    head_in: bool = field(default=False, kw_only=True)  # `entry` or `far` read occupied
    at_far: bool = field(default=False, kw_only=True)  # `far` read occupied


@dataclass(frozen=True)
class Facts:
    """What one reading made true of a move."""

    tail_out: bool = False
    head_in: bool = False
    whole_in: bool = False
    at_far: bool = False
    out_of_order: bool = False  # an occupied reading the train cannot have made


def follow[S: Seen](
    seen: S,
    *,
    exit: str | None,
    entry: str,
    far: str,
    sensor: str,
    occupied: bool,
    short_of_exit: bool,
    entry_unknown: bool,
) -> tuple[S, Facts]:
    """`seen` updated by `sensor` reading `occupied` or clear, and the facts
    that reading gives. The head is in only once; the tail out, the whole
    train in and the far sensor are given at each reading that says them. The
    tail is out only once the head is in: at `exit` reading clear after
    occupied where it is, and else at the reading that brings it in, where
    `exit` has read occupied and then clear, and not occupied since.
    `exit` is None for a move followed in the entered block only, as
    `layout`'s crossing is: no reading then gives the tail out.

    `short_of_exit`: the head is known to be short of `exit`.
    `entry_unknown`: `entry` reads `unknown`."""
    if occupied:
        if sensor == exit:
            return replace(seen, exit_read=True, exit_clear=False), Facts()
        if (sensor == entry and short_of_exit) or (
            sensor == far and not seen.head_in and not entry_unknown
        ):
            return seen, Facts(out_of_order=True)
        if sensor in (entry, far):
            at_far = sensor == far
            head_in = not seen.head_in
            facts = Facts(
                tail_out=head_in and seen.exit_clear, head_in=head_in, at_far=at_far
            )
            return replace(seen, head_in=True, at_far=seen.at_far or at_far), facts
        return seen, Facts()
    if sensor == exit:
        return (
            replace(seen, exit_clear=seen.exit_read),
            Facts(tail_out=seen.exit_read and seen.head_in),
        )
    if sensor == entry:
        return seen, Facts(whole_in=seen.head_in)
    return seen, Facts()
