"""Why a request was rejected, or a placement refused: one set each, both
sides answering to it (#126, ADR-0092).

The dispatcher is the only app that mints a rejection reason, and every
reader of one — the panel first — has to know the same names. Minted as bare
literals at each call site, the set was something nobody held: #107 landed a
reason the panel could not spell, and nothing failed. So the names live here,
where the dispatcher takes them from and the UI's copy is generated from
(`rejection.generated.ts`, written by `tc49 generate`) rather than kept by
hand, the way the symbol library already is (ADR-0014).

The names alone. What a rejection *tells a reader* is wording, and wording
belongs to the panel (ui/PANEL.md); a schema carrying the English would put
the panel's voice in the dispatcher's mouth.

A `StrEnum` because the value crosses the bus: inside Python every call site
names a member and is type-checked, while on the wire a member is its own
name and a browser reads a plain string (ADR-0008).
"""

from enum import StrEnum

GENERATED_PATH = "ui/src/rejection.generated.ts"


class Reason(StrEnum):
    """Why the dispatcher rejected a request outright rather than queuing it,
    in the order admission reaches them: the payload could not be read as a
    request at all, it names stock or track the railroad does not have, it
    names a train that is known but off the layout, it names a train listed
    crossing with no request of its own while the railroad runs by its
    sensors (#1326), it departs from where the train is not standing, no
    arrival end survives pruning — none fits, asked only while the railroad's
    settings do not say `short_blocks` (#1287), none can be entered, or no
    route to one exists from the origin, which for a request queued behind a
    pending one is settled at the first launch attempt instead. A grant
    refused mid-run is a different event with its own reasons
    (`grant_refused`)."""

    MALFORMED = "malformed"
    UNKNOWN_TRAIN = "unknown_train"
    UNKNOWN_BLOCK = "unknown_block"
    NO_ORIGIN = "no_origin"
    CROSSING = "crossing"
    WRONG_ORIGIN = "wrong_origin"
    NO_FIT = "no_fit"
    NO_ENTRY = "no_entry"
    UNREACHABLE = "unreachable"


class PlacementRefusal(StrEnum):
    """Why the dispatcher did not accept a placement, in the order it judges
    one (ADR-0092, decision 3): the train is on neither its roster nor the
    store's, the block is not on the layout, or the block is not free. Length
    is not judged (#1597). A placement carries no id, so this
    travels on its own event, `placement_refused`, beside the train and block
    the gesture named, rather than as a `request_rejected` reason."""

    UNKNOWN_TRAIN = "unknown_train"
    UNKNOWN_BLOCK = "unknown_block"
    NOT_FREE = "not_free"


_HEADER = """\
// Generated from src/tc49/lib/rejection.py. Run `tc49 generate` to update.
//
// Why the dispatcher rejected a request, or refused a placement. The names
// alone: what each one tells a reader is the panel's wording, and no part of
// the schema.
"""


def render() -> str:
    """The whole of `ui/src/rejection.generated.ts`."""
    names = "\n".join(f'  | "{reason}"' for reason in Reason)
    refusals = "\n".join(f'  | "{reason}"' for reason in PlacementRefusal)
    return f"""\
{_HEADER}
/** A rejection reason, as `tc49/dispatch/request_rejected` carries it. A
 *  wording table keyed by this is total, so a reason minted in Python and
 *  left unworded here is a compile error rather than a raw token on screen. */
export type Reason =
{names};

/** A refusal reason, as `tc49/dispatch/placement_refused` carries it. */
export type PlacementRefusal =
{refusals};
"""
