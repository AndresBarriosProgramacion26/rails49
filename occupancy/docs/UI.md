# The UI

How `ui/` works today: the invariants behind each module, and why they hold. Component
contracts (properties, events, hierarchy) are in [`ui/README.md`](../ui/README.md); the
conventions are in [`ui/AGENTS.md`](../ui/AGENTS.md). Paths are relative to `ui/`.

## What the editor builds

The editor was reduced to what v4 supports (#19) — v3's point-marker authoring and `src/prototype/`
are gone for good — and rebuilt one ticket at a time: calibration points (place, drag, delete via
context menu), the tools and calibration gate, sensor authoring, car authoring, chaining,
reclassify, and the completeness affordance are all built. Every authoring surface v4 asks for
exists, but the editor is not finished — check GitHub Issues for what is open. **A missing
affordance is usually a deferral, not a bug.** One gap is deliberate and stated in the code: a
click **inside a car already labelled on this image** starts no car *while idle* — it would stack a
second box on the vehicle being aimed at — and it says so rather than doing nothing visibly (#43).
That is the whole width rectangle, `geometry.ts` § `carCovering`, generalising the older rule that a
click on a car *end* starts nothing — and the end handle now gives the **same reason**, because a
handle sits inside the same rectangle and two wordings would read as two rules. Under another tool a
car end stays silent: no car was being authored, so there is nothing to explain. A chain's second
click lands wherever it is aimed, existing end included; that is how a car is coupled onto a train
already drawn. Only the click that **starts** a
chain is checked: a drag may still take an endpoint into another car, and an archive that already
contains overlapping cars opens and edits unchanged — this gates authoring, and adds no validation
at the format layer.

Two more refusals the editor states out loud are at the **image add** (#255, #260). A picked or
captured JPEG's EXIF orientation tag is set to 1 in the bytes the archive holds — the browser
applies that tag and the detector's readers do not — and an image whose stored array is portrait is
then refused rather than rotated, recording nothing and naming the file in a toast. An image whose
stored array is not the size `camera.resolution` declares is refused the same way, naming both
sizes, once anything in the archive is positioned in those pixels; while nothing is, the image sets
the resolution instead. The invariant is that the editor labels the array a downstream reader gets,
so every add — a frame from the service through `addPrepared`, a pick through `addPickedFiles` —
goes through `prepareImage` first, and the size `camera.resolution` takes is measured on the
prepared bytes. All three live in `imageAdd.ts` and not in this element: `rr-app`'s camera button
adds through the same steps, and a second copy of them would be a second set of refusals to keep in
step. The size rule is the session's — `requiredImageSize` answers it, and `addRefusal` words it,
because the message names the file the user picked. `../SPEC.md` § Images states all three rules, why rotating
in the browser was rejected, and why an image of another size is not something the screen can show.

The **track tool** (#284, #317) does what `../SPEC.md` § Track centerlines says; this section
holds what the code keeps true, and which module keeps it.

`trackFit.ts` is the rule, pure. A `Fit` is a start pose and a length and a curvature per part.
`buildLine` takes the clicks with their marks and returns a `Built`: the line, or a refusal and its
reason (`behind`, `tight`, `off-straight`). It builds the whole line on every call and reads nothing
but the clicks, so the same clicks and marks give the same line on screen, in the archive and on
reload, and in either order. A click marked `straight` starts a straight gap; the last click's mark
is not read. A run of neighbouring straight gaps is fitted first (`fitStraight`, total least
squares) and refused if a click lies more than the tolerance off it. Next to a run, `joinCircle`
finds the circle through the two nearest free clicks that touches the run, no tighter than the
minimum radius, within a half turn between the two clicks, and touching the run between the
nearest free click and the run's second click; where there is none, the free gap ends at the foot
of the run's end click. When the circles at both ends of a one-gap run would touch it in the wrong
order, neither is used. The other free clicks take their headings in `headings`, after Akima
(1970), and each free gap is the equal-chord `biarc` between its clicks. The refusals are checked
on the whole line: two neighbouring clicks at one pixel, or a click not ahead of the click before
it along either click's heading, or a run that ends before it starts, is `behind`; an arc tighter
than the minimum radius is `tight`. The constants are `TRACK_FIT`, in gauges: tolerance 0.1 G,
minimum radius 10 G, start distance 1 G. `fitOptions` converts the first two through DPT, and
`insertAt` the start distance; none is stored. `fitNodes` makes a node of the start and of each
part's end, and cuts an arc into equal pieces of at most 90°, which the format's curve between
nodes follows closely. That curve is `@rails49/r49`'s `segment` (FORMAT.md § Node), which
`track.ts` draws and hits through.

`trackChain.ts` holds the gestures. `lineOf` is `buildLine` and `fitNodes` together, giving a
`Track` or the refusal; `refitLine` and `recordLine` do the same for an edit with no chain live,
and refuse through the session. `markedClick`, `withClickAt`, `withClickIn` and `withoutClick` are
the click edits, and keep the marks: an inserted click takes the mark of the click before it, so a
straight gap becomes two, and a deleted click's two gaps become one, straight only if both were.

The click sets in `tests/clickSets/` are part of the rule's regression suite
(`tests/trackFit.test.ts`). Today there is one set, synthetic. A set is a `gauge`, `lines` of clicks
in track order, and a `note` saying where the clicks came from; a set recorded in the editor is a
drop-in file in the directory. The test holds, on every set and on synthetic lines from
`tests/trackClicks.ts`, that the line passes through every click, has no kink, and is the same for
the clicks reversed; that on lines of twelve clicks or more a move, insert or delete changes at most
three gaps on each side; and, on marked lines, that each run is straight and within the tolerance
of its clicks, a curve meets it tangentially, and each refusal happens.

Every entry a track chain writes, a click or a move or delete of a click, writes the line's `clicks`
with their marks in stored order and the `nodes` of their line, as one `layout` entry. A click or
edit the rule refuses writes nothing. A chain continued from a line's first click draws the line
reversed, so the click it goes on from is last (`TrackChain.view`), and puts each new click at the
front of the stored clicks; the line is the same either way. A double-click on the click the chain
goes on from (`EditSession.doubleClick`, `TrackChain.straighten`) asks for the next gap to be
straight. The chain holds that as view state, drawn as a square on its last click, and the next
click writes the mark with itself as one entry; a refused click keeps it, and the end of the chain,
a delete or a change under the chain drops it. `TrackChain.preview` builds the line with a click at
the pointer on every pointer move and writes nothing.

The chain keeps the line from before each entry it wrote, so an undo restores it, and the chain
ends only once every entry it wrote is undone (`TrackChain.settle`). While a chain is live every
click goes on its end, even on a sensor or near another line, and a click within the grab radius
of that end adds nothing. With no chain live (`trackTool`, sharing its lookup with `trackHover`), a
click on a line's first or last click continues it; on a click between them it notifies
`MIDDLE_CLICK`; within `TRACK_FIT.startDistance` of a line it inserts a click at the pointer into the
gap `nearestGap` finds, or notifies `NO_CLICKS` on a line with no clicks; anywhere else it starts a
chain. A drag while a chain is live grabs only a click of the traced line; `TrackChain.hold` draws
the line of the moved clicks, or the last line the rule took, and the release moves the click as
one entry or is refused. With no chain live a drag grabs any line's click, or a press within the
start distance of a line inserts a click and drags it (`_grabInsert`); `_dragLine` writes the line
on every pointer move inside one history gesture, keeps the last line the rule took where it
refuses, and on release writes the rebuilt line or, where refused, the line as it was. The line a
drag holds is `heldLine`. Right-click on a traced click other than the one the chain goes on from
opens Delete click and Delete line and the chain goes on; elsewhere it ends the chain. With no
chain live the menu on a line's gap offers Make straight or Make free (`markGap`), and Delete line.
Deleting one of a line's last two clicks, or the line, ends a chain on it.

The traced or held line draws in place of its stored line, which `rr-editor-view` leaves out of the
viewer's `tracks`. `renderTrack` and `renderPendingTrack` draw the rails and the centerline from the
nodes, a dot per click, and a square at each end of a straight gap (`squareAt`); the pending line is
blue, and a straight mark on its last click draws that click square. `renderTrackCues` draws the
ring on the click the chain goes on from, the preview dashed blue or red where refused, the ring on
an end dot under the pointer and a faint dot where a click would insert. With no chain live the end
dots are hollow (`hollowEnds`). Under another tool `trackDetail` is false and a track draws as its
centerline alone.

A refusal is the one thing the tool says no to. `EditSession.refusal` is set by a refused click,
drag, insert, delete or mark change, which writes nothing and puts a dragged click back, and is
cleared by the next click or edit, the end of the chain or a tool change; the session also toasts
`refusalText` through `subscribeNotices`. `trackHint` is one of three sentences: with a refusal, why
and what to do; while tracing, how to click, mark a straight and end; otherwise, how to start,
continue or change a line. `rr-editor-view` shows it above the image while the track tool is
selected and DPT resolves, with the preview's refusal in place of the session's while a preview
follows the pointer.

The rule never looks at the photo: it knows the clicks, their marks and one shape rule, a line of
straights and arcs tangent at every join with no radius under `TRACK_FIT.minRadius`. The tolerance
has one job, how far a click of a straight run may lie off it. The tool never marks a gap straight
on its own.

Lines and clicks have no id, so a menu carries the line's first node or the click's pixel and checks
it is still there, and the reveal after an undo lights the changed clicks by pixel. Under any other
tool the track grabs nothing.

The **ruler** (#415) does what `../SPEC.md` § The ruler says. Its marks and height are the session's
state, like a chain, and never a manifest write, so they go through no history entry
(`EditSession.ruler`, `setRulerHeight`, `removeLastMark`, `clearMarks`). A click under the ruler
places a mark before anything is hit-tested, so it edits no sensor or reference point. Where it
lands and how a leg is measured are `../SPEC.md`'s. A mark keeps the track it landed on, as the
object, with its place along it (#416), so an undo or redo, which can change the tracks, clears the
marks. The view passes the click's `altKey` to `click`.
`rr-editor-view` shows the height field above the image while the ruler is selected, sends
Backspace and Escape to the session unless they are typed into a field or a dialog, and hands the
viewer the marks, the legs and the total's label, which `rulerMarker.ts` draws.

The **zone tool** (#1889) draws [exclusion zones](../GLOSSARY.md#layout-and-archive), the layout's
`exclusion_zones` in r49's format. It comes after the ruler in Setup and in no other view, and
needs no DPT. Under it a click with no chain live starts a zone (`zoneTool`, `zoneChain.ts`), even
on a sensor or inside another zone. A zone is a chain like a track's: each click adds a point, and
right-click or Escape ends it. The first two points are the chain's alone and write nothing. The
third click writes the zone as `place zone`, and each click after it adds a point as `extend zone`,
one `layout` entry each. Ending the chain closes the zone as it stands; a chain ended before its
third point writes nothing. A live chain takes every undo: an undo removes its last point, the undo
of `place zone` takes it back to its first two points, and the next undo ends it. With no chain
live a drag of a zone's point moves it as one entry, `move zone point`, and a right-click on a
point or inside a zone opens Delete zone, `delete zone`, the last zone drawn first where zones
overlap. While a zone chain is live nothing is grabbed. The menu carries the zone's index and its
first point's pixel and checks the point is still there. Under any other tool a zone grabs nothing,
so a sensor or a track in a zone is placed, moved and edited as anywhere else, and a zone drawn
over a track leaves the track as it is.
The last zone deleted takes the `exclusion_zones` key with it. A zone is not part of the layout an
archive id names (§ Saving goes to the occupancy service), so a save after a zone edit keeps the
id. Setup shows no warning for a sensor in a zone.

`rr-editor-view` hands the viewer the stored zones, less the one a chain is drawing, which it
passes as `pendingZone`, and sets `zonePoints` while the zone tool is selected. `zoneMarker.ts`
draws each zone as a closed polygon with a dark wash under the tracks, a dot at each point under
the zone tool, and the zone being drawn in blue. Setup, Label and Review all draw the zones; the
editor shows `zoneHint`'s sentence above the image while the zone tool is selected.

The **block tool** (#1897) makes a [block](../GLOSSARY.md#occupancy): the two sensors `<name>.A`
and `<name>.B` on one track, and the name in the archive's list of blocks (r49 FORMAT § The sensors
file). It comes after the sensor tool in Setup and in no other view, and not on a corpus archive.
Its first click holds end `A` (`EditSession.blockStart`) and writes nothing; right-click, Escape or another
tool drops it, and a second click within the grab radius of it does nothing. Each click lands on
the sensor under the pointer, or on the nearest track within `SNAP_TRACK_WIDTHS` track widths, as a
sensor is placed; anywhere else it notifies `NO_TRACK`. The second click judges the two ends with
`@rails49/r49`'s `blockLength`: where there is no length, a notice gives `BLOCK_REFUSALS`' reason,
not calibrated or not on one track, and nothing is written. In an archive with no calibration the
first click is refused the same way. Otherwise the click returns `name-block`, and `rr-editor-view`
opens `rr-block-dialog`. It offers `x` when the two ends are the sensors `x.A` and `x.B`, in that
order, and judges the name by `blockNameRefusal`: no blank, none of the characters a sensor id
refuses, and no name whose sensor ids another sensor holds. `makeBlock` judges the ends and the name
again and writes, as one `layout` entry `make block`, the end that is a sensor renamed or a new
sensor at the end, `.A` for the first click and `.B` for the second, and the block on the list.

A layout entry holds the sensors and the blocks, so one undo takes a block back. Any write that
leaves a listed block without both its sensors takes the block off the list (`_writeLayout`):
deleting one of its sensors leaves the other, and giving one another id in the sensor dialog leaves
both. A block made from a sensor of another block takes that block off the list. Each block an
edit takes off the list this way is announced: the session sends `blockLeftNotice`'s sentence
through `subscribeNotices`, and the page shows it as a toast, "Block c3 is off the list: a
block needs both its sensors, c3.A and c3.B." Remove block and Rename block name the block they take off
the list and send no notice, and an undo or redo sends none. The menu on a
block's sensor adds Rename block, which opens `rr-block-dialog` on the block's name and renames both
sensors and the entry as one entry `rename block`, and Remove block, which takes it off the list
and leaves both sensors, `remove block`. Two sensors placed with the sensor tool stay two sensors,
whatever their ids.

`EditSession.blocks` measures each listed block with `blockLength`, in whole mm at the reference
height, the number the ruler totals for the same two points at that height. `blockViews` draws a
block along its track through `wayAlong`, the shorter way round on a closed track, and a block with
no length straight from `A` to `B`. `rr-editor-view` hands the viewer the blocks in Setup alone,
each with `blockLabel`'s label, `c3: 412 mm` or `c3: no length, not on one track`, and the first
end; `blockMarker.ts` draws a band over the track, orange, or red and dashed with no length.

The picker takes **several files in one pick** (#262), and the pick — not the file — is the unit:
`addPickedFiles` prepares and judges each file in filename order, hands what survives to
`EditSession.addImages` as **one** history entry, and returns one notice naming everything it
refused, so forty photographs with one 0.5x shot among them cost one Cmd+Z and one toast. The size
the pick is held to is `requiredImageSize`, or, in an archive where nothing is positioned, the first
file the pick accepts — which is the same answer, since that file is the one `addImages` takes
`camera.resolution` from (#254). Each file keeps its own name because the corpus is indexed by those
names outside this program; the collision fallback is the session's, beside the other rules about
what the archive holds (#256).

## The four views (#458)

The rail has four views, in this order: Live, Setup, Label and Review. A person who wants only
occupancy reports uses Live and Setup and never sees a car tool. Review is in the rail only where
the service serves a findings file, and Live only where the service has an archive for the box and
no corpus archive is open (§ Review lists the box's copy of the corpus). The page is on Setup until
the service check answers, and opens in Live once the check answers that the box has an archive,
unless a view was picked before then; an archive that then fails to load leaves it in Live (§ An
occupancy service is found at `/live`). Elsewhere Live is not offered and the page stays in its view,
Setup unless one was picked (#1903). With no railroad loaded, Setup shows the editor's sentence for
it. With no archive, Setup shows the editor's sentence where the camera sends no picture, and
otherwise the settings dialog opens over a fresh archive; once the first save creates that archive,
Live is offered and the page stays in the view on screen.

| View | Image | Tools | What else it holds |
| :--- | :--- | :--- | :--- |
| Setup | the reference image alone, with no thumbnail bar | calibration point, track, sensor, block, ruler, zone | the rail's Reference group, with New Reference Image (#461) |
| Label | every image, in the thumbnail bar | car | capture, adding images from files, the completeness control; no capture on a corpus archive |
| Review | every image, in the thumbnail bar, with no add | car | the findings queue, and the list of the box's copy of the corpus beside the editor |
| Live | the camera's frames | none | the rail's Live group, with the Details, Classifier and Detector switches, the detector interval and Reset delays (#1878); § Frames and results come from sources |

The reference image is the one the manifest's `reference` names.

Setup, Label and Review show `rr-editor-view` on one `EditSession`. The view is the session's
(`EditSession.view`, `setView`), because the session holds the rules it changes: `tools` is the
view's list from `tools.ts` (`toolsFor`), `selectTool` takes only one of them, and `setView` starts
the view on its first tool and ends a chain and the ruler's marks. In Setup the image on screen is
the reference image and `selectImage` does nothing; leaving Setup shows again the image shown
before. The session hit-tests only what the view edits: in Setup the reference points, the
sensors and, under the zone tool, the exclusion zones, in Label and Review the cars. A sensor, a
reference point or a zone is still drawn in Label, but a click, a drag or a right-click does not
reach it. Setup draws the reference image with its zones, tracks, blocks, sensors, reference points
and ruler, and no cars, couplings or pending car: the editor gives the viewer no cars there. A gated
tool drops back to the view's first tool, so in Label without DPT the car tool stays chosen,
disabled, and a click does nothing.

`rr-app` holds the view mode and hands each change of view to the session; an archive it opens
starts in the view on screen. An undo or a redo can move the session to another view, and outside
Live `rr-app` takes the session's view after every change (§ Every manifest mutation goes through
`history.record`). It watches the service's camera only in Label on the box's own archive, the one
place with capture. It passes the findings files down in Review alone, so the queue is in Review
alone.

## State: props down, events up

`rr-app` owns the view mode and one `EditSession` (`src/editSession.ts`) per archive, created when
the service's archive opens. It passes `.session` to the editor and the service's sources to the live view, and
listens for bubbling `rr-*` events coming up. Every child event is
`new CustomEvent('rr-<verb>', { detail, bubbles: true, composed: true })` — `composed` is required to
escape the shadow root. Children never reach into the archive's parent or mutate global state.

The editing rules live in the session, not in `rr-editor-view` (ADR 0017): every write the editor
makes, the tool and its gate, the chain, drags, the image on screen, hit-testing, and undo and redo.
The editor turns pointer, dialog and menu events into session calls and keeps what is only for
display: dialogs and menus and what they are open on, zoom and pan, highlights and blob URLs.
Add an editing rule to the session and test it in `tests/editSession.test.ts`, without mounting
anything.

Saving lives beside the session, in `src/serviceSave.ts` (§ Saving goes to the occupancy service).
`rr-app` makes one `ServiceSave` for each archive it opens, on the session and its `ServiceFiles`,
and stops the one before. It hands it a listener and a function that says whether the settings
dialog is open, asks it to save, and shows each save's outcome. Test saving in
`tests/serviceSave.test.ts`, without mounting anything.

Lit does not observe mutations *inside* `R49Archive`. The session calls its listeners after every
change, and `rr-app` and the editor re-render on that. The settings dialog's edits go through the
session too (`editLayout`, `setCameraHeight`), so nothing edits the manifest outside it.

## Saving goes to the occupancy service (#333)

The page runs only as an occupancy service's page. Where no service answers at `/live`, `rr-app`
says that it found no occupancy service and offers nothing else: no rail, no gear, no editor. The
archive is written back to the service a file at a time. It needs no file handle, so it works in
every supported browser and on a phone. There is no Save button and no command that opens, saves or
downloads an archive file: the page saves by itself (§ The service page saves by itself).

`serviceArchive.ts` holds the archive's files on the service, and `serviceSave.ts` the save of one
session. **The archive saves itself**:
`saveToService` calls `R49Archive.save()`, which writes only the files that changed, through a
`ServiceFiles` that speaks the routes of `LIVE.md` (version 5). A label edit is one `PUT` of that
image's label file, a moved sensor one `PUT` of `sensors.json`, and neither touches the manifest.

* A **`ServiceFiles`** is the archive on the service this session writes back to: its base, the
  manifest's `ETag`, and `creating` for an archive the service does not have yet. `rr-app` holds it,
  and the check in § An occupancy service is found at `/live` makes it at page start. It lists the
  archive with `GET <base>/archive/` and reads each file under it, so the archive loads its manifest,
  sensors and label files at once and each image when something asks for it.
* **The write order is the format's** — `R49Archive.save()` writes each added image, then each
  changed label file, then `sensors.json`, then the manifest if it changed, then removes each deleted
  image and its label file. `ServiceFiles` supplies only the verbs: `PUT` and `DELETE` under
  `<base>/archive/` with each segment percent-encoded, `If-Match` on every request, the `ETag` out of
  the manifest's answer carried into the requests after it. A `DELETE` is answered as a `PUT` is:
  a 412 is a stale copy, and any other failure fails the save and leaves the edit unsaved. A 404 on
  a `DELETE` means the file is already gone, and the save goes on. A captured or picked image goes under
  `images/`. The reference image is the only image at the root, and the editor refuses to delete it.
* **The first save creates the archive** (#382). Until it lands, `ServiceFiles` holds every file the
  archive writes. When the manifest arrives it sends the reference image and then the manifest, each
  with `If-None-Match: *`, then the files it held, with `If-Match` and the `ETag` the create answered
  with. The session goes on: nothing is reloaded, and later saves go file by file. A create that is
  refused keeps what it held, and the next save sends it all again.
* **A layout change gets a new id** (#460). An archive id names one reference image with its
  calibration, tracks, scale and resolution, and the service refuses a manifest that changes one of
  them under the same id (`layout/same-id`, `LIVE.md`). Before each save `ServiceSave` calls
  `EditSession.prepareSave`, which compares the manifest with the one the last save sent. Where one of
  those five changed and the id is still the one that save sent, it mints a new id with `make_id`.
  Two layout edits in one save mint one id, and a save that fails keeps the minted id for the next.
  The new id is not a history entry, and undo does not take it back. A sensor edit and a change of
  name, description or contact keep the id. The first save of a fresh archive mints nothing. Once a
  save under a new id lands, `layoutSaved` sets `EditSession.newArchive`, and Setup says that images
  from now on go to a new archive. The archive keeps its folder on the service and every image in it.
  A `layout/same-id` refusal is shown like any other 422, and the edit stays.
* **A new reference image replaces the old one and the images in its pose** (#461). When the camera
  or the rails moved, Setup's New Reference Image saves any edit not yet saved, then
  `rr-reference-dialog` says how many images under `images/` the service deletes, and asks. Cancel
  sends nothing. On confirm `rr-app` takes the service's next frame and sends it with
  `serviceArchive.ts`'s `postReference`: one `POST <base>/reference` with the parts `manifest` and
  `image`, and `If-Match`. The manifest is the one on screen with a new id, `camera.resolution` the
  frame's size, and `reference` a new `capture_<id>.jpg`. The service keeps `sensors.json` and deletes
  the old reference image, its label file and everything under `images/`. Once it answers 204, the
  page opens the archive again with a new session: Setup shows the new image with the layout as it
  was, Label shows no other image, and Setup says that images from now on go to a new archive. The
  history starts empty. A refusal changes nothing and says why; a 412 reloads, as a save's does.
* **The `ETag` is the version, and `If-Match` is the whole concurrency story.** It is read from the
  check's answer *before* the manifest is loaded, so a save landing between the two leaves this page
  holding the older version and **this page's** save refused — which is the right way round. A 412
  comes back as `stale`. `ServiceSave` saves nothing after it, and `rr-app` says the archive was
  changed on another page and reloads after a few seconds, losing what it had not saved and raising
  no leave prompt (#381). Any other refusal is reported and nothing else: the archive stays dirty
  and stays bound to the service, and the page merges nothing. 422 quotes the rule in the answer's
  `error`, any other status is named, and a network failure is the ordinary `Save failed` toast.
* **No `ETag` means read-only**: a service that cannot write its archive. The
  page turns editing off and says this service does not accept changes (#381), so nothing is saved.
* **A save is not instant.** The history position is taken when the save starts and *that* position
  is what is marked, so an edit made while the requests were in flight leaves the archive dirty — it
  is not in what went. A save asked for while one is running runs once more when it ends. A save says
  nothing unless it fails: it runs every few seconds while the person edits.
* **Cmd/Ctrl+S saves to the service at once**, with or without Shift, in the editor view with an
  archive open (#326, #381). The key cancels the browser's Save Page even when a field has focus. It
  saves nothing on a key repeat. It saves nothing from inside an open dialog either, since a dialog's
  fields commit on blur or Enter.

### The service page saves by itself (#381)

`ServiceSave` saves a writable service page's archive `AUTOSAVE_MS` (10 s) after the last edit,
and at once when `rr-app` asks: on Cmd/Ctrl+S, a view switch, `visibilitychange` to hidden, and
when the settings dialog closes. Before it opens another archive, brings the copy of the corpus to
`main` or asks for a new reference image, `rr-app` saves and goes on only where the edits landed.
An edit is a change of the history's position, so an undo or a redo counts and a selection or a
tool change does not. Each save is the service route above, with `If-Match`; a trigger while a save
runs makes it run once more when it ends. The service reloads on each save, so an edit reaches the
live view and MQTT within seconds, a half-finished one included. While an edit has not reached the
service, `beforeunload` still asks.

## An image is read when it is needed, and a read can fail (#333)

An archive on an occupancy service reads each image over the network,
so **it can reject, and every caller takes that.** The reading is `@rails49/r49` 0.3.0's, not this
package's (org ADR-0022).

* **The editor reads the image on screen first and paints after each one.** Reading in manifest
  order and painting once at the end would leave the photograph the person is looking at waiting
  behind every image before it. The next name is chosen afresh on each turn, so selecting an unread
  image reads it next rather than at the end of the queue; the rest follow one at a time, because
  the thumbnail strip is made of them.
* **A failed read costs that image alone.** The pass goes on and ends with **one** toast naming
  everything it could not read, and a name that failed is **not asked for again**: `updated()` runs
  the pass after every render, so a retry there is an unbounded loop of failing requests behind an
  unbroken wall of toasts. One pass runs at a time, for the same reason.
* **A delete whose bytes cannot be read leaves the image in place**, with a notice.
  `history.record`'s `retain` reads them *before* the mutation, so the refusal lands before anything
  is removed — rather than leaving an undo that would restore a manifest entry naming bytes the
  archive no longer has, which is the hole this design refuses everywhere.
* A 404 is **not** a failed read: it is the archive having a hole in it, which `imageMismatches()`
  is the question for, and it answers `null` as for any absent file. It gets no toast,
  but like a failed read it is not asked for again while the manifest names it.

## Every manifest mutation goes through `history.record`

Each `EditSession` owns one `EditHistory` (`src/history.ts`). **Any code that changes
`ManifestData` must run inside `history.record(label, target, mutate)`** — in the session, each write
picks its own target.

Nothing enforces this. A component that reaches into `.archive` directly still typechecks, still
renders, and leaves a stack that is *wrong* rather than merely short: undo then reverses the edit
before it, which is worse than having no undo. Rules, from entries being scoped snapshots:

* **Declare the subtree you actually touch** (`layout`, whose entry also holds the sensors, one
  `image`, or the image list, whose entry also holds `camera.resolution`).
  Mis-declaring it is the only class of bug this design admits; `tests/history.test.ts` fuzzes a
  round-trip specifically to catch it. Cars are per **image** and sensors are per **layout**, so a
  car edit targets `{ kind: 'image', filename }` and a sensor edit targets `layout` — a drag picks
  its target from what the press grabbed.
* **Key on label `id`, never on object identity.** Applying a snapshot replaces objects wholesale.
* An edit that **removes images** must pass `options.retain` with their filenames — the bytes are
  gone from the archive by the time the entry could look for them. Additions are captured automatically.
* **A drag uses `beginGesture`, not `record`**: a drag mutates on every pointer-move and must still
  be one Cmd+Z. Snapshot when the drag starts, mutate freely, `commit()` at pointer-up records one entry
  — or none, when the subtree came back byte-identical. One entry covering several objects falls
  out of the target being a subtree (a coupler drag's two cars share one image record). Undo and
  redo are **refused while a gesture is open** — the drag has already mutated outside the stack —
  so every ending path (a repeated `pointerId`, `disconnectedCallback`, `attach`) must close one.
  `EditSession.undo` refuses before it selects anything, so an undo pressed mid-drag does not move
  the user either.
* **A reveal is three steps in one order** (#37), all in `EditSession.undo` and `redo`: select the
  *pending* entry's view and image, apply, then tell the listeners what changed. Undo may move the
  user; it may never change something they cannot see. `revealView` in `history.ts` names the view
  (#1905): an image's entry from Setup, which draws no cars, goes to Label, and so does an entry on
  the image list, since Setup has no thumbnail bar (#1948). An entry that
  makes, renames or removes a block or swaps its ends (`changesBlocks`) from Label or Review, which draw no blocks, goes to
  Setup. Any other entry stays in the view on screen. The move is `setView`'s, with the view's
  first tool and the chain and the ruler's marks ended, and the listeners hear once, after the
  apply. The ordering keeps the snapshot from landing while the session still points at the frame
  being left — it buys no intermediate paint, since Lit batches the two into one update, so **the
  highlight is what actually shows the user what moved**.
* **What an entry changed is diffed from its own snapshots**, never declared by the caller —
  `changedObjects` in `history.ts`. The editor holds those candidates as the history gave them and
  **resolves them on every render** — by `id` for a car or sensor, by name for a block (#1948), by
  pixel for a calibration point, which has no id. A renamed block is a candidate under both names,
  and the one on the list after the step is lit. A block whose two sensors changed places is one too;
  a block with a sensor dragged is not. So an undone **add** lights nothing rather than throwing, and an edit arriving
  while the glow is up cannot leave it on a renumbered crosshair. The glow is `highlight.ts`,
  transient by a timer, and view state: it is written nowhere and survives no image change.
* The rail's Undo and Redo tooltips are **qualified with the view and the image** when the entry
  lands in another view or on another image ("Undo delete car — img_3.jpg", "Undo delete car —
  Label, img_3.jpg", "Undo add image — Label", "Undo make block — Setup"). `rr-app` composes the phrase from `revealView` and
  the session's view and image on screen.
* **A write to the layout replaces `manifest.layout`**, and never edits it in place. `rr-app` keeps
  the calibration fit, and the metadata the layout still owes, for each layout object (#1911).

`SPEC.md` § Undo and redo carries the reasoning.

## Chaining (#33)

The car tool and the track tool share the chain (`chain.ts`, #284): `EditSession` runs click, undo,
redo, right-click and drags the same way for both. The rules below are the car's; the track
tool's are under [What the editor builds](#what-the-editor-builds).

* Every click after the first is simultaneously the end of the current car and the start of the
  next: the same pixel is written as one car's `p1` and handed on as the next one's `p0`, so the
  coincidence a coupling is derived from is exact by construction — chaining records no train.
  **One history entry per car, never one for the train**: a mis-click on the last coupler of a
  twelve-car consist must cost one car.
* A chain is **view state**. Its anchor writes nothing, so every way of abandoning one (right-click,
  tool change, image change, a lost DPT, a new archive) costs the manifest and the undo stack
  nothing; the cars already written stay, each on its own entry.
* `EditSession.rightClick` and `undo` are the state-dependent gestures: with no chain, right-click
  names a menu subject and undo goes to the stack; with a chain live, right-click ends it and undo
  stays inside it.
* The **rubber band** (`rr-viewer`'s `pendingCar`) draws the whole car it would commit, rectangle
  included — the rectangle is the only feedback that a label covers the car. The cursor is tracked
  **only** while a chain is live. On touch there is no cursor between taps, so the band is just the
  anchor's handle — a platform limit, not a gap to close, but worth knowing since the labeling
  device is a phone.
* **A live chain consumes every undo** (`EditSession.undo`): further along it undoes the last car
  and walks the anchor back — but only if that undo actually removed the chain's car — and at the
  chain's start it clears the anchor and touches no history. Redo ends a live chain. Known cosmetic
  lag: the rail's Undo label reads the stack's `undoLabel` and does not show this wall.
* A **coupling renders as one shared handle**, derived by `rr-viewer` from exact coincidence
  (`geometry.ts` § `couplerPoints` — the same rule the hit-test grabs by); the cars leave their own
  handles off at those ends. Dragging it is one entry moving every end under it.
* A second click on the **anchor's own pixel** writes no car — a zero-length span has neither an
  axis nor two ends — and the chain stays where it was.

## The vocabulary (#35)

`vocabulary.ts` reads the vocabulary out of `@rails49/r49`'s data file (`@rails49/r49/data.json`)
and is the **only place in `ui/` a class name comes from** — including the class
a new car is created as, which is the taxonomy's root rather than a literal `'stock'`. A hardcoded
class anywhere in `ui/` breaks the data-file→menu path while still typechecking. Rules, each stated in
detector's [`SPEC.md` § Parameters live in `config.yaml`](../../detector/SPEC.md#parameters-live-in-configyaml):

* **The root is required in the stored class and never rendered.** An unrooted class is a
  segment-prefix of no `detector.classes` entry and is dropped from the export — the
  unlabeled-car-as-background failure the completeness rule exists to prevent. So the menu offers
  the root's *children*, and every row carries the full dotted class.
* **A nested object is a subtype; anything else (`width_mm`) is a property.** The distinction is
  structural, which is what avoids a reserved list of key names.
* **Conformance is a warning here, never a parse error.** A car whose class names no vocabulary
  entry draws in red with the class beside it, and the archive opens exactly as before — a format
  that refused files over a pruned vocabulary would punish vocabulary edits. The exporter is where
  the same mismatch becomes fatal.
* A **submenu row is opened, never chosen** (Shoelace does not select a parent), so a subtype with
  subtypes of its own repeats itself as the first row of its own submenu ("loco (unspecified)") —
  "kind unknown from the photograph" is a real answer and must stay reachable.

## Completeness (#36)

`labeled_complete` is the only place in the format where a human asserts something about **absence**
— no car in this image is unlabeled — and it is the one gate on detector training.

* `EditSession.setComplete` is the **only** place `true` is ever written, one history entry per
  toggle, and the editor calls it only from the checkbox. Nothing computed may stand in for it: an image whose labels are all `proposed` is
  byte-identical whether the user checked every one or clicked accept-all blind, so an accept-all
  must never set it.
* **Deleting a car clears the flag, in the same entry** (`SPEC.md` § Labeling completeness). Nothing
  can tell a label deleted off background from one deleted off a car still in the photograph, and a
  flag surviving the second case exports an image teaching the detector that cars are background.
  Setting is the claim only a human may make; clearing withdraws it and asks again. Deletion alone
  clears — adds, drags, and reclassify do not.
* The thumbnail-bar badge is a **readout, not a second control**: a toggle on a 64px thumbnail would
  let a click aimed at selecting an image assert completeness by landing a few pixels off.
* An image marked complete with **zero** cars is a valid all-background sample and warns about
  nothing.

## Checked points (#438)

A [checked point](../GLOSSARY.md#cars-and-labels) is a person's word that the labels are right at one
place in an image, given after a model disagreed. The session owns them, in the image's `checked`
field, and writes them through the history like any other edit.

* `EditSession.addCheckedPoint` and `removeCheckedPoint` act on the image on screen, one `image`
  entry each. The last point removed takes the `checked` key with it, so an image with none is
  written without the key.
* `addCheckedPoint` keeps a point inside the image, `0 ≤ x ≤ width` and `0 ≤ y ≤ height` of
  `camera.resolution`, as r49's validator requires: it moves a point outside to the nearest point
  of the image. A phantom's box at the image's edge can have its centre outside.
* **A car label edit removes the checked points in its box**, in the same entry: adding a car,
  moving one, or deleting one. A point is removed when it lies in the box the label had or the box
  it has now (`carCovering`). One undo brings back the label and the point together. A point never
  vouches for a label it was not set on.
* A drag checks once, on release, against the labels it began with. A point the car only passed
  over stays, and so does every point under a cancelled drag.
* Reclassifying a car, `labeled_complete` and track edits remove no checked point.
* A checked point carries an optional `reason` (#462), one of `CHECKED_REASONS` from
  `@rails49/r49`, in that order. The editor takes the list from the package and keeps no copy.
  `addCheckedPoint(at, reason?)` writes a point with no `reason` key when none is given, so a point
  with no reason stays valid and an archive whose points have none opens and saves unchanged.
  `addCheckedPoint` returns the point it wrote.
* `EditSession.setCheckedReason(filename, at, reason)` changes the reason of the point at pixel `at`
  of any image, or removes the key for `null`, as one `image` entry. It names the image because
  the queue's reason step comes after the check has gone on, perhaps to another image. A pixel with
  no point, or the reason the point already has, writes nothing.
* A point that a car label edit leaves keeps its reason.
* The editor sets one with the key that says the label is right, then offers the reasons, and draws
  and removes them while a findings file is open (#441, #462): § The editor steps through a
  findings file. The menu on a checked point has a **Reason** submenu with each reason and **No
  reason**.

## The calibration gate

* The rail's Tools group holds the tools the view offers (§ The four views), chooses the tool a
  click means and **disables the labeling tools while DPT
  is unresolved, with the reason as their tooltip** — naming DPT, not the width rectangle: car width is derived from DPT
  rather than stored, so an uncalibrated archive cannot draw the rectangle that is the only
  feedback a label covers the car.
* The gate is on **existence, never completion** (`SPEC.md` § Labeling Workflow): `getDPT` returning
  a number *is* the gate. It is enforced twice on purpose — the rail disables the buttons, and
  the session demotes a live tool back to the view's first tool after every change — because DPT can vanish
  through an **undo**, which no disabled button can stop.
* The **sensor** tool is gated with the car tool, one step beyond `SPEC.md` § Labeling Workflow — a
  sensor point needs no DPT to draw, but #31 asked for both. The **track** tool is gated because the
  rule's constants are in gauges, and the **ruler** because a length in mm needs DPT (#415). The
  **block** tool is not gated: in an archive with no DPT its click is refused with the reason
  (#1897). `needsDpt` is per tool in `tools.ts` if that is revisited.
* Sensors are **per layout**, carry **no provenance** (no model can propose where a human wants an
  answer), and their snowflake ids live in a namespace never compared with label ids. A sensor is
  placed unnamed: `name` is optional passthrough, never auto-generated, and the UI shows the `id`
  in its place.

## `rr-viewer` is shared, and that is load-bearing

The same component backs the editor and the live view, both showing `src` as an `<img>`.

* **The media and the overlay resolve to one box, by construction** (#41). Both cover the container
  and fit their content by the same rule — `object-fit: contain` against
  `preserveAspectRatio="xMidYMid meet"` — over a viewBox that is the **media's own pixel grid**.
  Two boxes fitted independently coincide only by luck; that drift is what let a sensor slide off
  its track as the window was resized.
* The authored frame (`camera.resolution`) reaches that grid through the `g.frame` scale
  (`geometry.ts` § `overlayFit`): everything drawn and every coordinate emitted is in the frame the
  manifest is written in (`SPEC.md` § Output encoding), **not** the image's own pixels. When an
  image is a different shape than the declared resolution, no mapping is correct (nothing records
  the crop); the defined answer is that the frame is **stretched** to cover the photograph, and the
  viewer emits `rr-media-frame` so the editor can warn (`.frame-warning`, which blocks nothing).
  Silently absorbing the mismatch is forbidden (#41).
* The viewer **reports pointer gestures and authors nothing**. It emits `rr-pointer-down`/`-move`/
  `-up`/`-cancel`/`-contextmenu` with coordinates already converted to **image pixels**, via
  `createSVGPoint` + the inverse of the **content group's** `getScreenCTM` (the group's user space
  is the authored frame) — **never a hand-rolled subtraction of `getBoundingClientRect()`**, which
  ignores the letterbox and is right only when the viewport matches the image's aspect ratio. The
  same matrix yields `imagePxPerScreenPx`, which converts grab radii and measures `symbolSize`.
  Deciding what a gesture means is `EditSession`'s job; the arithmetic is in `geometry.ts`. The v3
  machinery that mutated does not come back.
* `symbolSize = SYMBOL_SIZE_SCREEN_PX / ctm.a`, recomputed by a `ResizeObserver` off the **content
  group's** CTM (a ratio from the SVG's bounding rect is wrong by the letterbox), keeps annotations
  a constant screen size.
* It draws what it is given — `cars`, `calibrationPoints`, `sensors` from the manifest, and
  `detections`/`sensorStates` from the live view's loop — never writing any of it. Order is a
  claim: cars **first**, then the detections over them (a prediction is read *against* a label),
  then points and sensors over both. Their rectangles are the overlay's only area fills, and a
  point or sensor on a car must not be tinted over.

## Zoom is one transform above the overlay (#44)

* `rr-editor-view` owns a nullable **rect of the authored frame**; `rr-viewer` applies it to a layer
  carrying the media **and** the SVG. That placement is the whole feature: two children of one
  transformed box stay one box by construction (#41), and because `getScreenCTM()` walks up through
  it, `imagePxPerScreenPx` and `symbolSize` are zoom-aware with **no arithmetic changed anywhere** —
  annotations stay 36 screen px, cars stay 2.09 track widths, the grab radius stays 14 screen px.
  `hitTest`, `carUnderPointer`, `carCovering`, `dragHandles`, `dragTo` and `isClick` needed no edit,
  and a zoom implemented by moving the viewBox and transforming the media separately would undo #41.
* **`null` is fit** — the absence of a zoom, not a rect covering the frame. Zoom is **view state**:
  it records nothing, `SPEC.md` § Undo and redo already names it among what undo does not restore,
  and it survives an image change and a live chain. A new session drops it.
* The rect→transform, the pan clamp, the cap and the reveal decision are pure and live in
  `geometry.ts`; jsdom can prove all of them and **cannot** prove the transform lands on screen —
  `tests/rr-viewer.test.ts` stubs the CTM, so a viewer test shows the property was applied and
  nothing more. Do not describe a test here as visual verification.
* A **pan is measured on the glass** (`originalEvent.clientX/Y`), the one gesture in the editor that
  is: panning moves the transform image coordinates are reported through, so a delta taken from them
  would measure the pan's own effect.

## `geometry.ts` holds the arithmetic, because a component cannot be tested

jsdom does not lay out or paint, so anything left inside a Lit element is covered by nothing — and
by decision (#109) nothing is coming to cover it. Put new editor geometry here, not in the component
that happens to need it first. Rules it encodes, each wrong somewhere if reimplemented:

* **No scale lookup.** The ratio cancels out of `DPT × STANDARD_WIDTH / STANDARD_GAUGE`, so a car is
  2.09 track-widths wide in every scale. `carWidthPx` itself is **re-exported from
  `detection.ts`** rather than implemented here, so the width the findings queue matches with and
  the width the editor draws cannot disagree.
* **Objects draw at world sizes; annotations at screen sizes.** A sensor is one track width across
  (`trackWidthPx` *is* DPT: px/mm × gauge_mm) and a car is 2.09, so both shrink with the
  photograph; labels, crosshairs, markers and endpoint handles stay constant on screen. `rr-viewer`
  holds both: `dpt` for world sizes, `symbolSize` for screen ones.
* **Tolerances are screen pixels**, converted with `imagePxPerScreenPx` — a grab radius belongs to
  the mouse, not the photograph — but a radius is a **floor, not a cap**: a world-sized symbol is
  grabbable across its whole footprint. `sensorDiameterPx` is shared by renderer and hit-test so
  the two cannot drift.
* **A coupler is exact coincidence.** Nothing about a coupling is stored; a proximity test would
  fuse cars placed separately. `hitTest` and `couplerPoints` apply the one rule, so what draws as a
  coupling is exactly what grabs as one.
* **Three questions, deliberately not one**, all off the same `HitScene` so they can never disagree
  about what is on screen. `hitTest` is what a gesture can **grab** — a car's body grabs nothing.
  `carCovering` is whether a pixel is already **labelled**, a claim about the image, asked only by
  the car tool's first click (#43). `carUnderPointer` is which car a gesture is **aimed at**, a
  claim about the pointer, asked only by the menu (#45). The last two measure the same rectangle in
  the span's own frame — a diagonal car across its axis, not across a bounding box half again too
  big, boundary inside — and differ only in the fingertip floor, which the pointer's question has
  and the image's must not: widening `carCovering` would refuse a chain start across a band of
  demonstrable background, which in a yard photo is the gap between parallel tracks.
* `hitTest`'s `kinds` parameter **narrows the search, not the answer**. Nearest-wins has already
  discarded everything the winner beat, so filtering the *result* loses a sensor standing just
  behind a car end. Passing a scene with `cars: []` would work and is wrong for the same reason the
  three questions share one scene.
* One `DEFAULT_GRAB_RADIUS_SCREEN_PX` for every tool — it describes the pointing device, not the
  object. `CLICK_SLOP_SCREEN_PX` is smaller (hand tremor, not aim), and `isClick` keeps a swipe on
  a phone from placing a point.
* `dragHandles` turns a hit into the **list** of points a gesture moves — the coupler case, and why
  one entry can cover several objects. `dragTo` applies the same delta to each handle's
  *pointer-down* position: measured from the press so the grab offset survives, identical across
  handles so coupled ends stay on one pixel.

## Right-click is a state branch, and the menu knows nothing

* `rr-editor-view` hands `rr-pointer-contextmenu` to `EditSession.rightClick`: a subject for the
  menu when idle, end-the-chain while chaining (`SPEC.md` § Right-click is state-dependent). Undo is
  state-dependent against the same states, inside `EditSession.undo`.
* The native menu is suppressed **in the editor, not in `rr-viewer`**, and for every right-click —
  inside the labeling surface the gesture is the editor's whatever it lands on. `rr-live-view`
  shares the viewer, does not listen, and keeps the browser's menu.
* `rr-context-menu` renders rows and reports which was chosen; it never learns what the object is.
  The session names the subject and the editor maps it to rows (`itemsFor`); empty image opens no
  menu at all.
* **A car's subject is its body, and the subject is one object** (#45). `rightClick` resolves it
  **topmost drawn first**: `hitTest` for sensors and calibration points only, then `carUnderPointer`
  for the area. Car ends are not asked about at all — a shared handle is two cars at one pixel, so a
  hit there must fall through to the area or right-clicking a joint opens nothing — and a sensor
  inside a car's rectangle, the normal case, stays reachable because it is drawn over the car. Two
  cars covering a pixel is the zero-area seam of a coupling; the first in scene order wins.
* Rows are therefore **verbs and name nothing**: `delete`, `reclassify:<class>`. A row that only
  opens a submenu uses a separate prefix (`reclassify-group:<class>`) — an id identifies a row, and
  two rows sharing one defeats that. `MenuSubject` is its own union, not a `HitTarget`: a
  `HitTarget` means *what a gesture can grab*, and a body grabs nothing.
* Delete is **one entry scoped to what it deletes**: `layout` for a point or sensor, that image's
  record for a car. A calibration-point subject carries the pixel it was opened on
  (`_pointIsStillAt` in the session, the same staleness guard the calibration dialog uses) — an undo landing while
  either is up can slide an index onto another point. Cars and sensors carry an `id` and need no
  guard.
* Right-click shares the pointer stream with the left button: the editor **ignores presses and
  releases whose `button` is not primary** (otherwise the press that opens the menu also runs the
  click path, and a secondary release ends a left drag mid-gesture), and the menu **swallows its
  own dismissing press** (so closing a menu over empty image places no point).

## Markers are modules, not elements

Custom elements break the SVG namespace when nested in `<svg>`, so `calibrationMarker.ts`,
`sensorMarker.ts`, `carMarker.ts`, `trackMarker.ts`, `rulerMarker.ts`, `zoneMarker.ts` and
`checkedMarker.ts` are plain-export modules whose exports (renderer, defs where needed, styles)
**must be used together** —
the module boundary is the encapsulation. Each object type is unmistakable in both shape and colour,
a requirement rather than taste (`SPEC.md` § Reference points: authored by different tools, meaning
different things); README carries the exact exports and glyphs. Two rules that don't show in the
README table:

* `renderCar` takes the **DPT**, not a width — the 2.09 derivation lives in `geometry.ts`, and a
  caller passing a number would be a second place to get it wrong. A `null` DPT draws the chord and
  handles with **no rectangle**: there is no derived width to claim, and authored cars must stay
  visible after a calibration point is deleted. `renderDetection`, beside it in the same module,
  takes the opposite: a `Detection`, drawn at the width the *model* predicted (#85).
* `marker.ts` is **gone** (#85). Its glyph set — `track`, `train`, `coupling` — was the CNN's label
  vocabulary, and nothing could produce a `MarkerData` once the live view stopped classifying
  points. Do not reintroduce it: L0 is a box and L1 is a state on the sensor that already exists.
* Labels flip inwards at a frame edge through the shared `placeLabel`. A sensor's name does not
  use it: the name sits to the right of the diamond, level with the sensor, and goes on the left
  near the right edge (#420).
* `checkedMarker.ts` draws a checked point (#441) as a white tick in a dark disc. White stands
  apart from the crosshair's cyan, the sensor's amber, the car's magenta, the track's green and the
  findings' colours, and no other marker draws a tick.
* `highlight.ts` spans them all: one white glow, on the group, for whichever object a reveal
  points at. Its class and its styles are used together like every other pair here. White because
  each type's own ink is a requirement, so a coloured highlight would read as another kind of
  object.

## Absolute asset paths

`base: '/'` in `vite.config.ts`, and `setBasePath('/shoelace')` in `rr-app.ts` matches it. Changing
`base` means changing both.

It was `/ui/` while the app shared the apex with a landing page; the app owns its origin outright
now (rails49/control#47).

## L1 is the service's

The page computes no L1. `occupancy.ts` holds only its shape, `SensorState` and `UnknownReason`, in
which the occupancy service's answers arrive (`occupancyService.ts`).

**`occupied` carries `confidence`, and the covering `detection` only where there is one.** Geometry
over L0 answers with a box; a classifier answers with P(occupied) and no box at all (ADR 0022), so
the number is the part every occupied state has and the box is the extra. `clear` carries nothing.

**`unknown` has two shapes, and that is a compile-time check.** A cause *this page* found is one of
the closed `UnknownReason` set, which `sensorMarker.ts` words in a total `Record` — adding a cause
is a type error there. The set holds the two causes this page finds about a service: its answer
cannot be read (`no-service`), or it named no state for a sensor (`not-reported`). A cause the
occupancy service found arrives as `serviceReason` and is shown as sent (#331): this page cannot
enumerate the service's causes, and rewording them would be inventing a vocabulary for somebody
else's measurement.

## Frames and results come from sources (#330)

`rr-live-view` owns a loop; it owns no camera, no model and no drift check. The loop asks a **frame
source** for a frame and then a **result source** for that frame's L0 and L1, both declared in
`ui/src/liveSources.ts`. The occupancy service is both (`occupancyService.ts`); tests hand in
stand-ins.

* `FrameSource` — `start()`, `stop()`, `next()`. `next()` resolves with the next frame and with
  `null` once the source has stopped, which is the loop's **one** way out. It is also the loop's
  pacing: the service waits on its poll. A source that resolved synchronously would spin the loop in
  microtasks and starve every timer on the page.
* `ResultSource` — `open()` answers with the message to show or `null`, `close()` releases the
  connection, and `resultFor(frame)` answers with L0 and L1. It **never rejects**: a frame that
  fails is one frame, and the loop must keep running and report `unknown` for it rather than
  freezing the last answer on screen. The loop does not bet the session on that contract either — a
  rejection is logged and the frame skipped. `open()` after a `close()` is a **new session**: a
  source the app holds across mounts is handed back on the next one.

**Nothing is acquired for a session that is over.** `connectedCallback` checks that its session is
still the current one after `start()` and after `open()`, so a view left while the source was
starting opens nothing.

**A frame is a picture, and the source brings the layout** (#331):

* `SourceFrame.src` is an object URL `rr-viewer` shows through its `src`. The **source** created it
  and the source releases it; the view holds only what to show, and nothing reads pixels back out of
  the viewer.
* `ResultSource.layout` is the sensors, the `resolution`, the DPT, the tracks and the calibration
  points the answers are about, and it is a **getter the view reads every frame**. A service
  re-reads its manifest whenever its event stream reconnects, and a sensor that moved has to reach
  the viewer along with the state keyed on it. So an unsaved edit in the editor cannot move what the
  live view draws.
* **Nothing stands in for a layout the source has not got** (#353). On mount before its first
  `open()` returns, and for as long as its manifest will not read, the view draws **no sensors**,
  gets DPT `null` and the default resolution. The archive bound in the editor is the service's own
  copy carrying whatever the editor has not saved, so drawing it would publish an unsaved edit as
  the service's answer.

**`SourceFrame.fresh: false` is a turn that carried no new picture.** The service answered, and the
answer held no frame: it has none, or the request failed. The last picture stays up, and the answers
that came with it are written as usual. That last part is the point: every sensor reads `unknown`
with the source's reason instead of the previous frame's answers freezing on screen, which is the
failure mode #341 named for a source that cannot answer. `FrameResult.notice` is the reason,
rendered as a notice and cleared by the next answer, and `FrameResult.detections` **absent** means
no L0 was published at all — no boxes — where an empty list means a model looked and found none.

**The view shows the service's judgement.** It shows no drift banner, recorder, alignment readout,
or model and DPT notices: the service publishes states this page cannot withhold, and its drift
state arrives with each answer. The source's `open()` error is shown as a notice that the service
could not be read.

**The service delay is a reading on the band** (#1879). While the live view's last answer brought
`delays`, `rr-app` puts a `look-reading` on the band's right: "Service delay 45 / 212 ms", the median
and the max. Its tooltip gives the median, the max, the mean and the local time of `since`, when the
period began. With no `delays`, and outside Live, there is no such reading. Nothing is drawn over
the picture.

**The live view's controls are on the rail** (#1878). Nothing is drawn above the picture but the
notices. While a service is found, `rr-live-rail` puts one group, Live, on the rail below the views:
the Details switch, the Classifier switch, the Detector switch, a detector interval field in
seconds, and Reset delays, a `look-command`. `rr-app` hands it the `details` the live view's last
answer brought (`rr-details-change`), and keeps whether Details is open and the last refusal, both
cleared each time Live opens. The Classifier switch is shown only where `classifier` has a `paused`
boolean: it is on while that is false, and a change sends `PUT /live/classify-paused` with the other
state. The Detector switch and the field under it are shown only while the service's `detector` is
`ok` with `every_s`, which the field shows. Detector is on while `detector.paused` is false, and a
change sends `PUT /live/detect-paused` with the other state. Each switch shows the state the service
last sent, so a refused change puts it back. Reset delays sends `POST /live/delays/reset`.
The field sends `PUT /live/detect-every` on Enter or when it loses focus, unless it holds the
interval in use; an empty or non-numeric entry sends nothing and the field shows the interval in use
again. A refused or failed write shows a refusal notice in the live view, in the danger colours,
with the service's `error`, or its status where it sent none. That notice stays until the next
write, not only until the next answer, and a refused interval puts the one in use back in the field.

**`sources` is read on connect.** The loop and the source's lifetime hang off one mount. With no
`sources` the view runs nothing.

**One object is both sources.** A service answers with a frame and its results together, so `rr-app`
hands the same object in twice; a frame may carry data only its own source reads, which is why
`SourceFrame` is a floor and not a ceiling.

`tests/rr-live-view.test.ts` drives the view with stand-ins: a frame source and a result source
apart, and one object shaped like a service — the picture through `src`, the layout re-read every
frame, a turn with no new frame, Details and its divider, the refusal it is handed — and the
real `occupancyService` over a stubbed `fetch` for Details and the alignment.
`tests/rr-live-rail.test.ts` holds the rail's controls to what they show and send, and
`tests/rr-app.test.ts` checks that they are on the rail in Live alone and reach the live view.

## An occupancy service is found at `/live` and read in one place (#331, #333)

The page asks `/live/archive/manifest.json` once, when `rr-app` connects. **Only a JSON content type
counts as a service**: a static host answers every unknown path with 200 `text/html`, so
`response.ok` alone would find one there. A JSON 404 whose `error` is `archive/none` is a service
with no archive (#382). Any other answer, and any network failure, is no service, and the page says
`NO_SERVICE_MESSAGE` and offers nothing else. `liveContract.ts`'s `findService` returns a `FoundService`,
not a boolean; for an archive it carries the **`Response`**, so the version in its `ETag` is read
before anything is loaded.

`/live` is one constant and not a setting. The page is served by the occupancy service it watches,
so the service is always on the page's own origin, and a base somebody could type would be a second
way for the page to be wrong about what it is watching.

**`liveContract.ts` is the only file that names the wire.** The paths, the part names (`json` and
`frame`), the field names, the version, the five-second timeout, and the methods, headers and
refusal statuses an archive is written back with (#333), the align's request and refusal
fields (#410), and the delays reset and the detector interval write (rails49/occupancy-service#188)
are there, and `readLatest` is one
function over `response.formData()` — the browser already has a multipart parser, and the hand-rolled
one in rails49/control#950 exists only because WebKit refused that type there. If `formData()` turns
out to fail on a real iPhone (#331's human step) that function is the one place that changes. It
throws a `LiveError` naming what was wrong, and the payload is validated field by field: this is the
network, and a field of the wrong type otherwise reaches a sensor marker or a box drawn at `NaN`.

**`occupancyService.ts` is one object that is both sources.** The service answers a frame and that
frame's L1 together, so two sources would mean two requests for one answer and L1 that could belong
to a different frame than the picture under it. The rules it keeps:

* **It never rejects.** Every failure — a non-2xx, an answer that is not the multipart form (this
  page's own HTML from a proxy whose service is down), a malformed body, a wrong version, a request
  with no answer in five seconds, a frame that will not decode — becomes one answer in which every
  sensor reads `unknown` (`no-service`) under the notice "Cannot reach the occupancy service". The
  detail goes to the console, and it asks again after about a second. The frame it hands over is the
  one already on screen, marked `fresh: false`.
* **An answer with only the `json` part is the service having no frame.** The picture on screen
  stays, with no boxes, under the notice "No picture from the camera", and each sensor reads
  `unknown` with the reason the service sent for it. `LIVE.md` has the service wait about a second
  before answering so, and has `after` wait up to about a second for a new frame, so the service
  paces the loop and this object adds no pause of its own.
* **A frame the service did not score is drawn as any frame** (#1877). While track power is off or
  the classifier is paused, the service answers each new frame with no scores, and each sensor reads
  `unknown` with the reason the service sent. The picture keeps moving, with no notice.
* **A frame is new when its id *differs* from the last, not when it is greater.** The id is the
  service's token, sent back as `after` unchanged, never parsed or ordered — so a service that
  restarted and numbered from scratch recovers on its next answer rather than being ignored for the
  rest of the session. An answer repeating the id is not a frame and it asks again.
* **`next()` resolves only once the frame has decoded**, so asks cannot outrun a slow device. Each
  object URL is released when the next frame replaces it on screen, and on leaving. Nothing reads
  pixels back out of `rr-viewer`: the frame goes in through `src`.
* **L1 on screen comes only from `latest`**, so it always belongs to the frame shown. One
  `/live/events` connection is held and **no message is read from it** — L1 arriving there would be
  about another frame. What the stream is for is the *connect*: every connect after the first
  re-reads the manifest, because occupancy-service#7 drops every event client after a save and a
  connect is therefore the full list of sensors. A failed re-read keeps the held manifest, which was
  true a moment ago. A connection that closed for good — which a non-200 answer does, and
  `EventSource` does not retry — is reopened after a few seconds.
* **The manifest is the service's**, validated by `R49Archive.setManifest`, and it is what
  `ResultSource.layout` reports. So an unsaved edit in the editor cannot move what the live view
  draws, and a sensor the manifest does not have is not drawn and so is not answered. Until that
  manifest has been read there is **no layout at all**, and the view draws nothing rather than the
  bound archive (#353) — see § Frames and results come from sources.

**Details shows only the current answer** (#332). While the panel is open the object asks with
`patches=1`, and each result carries the answer's optional fields as `details`, with every patch as
an object URL that the next answer releases. A field the service did not send, or sent in the wrong
shape, has no line or column. An answer with no frame carries no patches and keeps what it sent,
such as `camera`; a failed answer carries no details at all. From `delays` the panel shows the
slowest frames of the period as a Slowest table and the service delay split by what else ran, one
line per `by_load` row sent; a row the service did not send has no line, never a zero
(rails49/occupancy-service#188). The Rate line holds only the service's, the camera's and the
detector's rates: the page measures no rate of its own.

**The overlay is drawn through the service's alignment** (#409). The service's sensors, tracks,
calibration points and L0 are in reference pixels, the pixels of the archive's `images[0]`. Where an
answer's `drift` carries an `alignment`, `rr-live-view` draws them through it with `alignment.ts`'s
`alignOverlay`: a position through the homography, a track's heading and a box's angle through its
local linear part, a box's length and width kept. An alignment whose error is past the tolerance
is drawn through as well. A failed fit, an unmeasured drift and an answer with no `drift` draw them
as the manifest has them. Reference and frame pixels are both taken as `camera.resolution` pixels. `drift` comes
with every answer, so this holds with Details closed.

**A divider sets the Details panel's height** (#398). While the panel shows, look's `look-gap` sits
between the picture and the panel, on `--sl-color-neutral-200`. A drag sets the panel's height,
measured from the view's bottom edge. It is held to a least of 96px and to what leaves the rest of
the view 192px (`detailsHeight.ts`), and the same limits hold when the window changes size. Until
the divider is first dragged the panel is as tall as its content, up to 40% of the view. Once
dragged, its content scrolls in it. The height is kept in the browser's `localStorage` under
`occupancy.details`, and a reload brings it back. A browser that refuses the store opens the panel
at its undragged size. `rr-live-view` hands the height to its stylesheet as `--details-height`.

**The page opens the archive the service serves** (#333), in `rr-app._lookForService`:
`R49Archive.load` reads it through a `ServiceFiles` on the service's `archive/`. The check's answer gives the `ETag` and
the load reads the manifest again — two reads, deliberately, since the version has to be the one this page is saving *against*
and a save landing between them is exactly what `If-Match` is for. Images follow one at a time, as
they are asked for, and § Saving goes to the occupancy service has where a save goes. A manifest that will not
load is a failed load like any other, with the same toast; the live view still watches the service,
since finding one and loading its archive are different questions.

**A service with no archive gets a fresh one** (#382). `findService` reads the manifest's 404,
`{"error": "archive/none"}`, as `FoundService`: `railroad` a name, absent where the archive's path
does not depend on the railroad, or `null` with none loaded. With none loaded, `rr-app` hands the
editor `NO_RAILROAD_MESSAGE` and opens nothing. Otherwise it reads one frame through
`serviceCamera.next()`, sizes it with `imageSize`, and opens a fresh archive named for the railroad
(empty without one) at that size, with that frame as its reference image, on a `ServiceFiles` that
is `creating`; with no frame it says so instead. The
required-metadata gate opens the settings dialog, and `rr-settings-close`, sent on the dialog's
`sl-hide`, saves at once. A fresh archive is not saved while the dialog is open or the gate still
asks for something. Its first save creates the archive, as § Saving goes to the occupancy service
says. A 412 on the create says another page created it first and reloads; a 422 quotes its rule.

**The page holds only the service's archive** (#381). It offers no New, no Open, no Save to a file,
no download and no device camera, so nothing leaves the service. Add Images from Files
adds to the service's archive.

**A frame from the service is stored in the reference image's pose** (#410). Before the add,
`rr-app` sends the frame through `serviceAlign.ts` to the service's `POST /live/align`, and stores
the JPEG it answers, so a picture from a camera that has moved lines up with the sensors and tracks
drawn in the reference image's pixels. The answer is the frame's size, so the size rule still holds.
With nothing to measure against, the service answers the frame unchanged. The service aligns
against its own copy of the archive, so a frame added before the first save is aligned against
what the service holds. A refusal adds nothing and is a warning toast naming
the service's reason. The align makes no history entry, so one press is still one.

The add goes through `imageAdd.ts` under a `capture_<id>.jpg` name. It is **one history entry**,
which autosave writes, and the toast names the file. **What the live view draws does not change**
until that save: it draws the service's manifest. A press while an add is running adds nothing;
`rr-app` holds that guard, because it is what knows an add is in flight. A read-only service adds
nothing and says why.

**The editor's camera button adds the service's next frame** (#381). On a service page
`rr-editor-view` sends `rr-frame-capture` for it instead of opening the device camera, and
`rr-app` takes the frame from `serviceCamera.ts` and adds it as above, align included.
`serviceCamera.next()` asks `latest` with `after` set to the last `frame_id` it saw, and asks again
on an answer repeating that id, so the frame is newer than any the page has seen. Its `watch` asks
every `WATCH_INTERVAL_MS` whether the answer carries a frame, which is what disables the button; it
runs only while the editor is shown on a writable service page. It decodes nothing.

`bin/live-stub.mjs` is a stand-in service for checking this by hand on a device, and serves the built
page from the same origin because `/live` has to be. It is not the service — occupancy-service
is — and `README.md` § Checking the live view against a service has the commands.

## `diagnostics.ts` matches the model's boxes to the labels (#87)

`ui/src/diagnostics.ts` is the scoring, and it is pure — same reason `geometry.ts` is: jsdom lays
nothing out, so anything left in a Lit element is untestable. Rules that are decisions rather than
implementation:

* **The car-box geometry it builds on is `detection.ts`'s**: the `Detection` shape, `carWidthPx`,
  `boxCorners` and `polygonIoU`. Scoring belongs to whoever is evaluating, and here that is the
  editor's findings queue.
* **Matching is confidence-ordered greedy assignment over oriented-box IoU**, not nearest centre.
  The case that decided it is in the tests: a box lying *across* a car sits at zero centre distance
  and reads as a perfect match, where overlap correctly calls it a phantom over a missed car.
* **`duplicate` is a separate kind from `phantom`.** The matcher's first run against a real archive
  showed the detector emitting two or three boxes per car — 48 duplicates against 29 genuine
  phantoms on `cars-0-10`. Both are false positives and a scorer counts
  them alike, but they are different faults: a phantom is the model seeing a car in the ballast, a
  duplicate is nothing having deduplicated the output. Collapsing them reports "77 boxes over
  nothing" and sends the reader looking in the wrong place. A duplicate **carries the label it
  duplicates** so `findingBounds` can frame both — that is not a claim it matched; the kind says
  otherwise.

  **The cause was found and fixed** (#107): `end2end`'s `TopK` selects the top 300 slots and
  suppresses nothing, at fp32 and INT8 alike. detector's decode now suppresses duplicates
  before returning L0, so this count should read near zero against a current model — **keep the kind
  anyway**. It is the only thing that would show the suppression regressing, and it distinguishes
  the two faults that a single "false positive" number cannot.
* **The polygon IoU is `detection.ts`'s**, not this module's, beside `boxCorners`: one winding rule
  for the corners drawn and the corners matched.
* **Matching is width-normalized**, the same substitution L1 makes and for the same
  reason: a label's width is *derived* from DPT rather than authored, so scoring the predicted width
  would charge the model against no ground truth. The raw ratio is reported, never matched on.
  Matching keeps the raw length: L1's margin (#337) is not added here.
* **`AGREE_IOU` is 0.7, deliberately not mAP50's 0.5.** At 0.5 a box half the car's length scores as
  agreement — two equal-width rectangles sharing half their length have exactly IoU 0.5 — and nobody
  looking at that picture would say the model agreed. It is a legibility threshold; no published
  figure depends on it, and it is **not** the automated model gate SPEC says not to invent.
* **The vocabulary is "agreed", never "correct" or "accurate".** This measures one model against one
  archive's labels. detector's `SPEC.md` § Accuracy makes a generalization estimate a property of a held-out
  protocol over a corpus that does not exist yet.
* **`KIND_COLOR` lives here**, not in a component's `static styles`: the same hues colour the
  findings queue's card **and** the ink passed to `rr-viewer` as a value, so they cannot come from a
  stylesheet.

## Review lists the box's copy of the corpus (#463)

A person who cleans the corpus opens the editor on their box and sees every archive of the
[box's copy of the corpus](../GLOSSARY.md#boxs-copy-of-the-corpus) with its count of findings. They
pick no file. `serviceCorpus.ts` reads the copy through the service's `<base>/corpus/` routes
(occupancy-service's `LIVE.md` § `<base>/corpus/`), whose paths and fields `liveContract.ts` names.

* At page start `rr-app` loads the predictions file and the scored-positions file of the newest
  model tags (`loadFindings`), each with the model tag the service names. Where the service serves
  either, the rail has Review; where it serves neither, there is no Review. A file the reader refuses
  is left out, and its error is the editor's `findingsRefusal`.
* Each switch to Review saves, then reads the copy again (`readCorpus`) and counts each archive's
  findings (`countFindings`): it reads each archive's manifest and label files through its list of
  files, with no image, and makes its queue against the two files as `findingsQueue` does. An
  archive that will not load is counted as not read.
* `rr-corpus-list`, beside the editor, shows the commit the copy is at, the model tag of each file,
  and the archives, most findings first, then by path. The archive open is marked.
* Picking an archive saves the one open, then opens the corpus archive through its own face
  (`openCorpusArchive`: the manifest's `ETag`, then the load, as for the box's archive). The editor
  keeps the files and goes to the archive's first finding. An edit that did not save keeps the page
  on the archive open and says so.
* While a corpus archive is open, Setup and Label work on it and saves go to its face. The band's
  `look-reading` names it, `corpus <path>`. The rail has no Live and no Reference group, Label has
  no capture (`rr-editor-view`'s `capturable`), and a layout save keeps the id: the corpus allows a
  layout corrected under the same id. Setup offers no sensor tool, so no `sensors.json` is saved:
  an archive in the corpus has no sensors file. Both follow `EditSession`'s `corpus`. The rail's
  Corpus group has `#corpus-back`, which saves and opens the box's own archive again, and the rail
  has Live again.
* `rr-app` changes the path of the corpus archive, the files and the session together, once the
  archive to show has loaded (#1946). Going back, the corpus archive stays open and named until the
  box's has loaded, and stays where that load fails or the service does not answer. Where the box
  has no railroad loaded, or no archive and a camera that sends no picture, no archive is open and
  the editor shows the sentence for it.
* Each request to open an archive has a number. A load that ends after a later request has opened an
  archive opens nothing, so the archive asked for last stays. A later request whose load fails
  stops no earlier one. A corpus archive whose load ends in Live opens nothing. A statistics
  row whose archive is open already is such a request too, and stops an earlier one. The corpus
  archive read again after `main` takes no number, and opens only where it is still the one open. A
  new reference image's archive opens only over the archive it was taken for.
* The archive open can be edited while another loads, so it is saved again after the load. Where
  that save fails it stays open, and the page says so. A corpus archive edited while it is read
  again is read once more.
* In Review the rail's Corpus group has `#corpus-main`, which asks the service to bring the copy to
  `main` (`POST <base>/corpus/main`), once the archive open is saved. It is off while that runs. On success the list shows the new commit, a corpus archive open is
  opened again, and the counts are made again. On a 409 the list names the files the service gives
  as not yet sent, and the copy stays at its commit. Any other refusal is a toast.

## Review shows the statistics table (#464)

A person who improves the classifier sees where it fails: by pose, by track, by DPT, by car class
and by distance from a car's end. `statisticsTable.ts` computes the table and holds no DOM.
`rr-statistics-table` shows its rows as given and counts nothing itself. `rr-app` puts it in
`rr-corpus-list`, under the archives.

* Each switch to Review, and each recount of the list, reads `GET <base>/corpus/statistics`
  (`readCorpusStatistics`; occupancy-service's `LIVE.md` § `GET <base>/corpus/statistics`): each
  archive's DPT, the hash of its reference image and its checked points. With the corpus list and
  the scored-positions file the service serves, that is all the table needs; it opens no archive. A
  service that does not answer it is logged, and the table is left out.
* A position is a column entry of the scored-positions file (`../docs/SYSTEM.md` § The
  scored-positions file). Its archive is found by `id` in the corpus list, and a position of an
  archive the copy does not hold is in no row. A false clear is a position labeled occupied that
  scores below the file's threshold; a false occupied one labeled clear that scores at or above it.
  Every row of positions gives the positions labeled occupied and clear, the false clears and the
  false occupieds, so a rate can be read from it.
* A position counts whatever its findings: one a checked point covers counts, and so does one of an
  archive that is not open.
* The rows, each group in order:
  * **Pose.** Archives that share a reference image (`reference_sha256`) are one pose, named by
    their paths. An archive with no reference image is a pose by itself.
  * **Track.** Per track of a pose, by the track's index in the layout.
  * **DPT.** By the archive's DPT in steps of one pixel, `16–17 px`, then `No DPT`.
  * **Car class.** By the class of the nearest car on the position's track (`car_class`), in
    alphabetical order.
  * **Distance from the car's end.** By `end_g` in half-gauge steps, `0.0–0.5 g`, `0.5–1.0 g`, and
    on. A step holds its lower end. A false clear in a step lies under a car, and a false occupied
    outside one, since `occupied` says which side of the end the position is on.
  * **Checked points by reason.** Every checked point of the copy, by reason: r49's
    `CHECKED_REASONS` in its order, any other reason alphabetically, then `No reason` for those
    with none.
* A position whose track holds no car (`end_g` and `car_class` `null`) is in no car class row and
  in no distance row. With no scored-positions file, only the checked points are counted.

### Picking a row narrows the queue (#465)

A person goes from a count to the cases behind it. Each row of positions carries a `RowFilter`
(`findingsQueue.ts`): the ids of its archives, its track, its car class or its step of distance,
whichever the row is by. A pose row names the archives of the pose, a track row those and the
track, a DPT row the archives of that DPT, and a car class row and a distance row no archive. The
rows of checked points by reason count no finding and cannot be picked.

* `findingsQueue`, given a row, holds only the classifier findings it counts: a finding of one of
  the row's archives, on its track, with at least one of its positions of the row's class or step.
  It holds no detector finding, since no row counts one. The order and the count hidden by checked
  points are the queue's as before, over those findings alone.
* `rr-app` holds the row picked. It counts each archive's findings of the row (`countFindings` with
  the row), and `rr-corpus-list` shows those counts in place of the whole ones and names the row.
  Where the archive with the most of them is not the one open, the page opens it as a pick from the
  list does. A row of one archive, such as a track row, opens that archive.
* `rr-editor-view` gets the row as `findingsRow` in Review, makes its queue with it, goes to its
  first finding, and `rr-findings-queue` names the row.
* Picking the row again, or the queue's **Show all** button, clears the row: the queue of the
  archive open and the list's counts are whole again. The row stays picked across a save, a switch
  of archive and a recount of the list, which counts its findings again.

## The editor steps through a findings file (#439)

A person who reviews steps through the findings of a run's predictions file, its scored-positions
file, or both (`../docs/SYSTEM.md` § Findings files), on the archive open, with every editing tool
live.

`findingsQueue.ts` makes the queue and holds no DOM. `findingsQueue` takes the manifest and the open
files:

* It keeps each file's entries whose `archive` is the manifest's `id`, and counts the rest
  (`predictionsElsewhere`, `scoredPositionsElsewhere`). An entry for an image the archive does not
  hold gives nothing. An archive whose DPT does not resolve has no findings.
* It matches each image's boxes at or above the predictions file's `confidence_threshold` against the
  labels as they are now, with `diagnostics.ts`'s `diagnoseImage`. A miss, a phantom and a pose-off
  are findings; an agreed box and a duplicate are not.
* A phantom's and a pose-off's score is the box's confidence. A miss's is 1 minus the highest
  confidence of any box in the file, below the threshold too, that the matcher would pair with the
  label (width-normalized IoU at least `MATCH_IOU`). With no such box the highest is taken as the
  file's `confidence_floor`, since the file holds nothing below it.
* From the scored-positions file (#440) it lists a position whose score is on the other side of the
  file's `threshold` from the label the run derived: a false clear scores below it on an occupied
  position, a false occupied at or above it on a clear one. Consecutive such positions of one kind
  on one track are one stretch, and one finding; a gap in `along_g` or another track starts a new
  one. A stretch's score is the distance of its worst position's score from its label, 1 for
  occupied and 0 for clear. The file's scores are compared with the file's labels, not with the
  labels as they are now.
* A classifier finding carries its track, its positions from the file, and the car labels under it:
  those whose box, at the archive's DPT, holds one of its positions. The stepper compares those
  labels with the manifest as it is now, for the findings in the queue and those a checked point
  hides (`hiddenStretches`). A finding with a label under it added, moved, deleted or given another
  class is struck: `findingsQueue` leaves it out for the session, even once the label is back.
* No finding is raised in an exclusion zone of the layout (#1892). A detector finding whose
  centre is in one is left out: the middle of the label for a miss or a pose-off, the
  box's centre for a phantom. A scored position in one is left out before stretches are formed, so
  it ends a stretch as a gap in `along_g` does. A zone's points are image pixels, as a track's are.
  Nothing counts what a zone leaves out.
* A finding covered by a checked point of its image is left out and counted (`hiddenByChecked`,
  #441). A point covers a miss or a pose-off when it lies in the label's box at the archive's DPT
  (`carCovering`), a phantom when it lies in the box the model gave, at the model's width, and a
  classifier finding when it lies within one patch width of one of the stretch's positions. The
  patch width is the patch's extent across the track, the scored-positions file's `patch.across_g`,
  times the archive's DPT. One point can cover findings of both models.
* Images go in order of their highest-scoring finding of either model, and findings within an image
  in order of score. The two models' findings are never merged with each other.

The stepping rules live in `FindingsStepper`, in `findingsQueue.ts`, a plain class with no DOM,
tested in `tests/findingsQueue.test.ts` by direct calls on an `EditSession`. It holds the queue,
the place, the struck findings and the checked point the last check set. `rr-editor-view` makes one
for each session and holds the zoom.

The place is the image on screen, its current finding, and the rank the image holds or last held in
the queue. After the queue or the image changed the place goes to the image on screen: the same
image keeps its finding, down to its last; another image starts at its first. A step past an
image's last finding goes to the next image's first, and back before its first goes to the image
before's last. From an image outside the queue, which is where an image whose last finding was fixed
ends up, a step on goes to the image now at its old rank and a step back to the one before. The
position counts the place's finding among all of the queue's. `sameFinding` tells whether two
findings of queues made one after the other name the same place. A step selects its image through
`EditSession.selectImage`, and the stepper tells its listeners of every change, as the session does.

`rr-app` holds at most one file of each model and passes them down to `rr-editor-view` as
`findingsFiles`, with the last refusal as `findingsRefusal` (§ State: props down, events up). The
editor gives the files and the row picked to the stepper. While the editor listens to it, the
stepper listens to the session, and after each change strikes against the last queue and makes the
queue again, so an edit that ends a finding takes it out at once. While a drag is in progress
(`EditSession.dragging`) it does neither: the place and the zoom stay, and the drag strikes on what
it leaves when it ends, as § Checked points says for the points. A stretch a car only passed over,
and one under a cancelled drag, stays in the queue. Whenever the current finding changes, by a step,
an image chosen from the strip or an edit, the editor sets the zoom to `queuedFindingBounds` of it:
for a detector finding `findingBounds`'s framing of label and box together, and for a classifier
finding the same padding around the stretch's positions. The viewer draws the labels as usual, plus
a detector finding's box in its kind's colour from `KIND_COLOR` and a missed label in the miss
colour, or a classifier finding's stretch as a line a gauge wide along its positions. A false clear
takes the miss colour and a false occupied the phantom colour (`FINDING_COLOR`). `rr-findings-queue`
shows each open file's r49 commit and its count for other archives, the finding's kind, score and
description, and steps with its buttons, `↓`/`j` and `↑`/`k`.

The label is right (#441): `c` with no modifier, or the bar's **Label is right** button, sets a
checked point at the centre of the current finding, through `EditSession.addCheckedPoint`, and
goes to the first finding after it that is still in the queue. The centre is the
label's middle for a miss or a pose-off, the box's centre for a phantom, and the stretch's middle
position for a classifier finding, so the point covers the finding it was set on. It is one history
entry; an undo takes the point away and the finding is back in the queue. After the check the bar
offers r49's reasons for the point just set, each a button with its digit key, `1` for the first.
A digit or a click sets the reason through `setCheckedReason` on the point's image, as a second
entry. The next step, by key or button, takes the offer away and leaves the point with no reason,
so a check without a reason costs no more keys than before. The bar shows the
archive's count of findings hidden by checked points. While a file is open the viewer draws the
image's checked points, a white tick in a dark disc over the sensors, and a right-click within the
grab radius of one names it before anything else; the menu's **Remove checked point** removes it
through `removeCheckedPoint`, and its **Reason** submenu sets or removes the reason. With no file open checked points are neither drawn nor reachable by
the menu. A scored-positions file passed down starts with no finding struck. A file the reader refused
is not passed down, and its error stays in a bar. The files stay when the archive is replaced,
which forgets the struck findings and the place and goes to the new archive's first finding.

That a finding lands on the pixel it names and that the zoom frames it is checked by hand.

## What the two views draw, and why the viewer holds all of them

`rr-viewer` takes the editor's authored objects (`calibrationPoints`, `sensors`, `cars`,
`tracks`), the live view's per-frame answers (`detections` for L0, `sensorStates` for L1), and the
editor's findings queue's per-object inks (`carInks`, `detectionInks`) — and computes none of it. The live
view draws tracks and calibration points only while Details is open, from the service's manifest
(#332, #409).
Rules the code depends on:

* **The inks are parallel arrays, and a short one reads as "no override".** So the live view passes
  nothing and gets today's appearance exactly. A `Detection` is the model's output and a colour is
  the caller's opinion of it; putting the opinion inside the data would make the viewer's input
  something no detector produces.
* **A detection's ink moves `--car-ink` and `--detection-fill` together** (`carMarker.ts` §
  `detectionInk`). One without the other is a coloured wash inside a pink outline. **`renderCar`
  refuses an ink when the class is non-conforming**: that warning is a fact about the archive, and
  letting a verdict about some model overwrite it would cost the labeler the one signal telling them
  to fix it.

* **`sensorStates: null` is not an empty map.** `null` is the editor, where a sensor is being placed
  rather than answered, and the diamond keeps its authored amber. An empty map would be a live view
  that answered no sensor, which an answer never is: it holds every sensor.
* **Shape carries identity, colour carries state.** A diamond is a sensor whatever it reads, so
  `data-state` moves only the `--sensor-ink` literal and the whole symbol recolours together (the
  same one-override mechanism `.car.unknown-class` uses). Red is `occupied` and green is `clear`,
  mirroring prototype signalling and SPEC's deliberate bias where a failure shows occupied.
* **A detection draws at the model's own width, an authored car at the DPT-derived one.** L0 is the
  pose exactly as emitted; substituting the constant would draw a box the model never produced and
  hide the error the raw one shows. L1 *does* substitute it, where a sensor is tested. That is why `renderDetection` takes a `Detection` and `renderCar` takes a DPT, and why
  both live in `carMarker.ts`: a detection is the same object seen from the other side, and giving
  it its own module would mean a second copy of the ink.

`ui/src/geometry.ts`'s `carWidthPx` is **re-exported from `detection.ts`, not implemented**, so
the editor's cars and the findings queue's matching use one width.

## The panes follow the theme (#151)

**The work panes follow the theme** (#151). Every surface and ink in `rr-app`, `rr-thumbnail-bar`,
`rr-live-view` and `rr-editor-view`'s `.main-content` is an `--sl-*` neutral, which inverts when the operating system's
preference changes. The vocabulary is the one `rr-editor-view` and `index.html` already used, and
new code takes it rather than picking a fresh step: `neutral-0` a pane, `neutral-50` a raised card,
`neutral-100` a bar, `neutral-200` a hairline, `neutral-500`/`600`/`700` graded ink, `neutral-900`
the primary ink.

**Warning and fault are Shoelace's too.** The notice bars are `--sl-color-warning-100`/`-800`, and a refusal `--sl-color-danger-100`/`-800`
— the pair `rr-editor-view`'s readout bars already used. They invert like the neutrals, so neither
needs a second amber written for one theme; and both ends of those scales sit clear of the marker
inks, which are saturated mid-tones stroked onto the photograph rather than a filled bar in a pane.
Refusal text in a dialog has no bar: the block, sensor and calibration dialogs set the reason under
their fields in `--sl-color-danger-600`, beside the pairs for bars.

**A finding's colour is text in one place** — the kind on `rr-findings-queue`'s bar — and
`diagnostics.ts`'s `KIND_COLOR` is one vocabulary shared with the boxes drawn on the photograph,
where a saturated mid-tone is right against any image. As small text on a white pane it is not:
amber is 1.9:1 there. The bar mixes it 65% toward
`--sl-color-neutral-1000`, which is black under one preference and white under the other, so one
declaration darkens it in light and lightens it in dark. A swatch, a bar segment and a border take
it **undiluted** — a filled shape carries at any lightness, and diluting it would put two greens on
one screen.

**What the panes still state outright is three things, and all three sit off the pane.**
`src/matte.ts`'s `--photo-matte` is the black a photograph or a live frame is matted against —
`rr-viewer`'s viewport and a thumbnail take it, and nothing else may. `rgba()` scrims and drop shadows stay: a shadow is an alpha over whatever is under it, and
the fit control's scrim sits on the photograph. And `color: white` stays on a badge whose background
is `--sl-color-danger-600` or `--sl-color-success-600` — a saturated fill that does not move with
the theme, so neither may its ink.

`tests/theme.test.ts` is the guard, and its scope is exactly **no hex literal in a pane module**,
template included, because a tint set from an inline `style` attribute is as hardcoded as a rule. It does not see
`rgba()` or `white`, which is why those three are argued above rather than asserted. It runs inside
the required gate: a literal creeping back is this repository's own regression. jsdom does not paint (#109), so the result was
judged by hand in both OS settings and no browser runner was added for it.

## The chrome is `@rails49/look`'s (#161)

The band, the rail, the dialog shell and the Shoelace theme layer come from
`@rails49/look`, a `file:` dependency on the `look` folder beside this one. pnpm copies look's
built files into `ui/node_modules` at each install, and the gate installs on every run.

* `rr-app` declares the chrome on look's elements. `look-band` names the UI, "occupancy", and holds
  `look-about` (the layout's name and scale, absent with nothing loaded), a `look-reading` with the
  archive's DPT, or "Not calibrated", while one is loaded (#1857), a `look-reading` naming
  the occupancy service where the archive takes writes, in Live the service delay's `look-reading`
  (§ Frames and results come from sources, #1879), and `look-gear` for the settings dialog.
  `look-rail` holds the four views, then, in Setup, Label and Review, History and, while a
  manifest is loaded, Tools, and in Review the Review group. Live has the Live group (§ Frames and results come from sources). A read-only service has no History, Tools or
  Review (#381). The page with no service has the band alone, with no gear and no rail.
* The rail is `rr-app`'s and the tool state is the session's. The rail reads the tool, whether DPT
  resolves and the image on screen from the session, and a press calls `session.selectTool`.
* Status text is a toast, `rr-app`'s own `sl-alert`. There is no unsaved mark and no source link.
* The settings, calibration and sensor dialogs are `look-dialog`s (`medium`, `small`, `small`),
  still opened with `show()`.
* The editor's readout bars give back their padding at look's `TURN_HEIGHT_PX`, where the rail lies
  down as a strip. `tests/layout.test.ts` holds them to that number.

## Tests run in jsdom (#109)

**jsdom is the whole automated story, and no browser runner is coming** (#109). `@web/test-runner`
sat in `devDependencies` for months with no config file and no script, running nothing while
implying browser coverage existed; it is removed. Visual behaviour — that a box lands on the pixel
it names, that a real pointer capture holds through a drag — is verified **by hand**, and the
project accepts that. Do not add a second runner without reopening #109.

That decision is not a claim jsdom is sufficient; it is a reading of where the defects actually
were. Reviewing #106 turned up six, and four were plainly jsdom-testable and had simply never been
written — the components it reviewed shipped with **zero** test files. A browser runner would have
caught none of the six. Two more things follow, and both are load-bearing:

* **A component with no test file is the failure mode**, not a component whose test file cannot
  reach the paint. #108's leak lived in a component that owned a loop and every blob URL on
  screen with nothing exercising any of it, and writing its tests
  surfaced a second defect of the same family.
* **jsdom's gaps are stubbable more often than they look.** It implements neither
  `HTMLImageElement.decode` nor `URL.createObjectURL`; both are a few lines in a `beforeEach`, and
  the second must be stubbed *per test* when a test needs to tell handles apart — the global in
  `setup.ts` returns `undefined` for every call, which is enough to pass a handle along and useless
  for asserting one came back. Reach for a stub before concluding a module is untestable.

* **jsdom's `File` is not the one Node's multipart parser accepts.** `Response.formData()` in these
  tests is Node's — jsdom implements no fetch — and its parser builds each part with the global
  `File` and then brand-checks it. So the two suites that read a real multipart body
  (`tests/liveContract.test.ts`, `tests/occupancyService.test.ts`) swap Node's `File` and `Blob` in
  for their duration, through `tests/liveFixture.ts`'s `useNodeFileGlobals`. Nothing under test is
  replaced: the bodies are real multipart bytes built from the format, and the parser is the one a
  browser would run. It is scoped to those two files rather than put in `setup.ts` because every
  other test file wants jsdom's two.

* **The service route needs no file handle**, so jsdom runs it end to end, against a stubbed
  `fetch`. `tests/serviceStandIn.ts` answers the archive routes as `LIVE.md` gives them, status codes
  and headers included, and `tests/serviceArchive.test.ts` asserts the requests a save sends, in
  order, with their headers.

* **jsdom does not lay out or paint.** `getBoundingClientRect()` is all zeros and SVG geometry
  (`createSVGPoint`, `getScreenCTM`) is absent, so `tests/rr-viewer.test.ts` stubs both per test —
  a scale plus an offset, standing in for a letterboxed viewport — and polyfills `PointerEvent` as
  a `MouseEvent` carrying a `pointerId`. The stub proves the viewer converts through the transform
  it is given, not that the transform is right — which is why the arithmetic lives in
  `geometry.ts`.
* The drag tests dispatch `rr-pointer-*` events shaped the way `rr-viewer` emits them, so they
  cover the editor's half of a gesture — the click threshold, the sticky drag flag, and closing a
  drag whose end never arrives — and **not** pointer capture, which is the browser's and the
  viewer's. One entry per drag and no-op suppression are session tests. A drag leaving the viewer is
  exercised as coordinates outside the image, which is what the editor actually sees.
