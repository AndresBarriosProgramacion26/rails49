"""The store's HTTP face: what the layout editor talks to (ui/EDITOR.md).

Every route is a store operation, which is why this belongs to the store
rather than to an app of its own — a `ui` package could not import
`tc49.store` and stay inside ADR-0013.

    GET  /drawings              the railroads there are
    GET  /drawings/<name>       one drawing, as the document it is
    PUT  /drawings/<name>       save it, keeping what the file says
    POST /review                what a drawing means, derived and explained
    GET  /layouts/<name>        the layout that drawing derives to
    GET  /rosters/<name>        one railroad's roster, as the document it is
    PUT  /rosters/<name>        save it, keeping what the file says
    GET  /rosters/<name>/trains its trains, each with its length, the
                                functions its cars declare, each with
                                its mode, but none that is off, whether
                                one carries a camera, its first
                                locomotive's model, its cars' addresses
                                and its colour
    GET  /catalogue             every model the installation knows, by key
    GET  /catalogue/<name>      one model, as the document it is
    PUT  /catalogue/<name>      save it, keeping what the file says
    DELETE /catalogue/<name>    delete it and its photo, if no roster uses it
    GET  /catalogue/<name>/photo that model's photo, as the JPEG it is
    PUT  /catalogue/<name>/photo save it, replacing any before it
    GET  /decoders              every decoder's record, by address
    GET  /decoders/<addr>       one decoder, as the document it is
    PUT  /decoders/<addr>       replace it, making the file where there is none
    POST /decoders/<addr>/measurements add one measurement, keeping the
                                newest of its bin of fraction
    GET  /scripts/<railroad>    the translator script that railroad carries
    PUT  /scripts/<railroad>    save it, as the text it is
    GET  /clocks/<railroad>     the start time and speed-up that railroad keeps
    PUT  /clocks/<railroad>     save them, replacing what was
    GET  /settings/<railroad>   the settings that railroad keeps
    PUT  /settings/<railroad>   save them, replacing what was
    GET  /timetables/<railroad> the names of that railroad's timetables
    GET  /timetables/<railroad>/<name> one timetable, as the document it is,
                                or as its file's text to an `Accept` that
                                names `application/yaml`
    PUT  /timetables/<railroad>/<name> save it, replacing what was
    DELETE /timetables/<railroad>/<name> delete it
    POST /railroads/<from>/copy copy that railroad's drawing, roster, script,
                                clock, settings and timetables under the name
                                the body gives
    DELETE /railroads/<name>    delete that railroad's drawing, roster,
                                script, clock, settings, timetables and
                                scenarios, if it is not loaded, backing the
                                store up first
    GET  /loaded                the railroad the store records as loaded, or ""
    PUT  /loaded                record which railroad is loaded
    GET  /installation          the installation's settings
    PUT  /installation          save them, replacing what was
    GET  /backup                whether the store can be backed up, is being,
                                and what there is to restore to
    PUT  /backup                turn automated backup on or off
    POST /backup/commit         back the store up now, and attempt a push
    POST /backup/restore        put the store back as a backup held it
    POST /backup/repository     back up to a repository the person made: adopt
                                an empty one, move to one, or bring one's
                                backups into an empty store
    POST /backup/key            replace the store's deploy key with a new one

`review` is the one that carries the editor's whole view of topology: red
pins, the portal labels that pair with nothing, junction membership, the
derived layout, and why each pair of transits does or does not run together.
The front end reimplements none of it, so a second union-find cannot disagree
with the first inside the tool whose job is to be believed.

`/layouts/<name>` is the other derivation, and it is the apps': the scheduler,
the dispatcher and the layout interface each take a `Layout` at construction,
and in its own process none of them can import the store to derive one
(ADR-0013, ADR-0059 decision 5). Read-only, since a layout is derived and
never authored (ADR-0015), and a drawing that does not derive yet is a 422
rather than a refusal inside a 200 — `review`'s caller is drawing the fault
on the canvas, and this one is an app that has nothing to run on.

**The route is the document, so `GET` and `PUT` on `/rosters/<name>` are
inverses**: the roster as the file has it, which is what an editing surface
needs and what makes a roster creatable from the app at all. Until it was, a
person could draw a railroad and save it and then not put a train on it — the
flow the app exists for stopped one step short (#388). Strict, unlike a
drawing: a drawing is readable half-made because there is a picture to look at,
and a roster is not. A roster arriving without a car is that car removed, so
removing one needs no verb.

`/rosters/<name>/trains` is the run views': a run is built from a railroad, and
its stock is the railroad's roster (ui/PANEL.md, ADR-0039); what the run is
doing is the bus's to say and never this face's. The run view reads a train's
length off it
and the throttle reads what a person driving that train can switch
(ui/THROTTLE.md), both of them derived from the cars the train is made of. It
is a path of its own because it is a *derived* answer and deliberately
withholds the cars, the addresses and the function numbers an editing surface
has to have, so one route could not serve both.

A **scenario is not served at all**. It is the harness's file format, read off
disk by `tc49 bench` and by `bench/replay.py`, and never browser-reachable
(#171).

Either way the roster is the railroad's and not the run's: which trains it owns
does not change while a run is up, and what the bus says is where they are.

The **catalogue** routes are the installation's rather than any railroad's: a
model is what a product is and a car names one (ADR-0045). They answer
documents rather than the merged models a roster is read against, because what
reads them is the screen that edits them — and because a model document keeps
fields nothing here will ever branch on, the shelf a locomotive lives on among
them (`lib/stock.py`). One file per model, which is what keeps two entries
independently editable and a backup's `git diff` readable.

`PUT /catalogue/<name>` is the first write on this face that is not a
drawing's, and it is the one a fresh box needs: with no `catalogue/` directory
every car names a model the installation has not got, so no roster can be
written at all (#392). `DELETE /catalogue/<name>` removes the model's photo
with it; `DELETE /railroads/<name>` and a timetable's are the face's other
DELETEs, and the first refuses the loaded railroad (#1073). **A model a roster uses is
refused** — every `layouts/*.roster.yaml`, whichever railroad is loaded, read
as written for a car or a train entry naming it — with a 400 naming each
railroad and place, so a person knows what to change (#976).

A model's **photo** hangs below its document, the way a roster's trains do, and
it is the one thing here that is not a document: the JPEG itself, kept as
`catalogue/<name>.jpg` beside the YAML and backed up with it. **These are the
only routes on this face whose body is not JSON** — the `PUT` is the picture's
bytes, stored byte for byte, and the `GET` answers them under `image/jpeg`;
every other route is JSON both ways. **The route says which**, and neither the
shape of a path nor the shape of a payload does: `photo` is a document name
like any other, so a drawing and a model called `photo` are JSON like their
neighbours, and a model document holding a `jpeg:` field is answered as the
document it is (#635) — or refused with a 400 naming the file, where what the
field holds is a value no document can hold (#641). The document says nothing about a photo, so a model
that has none is a 404 and `GET /catalogue` does not say which models have
one. Refused with a 400 where the bytes do not open as a JPEG or where the
installation has no such model, both of them the client's mistake
rather than a missing page. No `DELETE` of a photo alone, and the origin
rule is the same one: a page on another origin writes no picture either
(#626).

The **script** routes are one railroad's translator script: the text a
translator loads to speak to that railroad's command station, filed beside its
drawing as `layouts/<railroad>.script.py` and answered as the text it is. The
store keeps it and reads none of it — it does not parse, compile or run the
text, and the only thing it refuses is the shape of the document, so a script
that will not compile is still one somebody can save and come back to. No
`ETag` and no `304`: a translator holding a script compares the text itself.
No `DELETE`, as for every document here but a model and a timetable.

**Both callers are apps rather than pages** — the translator that loads the
script, and the face that edits it — each `rails49/dccex`'s and reaching this
server over `rails49`, the box's shared network, which is why these two prefixes
are on no proxy in front of a page and the origin rule is untouched (ADR-0055).

The **clock** routes are one railroad's start time and speed-up,
`layouts/<railroad>.clock.yaml`, answered and taken as the document the file
holds: `{"start": "HH:MM", "speed_up": <number>}` (ADR-0090, decision 3). A
railroad that keeps none is a 404, and `layout` starts it at the box's wall
time. Its one caller is `layout`, writing it when a person sets the clock and
reading it at each build, so `/clocks` is on no proxy in front of a page
either.

The **settings** routes are the same for one railroad's settings, its point
gap, `short_blocks` and `without_sensors`,
`layouts/<railroad>.settings.yaml`, answered and taken as `{"point_gap":
<seconds>, "short_blocks": <boolean>, "without_sensors": <boolean>}`,
`short_blocks` and `without_sensors` optional (#1126, #1132, #1286, #1316).
A railroad that
keeps none is a 404, and `layout` loads it at the defaults. Their one caller
is `layout` too, so `/settings` is on no proxy in front of a page.

The **timetable** routes are one railroad's timetables (#1345), one file each
at `timetables/<railroad>/<name>.timetable.yaml`, answered and taken as the
document `tc49.lib.timetable` reads. `GET /timetables/<railroad>` answers
`{"timetables": [<name>, …]}`, sorted, and an empty list for a railroad with
none. A `PUT` creates or replaces one and is a 400 where the body is no
document, does not pass that module's shape check, or has a `layout` or
`timetable` that is not the railroad or the name in the path. A `GET` of a
file that fails either check is a 400 too. A `GET` or a `DELETE` of one that
is not there is a 404. A `GET` whose `Accept` names `application/yaml` is
answered the file's bytes as stored, under that type, once the file passes
the same checks; its 400 and 404 are the JSON errors any `GET` gets (#1381).
The railroad is not checked for a drawing, as a clock's is not. The scheduler
reads, writes and deletes them, and the page reads the list, one document and
one file's text, and deletes, so `/timetables` is on the proxy in front of a
page.

`/installation` is the installation's settings, `installation.yaml` at the
store root, built as `/loaded` is: `{"throttle_silence": <seconds>,
"sensor_silence": <seconds>, "arrival_allowance": <seconds>, "confirm_time":
<seconds>, "clear_hold": <seconds>, "scale": <one of Z, N, TT, H0, S, 0, 1,
G>}`, the scale a string, any of them optional but not all, a 404 where there
is none, and its one caller `layout`, reading it as it starts and writing it
when a person sets it, so it is on no proxy either (#1132, #1188,
rails49/.github#88, rails49/.github#90).

`/decoders` is the installation's decoders, `decoders/<addr>.yaml` at the
store root, one per address (#1476, #1542). A document has `addr` and
`measurements`, and `make`, `cvs` and `set_at` all three or none
(rails49/.github#116). `cvs` is keyed by the CV number as text.
`GET /decoders` answers `{"decoders": {<addr>: <document>}}`, `{}` where
there are none, and `GET /decoders/<addr>` the one document, a 404 where
there is none. `PUT /decoders/<addr>` takes a whole document, checked as a
read is, writes it in place of what was and answers the document written; a
body that does not read, or whose `addr` is not the route's, is a 400 and
writes nothing. `POST .../measurements` takes one measurement, exactly
`at`, `fraction`, `direction`, `speed`, `block`, `entry`, `seconds`,
`length` and `cars`, appends it, drops the oldest of its bin of fraction
while that bin holds more than `KEPT_PER_BIN` (`tc49.lib.decoders`),
whatever their directions, keeps `make`, `cvs` and `set_at`, and answers the
document written. It and `PUT` make the file where there is none. An
address that is empty or starts with `.` is a 400, and one holding `/` is no
route, a 404. A file that does not read is a 400 at its own route and is left
out of `GET /decoders` with a line on the log, so the others are still
answered. The `curves` app reads every decoder at each build, posts a
measurement at each timed pass and puts a decoder's whole record at decoder
setup; the stock view reads one, and `/decoders` is on the proxy in front of
a page. Nothing on `/decoders` arms the backup: the push timer commits what a
`POST` or a `PUT` moved (BACKUP.md, "What moved without a save").

`review` takes a *document* rather than a name because the interesting drawing is
the one being edited, which has not been saved and may not derive. Work in
progress is answered with 200 and a refusal inside; only a document that will
not load at all is a bad request.

The **backup** routes are store operations like the rest: what they act on is
the installation's store, which is what this server has open, and a browser
cannot shell out to git. The app drives git and does not own it, so a store
that is not a repository is answered rather than initialized, and what git
said comes back as it came (ADR-0053, #321). It becomes one by adopting an
empty repository the person made, cloned at the address they give (#355). A
save is what arms the idle timer, which is why every `PUT` — a drawing's, a
model's, a roster's, a script's, a clock's, a railroad's settings, a
timetable's, the installation's — tells the
backup it happened, the one place the two meet.

**Every route is refused to a page on another origin.** A request carrying an
`Origin` header that is not this server's own `Host` is answered 403 and
nothing here runs, and no `Access-Control-*` header is sent at all. The app
fetches these routes on its own origin — through vite's proxy in development
and through the same proxy that serves the page on a layout server — so it
never needed one. Vite rewrites `Host` to the proxy's target, which is why a
page served from this machine is admitted whatever the `Host` (ADR-0057).
What this stops is a page somebody's browser happens to visit driving the
store of a railroad it is on the same network as, which is not what "the LAN
is the trust boundary" ever meant (ADR-0055, ADR-0042). A request with no
`Origin` at all is a native client and goes through: the LAN boundary is
unchanged.

The run view reads `tc49/#` from the broker alongside this, over its own
WebSocket listener (ui/PANEL.md, ADR-0059 decision 4). That is not a store
operation and does not live here.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import isfinite
from pathlib import Path
from typing import Any, NoReturn, cast
from urllib.parse import unquote

from yaml import YAMLError

from tc49.lib.origin import is_own_page
from tc49.lib.roster import Roster
from tc49.store.backup import Backup, Said
from tc49.store.drawing import Drawing
from tc49.store.store import AssetStore

Response = tuple[int, dict[str, Any]]

JSON = "application/json"
"""What every route on this face answers but two."""

YAML = "application/yaml"
"""What a timetable is answered as to a client whose `Accept` names it."""


class Picture(dict[str, Any]):
    """A reply that is a picture rather than a document: the JPEG's bytes,
    carried under `jpeg` because `handle` answers a mapping on every route.

    The type is how the route that made it says the reply is a picture
    (`_photo`, `media_type`). Read off the payload instead, a `jpeg` key was
    a thing any document could hold, so a hand-edited model document with a
    `jpeg:` field came back as a JPEG of that field rather than as the
    document it is (#635). Those bytes reach here no longer — the store's
    reader refuses a document holding a value no document can hold (#641) —
    and the rule stays the route's all the same: what a reply is, is not a
    guess about what it carries.
    """

    def __init__(self, jpeg: bytes) -> None:
        super().__init__(jpeg=jpeg)
        self.jpeg = jpeg


class Yaml(dict[str, Any]):
    """A reply that is a stored file's text rather than a document: its
    bytes, sent as they are under `application/yaml`, as a `Picture`'s are
    under `image/jpeg` (#1381)."""

    def __init__(self, text: bytes) -> None:
        super().__init__()
        self.text = text


def media_type(payload: dict[str, Any]) -> str:
    """How a reply goes out: `image/jpeg` where the route that produced it
    answers a picture, `application/yaml` where it answers a file's text, and
    JSON for every document, whatever values it holds.

    One rule, read by the HTTP face (`on_the_wire`) and askable of a reply the
    in-process `handle` gave back, so a test of what a route answers as needs
    no socket.
    """
    if isinstance(payload, Picture):
        return "image/jpeg"
    if isinstance(payload, Yaml):
        return YAML
    return JSON


def on_the_wire(payload: dict[str, Any]) -> tuple[str, bytes]:
    """A reply as it is sent: its media type, and the bytes under it.

    The one place a reply is serialised, and the request handler runs it inside
    the same guard the routing is under (`_answer`): a payload that cannot be
    encoded is then answered with a status, where `json.dumps` reached after
    that guard ended the request with no reply at all — which is what a stored
    document holding a date did (#641).
    """
    kind = media_type(payload)
    if isinstance(payload, Picture):
        return kind, payload.jpeg
    if isinstance(payload, Yaml):
        return kind, payload.text
    return kind, json.dumps(payload).encode()


def handle(
    store: AssetStore,
    backup: Backup,
    method: str,
    path: str,
    body: Any,
    accept: str = "",
) -> Response:
    """Route one request. A function of what was asked rather than of a socket,
    so the contract is testable without serving anything.

    Every way a document can be wrong answers with a status. A drawing that
    will not load is the client's problem or the file's, and either way the
    editor wants to read the reason rather than lose the connection. A
    document holding a value no document can hold — `!!binary` or `.inf` in a
    hand-edited model file — is the store's own refusal and arrives here as
    the 400 a model that does not validate gets, naming the file (#641, #649): a
    stored document's faults become statuses in this one place, so the
    in-process caller and the socket cannot read one differently.

    `accept` is the request's `Accept` header, read by the one route that
    answers more than one media type (`asks_for_yaml`).
    """
    try:
        return _route(store, backup, method, path, body, accept)
    except FileNotFoundError as missing:
        return 404, {"error": str(missing)}
    except (ValueError, TypeError, YAMLError) as bad:
        return 400, {"error": str(bad)}


def asked(path: str) -> str:
    """The route a request names: the path itself, a cache-buster dropped.

    A query string is no part of any route here, which is what lets a page
    fetch a photo again after saving one by asking for `?v=<n>`. Named rather
    than inlined because the request handler reads it too — which routes take
    a body that is not JSON is a question about the route and not about the
    socket.
    """
    return unquote(path.split("?", 1)[0])


def photo_of(route: str) -> str | None:
    """The model whose photo `route` names, and `None` where it names no
    photo: `/catalogue/<name>/photo` and nothing else on this face.

    The argument is a route — a path already read by `asked` — and is not
    read again: decoding it here as well meant `_route` decoded a photo's
    path twice where the request handler decoded it once, so a model whose
    name carries a `%` had its body handed on as raw bytes and the route
    itself refused (#640).

    The route is what decides, which is why `_route` and the request handler
    ask the same question of it. A path whose last segment is `photo` is a
    document by that name — `/drawings/photo`, `/catalogue/photo`,
    `/rosters/photo` and `/scripts/photo` are a drawing, a model, a roster
    and a script called `photo`, and every one of them had its document
    handed on as raw bytes and refused while the suffix was the test (#635).
    """
    entry = route.removeprefix("/catalogue/")
    if entry == route:
        return None
    model, _, part = entry.partition("/")
    return model if model and part == "photo" else None


def takes_bytes(path: str) -> bool:
    """Whether the body of a request to `path` is the bytes it arrived as
    rather than a JSON document: the catalogue's photo route, and nothing
    else on this face (#626, #635).

    The raw request path, as the socket read it: `asked` is what turns it
    into the route `photo_of` names."""
    return photo_of(asked(path)) is not None


def asks_for_yaml(accept: str) -> bool:
    """Whether an `Accept` header names `application/yaml`, whatever its
    quality or the other types beside it."""
    return any(part.split(";")[0].strip() == YAML for part in accept.split(","))


def _route(
    store: AssetStore,
    backup: Backup,
    method: str,
    path: str,
    body: Any,
    accept: str,
) -> Response:
    route = asked(path)

    if method == "GET" and route == "/drawings":
        return 200, {"drawings": store.list()}

    if route == "/loaded":
        if method == "GET":
            return 200, {"railroad": store.loaded()}
        if method == "PUT":
            return _put_loaded(store, backup, body)

    if route == "/installation":
        if method == "GET":
            try:
                return 200, store.installation()
            except FileNotFoundError:
                return 404, {"error": "no installation settings"}
        if method == "PUT":
            return _put_installation(store, backup, body)

    if route.startswith("/backup"):
        return _backup(backup, method, route, body)

    if method == "POST" and route == "/review":
        if not isinstance(body, dict):
            return 400, {"error": "review takes a drawing document"}
        return 200, Drawing.from_document(body).review()

    if method == "GET" and route == "/catalogue":
        # An installation with no `catalogue/` directory knows no models,
        # which is every fresh box: an empty map rather than a 404.
        return 200, {"models": store.models()}

    # The document is the route, so `/catalogue/<name>` alone is the model
    # itself and its photo hangs below it, as a roster's trains do. The photo
    # route is `photo_of`'s to name, the request handler reading the body as
    # that one route takes it (`takes_bytes`).
    photographed = photo_of(route)
    if photographed is not None:
        if method == "GET":
            return _photo(store, photographed)
        if method == "PUT":
            return _put_photo(store, backup, photographed, body)

    model = route.removeprefix("/catalogue/")
    if model != route and "/" not in model:
        if method == "GET":
            try:
                return 200, store.model(model)
            except FileNotFoundError:
                return 404, {"error": f"no model '{model}'"}
        if method == "PUT":
            return _put_model(store, backup, model, body)
        if method == "DELETE":
            return _delete_model(store, backup, model)

    if method == "GET" and route == "/decoders":
        return 200, {"decoders": store.decoders()}

    decoder = route.removeprefix("/decoders/")
    if decoder != route:
        addr, _, below = decoder.partition("/")
        if method == "GET" and not below:
            try:
                return 200, store.decoder(addr)
            except FileNotFoundError:
                return 404, {"error": f"no decoder '{addr}'"}
        if method == "PUT" and not below:
            return _put_decoder(store, addr, body)
        if method == "POST" and below == "measurements":
            return _post_measurement(store, addr, body)

    rest = route.removeprefix("/rosters/")
    if rest != route:
        # The document is the route, so `/rosters/<name>` alone is the roster
        # itself and the run view's derived answer hangs below it. Which is
        # why the guard is a partition rather than a refusal of every path
        # with a '/' in it, as the drawing's and the model's still are.
        railroad, _, derived = rest.partition("/")
        if method == "GET" and derived == "trains":
            return 200, _trains(store.roster(railroad))
        if not derived:
            if method == "GET":
                return 200, store.roster_document(railroad)
            if method == "PUT":
                return _put_roster(store, backup, railroad, body)

    script = route.removeprefix("/scripts/")
    if script != route and "/" not in script:
        if method == "GET":
            try:
                return 200, {"script": script, "text": store.script(script)}
            except FileNotFoundError:
                return 404, {"error": f"no script '{script}'"}
        if method == "PUT":
            return _put_script(store, backup, script, body)

    clock = route.removeprefix("/clocks/")
    if clock != route and "/" not in clock:
        if method == "GET":
            try:
                return 200, store.clock(clock)
            except FileNotFoundError:
                return 404, {"error": f"no clock '{clock}'"}
        if method == "PUT":
            return _put_clock(store, backup, clock, body)

    settings = route.removeprefix("/settings/")
    if settings != route and "/" not in settings:
        if method == "GET":
            try:
                return 200, store.settings(settings)
            except FileNotFoundError:
                return 404, {"error": f"no settings '{settings}'"}
        if method == "PUT":
            return _put_settings(store, backup, settings, body)

    timetable = route.removeprefix("/timetables/")
    if timetable != route:
        # `/timetables/<railroad>` is the list of that railroad's, and
        # `/timetables/<railroad>/<name>` is one of them.
        railroad, below, name = timetable.partition("/")
        if not below:
            if method == "GET":
                return 200, {"timetables": store.timetables(railroad)}
        elif "/" not in name:
            if method == "GET":
                try:
                    if asks_for_yaml(accept):
                        return 200, Yaml(store.timetable_text(railroad, name))
                    return 200, store.timetable(railroad, name)
                except FileNotFoundError:
                    return 404, {"error": f"no timetable '{railroad}/{name}'"}
            if method == "PUT":
                return _put_timetable(store, backup, railroad, name, body)
            if method == "DELETE":
                return _delete_timetable(store, backup, railroad, name)

    copied = route.removeprefix("/railroads/")
    if method == "POST" and copied != route:
        source, _, verb = copied.partition("/")
        if verb == "copy":
            return _copy(store, backup, source, body)
    if method == "DELETE" and copied != route and "/" not in copied:
        return _delete_railroad(store, backup, copied)

    railroad = route.removeprefix("/layouts/")
    if method == "GET" and railroad != route and "/" not in railroad:
        return _layout(store, railroad)

    name = route.removeprefix("/drawings/")
    if name != route and "/" not in name:
        if method == "GET":
            try:
                return 200, store.drawing(name)
            except FileNotFoundError:
                return 404, {"error": f"no drawing '{name}'"}
        if method == "PUT":
            return _put(store, backup, name, body)

    return 404, {"error": f"no route {method} {route}"}


def _layout(store: AssetStore, name: str) -> Response:
    """The layout a railroad's drawing derives to, as the document
    `Layout.from_document` reads.

    Derived and never stored (ADR-0015), so this is the drawing read and
    derived on the way out and there is no `PUT`: what a person edits is the
    drawing, and a layout arriving here would be a second description of the
    same railroad.

    **Three answers, and an app has to tell them apart.** 404 is a railroad
    with no drawing — the name is wrong, or nothing has been drawn under it
    yet. 422 is a drawing that is there and does not derive: work in progress,
    which the editor shows as red pins and unpaired portals (`review`), and
    which an app can do nothing with but say what is wrong and wait for
    somebody to finish it. A drawing that will not load at all stays a 400
    like every other route's, the fault being in the document rather than in
    what it describes.

    It exists because an app in its own process cannot import the store to
    derive one (ADR-0013, ADR-0059 decision 5); `lib/documents.py` is what
    reads it.
    """
    try:
        drawing = Drawing.from_document(store.drawing(name))
    except FileNotFoundError:
        return 404, {"error": f"no drawing '{name}'"}
    try:
        return 200, drawing.derive()
    except ValueError as refusal:
        return 422, {"error": str(refusal)}


def _backup(backup: Backup, method: str, route: str, body: Any) -> Response:
    """The six backup routes.

    **A refusal comes back inside a 200**, the way `review`'s does. Nothing
    here is a bad request: the store not being a repository, a remote that is
    not there and a restore over documents that were never backed up are all
    states of somebody's machine that the UI has to read and say, and a status
    code would leave it guessing which of them it was. `ok` says whether it
    happened and `said` carries git's own words.
    """
    if method == "GET" and route == "/backup":
        return 200, backup.status()

    if method == "PUT" and route == "/backup":
        if not isinstance(body, dict) or not isinstance(
            (on := cast(dict[str, Any], body).get("automatic")), bool
        ):
            return 400, {"error": "the switch takes {'automatic': true|false}"}
        backup.switch(on)
        return 200, backup.status()

    if method == "POST" and route == "/backup/commit":
        return _said(backup, backup.back_up())

    if method == "POST" and route == "/backup/restore":
        # The backup to come back to, and the last one where none is named:
        # a person restoring usually names an earlier one, the session they
        # want undone having been backed up itself.
        wanted: Any = (
            cast(dict[str, Any], body).get("commit") if isinstance(body, dict) else None
        )
        return _said(backup, backup.restore(str(wanted) if wanted else "HEAD"))

    if method == "POST" and route == "/backup/repository":
        if not isinstance(body, dict) or not isinstance(
            (url := cast(dict[str, Any], body).get("url")), str
        ):
            return 400, {"error": "adopting takes {'url': '<address>'}"}
        return _said(backup, backup.adopt(url))

    if method == "POST" and route == "/backup/key":
        return _said(backup, backup.new_key())

    return 404, {"error": f"no route {method} {route}"}


def _said(backup: Backup, said: Said) -> Response:
    """What git made of it, over the state it left behind. One shape for both
    driving routes, so a surface reads the answer and the store's standing
    from one reply and cannot draw them from different moments."""
    return 200, {"ok": said.ok, "said": said.words, **backup.status()}


def _put(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    if not isinstance(body, dict):
        return 400, {"error": "a drawing document is required"}
    doc = cast(dict[str, Any], body)
    if doc.get("drawing") != name:
        return 400, {
            "error": f"drawing '{doc.get('drawing')}' cannot be saved as '{name}'"
        }
    store.put(doc)
    # The save that arms the idle timer. It says a document was written and
    # nothing about which — what moved is git's answer, and a person editing a
    # roster by hand under the same store is as much a change as this is.
    backup.saved()
    return 200, {"saved": name}


def _trains(roster: Roster) -> dict[str, Any]:
    """What the run views read a roster for: each train's length, what a
    person driving it can switch, whether it carries a camera, the model of
    its first locomotive, which the throttle draws it as, its cars'
    addresses, which the throttle shows, and its colour, which the run view
    draws its route in.

    Derived rather than written down, which is why it is a path of its own
    below the document: `/rosters/<name>` is the roster as the file has it and
    `GET` and `PUT` there are inverses, and one answer cannot be both that and
    this. The cars a train is made of and which function number each name
    sits on are the stock screen's and the translator's, not a view's
    (ui/THROTTLE.md, ADR-0045) — and so is where a camera answers: the route
    says a train carries one, the picture reaching a view through the
    `camera` app (ADR-0082). The first locomotive's model is a view's: a model
    name is not a decoder detail. So are the decoder addresses, head first,
    for a person to copy onto another throttle; a view shows them and never
    writes one (#1032). Each function's mode is a view's too: the throttle holds a
    momentary one on only while its button is (#977). A function that is `off`
    is left out: control keeps it off, and no throttle shows it. Written out rather than `asdict`, which would put every field of
    the document on this face the day one is added — and would drop all of
    these, which a train derives.
    """
    return {
        "roster": roster.railroad,
        "trains": {
            name: {
                "length": train.length,
                "functions": [
                    {"name": function.name, "mode": function.mode}
                    for function in train.functions
                ],
                "camera": train.camera is not None,
                "locomotive": train.locomotive,
                "addresses": list(train.addresses),
                "colour": str(train.colour),
            }
            for name, train in sorted(roster.trains.items())
        },
    }


def _put_roster(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    """One railroad's roster, created or replaced.

    Whole-document like every other write on this face, so a roster arriving
    without a car is that car removed and removing one needs no verb of its
    own. Strict: a drawing is readable half-made because there is a picture to
    look at, and a roster is not, so a document that does not validate is a
    400 carrying the validator's words and nothing is written.
    """
    if not isinstance(body, dict):
        return 400, {"error": "a roster document is required"}
    store.put_roster(cast(dict[str, Any], body), name)
    # As a drawing's save does, and for the same reason: a roster written is a
    # document of the store that has moved (#388).
    backup.saved()
    return 200, {"saved": name}


def _put_script(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    """One railroad's translator script, created or replaced.

    The shape is the whole of what is checked, because the text is not this
    store's to read: a document that is not an object, one naming another
    railroad than the path does, and one whose `text` is missing or is not a
    string are refused, and everything that gets past those is written as
    given. Whether it compiles is settled where it is authored, and a script
    that does not is still one somebody has to be able to save and come back
    to.
    """
    if not isinstance(body, dict):
        return 400, {"error": "a script document is required"}
    doc = cast(dict[str, Any], body)
    if doc.get("script") != name:
        return 400, {
            "error": f"script '{doc.get('script')}' cannot be saved as '{name}'"
        }
    text = doc.get("text")
    if not isinstance(text, str):
        return 400, {"error": f"script '{name}': 'text' is the script, as a string"}
    store.put_script(text, name)
    # As a drawing's save does, and for the same reason: a script written is a
    # document of the store that has moved.
    backup.saved()
    return 200, {"saved": name}


def _put_clock(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    """One railroad's clock, created or replaced: `{"start": "HH:MM",
    "speed_up": <number>}` and nothing else (ADR-0090, decision 3).

    The layout binding is the one writer, when a person sets the clock; the
    railroad is not checked for a drawing, as a script's is not either.
    """
    if not isinstance(body, dict):
        return 400, {"error": "a clock document is required"}
    try:
        store.put_clock(cast(dict[str, Any], body), name)
    except (ValueError, TypeError) as refused:
        return 400, {"error": f"clock '{name}': {refused}"}
    # As a drawing's save does: a clock set is a document of the store that
    # has moved, and the one write the clock makes (ADR-0090).
    backup.saved()
    return 200, {"saved": name}


def _put_settings(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    """One railroad's settings, created or replaced: `point_gap`,
    `short_blocks` or none, `without_sensors` or none, and nothing
    else (#1126, #1132, #1286, #1316).

    The layout binding is the one writer, when a person sets them; the
    railroad is not checked for a drawing, as a clock's is not either.
    """
    if not isinstance(body, dict):
        return 400, {"error": "a settings document is required"}
    try:
        store.put_settings(cast(dict[str, Any], body), name)
    except (ValueError, TypeError) as refused:
        return 400, {"error": f"settings '{name}': {refused}"}
    # As a clock's save does: settings set are a document of the store that
    # has moved.
    backup.saved()
    return 200, {"saved": name}


def _put_timetable(
    store: AssetStore, backup: Backup, railroad: str, name: str, body: Any
) -> Response:
    """One timetable of a railroad, created or replaced (#1345).

    Refused where the body is no document, where it does not pass
    `tc49.lib.timetable.read_timetable`, and where its `layout` or
    `timetable` is not the railroad or the name in the path. The railroad is
    not checked for a drawing, as a clock's is not.
    """
    if not isinstance(body, dict):
        return 400, {"error": "a timetable document is required"}
    store.put_timetable(cast(dict[str, Any], body), railroad, name)
    backup.saved()
    return 200, {"saved": f"{railroad}/{name}"}


def _delete_timetable(
    store: AssetStore, backup: Backup, railroad: str, name: str
) -> Response:
    """One timetable of a railroad, deleted. A 404 where there is none."""
    try:
        store.delete_timetable(railroad, name)
    except FileNotFoundError:
        return 404, {"error": f"no timetable '{railroad}/{name}'"}
    backup.saved()
    return 200, {"deleted": f"{railroad}/{name}"}


def _put_installation(store: AssetStore, backup: Backup, body: Any) -> Response:
    """The installation's settings, created or replaced: any of
    `throttle_silence`, `sensor_silence`, `arrival_allowance`,
    `confirm_time` and `clear_hold`, in seconds, and `scale`, at least one,
    and nothing else (#1132, #1149, #1188, rails49/.github#88,
    rails49/.github#90). The layout binding is the one writer, when a person
    sets them."""
    if not isinstance(body, dict):
        return 400, {"error": "an installation settings document is required"}
    try:
        store.put_installation(cast(dict[str, Any], body))
    except (ValueError, TypeError) as refused:
        return 400, {"error": f"installation settings: {refused}"}
    # As a railroad's settings' save does.
    backup.saved()
    return 200, {"saved": "installation"}


def _copy(store: AssetStore, backup: Backup, source: str, body: Any) -> Response:
    """Railroad `source` copied under the name the body gives (ADR-0072).

    The name is checked here because it becomes a file name: one with a `/`
    in it would file the copy somewhere no route reads it. A name already
    taken by any of a railroad's documents is a 409, the store writing
    nothing — the person picks another name, which is not a fault in what
    they sent so much as a clash with what is there.
    """
    to = cast(dict[str, Any], body).get("to") if isinstance(body, dict) else None
    if not isinstance(to, str) or not to or "/" in to:
        return 400, {"error": "a copy takes {'to': '<name>'}, a name with no '/'"}
    try:
        store.copy(source, to)
    except FileExistsError as taken:
        return 409, {"error": str(taken)}
    except FileNotFoundError:
        return 404, {"error": f"no drawing '{source}'"}
    # As a drawing's save does: the copy is documents of the store that moved.
    backup.saved()
    return 200, {"copied": to}


def _delete_railroad(store: AssetStore, backup: Backup, name: str) -> Response:
    """Railroad `name` deleted, every document and scenario of it (#1073).

    **The loaded railroad is refused**, a 409: the binding is running on it,
    and the person loads another first. **Backed up first** where the store
    is a repository, so the railroad as it last stood is in a commit and a
    restore brings it back; a backup that fails is a 409 in git's words and
    nothing is deleted, while one with nothing to commit goes ahead. A store
    that is no repository has no backup to make, and deletes all the same.
    """
    if name == store.loaded():
        return 409, {"error": f"'{name}' is loaded; load another railroad first"}
    if name not in store.list():
        return 404, {"error": f"no railroad '{name}'"}
    if backup.repository():
        said = backup.back_up()
        if not said.ok:
            return 409, {"error": said.words}
    store.delete_railroad(name)
    # As a copy does: the railroad gone is documents of the store that moved,
    # and its removal is the next backup's.
    backup.saved()
    return 200, {"deleted": name}


def _put_loaded(store: AssetStore, backup: Backup, body: Any) -> Response:
    """Which railroad is loaded, recorded for the binding to start on
    (ADR-0072 decision 5).

    A name and nothing more is checked: whether there is a drawing under it
    is the binding's to know, as a script's railroad is not checked either.
    """
    railroad = (
        cast(dict[str, Any], body).get("railroad") if isinstance(body, dict) else None
    )
    if not isinstance(railroad, str) or not railroad:
        return 400, {"error": "the record takes {'railroad': '<name>'}"}
    store.put_loaded(railroad)
    # A load moves the store as a save does, so it is backed up and taken
    # over with the rest of it.
    backup.saved()
    return 200, {"loaded": railroad}


def _refused(constant: str) -> NoReturn:
    """`NaN`, `Infinity` and `-Infinity` in a request body, refused.

    `json.loads` reads those three bare tokens as floats, and nothing else
    reading this contract has a word for them: they are not JSON, a browser
    will not write one, and the store would have filed `.nan`/`.inf` into a
    YAML file that the next `GET` then refuses (`_check_values`, #649). So a
    body holding one is a body that is not JSON, and the route answers what a
    missing body is worth rather than writing something no reader can read
    back.

    A number that overflows a double is the same value spelled as a numeric
    literal, and `_number` refuses it here for the same reason (#654).
    """
    raise ValueError(f"a document cannot hold {constant}")


def _number(literal: str) -> float:
    """A number in a request body, refused where it is no finite number.

    `parse_constant` sees the three bare tokens and nothing else, so `1e400`
    came past it into `float()` and became `inf`: the face answered 200, the
    store wrote `.inf`, and from then on both the model and the whole
    catalogue were refused on the way out (#654). What is wrong with it is the
    value and not how it was written, so the overflow is refused where the
    token is — and `1e300`, which is a number a double holds, is a number a
    document holds.
    """
    value = float(literal)
    if not isfinite(value):
        _refused(literal)
    return value


def _put_model(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    """One model, created or replaced.

    The name in the path is what the document is filed under and what every
    car refers to it by, so a document naming another model is refused rather
    than filed under this one — the disagreement `_put` catches for a drawing,
    caught here by the validator and in the words it puts it in.
    """
    if not isinstance(body, dict):
        return 400, {"error": "a model document is required"}
    store.put_model(cast(dict[str, Any], body), name)
    # As a drawing's save does, and for the same reason: a model written is a
    # document of the store that has moved (#392).
    backup.saved()
    return 200, {"saved": name}


def _delete_model(store: AssetStore, backup: Backup, name: str) -> Response:
    """One model deleted with its photo, where no roster in the store uses it.

    A model a car or a train still names is the store's refusal, a 400 naming
    every railroad and place that does (`AssetStore.delete_model`), and
    nothing is deleted (#976).
    """
    try:
        store.delete_model(name)
    except FileNotFoundError:
        return 404, {"error": f"no model '{name}'"}
    # As a model's save does: a model gone is a document of the store that
    # has moved.
    backup.saved()
    return 200, {"deleted": name}


def _photo(store: AssetStore, name: str) -> Response:
    """One model's photo, as the bytes it is.

    The payload carries them under `jpeg` rather than being them, because
    `handle` answers a mapping on every route — a `Picture`, which is this
    route saying the reply is a picture: what reaches the wire is those bytes
    alone, under `image/jpeg` (`media_type`, `_respond`).

    A model with no photo is a 404 — nothing on the document says whether
    there is one, the picture existing when the file does, so this is how a
    screen learns there is none to draw.
    """
    try:
        return 200, Picture(store.photo(name))
    except FileNotFoundError:
        return 404, {"error": f"no photo for model '{name}'"}


def _put_photo(store: AssetStore, backup: Backup, name: str, body: Any) -> Response:
    """One model's photo, created or replaced.

    The body is the JPEG rather than a document carrying it, so what arrives
    as something else — a JSON document on this route, or a body this face
    could not read at all — is refused in the same words as bytes that do not
    open as a JPEG: either way nothing here has a picture to keep. Byte for
    byte, the store scaling and cropping nothing.
    """
    if not isinstance(body, bytes):
        return 400, {"error": f"photo '{name}': the body is the JPEG's own bytes"}
    store.put_photo(body, name)
    # As a drawing's save does, and for the same reason: a photo written is a
    # file of the store that has moved (#626).
    backup.saved()
    return 200, {"saved": name}


def _post_measurement(store: AssetStore, addr: str, body: Any) -> Response:
    """One measurement added to the decoder at `addr`, answered with the
    document written (#1476). The backup is not armed: the push timer
    commits what moved."""
    if not isinstance(body, dict):
        return 400, {"error": "a measurement is a document"}
    return 200, store.add_measurement(addr, cast(dict[str, Any], body))


def _put_decoder(store: AssetStore, addr: str, body: Any) -> Response:
    """The whole record of the decoder at `addr` replaced, answered with the
    document written (rails49/.github#116). The backup is not armed: the
    push timer commits what moved."""
    return 200, store.put_decoder(addr, body)


def make_server(
    root: Path,
    port: int = 8765,
    host: str = "127.0.0.1",
    backup: Backup | None = None,
) -> HTTPServer:
    """A server over `root`, not yet listening. One request at a time: there
    is one editor, and the YAML round trip behind `put` is a single shared
    reader. Handing the server back rather than running it is what lets a test
    start and stop one.

    Loopback unless told otherwise: the write face asks nobody who they are,
    so the bind is the whole of the authorization. A deployment is what says
    otherwise — `deploy/compose.yaml` passes `--host 0.0.0.0` so the door can
    dial this over `rails49`, the box's shared network, and the door is where
    the LAN as the trust boundary is drawn (ADR-0042).

    The backup is taken rather than made where the caller has one — `tc49
    serve` holds it so that its watch thread and its own quit commit drive
    the same timers this server's saves arm (#321)."""
    store = AssetStore(root)
    backing = backup if backup is not None else Backup(root)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._answer("GET", None)

        def do_PUT(self) -> None:
            self._answer("PUT", self._body())

        def do_POST(self) -> None:
            self._answer("POST", self._body())

        def do_DELETE(self) -> None:
            self._answer("DELETE", None)

        def do_OPTIONS(self) -> None:
            """A preflight only ever comes from a page on another origin, and
            the answer to those is no (ADR-0055). Refused in the terms that
            make it a refusal to a browser: no `Access-Control-Allow-Origin`
            in the reply, whatever the status says."""
            self._respond(403, {"error": "cross-origin request refused"})

        def _answer(self, method: str, body: Any) -> None:
            if not self._same_origin():
                self._respond(403, {"error": "cross-origin request refused"})
                return
            try:
                status, payload = handle(
                    store,
                    backing,
                    method,
                    self.path,
                    body,
                    self.headers.get("Accept") or "",
                )
                reply = on_the_wire(payload)
            except Exception as failure:  # noqa: BLE001 — a reply beats a reset
                status, reply = 500, on_the_wire({"error": repr(failure)})
            self._send(status, *reply)

        def _same_origin(self) -> bool:
            """Whether this request comes from the page this server is part
            of, which is the only browser it serves (ADR-0055).

            The rule itself is `lib/origin.py`, written once so that this
            face and the proxy middleware in front of the broker's cannot
            drift (ADR-0057, ADR-0059 decision 4).
            """
            return is_own_page(self.headers.get("Origin"), self.headers.get("Host"))

        def _body(self) -> Any:
            """What was sent, read as the route takes it: the bytes
            themselves where a photo is being saved, and a JSON document
            everywhere else (`takes_bytes`). A length this face cannot read is
            a body it cannot find the end of, so nothing is read at all and
            the route answers what a missing body is worth — as does a body
            that is not JSON, which is what a body holding a number that is
            no finite number is, however it was written (`_refused`, #649;
            `_number`, #654)."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
                sent = self.rfile.read(length)
            except ValueError:  # a bad length: there is no body to find
                return None
            if takes_bytes(self.path):
                return sent
            try:
                return json.loads(
                    sent or b"null", parse_constant=_refused, parse_float=_number
                )
            except ValueError:  # a body that is not JSON
                return None

        def _respond(self, status: int, payload: dict[str, Any]) -> None:
            """A refusal this handler makes of its own, sent as `on_the_wire`
            puts it (`media_type`, #635): the origin rule's, which is the one
            reply here that no route produced.

            What a route produced goes out through `_answer`, where the
            serialising sits inside the guard rather than after it (#641)."""
            self._send(status, *on_the_wire(payload))

        def _send(self, status: int, kind: str, encoded: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(encoded)))
            # No `Access-Control-*` at all: the app fetches these routes on
            # its own origin, in development through vite's proxy and on a
            # layout server through the same proxy that serves the page, so
            # nothing this server answers needs a browser's permission to be
            # read (ADR-0055).
            self.end_headers()
            self.wfile.write(encoded)

    return HTTPServer((host, port), Handler)
