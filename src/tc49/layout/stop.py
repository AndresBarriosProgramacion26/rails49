"""The arithmetic of a stop at a far sensor (#1662) and of a centered stop
(#1663): speeds in mm/s on the track, rates in mm/s² and distances in mm,
under a constant rate.

`layout` keeps the count of how far a train has run into its block and
decides when it slows to creep speed or to 0 (`interface.py`, *The traction
write*); what it needs worked out is here.
"""


def slowing(speed: float, to: float, rate: float) -> float:
    """The distance a train needs to slow from `speed` to `to` at `rate`:
    (`speed`² − `to`²) ÷ (2 × `rate`), and 0 where `speed` is not above
    `to`."""
    if speed <= to:
        return 0.0
    return (speed * speed - to * to) / (2.0 * rate)


def meeting(speed: float, to: float, distance: float) -> float:
    """The rate that slows a train from `speed` to `to` in `distance`, which
    is above 0: (`speed`² − `to`²) ÷ (2 × `distance`)."""
    return (speed * speed - to * to) / (2.0 * distance)


def target(block: float, train: float) -> float:
    """How far past the entry sensor the front of a train `train` long
    stands in a centered stop in a block `block` long: (`block` + `train`)
    ÷ 2, which puts the train's middle at the block's (GLOSSARY.md, **Stop
    position**)."""
    return (block + train) / 2.0


def from_clear(train: float, ran: float, cleared: float) -> float:
    """How far past the entry sensor the front of a train `train` long is
    at the entry sensor's `clear` that stands in a centered stop (#1688),
    the count saying `ran` now and `cleared` at the first report of that
    `clear`: `train` + `ran` − `cleared`. The sensor is taken as a point, so
    the tail was at it at that report, and the front `train` past it."""
    return train + ran - cleared
