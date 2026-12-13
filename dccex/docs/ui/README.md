# The page

The UI for the command station: one page, served under the box's door at
`https://dccex.$BOX_DOMAIN`, and on the UI port at
`http://<hostname>.local:8082`, `http://<address>:8082`,
`http://$BOX_DOMAIN:8082` and `http://dccex.$BOX_DOMAIN:8082`, about the
**station** at the end of the cable and about nothing else.

**The page is here, the monitor is a full client of the mirror, the page says
what the station is doing, it lists what the station could be written with, and
it writes one of them.** `ui/` holds the band, the rail and the work pane, built
and served the way this page says (#3) — which is the tracer bullet, and it is
the installation everything below rests on. The work pane shows one **view** and
the rail picks it (#169): the monitor view, which is the **tile**s and the
**monitor** under them — the station's conversation as it arrives, every line
stamped with the time it arrived, newest at the bottom (#4), and a box at the
foot that types a whole `<…>` message back (#6) — the **release**s, the
railroad's **script**, or the **journal**. The band carries the **link** and the
power button and the tiles carry the particulars — all of them made of what
the station said and kept live by the page's own polling, except the power,
which is a row `layout` reports on the bus (#7, #168, #205). The releases are
listed newest first with the one on the station marked (#8), and choosing one
writes it onto the station — which is the last thing here that needed a
terminal (#9). The script is the translator's commands for this railroad's
station, edited in an editor and applied to `control`'s store through the face
(#185). The journal is what the station said about power while nobody was
watching, read afterwards with the counts beside it (#266, ADR-0022). What it
says was decided in rails49/dccex#1 and the tickets under that spec are each a
part of it, as [the cutover page](../cutover.md) was written ahead of its
evening. What is already here besides is the other end: the **mirror**'s
**face**, which is one of the two things the page talks to
([the mirror's page](../dccex_usb/README.md)).

## What it talks to

Two counterparties: `dccex-usb`'s face, and the bus. Both on the page's own
origin, behind the same door
([ADR-0004](../adr/0004-the-face-reaches-a-browser-through-the-door-and-never-the-lan.md),
[ADR-0008](../adr/0008-the-page-talks-to-the-face-and-reads-the-build-off-the-banner.md),
[ADR-0017](../adr/0017-the-band-asks-layout-for-power.md)).

```
https://dccex.$BOX_DOMAIN/                     this page
https://dccex.$BOX_DOMAIN/dccex-usb/releases   what the configured source carries
https://dccex.$BOX_DOMAIN/dccex-usb/flash      write one of them onto the station,
                                               and read how far that has got
https://dccex.$BOX_DOMAIN/dccex-usb/clients    how many are on the mirror's port
https://dccex.$BOX_DOMAIN/dccex-usb/scripts/<railroad>
                                               one railroad's script, read and
                                               applied
https://dccex.$BOX_DOMAIN/dccex-usb/journal    the journal, served
https://dccex.$BOX_DOMAIN/dccex-usb/log        the translator's log, from a byte on
wss://dccex.$BOX_DOMAIN/dccex-usb/stream       the station's conversation, both ways
wss://dccex.$BOX_DOMAIN/mqtt                   `control`'s broker: the railroad's
                                               power, read and asked for
```

On the UI port the same paths are at `http://<hostname>.local:8082`,
`http://<address>:8082`, `http://$BOX_DOMAIN:8082` and
`http://dccex.$BOX_DOMAIN:8082`, with `ws://` for the two streams. A box with no
certificate has the UI port alone (installation#53).

Not the store directly. The organisation's ADR-0002 permits all three and this
page uses two of them. The face is the one its subject wants, because that
subject is a command station rather than a railroad — which is what makes it
the same page on a box with a station and no layout as on the layout box, with
no branch between them. Every reading about the station is made of what the
station said on the **stream**.
How many **client**s are on the mirror's port was the one that was not, and the
page no longer draws it, so what it asks the face for is the releases, a flash
and how far that flash has got rather than a reading of the station's (#111,
#172). The count is still the app's own business about itself and the face still
answers it at the address above.

**The journal is the one thing it asks for that is not about the mirror.** It
is the **translator**'s record of what the station said about power, kept on a
volume both apps mount, and the mirror's face serves the file as it stands
(ADR-0022 d.4, #264): the translator has
no face, and a page may talk to its own app's face and no other, which is the
organisation's ADR-0002. The page asks for it when a reader opens the journal
view and when they press its reload, and never on a schedule.

**The bus carries two rows up and one down** (ADR-0017, ADR-0026, org
ADR-0014, #205, #208, #239). The band asks `layout` for power rather than
typing `<1>` or `<0>` at the station, because `layout` drains the railroad and
zeroes every locomotive's speed before a cut (control ADR-0078), and the
translator runs the **script**'s power handler — none of which a message
through the face reaches.
So the page publishes `tc49/layout/power_wanted` and subscribes to
`tc49/layout/state/power`. It subscribes to `tc49/layout/state/railroad` as
well, which is the railroad the band names and the row the **translator**
loads a **script** off, and to nothing else: what a railroad is *doing* is
`control`'s UI next door. The broker is `/mqtt` on this page's own origin,
which the box's door routes to `control`'s service and refuses from any other
origin (`compose.box.yaml`, `compose.https.yaml`); the page names no host and
no port, as it names
none for the face. The STOP is on the same row the power button writes and
asks for `off` (ADR-0026 d.2). On a box
with no `control` beside it neither row arrives: both presses are disabled and
the band names no railroad, which is the same page with its controls turned off
rather than a second page.

**The one document it edits goes through the face too, and for a reason of the
door's rather than of the rule's** (#185,
[ADR-0015](../adr/0015-the-script-is-a-railroads-document-in-the-store.md)
d.5). A railroad's **script** is a document in `control`'s store, and the store
is on the box's own network with no router of its own: this page is served over
the door's certificate and cannot fetch a service the door does not route. So
the face reads the script and applies one server-side, and the page asks the
one address above like everything else it asks. Which railroad it names is the
one the bus says `control` has loaded, which the band names too: the page asks
for no list, because the view edits the loaded railroad and no other (#238).
Nothing about the store is on this page — no host, no port and no route of the
store's (`ui/src/face.ts`).

It calls no third-party service. The releases are read by the app from its
configured source and handed on; the browser never reaches the release API, and
no module of the page names one — not a host, not a repository and not a query
([the mirror's page](../dccex_usb/README.md#the-face),
`tests/ui/test_releases.py`). Neither do the face's own sentences: a flash
turned down because the source could not be read says so without spelling it,
so the source does not arrive in the words the page shows either
(`tests/dccex_usb/test_firmware.py`, #94).

## What is on it

The **band** across the top, the rail down the side, and the work pane between
them. The band and the rail are `@rails49/look`'s elements and do not vary
between rails49 UIs (ADR-0023). What this page puts in them is
`ui/src/ui/chrome.ts`.
The band is the same over every view; the rail is what picks the view, and the
work pane is what changes.

### The band

The mark and the UI name `dccex` on the left, both look's (org ADR-0019); on
the right the railroad `control` has loaded, the **link**, and the two presses
(#168, ADR-0017, ADR-0026, #239). The **build** is not on the band; the
releases view shows it (#316, ADR-0027).

**The band names the railroad `control` has loaded** (org ADR-0014, #239). It
is the `name` off `tc49/layout/state/railroad` — the row the **translator**
loads a **script** off — and `no railroad loaded` where that name is empty,
which is an ordinary state of a box that has chosen none (control #727). The
slot is blank while no railroad row has arrived since the connection came up —
a page with no broker, and the gap after a reconnect — because `control` may
have a railroad loaded the whole time, and the sentence there would be a state
nobody reported (#246). A reading and not a control: nothing on this page loads
a railroad, so it presses nothing and the two presses stay the only controls on
the chrome.

The row's `built` is `false` for a railroad whose drawing is invalid (control
ADR-0085 d.4). The band then shows the name followed by `not built` in a muted
style. An absent `built`, or one that is not a boolean, reads as built. The
presses and the script view are the same either way
([ADR-0028](../adr/0028-a-railroad-that-is-not-built-still-runs-its-script.md)).

It does not go with the link. The name is `layout` talking, so a station that
has stopped answering is still a railroad `control` has loaded; what takes it
away is the bus going.

The link is a `look-dot`, green and alone while the station is answering and
red with `dcc-ex offline` beside it while it is not. **The link says so when
the station stops answering**, rather than leaving the page looking idle,
which is the difference between a dead station and a quiet one and the reason
any of this exists. 

**The band asks `layout` for power** (ADR-0017, superseding ADR-0011 d.1, d.2
and d.4). The button used to send `<0>` or `<1>` through the face, which
skipped `layout` and the **translator**: `layout` is what drains the railroad
and zeroes every locomotive's speed before a cut (control ADR-0078), and the
translator is what runs the **script**'s power handler. So track power is
`look-power`, a reading and a control at once, and both of them are
`layout`'s — its `state` is `tc49/layout/state/power`, and a press publishes
`tc49/layout/power_wanted`. The page asks for what `control`'s band asks for
(ADR-0026, `control` ADR-0078). look's toggle fires `off` while it reads `on`,
and the page asks for `draining`; it fires `on` otherwise, and the page asks
for `on`, which also ends a drain. The stop sign right of it fires `stopped`,
and the page asks for `off`, which `layout` applies at once. `asked()` in
`readings.js` is the map. Nothing on this page asks for `stopped`.

`state/power` reads as `on` or `draining` where it says so, and as `off`
otherwise. `on` is green, `draining` pulses green and `off` is dimmed; the
colours are look's (ADR-0023). An ask that `layout` drops shows nothing: no
state row follows it, so the toggle stays as it was (ADR-0017 d.4).

Both presses are held while the bus is unreachable or no state row has arrived,
with the one tooltip `Waiting for the station` (ADR-0026 d.4). A silent station
holds neither. On look's element that is `reason`. The page asks for no
confirmation: the guard is `layout` and then the operator (ADR-0006).

These are the only controls on the chrome and the only power controls on the
page: the per-track readings in the monitor view show state and press nothing
(ADR-0011 d.3). The flash sequence cuts power as its own step, at the station,
and asks the operator first.

How the band fits a narrow screen is look's. It no longer drops the railroad
and the link's words below 560px and 400px (#208, ADR-0023).
`tests/ui/test_page_at_a_phones_width.py` loads the built page at 320px, 375px
and a desktop width and reads back the dot, the toggle and STOP on the screen.

### The rail

One `look-view` per **view**: Monitor `terminal`, Releases `lightning-charge`,
Script `file-earmark-code` and Journal `journal-text`, each a Bootstrap glyph
with its word under it (#169, #185, #266, ADR-0023). Choosing one is what a
person changes the work pane with. Which one is showing is marked by look, and
on a short window the rail lies along the top of the work pane, and is still
the rail.

**The view is kept in the page's hash** — `#monitor`, `#releases`, `#script`
and `#journal`, and a hash that names none of them is the monitor, which is
what a page opens on. So a
view can be linked to, a reload comes back where it was, and the back button
steps through the views rather than off the page. The rail's press writes the
hash and the page reads it: one direction each, and no second answer to which
view is showing (`ui/src/view.ts`).

A flash is not a button here: it is a gesture about one **release** and is
pressed on that release's row, where the tag it names is (#9).

### The tiles

One track's readings, at the top of the monitor view: one **tile** per track
the station names, in letter order (#7, #170).

| On a tile | What it reads |
| --- | --- |
| the track's letter | A, B, C… |
| a power symbol | green where the track has power, red where it has not, grey where the station has said nothing about it |
| mode | what the track is set to: MAIN, PROG, DC…, or PROG+MAIN for a PROG track joined to MAIN |
| current | the current it draws, in mA |
| max current | the most it may draw, in mA, after `max`: `max 1233 mA` |

The letter heads the tile, and the symbol and the three words are centred under
it. The power is the symbol's label as well — `track A power is on` —
because a reader who cannot see the colour is owed the same reading, which is
how the **link** is drawn on the band (#168). `<=>` lists every track the
firmware is built with, so a track set to `NONE` has a tile too. One the station
has given a current for and not yet a mode has a tile with a blank mode.

A PROG track joined to MAIN (`<1 JOIN>`) reads `PROG+MAIN`. The station
reports it as `<= B MAIN>` and ends its power summary with `<p1 JOIN>`. The
tile that reads it is the last track that reported `PROG`, while the last
summary was JOIN and the track's own mode is MAIN. `<p1 MAIN>`, `<p1 PROG>` or
`<p0>` ends the join.
A page opened while the station is already joined has seen no track report
PROG, so every tile reads `MAIN` until one does (#405).

The current is the station's own measure (`<JI>` → `<jI 120 2 0 0>`, A first),
asked four times a second and shown as the mean of the last eight readings. The
station reports one instantaneous ADC sample per track, and with a loco running
those scatter between under 20 and over 100 mA; their mean over two seconds is
the current. The limit is `<JG>` → `<jG 1233 1233 250 250>`, asked once as the
link comes up: it is compiled into the **build** and does not move while the
station is running. A reading the station has not given reads blank, not `0 mA`.

The tiles press nothing (ADR-0011 d.3). The **band**'s power button is the one
control on the page that asks for the railroad's power, and it asks `layout`
(ADR-0026 d.2).

The whole row goes when the link goes down, which is correct rather than a gap:
a tile is one track and a station that is not talking is not saying it has any
(ADR-0008 d.3). The row keeps its height while it is empty, so the monitor does
not move under the reader's thumb at the moment the station goes away. The
**link** is the band's and is not a tile: the band carries it at every width,
and a tile repeating it would be a second answer to a reading the chrome
already gives. The **build** is the releases view's (ADR-0027).

On a narrow window the tiles wrap onto more rows rather than running off the
side, and each may shrink below the share it asks for.

The page no longer shows how many **client**s are on the mirror's port. The
face still answers that at `/dccex-usb/clients`.

### The releases

Every **release** the **mirror** is configured to read, newest first, each
with its title on a line under the tag (left off where the title is the tag),
its publication date and whether it carries a flashable asset — one with
a digest to check it against, which is what the face answers `flashable` for
(#8, #81). The list is two columns: the tag line and the title on the left,
and each flashable release's *flash* button on the right, one under the
next. A release with nothing to write has no button and says so on its tag
line. The one whose **tag** matches the build on the station now is
marked as such, so being up to date is something to see rather than to work
out. The list is the releases view, and it is open: a reader who pressed
*releases* on the rail has asked for them. It stays a row that opens and
shuts — a long list on a phone is why — and it was collapsed until it had a
view of its own, where a list that grew pushed the conversation down the
screen (#169).

The pane stays in the document while the monitor view is showing, hidden. It
is the one that does: which step a flash is on and what became of it are this
pane's, and the minute a write takes is exactly when an operator goes to the
monitor to watch the station drop and come back. A pane built again on the way
back would have forgotten a write that is still running, and would offer the
press that starts a second one (#169).

**The app fetches and the browser does not.** A UI talks to the bus, the store
and its own app's face and nothing else (the organisation's ADR-0002), so the
list is read by `dccex-usb` from its configured source and handed to the page,
which asks its own face for it on its own origin. **Where releases are read
from is that app's configuration and cannot be set from here**: the LAN carries
no authentication on purpose, and a payload naming a repository would let
anyone on the wifi choose what the command station is offered to run (control
ADR-0042). No module of the page names a host, a repository or a query, and
`tests/ui/test_releases.py` holds that shut. The sentences the face answers
with name none either — this page shows a refusal word for word (#66), so one
that spelled the source would be the URL on the page by another road; what a
turned-down flash says is which thing went wrong and which **tag** it was, and
where releases are read from is left on the box's log
(`tests/dccex_usb/test_firmware.py`, #94).

It is asked for once, when the page opens, and not on the poll. What the
station is doing changes under the eye and that is what the five-second `<s>`
is for; what the source carries changes when somebody publishes, and a page
that asked the release API through the face every five seconds would spend
somebody else's rate limit on an answer that is the same all evening. What does
change — which release is on the station — arrives on the banner and is read
off the **build**.

Three things about the list are the page's own and are decided here:

- **newest first is the page's ordering.** The face passes the source's list on
  as it came, because which one is newest is a question about the dates; the
  stamps are compared whole, so two releases published in one afternoon keep
  the order they were published in, and a release the source stamped nothing on
  goes under the ones that can be ordered and is drawn with no date;
- **the date is the day and not the moment.** A stamp is UTC and a reader is at
  the layout, so an hour drawn here would be an hour in a zone nobody asked
  about; it is `2025-09-14` rather than a month's name because this page is read
  in more than one country;
- **nothing is marked while the station is quiet.** The build goes with the
  **link** (ADR-0008 d.3), so a page that held one over would be claiming to
  know what is on a board it cannot see. A build the source does not carry marks
  nothing either: that is a station running something nobody published here,
  which is a true thing to show and not an error.

A release there is nothing to write from says so — *nothing here to write and
check* — and is listed all the same: a release exists whether or not anything
can be written from it, and a row that looked like the others would send an
operator to a tag the mirror would refuse. The row does not say which of the
two it is, because the face does not: `flashable` is false for a release
published with no firmware on it and for one whose firmware the source reports
no digest for (#81), and one sentence that holds for both is what the page can
say truthfully about either (#109). Whoever asks for the tag to be written
anyway is told which by the mirror's refusal (`firmware.py`).

A face that could not be asked says the releases could not be read, which is a
different sentence from a source that has published nothing — nothing said is
not nothing published (ADR-0009 d.2). An answer that carries entries and names
no release among them is the first of those and not the second: it is a
document the page could not read rather than a source with nothing on it, and
the app draws the same line on the same document at the other end of the wire
(`face.ts`, `face.py`, #95).

Choosing one flashes it, and the page sequences that itself (#9).

1. Say plainly what is about to happen — the station resets, the rails drop,
   every throttle loses it, it takes a minute or two — and get a yes.
2. Send the emergency stop.
3. Cut track power.
4. Ask the face to write the tag.
5. Show which step is running, so a minute of silence is not a hang.

**The order is the whole of it.** The stop goes first because a locomotive
coasting on dead rails is what is left if the power is cut under it, and the
write goes last because it is the step the station does not come back from for a
minute or two. A step that did not leave the page stops the sequence where it
is: the stream is the only way anything reaches the station from here, so a stop
that did not go is a railroad nobody stopped, and nothing is written after one.
What the operator is told names the step that did not go and is right about the
one before it: a stop that did not go leaves the railroad untouched, and a cut
that did not go leaves the locomotives stopped and the power still on, which is
a railroad nobody should walk up to thinking it is dead (#93).

The control is on the release's own row and only on the releases that carry a
firmware with a digest to check the write against (#81, #109) — a tag the
mirror would refuse is not a thing to offer. The warning opens under it and the
yes is a press of its own beside a cancel, because a sequence the operator
declines is a flash that was not asked for rather than one that was refused. The
step is drawn under the row rather than inside it, since the row can be shut
while the station is away. And while a sequence is running there is nothing to
press: a second flash is a second station reset.

What goes down the cable, in what order, and what is said at each step is
`ui/src/flash.js`'s — a module with no socket, no face and no DOM of its own,
so the whole of it runs under a bare node (`tests/ui/test_flash.py`). The
drawing is `ui/src/ui/dccex-releases.ts`'s, and what it flashes with is handed
down from the page: the same `send` an operator's typing goes up, so the stop
and the cut are marked as the page's in the monitor, and the face's own `flash`.

**Nothing behind the page guards this.** The mirror checks the tag, the
release, the digest, the device and whether it is already writing, and it
checks nothing about a railroad, because on a box with a command station and no
layout there is no dispatcher to ask
([ADR-0006](../adr/0006-the-operator-is-the-only-guard-on-a-flash.md)). The
sequence above is where the care lives and the operator is the guard.

**A flash that cannot start says why.** The face answers a refusal with a status
and a sentence — a tag with no release, a source that could not be asked about
it at all or answered with something that is not a release, a release with no
asset or no digest, a digest that did not match, a station that is not there, a
flash already in flight — so a bad tag never looks like a slow one, and a
source that is away never looks like a bad tag: what the operator is told is
that the release source could not be read, and not to go and retype a tag that
is perfectly good (#46). A second flash asked for while one is running is
refused and not queued.

**How far the write has got is asked for and drawn as one bar** (#172,
[ADR-0012](../adr/0012-a-flash-says-how-far-it-has-got.md)). The mirror reads
esptool's output as it runs and answers the stage and, while esptool writes, the
percentage; the page asks twice a second while there is a flash to follow and
once on load, and draws a bar with the stage beside it in the mirror's own
words — *fetching*, *checking*, *writing NN %*, *verifying*. The bar is empty
before the writing, fills with esptool's percentage while it writes, and is
full for the verify (ADR-0012 d.5, #201).

The answer is about the mirror and not about who pressed, so a page opened or
reloaded in the middle of a write shows that write, and offers no press while it
runs — a second flash is what the mirror refuses anyway. An idle page asks
once, on load, and then nothing: a question with one answer asked four times a
minute by every tab left open on the box is not a poll worth spending (this
repository's ADR-0010). One ask is out at a time, because two could be answered
in either order and the older answer landing last would walk the bar backwards
— the defect the count of clients had (#88, #111).

**A flash that started is not replied to; it is observed.** The stream drops as
the device goes, the tiles go, and when the station comes back its banner
says which build it is running. That is how the page learns the write landed,
and nothing has to be reloaded. So the answer to the POST is not the end of it:
the page says it is waiting for the station until the **build** arrives, and
then says whether it is the **tag** that was written. A build that is something
else is a failure however the mirror answered — what is on the station is read
off the station (ADR-0006 d.3, ADR-0012 d.4).

### The script

The railroad's **script**, in an editor on a view of its own (#185, ADR-0015
d.5). A script is a railroad's Python document in `control`'s store, one per
railroad, holding the **handler**s the **translator** runs for this station —
which mode a track is set to, what current it may draw, what a turnout throwing
does to a track or a signal
([ADR-0013](../adr/0013-a-railroads-own-station-commands-are-a-script-in-the-translator.md)).
It is the one thing on this page that is about a railroad, and it is here
because the app that serves the page's face is the app that can reach the store
from the box's own network.

**The railroad is the one `control` has loaded**, named in the band and not
again in this view (#238, org ADR-0014, ADR-0015 d.5 as amended). The page
reads it off `tc49/layout/state/railroad` for the band and hands the same name
to this view, so which script is open is a reading and not a choice: there is
no list, and a script nothing is running cannot be edited here. Where no
railroad is loaded there is no editor and no Apply.

The loaded railroad's script opens in a CodeMirror 6 editor
([ADR-0019](../adr/0019-the-script-is-edited-in-codemirror.md)): monospace and
numbered, because the indentation is the structure of a Python document and a
compile error comes back naming a line, with the Python coloured in the
theme's own tokens. Tab and Shift-Tab indent and dedent the lines the
selection covers, Enter indents and indents one more after a `:`, Backspace in
leading spaces takes one indent, and Ctrl-/ comments. Undo and redo cover all
of it. Nothing closes a bracket or a quote and there is no search, and nothing
is loaded on demand — the editor is in the main bundle, so there is no view
that opens on a loading state. **A railroad the store has no script for opens
on the translator's sample, commented out** — the shape a script has, in front
of somebody writing their first one, and applying it unchanged is a railroad
whose script does nothing rather than one running values a page suggested
(`ui/src/script.ts`, `src/dccex/sample.py`). A script that could not be read
opens no editor at all: offering the sample for a document the page never saw
would be inviting somebody to overwrite it.

**Edits stay in the page until Apply.** Nothing is sent as it is typed —
applying a script stands the railroad down, so there is no version of this that
saves while somebody thinks. What that costs is edits that can be lost, so
closing the page with unapplied edits in the editor asks first, and so does
`control` loading another railroad under them: the text stays where it is with
Apply dead, the view says the railroad is no longer loaded, and the one control
is `discard them`. Nothing is written to either railroad. Both questions name
what is at stake; the browser's own words on a close are the browser's.

**Apply says what it does before it does it.** The translator exits on a text
that differs from the one it is running, which cuts track power and stands the
railroad down, and the script takes effect from the next ON (ADR-0015 d.3).
Nothing behind the page guards that — the face compiles and the store stores
— so the operator is told and asked a second time, exactly as they are for a
flash ([ADR-0006](../adr/0006-the-operator-is-the-only-guard-on-a-flash.md)
d.2).

The second press sends the text to the face, which compiles it and puts it to
the store. **A text that does not compile is refused with the line and the
message, and the page shows what the mirror said**: there is no Python in a
browser, and a second opinion here about what compiles is the disagreement that
would put a text in the store the translator cannot load. What the page says of
its own is one sentence, and only where there was no answer to read ([control
ADR-0050](https://github.com/rails49/rails49/blob/main/control/docs/adr/0050-broken-hardware-is-reported-never-worked-around.md)).
The editor marks the refused line until the next edit
([ADR-0019](../adr/0019-the-script-is-edited-in-codemirror.md)).

**The view is split into the editor and the translator's log** (#365, #416).
The **log** is what the translator writes to stdout and stderr, which the
mirror's face serves at `/log`
([the mirror's page](../dccex_usb/README.md#the-log)). A divider between the
two can be dragged. It is look's `look-gap`: grey at rest, and look's hover
colour under the pointer and during a drag. Wider than 1100 px the log is to
the right of the editor; narrower, it is below. Dragged to the log's edge the
divider hides the log, and dragged back it shows it. The browser remembers
where the divider is (`localStorage`); a browser that refuses the store opens
it at its default. The editor and the log have no frame and reach the view's
edges, and each scrolls on its own. The log has no heading
(`ui/src/ui/dccex-divider.ts`, `ui/src/ui/dccex-log.ts`).

**The log is read about once a second while the view is showing**, from the
byte the page has read up to (`Range: bytes=N-`), and new lines are added at
the bottom. A `416` is a file the translator trimmed, and the page reads it
whole again. Asking stops while another view is showing and while the log is
hidden. The log follows the bottom unless the reader has scrolled up, and
follows again once they scroll back down. A mirror started without `--log`
answers with a sentence, and the log shows it as it came (`ui/src/log.ts`).

**Whether the translator loaded it is said in the log.** A load error is a row
in `control`'s UI and a line in the translator's log beside the editor, which
is where a railroad's own state is said (ADR-0015, consequences). Deleting a
script is not on this page: this face has no verb for one, as it has none for
a document of any other kind.

### The journal

The **journal** on a view of its own: the record the **translator** keeps of
what the station said about power, read afterwards
([ADR-0022](../adr/0022-the-journal-is-what-the-station-said.md), #266). It is
the one view about something that happened rather than about what is
happening, and it is the only one that is not made of the **stream**: the file
is the translator's and the page reads it through the mirror's **face** (d.4,
#264).

**It is fetched when the view opens and when the reload is pressed, and never
on a schedule.** A record read afterwards does not move under the eye, and a
view polling for a file that grows all evening would be asking the box for a
megabyte a minute to redraw the same rows (this repository's ADR-0010). The
pane is taken out of
the document while another view is showing, so coming back to the journal is
what asks for it again.

**The period is the reader's**: the last day, the last 7 days, the whole file,
one **build** the journal carries, or one day it has a line on — the builds
and the days come off the file, newest first, and are offered in the same
chooser as the three spans, because they are the same answer to which lines
are read. The two spans are counted back from when the face answered rather
than from the draw, so nothing drops out of the list while somebody is reading
it. A day is spelt `2026-10-28` and runs from midnight to midnight on the
reader's clock, as the list's stamps do, so it is 23 or 25 hours long on the
day summer time starts or ends (#370).

**The statistics are at the top**: one row per district the file names, with its
**incident**s by kind, how many times the station cut it, how long for, the
highest mA it printed about it, the flips nothing came of, how long it was
powered and its incidents per hour powered — and one row for the station,
which is the link losses and the restarts, because those are about no district.
Every count is a number and a reading nobody took is blank: a district that was
never powered has no rate, and one the station printed no current about has no
peak (ADR-0009 d.2). The table scrolls sideways inside itself on a narrow screen
and never takes the page with it.

**The incidents are below it, newest first.** A row says when it happened,
which district, which kind, how many times the station cut it, the highest mA
and how long it was cut for, and it opens on the journal lines it is made of —
the station's own words, verbatim, so nobody has to read the file to see what
the reading was made of (d.2, d.3). Which lines those are is the reading's own
and not a window read off the row: the flip a short outlived comes before the
line the incident opened at, and the flips a burst took come before the one
that said so. A toggle brings in the lines no incident took — a flip that
cleared, a programming track's alert on an acknowledgement, the power going on
and off — each as a row of its own with the station's words on it and nothing
counted.

**The file's size and a download are on the controls.** The size is the
length of the bytes the face served, and the download is a link to
`/dccex-usb/journal` with `download` on it, so what somebody keeps is the file
rather than something this page rendered. Nothing on the page clears the
journal: the translator keeps it to a size (d.4 as amended).

**A journal with nothing in it and a journal nobody could read are different
sentences.** The first is a railroad that has said nothing about power, which
is an ordinary state of a box that has just come up; the second is a page that
has not been told. Neither draws a table: a row of zeros for a file nobody
read would be a count nobody made (ADR-0009 d.2).

The reading is `ui/src/journal.js`'s and what is drawn of it is
`ui/src/incidents.js`'s — both pure, both run rather than read
(`tests/ui/test_journal.py`, `tests/ui/test_incidents.py`) — and the view is
four small components: the controls, the table, the list, and the pane that
holds the period and asks the face (`ui/src/ui/dccex-journal.ts`).

### The stream

The station's conversation, below the tiles on the monitor view, with a box to
type into at the foot.

- Every line is stamped with the time it arrived.
- A line the **decoder** knows carries a **gloss** — one plain sentence beside
  it. A line it does not know is shown raw with no gloss, because a guess
  standing where a reading goes is an observation nobody made
  ([ADR-0009](../adr/0009-the-decoder-is-a-pure-function-and-an-unknown-line-gets-no-gloss.md)).
- The lines this page sent are marked differently from the lines the station
  said, so an operator can tell their own traffic from the railroad's. They
  carry no gloss.
- It follows the newest line while the view is at the bottom and stays put once
  it has been scrolled up, so reading back does not fight the stream —
  including across a trim, where the lines it is measured from are the ones that
  go. It can be paused, and it can be cleared, from two icons above the lines.

**Alerts a track cleared are one row** (#358). Each ack pulse on PROG crosses
the track's limit for 20-25 ms and the station says three lines about it, so a
CV read is 27 lines in about a second:

```
<* TRACK B ALERT  278mA *>
<* TRACK B CURRENT (100msec ignore) 396mA *>
<* TRACK B NORMAL (after 20msec/25msec) 17mA *>
```

- A cleared alert is an `ALERT` for a track, then that track's `NORMAL`, with
  no `POWER OVERLOAD`, `FAST OVERLOAD` or `FAULT` for it in between. The
  track's `CURRENT` lines in between belong to it.
- Cleared alerts on one track with no other station line between them are one
  row, stamped with its first line: `track B: 9 alerts cleared, peak 396 mA`.
  The peak is the highest mA on any of their lines.
- Clicking the row shows the lines it holds, each stamped as any line is.
  Clicking again folds them.
- An alert that has not cleared is shown line by line, and its lines fold once
  `NORMAL` arrives. An alert that ends in an overload or a fault is never
  folded, and nor is one with another station line among its lines.
- Lines this page sent, page notes, and the status lines the monitor leaves
  out do not break a run. Sent lines and notes stay rows of their own, after
  the folded row.

Which lines fold is `folded` in `ui/src/monitor.js`, run under node by
`tests/ui/test_monitor.py`. The journal keeps every line (ADR-0022 d.2).

**A loco's speed changes are one row** (#359). The station says `<l cab slot
speed functions>` after every speed change, so a throttle ramping a loco is
one line per step.

- A cab's `<l>` line starts a run and is shown as any line is.
- A following `<l>` for the same cab with the same slot, direction bit and
  functions joins the run. The run is one row that updates in place, stamped
  with its first line: `loco 3 forward: step 9 → 53 (23 lines)`. Stop and
  emergency stop read as the gloss says them.
- A change of direction, functions or slot starts a new run for the cab.
- `<l>` lines for other cabs do not end a run, so two locos ramping at once
  are two rows. Any other station line ends every run, as does an `<l>` with
  no slot.
- Lines this page sent, page notes, and the status lines the monitor leaves
  out do not end a run.
- Clicking the row shows the lines it holds, as the alert row does.

Which lines fold is `folded` in `ui/src/monitor.js`. What a `<l>` says about
a loco's speed is `speed` in `ui/src/decoder.js`.

**The box takes a list of commands** (#357). A list of CV writes can be pasted
and sent in one go:

```
<W 32 0> <W 263 128> <W 271 128> <W 279 128> <W 287 128>
```

The station handles one PROG command at a time: while a `<W>`, `<V>`, `<B>`,
`<R>` or `<r>` waits for its ack it answers any other one of these with `<X>`.
So the page paces the list.

- Text that starts with `<`, ends with `>` and has `>` then optional spaces then
  `<` inside is a list. Anything else is one message, as before. Text with no
  brackets is never split, and an empty `<>` in a list is dropped.
- The messages go up in order, each shown as its own `»` line. After a PROG
  command the next waits for the station's next `<r…>`, `<v …>`, `<w …>` or
  `<X>`. Any other command is followed right away. If no reply comes within
  10 s, a page note says so and the next goes.
- The page sends nothing more from the list if a reply ends in `-1`, a reply is
  `<X>`, or the stream closes. A page note says how many commands were not sent
  and why.
- What is sent from the box while a list runs waits behind it and follows the
  same rule. Pause and clear change only the view.
- ↑ recalls the whole typed text as one entry.

What goes next and when a list stops is `ui/src/paced.js`, a pure function run
under node by `tests/ui/test_paced.py`. The page holds the state and the 10 s
wait. The flash's own `<!>` and `<0>` do not wait behind a list.

**What is built of it is the reading** (#4). The page opens the stream on its
own origin — the page's own address with the scheme swapped, under the prefix
the door strips (ADR-0004 d.2, d.3) — cuts what arrives at the newlines the
station writes, and shows each line stamped with the time it arrived. Four
things about that are the page's own and are decided here rather than in an
ADR, because none of them is about anything but how much of a conversation a
browser can hold:

- the bytes are read one byte to one character and never as UTF-8: a serial
  line promises no UTF-8, which is why they ride as binary frames at all, and a
  replacement character drawn on the page is a byte the page threw away
  (ADR-0007 d.5);
- a line the stream was cut off in the middle of is shown as far as it got —
  those bytes arrived, and the newline that would have finished them never
  will;
- the last two thousand lines are kept and the oldest are dropped. A monitor is
  what the station is saying now, and there is no history behind it to scroll
  into: the mirror keeps none (this repository's ADR-0010);
- a status line — the banner, the power on a track or on all of them, the
  display, a track's mode — is shown only when it says something different
  from the last one about the same thing. The measured currents (`<jI …>`) and
  the limits (`<jG …>`) are never shown: the currents move on nearly every
  poll, and the tiles are where both are read. The fast clock's display line,
  `Time hh:mm (r)`, is never shown, whatever its row. Its broadcast,
  `<jC m r>`, is shown the first time after the page opens and then only when
  the rate `r` changes. The answer to a typed `<JC>`, `<jC m>`, is always
  shown (#356). Every poll is answered with the
  same eight lines, and every open page polls. The readings still hear every
  line; it is only the monitor that leaves the repeats out;
- a stream that closed is opened again after two seconds, because everything
  that ends one is something that ends — the cut-off, an outage past its
  grace, the app restarting (ADR-0007 d.2). Nothing is asked for on the new one
  and nothing is replayed on it, so what the station said while it was away is
  not in it.

**The busiest line is the cheapest drawing of it** (#74). Two thousand lines
kept and the oldest dropped means that at capacity every arriving line shifts
the whole conversation up by one, and a list matched by position re-commits
every binding on all two thousand rows for that — per frame the station sends,
which is the case the monitor exists for. So every line carries a key the page
gives it when it keeps it, assigned once and never reused, and the rows are
drawn under those keys: the shift moves the rows the page already drew. The
key is the page's own and is nothing the line carries — a line and the
millisecond it arrived in are both ordinary to see twice on a serial port, and
two rows keyed the same would be one row. The drawing itself waits for the
frame the browser is going to paint, so everything that arrived before it is
drawn once, which is as often as a reader can see it. None of it changes what
is on the page: the monitor drew the right thing before and draws the same
thing now.

**And the reader who has scrolled up keeps their place across a trim** (#75).
The oldest lines are dropped at capacity, so what a trim takes is the top of
the list a scroll position is measured from: a reader holding still is holding
a distance from a front that just got shorter, and the line they were reading
comes up under them by the height of whatever went. Below capacity nothing is
removed and nothing moves, which is why this is the one thing about the view
that only goes wrong on a page that has been open a while — which is when
somebody is most likely to be reading back. So what the monitor holds across an
update is a row and where in the view that row sat, and it puts the view back
to wherever that row has got to: a row is carried up along with everything
below what went, so it is the same line in front of the reader afterwards for a
trim of any size, and for none at all the correction is zero. Browsers have
scroll anchoring that would do some of this — it is best-effort, it is off in
cases of its own, and the monitor turns it off on the scroller rather than rest
a promise on it (`overflow-anchor`, `ui/src/ui/dccex-monitor.styles.ts`). The
measuring is the monitor's and not the page's: the page decides how much
conversation to keep and the monitor is what has a viewport.

**And it can be held still, and emptied** (#125, stories 12 and 13). Scrolling
up already holds the view, but at capacity the page goes on dropping the oldest
lines, so on a busy station the line a reader is reading goes off the front
while they read it. **Pause** is what scrolling cannot do: while it is held
nothing on screen is trimmed. What arrives goes to a queue out of sight, with a
count on the monitor — "137 waiting" — and the queue has a cap of its own, a
quarter of what is kept, which is five hundred because two thousand are kept:
the quarter is arithmetic in the one module both numbers live in rather than a
sentence in three places and a sum nowhere (#152). Past it the oldest *queued*
lines go and the count says how many — "500 waiting, 12 dropped" — because a
gap is shown and never hidden: a queue that quietly forgot what it was holding
would be the page pretending the station was quiet
([ADR-0009](../adr/0009-the-decoder-is-a-pure-function-and-an-unknown-line-gets-no-gloss.md)).
Resuming appends the queue in the order it arrived and the usual capacity trim
applies from there. A line typed at the box while the view is held goes up the
stream like any other and waits behind the pause with the rest: the view is one
thing, and letting the operator's own line through would be the trim the pause
exists to stop. **Clear** empties the conversation, and any queue behind
it, and nothing else. Neither of them stops the stream, the polling or the
tiles, and neither of them says anything to the station: they are the view and
not the conversation, so the band and the tiles go on saying what the station
is doing while a reader holds the monitor still.

**The two controls are icons** (#167). The pause is a pause and becomes a play
while the view is held, so what is drawn is what pressing it will do; the clear
is the lines going. Each button carries its word — *pause*, *resume*, *clear*
— as a tooltip and as an aria-label, because a shape is not a word and the
phone at the layout has no pointer to hover with. The glyphs are Bootstrap Icons
drawn by Shoelace — `pause-fill`, `play-fill` and `eraser` — served from the
page's own origin, like every glyph on the page (ADR-0023).

Two things a full queue is owed, and did not get until #144. **A line the queue
drops is forgotten as well as counted.** A status line is shown only when it
says something new, and one that was pushed off the front of the queue never
reached the conversation at all — so a `<p1>` dropped while the view was held
left every later answer about the power looking like a repeat, and the monitor
never said the power came on (#142). What went is forgotten, and the next poll
that answers for that subject is news again. **And the gap is marked where it
is.** The "500 waiting, 12 dropped" count goes away with the pause that made it,
so a resume used to leave twelve lines missing out of the middle of a
conversation with nothing at all saying so; now one note goes in where the gap
is — *12 lines dropped while paused* — ahead of the lines that survived. It
is the page's own note and is drawn as such, in the page's face and with no
stamp, no mark and no gloss, because none of those would be true of it; it is
trimmed and cleared like any other entry, and a resume that dropped nothing adds
none.

The conversation is the page's — the band and the tiles are made of the same
bytes — and everything that happens to it is `ui/src/monitor.js`'s: what is on
screen, what waits behind a pause, what the queue dropped and what each subject
last said are one value there, and a line arriving, a press of the pause and a
press of the clear are three pure functions of it, run rather than read (#144).
The page holds the value, hears every line into the readings whether the view
is held or not, and calls them; the monitor draws the two controls and is
handed what they do the way it is handed its lines and its sending.

**And what the page understood is beside it** (#5). A line the **decoder**
recognises whole carries one plain sentence, drawn quieter and smaller than the
bytes and in the page's own face rather than the monospace the station's words
are in; a line it does not recognise carries nothing at all, and neither does
a line this page sent (#327). What it knows is listed in `READS` in
`ui/src/decoder.js`, and it grows by adding a reader and a pair of strings
(ADR-0009 d.5). The component knows no protocol: it asks the pure function and
draws what comes back.
The decoder has no socket, no state and no clock, and the band and the tiles
are made of its readings too. It runs the opposite way from the translator,
which turns desired values into `<…>`.

**And the page types** (#6). The box at the foot sends one whole `<…>` message
— buffered until complete and written in one write, so two people on the page
at once cannot interleave a command. A command typed without the angle brackets
is sent as if they were there: `s` and `<s>` do the same thing, because the
brackets are the station's rather than the operator's. Everything the station
understands can be typed, `<0>` included; that is what a raw monitor is, and
none of it is a named control on the page. Four more things about it are the
page's own:

- what is sent for what was typed is a pure function of the box's text
  (`ui/src/message.js`), and nothing typed sends nothing: a `<>` on the wire is
  a message the station would refuse, and a page sending one would be typing at
  the railroad on its own account;
- the line the page sent is drawn where the station's lines are, with a mark in
  a column they leave empty and in the page's own accent — two channels rather
  than a colour alone, because which of these lines the page put on the
  railroad is the thing a monitor must not be ambiguous about;
- a command that was not sent draws no line and leaves the typing in the box.
  Nothing typed and no stream open are the two ways that happens, and a line
  claiming the station was asked something it was never asked is the
  observation nobody made (ADR-0009 d.2);
- the box is thumb-sized and the field shrinks rather than pushing the send off
  the side, because the phone at the layout is where a command gets typed.

The framing that makes it a whole message at the device is the **mirror**'s and
is not written a second time here: the page writes one message in one frame and
the mirror reads for the `>`, exactly as it does for JMRI and a throttle
(ADR-0007 d.2, `framing.py`).

**The pairs are run rather than read.** What is still read off the sources is
read there because the gate is Python and has no browser in it. These cannot be:
a sentence an operator is shown is worth nothing asserted against the source
that would produce it — and so is a rule about what goes down a cable to a
command station, and so is what the band says about the railroad's power, and so
is the order the releases an operator picks from come out in, and so is the
order a flash does things to a railroad in before it writes — and ADR-0009 d.3
asks for the pairs themselves. So `tests/ui/test_decoder.py` puts every line the
page glosses and every near miss through the real function under `node`, by way
of `tests/ui/gloss.mjs`, `tests/ui/test_message.py` puts every spelling an
operator may type through the real function the same way
(`tests/ui/message.mjs`), and `tests/ui/test_readings.py` puts whole
conversations through the readings and reads the band and the tiles back
(`tests/ui/readings.mjs`), and `tests/ui/test_releases.py` puts a `releases`
document through the reader that answers whether the page could read it at all
and what the face answered through the listing, and reads the release rows back
(`tests/ui/releases.mjs`), and `tests/ui/test_flash.py` puts a flash through the
sequence and reads back what went down the cable, in what order, what the page
said while it did, what it made of the mirror's answer about how far the write
had got, and what became of the flash once the station came back
(`tests/ui/flash.mjs`), and `tests/ui/test_stream.py` puts a page's own address
and a conversation arriving on the socket through the rules that answer where
the stream is and where a line ends (`tests/ui/framing.mjs`), and
`tests/ui/test_monitor.py` puts a scroller, a time and whole conversations —
lines arriving, a pause, a resume, a clear — through the rules that answer
whether the reader is at the bottom, what the stamp beside a line reads and what
is on the screen afterwards (`tests/ui/monitor.mjs`), and
`tests/ui/test_journal.py` puts whole journals through the function that reads
them into incidents and counts (`tests/ui/journal.mjs`). The framing and the
monitor's rules cannot either, and were read off their sources only for as long
as there was no node here to run them with: a framing that kept its delimiter, a
scheme picked the wrong way round and a stamp an hour out all leave a module
saying every right word, which is what reading one can be held to (#78). What
that asks of a machine is a node and nothing else — no packages, no bundler,
nothing fetched, no DOM — and it is not asked of every machine the gate runs
on: these checks carry the `node` marker, `scripts/check.sh` does not collect
them, and the workflow runs them in a job a pull request requires (#101). Where
they do run, a node that is not there is red rather than skipped, as everything
else a gate needs is. It is why the modules `tests/ui/test_decoder.py` lists are
written as JavaScript with their types in JSDoc: `tsc` checks them as strictly
as the rest (`ui/tsconfig.json`), and a bare node can still run them.

What is left in the modules those came out of is what needs a browser — the
socket, its timer and `window.location` in `ui/src/stream.ts`, the rows, the
box at the foot and the rectangles a held row is measured with in
`ui/src/ui/dccex-monitor.ts`, and the `fetch`, the status and the envelope in
`ui/src/face.ts` — and that is still read rather than run, for the reason the
next paragraph gives. Reading a `releases` document is not part of it and came
out to `ui/src/releases.js` for that reason: which of two sentences an answer
gets is a rule, and a rule is worth nothing asserted against the module that
would apply it (#95).

**And the components are mounted** (#126). What the band, the tiles, the
release rows and the monitor *draw* was read off their sources for as long as
there was nothing here to mount them in — and a source-text check passes on a
page that never rendered and goes red on a harmless rename, which is the
opposite of what a check is for. So `vitest` and `happy-dom` are dev
dependencies of `ui/`, the five cases #1 named are asserted against a DOM
(`ui/test/band.test.ts`, `ui/test/tiles.test.ts`, `ui/test/releases.test.ts`,
`ui/test/flash.test.ts`, `ui/test/monitor.test.ts`), and each source-text check
they replace went with them. The icon is mounted the same way
(`ui/test/icon.test.ts`): what a path reaches is a shape in the SVG namespace,
which is what a `<path>` through an HTML parser is not and reads the same off a
source. **That DOM is not in the gate.** It is an install,
and `scripts/check.sh` runs with no node on the machine at all; these run in the
root workflow's `dccex` job beside the modules a bare node runs, which is the
same split and the same reason (#101, the root `.github/workflows/ci.yml`).

What a mounted component still cannot answer is layout: happy-dom draws no
boxes. So the widths the band drops a reading at, the height an empty tile row
keeps, the wrap the tiles take at a phone's width and how loud a **gloss** is
beside the bytes are held against the
stylesheets as before (`tests/ui/test_band.py`, `tests/ui/test_tiles.py`,
`tests/ui/test_monitor.py`), which is the same cost the look values check names.

**A browser answers it, for the width it matters at** (#127). The rules that
are about a phone were written and never rendered, so the built page is loaded
in a real Chromium at 320px, at 375px and at a desktop width and measured
there:
`tests/ui/test_page_at_a_phones_width.py`, under the `docker` marker, in the
job that already builds and serves that image. It is not a second toolchain
here either — the browser is a container beside the page's, handed a driver,
and nothing is added to `pyproject.toml` or installed on the machine. What it
does not reach is what is not about a width: a stylesheet check is still where
a rule is held as written, and this is where it is held as drawn.

**Sending is held at the other end too.** What a page types is one more client's
bytes on the mirror's port, so two monitors typing at once is the interleaving
rule `tests/dccex_usb/test_face.py` runs against a pty — two whole messages at
the device, in one order or the other, on a machine with no command station
attached.

The pause, the clear and the queue behind a pause are held the same way and in
the same place: what the queue holds, what it drops and what it says, that the
page queues rather than trims while it is paused, that resuming appends through
the one trim there is and marks the gap a full queue left, and that a clear
empties the conversation and the queue and forgets nothing else are all run
under a node (`ui/src/monitor.js`, `tests/ui/monitor.mjs`). They were read off
`ui/src/ui/dccex-app.ts` until #144, which is what let two of them be wrong in
the source while every word of it read true. What is left to read there is
where the rules live and what the two controls reach, which no DOM and no
conversation can answer; the controls themselves are pressed on a mounted
monitor (`ui/test/monitor.test.ts`), handed the facts a page would hand it.

**The page is what polls** (#7). The station volunteers a banner and a `<p…>`,
and an idle one says nothing; on a box with no **translator** running, nothing
else asks. So the page asks on its own schedule — `<JI>` four times a second,
and `<s>` and `<=>` every fifteen seconds, because every client on the port
receives the eight lines `<s>` is answered with — and `<JG>` once each time
the **link** comes up, because the most a track may draw is compiled into the
build and does not move while the station is running (#170) — up the stream,
through the same send an operator's typing goes through, though the poll itself
is not written to the monitor — and the mirror goes on originating nothing
([ADR-0010](../adr/0010-the-page-polls-and-the-mirror-originates-nothing.md)).
Five seconds without a word, which is twenty polls, and the **link** is down.
The readings are worked out again on a one-second tick as well, because the link
going down is the absence of a line rather than the arrival of one; and a page
that has left stops asking, because a conversation that is quiet when nobody is
watching is the correct conversation (this repository's ADR-0010 d.4).

**The first one is asked when the stream is open, not when the page joins**
(#82). Opening a stream dials a socket, and a socket that is connecting cannot
be written to: the poll that used to go in the line after `open()` was refused
and went nowhere, so nothing had been asked and nothing had answered until the
interval came round, and every load of the page spent its first five seconds
saying a healthy station was not answering, with the **build** blank and no
tiles on the monitor view. The
stream hands the open up the way it hands a line up, and the page asks there —
which covers a reopen too, since the socket the reopen timer dials says it is
open like any other. The schedule is untouched and is started once, where the
page joins the document, so a stream that drops and comes back leaves one
poller and not two.

**No reading the poll feeds is a request** (#111). The count of **client**s was
the one that was: it came off the face rather than off the stream, and which
order a browser hands back the answers to a dozen requests in is the browser's,
so an answer from an older ask could put a count from a minute ago on the page
and leave it there until another happened to arrive in order. During a flash it
was a dozen — the face sits inside esptool for the length of a write while the
schedule goes on firing. The asks were numbered for it and an answer that was
not the newest ask's was dropped where it arrived (#88). The page stopped
drawing that count and the numbering went with the ask it guarded: every reading
here is now made of lines off the stream and of the clock, and both of those
only go forward. What the page asks the face for is the releases, once where it
joins the document, a flash, on a press, and how far a flash has got, on a
schedule of its own — twice a second while there is one to follow, once on
load, and not at all otherwise (`tests/ui/test_releases.py`,
`tests/ui/test_page.py`). That last one is a reading of this shape again, and
what keeps its answers in order is that one ask is out at a time rather than the
numbering (#172).

**Nothing typed is held for it.** A message an operator typed while the stream
was down is a command to a command station, and one arriving seconds later,
after the page has moved on, is worse than one that never went: `send` returns
nothing, the box at the foot says so, and the stream keeps no queue (#6). The
poll is the exception because it is not held either — it is stateless, so the
page asks again rather than the stream remembering.

The page is one more client of the mirror's port and is subject to every rule
that port has, including being cut off once it falls too far behind and being
disconnected alongside the throttles when the device has been away past the
grace
([ADR-0007](../adr/0007-the-monitors-stream-is-one-more-client-of-the-mirrors-port.md)).

## What it makes of the journal

The **journal** is the translator's record of what the station said about
power, kept on the box whether or not anyone is watching
([ADR-0022](../adr/0022-the-journal-is-what-the-station-said.md) d.1,
`docs/dccex/README.md`). Being an **incident** is a reading of that file and
not something written in it (d.3), so the rule is here and a rule that changes
is run over the whole journal again under itself.

**One pure function**, `ui/src/journal.js`: journal lines in, incidents and
counts out (d.5). No socket and no clock — the only time it knows is the `at`
each line carries — so what it makes of a file is asserted as that file and
that reading on a machine with nothing plugged in
(`tests/ui/test_journal.py`). Splitting the served file into lines is the
caller's: the mirror serves it while the translator appends to it, so a
truncated last line is the page's to drop.

**One incident per district**, from its first `ALERT` or trip until the
station says `NORMAL`, a `<p0 X>` or a `<p0>`, or the link goes down — however
many times the station cut it in between. It carries the start, the end, how
many times it was cut, the highest mA the station printed in it and how long
it was cut for, which is each trip until the next `POWER RESTORE` or until the
end.

**An incident's peak is read from its `ALERT` and trip lines; a district's
from every line on it but `NORMAL`.** The mA on a `NORMAL` line is the current
after the district recovered and is not counted. An `ALERT FAULT` prints no
mA, so a spike made of it and its `NORMAL` has a blank peak (#369).

**Its kind is the most specific reading of what happened**, in this order: a
`repeated reversal`, three flips on one district inside a second; a
`reversal`, an alert or a trip within 250 ms of a flip on any district; a
`slow reversal`, an `INVERT` the station did not call fast; a `trip`, anything
with a cut in it; and a `spike`, a current over the limit that did not become
one. The link going down and the station restarting are the station's own and
are `link` and `restart`. The 250 ms and the three in a second are named
constants and they are the page's own: the station prints no flip count, and
the right numbers are not known before the record exists (ADR-0022, context).

**A reversal is filed under the district that was cut**, which need not be
the one that flipped: a reverser flipping C shorts whatever is across the join.
A `reversal` or a `repeated reversal` carries the districts whose flips it
took, and where they are not its own district alone the row's kind names them,
A first: `reversal (C)`, `repeated reversal (D)`, `reversal (C, D)`. Where the
flip was its own district's, the kind reads as it is (#368).

**What is the railroad working is not an incident**: a flip nothing came of,
which is counted as a flip and nothing more; an `ALERT` that ended in `NORMAL`
on a district the station said was `PROG`, which is a decoder acknowledging;
and the lines the station wrote about a district it did not cut, which are
read as nothing at all.

**The counts are over a period** given as a start and an end, as a build, or
as the whole file. Per district: its incidents by kind, how many times it was
cut, how long for, the highest mA printed about it, the flips nothing came of,
how long it was powered and its incidents per hour powered. Powered is from a
`<p1 X>` until a `<p0 X>`, a link loss or a trip, and again from a `NORMAL`.
For the station: how many times the link went down, and how many times it
restarted.

What draws it is the journal view, above (#266).

## How it looks

The chrome is `@rails49/look`'s: the band, the rail, track power, the dialog
shell, the Shoelace theme and the glyphs, taken by path as
`file:../../look` in `ui/package.json`
([ADR-0023](../adr/0023-the-chrome-comes-from-look.md),
[PINS.md](../../../docs/PINS.md)). A look change reaches this page with the
commit that makes it. Each
work-pane component puts look's `lookTheme` first in its styles, and the gate
runs look's `look-check`, which fails on app code that styles the chrome.

Glyphs are Bootstrap Icons, which Shoelace fetches from `/shoelace` on the
page's own origin. Building the page copies them there (`ui/vite.config.ts`) and
nginx answers a missing one with 404 (`deploy/nginx.conf`).

The work pane takes the system's light or dark setting through `look.css` and
offers no toggle; the chrome keeps one look in both.

## How it is built and served

A multi-stage image, `deploy/ui.Dockerfile`: node to build the sources, nginx to
serve what came out. The box needs Docker and nothing else — no node toolchain
on a machine whose job is a command station — and the node that builds the
page is a container that lasts only while it builds. It installs with **pnpm**,
which is what the project builds pages with (#1, #58), at the version
`ui/package.json` names and from `ui/pnpm-lock.yaml`, frozen: the image is the
versions this repository was checked at, and a lock file that has drifted stops
the image from building. Nothing outside the image installs anything, so
building it is also the only step that catches the drift. A deploy builds it
on the box
([ADR-0005](../adr/0005-the-image-is-named-by-the-commit-it-was-built-from.md)),
and CI publishes it to GHCR for an installation release
(`.github/workflows/images-dccex.yml`). It is named by the commit it was built
from like everything else here, as `ghcr.io/rails49/dccex-ui:<commit>`; it is a
second image rather than the mirror's, which shares a lock file and an esptool
pin with the translator and neither with a page.

**Both bases are pinned by digest, and the tag is kept in front of it.** A tag
is republished, so `node:22-alpine` and `nginx:alpine` are whatever was pushed
under those names this morning: one commit built twice a month apart is two
different images, and
[ADR-0005](../adr/0005-the-image-is-named-by-the-commit-it-was-built-from.md)
d.7's rebuild of an older commit would not reproduce what shipped (#59). Each
`FROM` carries a digest with its tag in front of it, so what a commit was built
against is recorded in this repository at that commit and a rebuild resolves
the same two images. What a pin costs is that a base takes no security update
of its own until somebody moves it, and `deploy/ui.Dockerfile` is where the
procedure is written, beside the pins it is about: `docker buildx imagetools
inspect <tag>` on a machine that can reach a registry, and the digest it prints
goes into the file — a commit here like any other change to what the image is.
The gate has no registry and resolves nothing, so `tests/deploy/test_stack.py`
holds the shape rather than the values: neither line may name something that
can move. The mirror's image is pinned the same way and points here for the
argument rather than repeating it (`deploy/Dockerfile`, #96).

**And it carries that commit as well as being named by it.** Building it takes
the commit as an argument and writes it on the image as
`org.opencontainers.image.revision`, so a `docker inspect` on the box says what
a container was built from even for an image somebody renamed — the name is
not the only copy of the fact, which is what
[ADR-0005](../adr/0005-the-image-is-named-by-the-commit-it-was-built-from.md)
d.4 asks for and what the mirror's image has had since #15. `compose.yaml` sets
that argument from the same variable it builds the name from, so the two cannot
name different commits. An image built with no commit — which is what `docker
compose up --build` on a clean clone makes — carries that label empty: the
name says `dev`, where it is true, and a revision that reads like a commit
reference and is none would be worse than none at all (#57).

`compose.yaml` at the root is the compose project: one service, the door's
service as labels on its own container, and nothing more. `docker compose up
--build` from a clean clone serves the page. The stack a **box** runs — the
mirror beside it, the shared network the door dials containers on, the routers,
the broker's prefix on the page's host, the deploy and the record it appends to
— is that file and `compose.box.yaml` together, with `compose.https.yaml` for
the routers that need the box's name. The overlay exists so that this file
keeps the promise in the sentence before.

**It serves with no `control` clone present.** That is the installation this
repository exists for, and it is the first thing the first ticket proves.
`tests/ui/test_page_serves.py` is where it is proved: it builds the image, runs
it, and asks it for the page over HTTP, because a suite that reads the files
cannot tell two programs of the same name apart — which is how
`installation`'s `page/render.sh` ran green everywhere except the only
place it ran for real. It builds the way a clean clone builds, with no commit
passed, so it is also where the empty revision above is held: present, and
saying nothing. It is not part of the gate: it carries the `docker`
marker, and the workflow runs it in a job of its own that a pull request
requires, where a missing daemon is a failure (#54, #56). Run by hand where no
daemon answers it skips and says so.

**And it comes up as a project and not only as an image.** The sentence above
— `docker compose up --build` from a clean clone serves the page — is
`compose.yaml`'s own, and `tests/ui/test_compose_serves.py` is what runs it
rather than reading it (#53): `docker compose up -d --build` against this
repository's file with `DCCEX_UI_PORT=0` so the daemon picks the host port, the
page fetched over HTTP on the port `docker compose port web 80` says it got, the
image name, the commit the project built it from, and the three door labels
read back off the running container — which is where a door reads them from
— and `docker compose down` with its volumes, its network and the image it
built, in a `finally`, so a red assertion leaves nothing behind either. It
carries the same `docker` marker and the same no-daemon rule as the check above
it. Two things it does not hold: what a route *does*, which wants a door and is
#40's, and the shared network, which is declared external in `compose.box.yaml`
and deliberately not here, so that `up` works on a clean clone at all. A project
already up under the name the file pins — `name: dccex` — fails the check
with a sentence saying so, because taking down a project it did not start is not
its to do. The other guard — that nothing left in a shell can point those
commands at a project nobody here named — is a `monkeypatch` over the
environment the commands are run in and needs no daemon at all, so it is
asserted in `tests/ui/test_commands_run_clean.py`, which the gate does collect
(#112). That environment is on every command the check runs and not only on the
`docker compose` ones: the plain `docker` helper the two checks share takes an
environment, the compose check hands it one at each call, and the same
daemonless module holds that what the helper is handed is what the process it
starts runs in (#113).

**And it is laid out at a phone's width.** The page is read on a phone held at
the layout, and until #127 nothing here had drawn it at one:
`tests/ui/test_page_at_a_phones_width.py` runs the image this section is
about, loads it in a Chromium at 320px, at 375px and at 1280px, and holds six
things there — no horizontal scroll at any width on any view, the band keeping
its dot, the link's words and its two presses on the screen at every width,
the rail's four thumb-sized buttons on the screen with the hash saying which
view a press reached, the command box inside the viewport and a line typed into
it coming back out of it, a release row with a long **tag** wrapping with
nothing off the side of it, and the **script** box inside the screen (#185).
Each view is measured while it is the one showing, and the browser reaches the
releases the way a person does: it presses the rail (#169). There is no face
behind the page in that job, so the **stream** never opens and the link reads
as not answering — the state a page with nothing behind it draws, and enough
for layout. The one thing stood up is
the release list, because rows are what the wrap rule is about and that state
has none: the browser answers that one request, and the rows go in through the
page's own fetch. It carries the same `docker` marker and the same no-daemon
rule as the two checks above it.

## What is not on it

- **Anything about a railroad but its script.** No turnout names, no roster,
  no run state — none of them is a thing a command station says. Somebody
  wanting them wants `control`'s UI, which is next door on the layout box. The
  railroad's **script** is the exception and is above: it is a document about
  what this railroad wants of *this* station, and the app whose face this page
  talks to is the one that can reach the store it lives in (ADR-0015 d.5).
- **Commanding track power anywhere at all.** The band's power button asks
  `layout` for it on the bus (ADR-0026 d.2), the tiles press nothing (ADR-0011
  d.3), and the one module left that types `<0>` at the station is the flash
  sequence's own step. STOP asks `layout` for `off` on the bus (ADR-0026
  d.2). `<!>` at the station is the flash sequence's step and what the command
  box can type.
- **Station configuration.** There is none at runtime: the fork sets
  `DISABLE_EEPROM` so the station persists nothing, the translator drives
  points with raw accessory packets so the station holds no definitions, and
  `config.rails49.h` is compile-time and changed by flashing a build. What is
  left is `<D …>` and track mode, which the command box types.
- **Automations.** EX-RAIL is not compiled into this fork's firmware, so
  nothing runs on the station itself. The railroad's **script** is not one of
  these and is not on the station: it is Python the translator runs on the box,
  and an automation is EX-RAIL's word for the other thing (GLOSSARY.md).
- **Authentication.** The LAN is the trust boundary, as everywhere else
  (control ADR-0042).

## What is still open

Two things the prototype left open and the tickets settle while building:

- whether the release list stays a row at all once it grows past four entries.
  It is a row that opens and shuts as of #8 and it opens on its own view as of
  #169, and what would change it is somebody reading a long one on the box;
- narrow widths are drawn in a browser as of #127, and not all of them are
  asserted there. What is: no horizontal scroll, the band keeping the dot, the
  link's words, the power toggle and STOP, the rail's four buttons at a thumb,
  the command box on screen and typed into, and a release row wrapping rather
  than running off the side. What is not: the tiles onto more rows — there is
  no station behind the page in that job, so there are no tiles to measure —
  the flash's warning taking its own line above the two presses that answer it,
  the bar a flash fills, which wants a flash in flight and there is no face
  behind the page in that job to run one, and the **script** view's editor and
  controls, which want a face with a store behind it for the same reason, and
  the **journal** view's table and list, which want a face with a journal behind
  it — every button on the rail is measured there, including those two views',
  and the panes behind them are not (#185, #266). And what the check drives is a
  Chromium at a phone's width rather than a phone — a real one was considered
  for #127 and left out, so the thing that is still open is somebody holding one
  up to it. Mounting the components settled none of it and could not: happy-dom
  does no layout (#126).

What each tile reads while the link is down was the third and is settled above,
by ADR-0008 d.3.
