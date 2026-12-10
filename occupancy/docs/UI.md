# The UI

How `ui/` works today: the invariants behind each module, and why they hold. Component
contracts (properties, events, hierarchy) are in [`ui/README.md`](../ui/README.md); the
conventions are in [`ui/CLAUDE.md`](../ui/CLAUDE.md). Paths are relative to `ui/`.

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
so every add — a capture or a frozen frame through `addPrepared`, a pick through `addPickedFiles` —
goes through `prepareImage` first, and the size `camera.resolution` takes is measured on the
prepared bytes. All three live in `imageAdd.ts` and not in this element: Live's Freeze (#334) adds
through the same steps, and a second copy of them would be a second set of refusals to keep in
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
continue or change a line. `rr-editor-view` shows it under the DPT bar while the track tool is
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
`rr-editor-view` shows the height field under the DPT bar while the ruler is selected, sends
Backspace and Escape to the session unless they are typed into a field or a dialog, and hands the
viewer the marks, the legs and the total's label, which `rulerMarker.ts` draws.

The picker takes **several files in one pick** (#262), and the pick — not the file — is the unit:
`addPickedFiles` prepares and judges each file in filename order, hands what survives to
`EditSession.addImages` as **one** history entry, and returns one notice naming everything it
refused, so forty photographs with one 0.5x shot among them cost one Cmd+Z and one toast. The size
the pick is held to is `requiredImageSize`, or, in an archive where nothing is positioned, the first
file the pick accepts — which is the same answer, since that file is the one `addImages` takes
`camera.resolution` from (#254). Each file keeps its own name because the corpus is indexed by those
names outside this program; the collision fallback is the session's, beside the other rules about
what the archive holds (#256).

## State: props down, events up

`rr-app` owns the view mode and one `EditSession` (`src/editSession.ts`) per archive, created on New
and Open. It passes `.session` to the editor and the session's `.archive` to the live view, and
listens for bubbling `rr-*` events coming up. Every child event is
`new CustomEvent('rr-<verb>', { detail, bubbles: true, composed: true })` — `composed` is required to
escape the shadow root. Children never reach into the archive's parent or mutate global state.

The editing rules live in the session, not in `rr-editor-view` (ADR 0017): every write the editor
makes, the tool and its gate, the chain, drags, the image on screen, hit-testing, and undo and redo.
The editor turns pointer, dialog and menu events into session calls and keeps what is only for
display: dialogs and menus and what they are open on, zoom and pan, highlights, blob URLs and drift.
Add an editing rule to the session and test it in `tests/editSession.test.ts`, without mounting
anything.

Lit does not observe mutations *inside* `R49Archive`. The session calls its listeners after every
change, and `rr-app` and the editor re-render on that. The settings dialog's edits go through the
session too (`editLayout`, `setCameraHeight`), so nothing edits the manifest outside it.

## Saving is three routes, and the fallback is permanent (#48, #333)

`persistence.ts` owns all three and is the only place that knows which one runs. A browser cannot
write to a file handed to it by `<input type="file">`; only the File System Access API yields a
writable handle, and that API is **Chromium desktop only** — not Firefox, not Safari, on no phone.
Since this file supports all three engines equally and the labeling device is a phone, **write-back
is an enhancement layered over the download path, never a replacement for it.** Do not delete the
fallback, and do not gate a feature on a handle existing.

The third route is an **occupancy service**: on a service page the archive is written back to the
service a file at a time (#333). It needs no handle, so it is the one write-back route that works in
every supported browser and on a phone — which is the device `SPEC.md` assumes is doing the labeling.
A service page has no Save button: `rr-app` saves by itself (§ The service page saves by itself), and
its File offers Download alone. The two file routes, New, Open and Save As are the cloud page's.

**`writeArchive` takes the archive, not its bytes.** The service route writes the files that changed
and never an archive, so exporting for it would fetch every image the page has not looked at for
nothing. The file routes export **before the picker opens and before the first write** — an export
can now fail, since an image may be on the far end of a network, and it has to fail before a file
has been named: a picker save that exported afterwards would leave an empty `.r49` at the name the
person chose, truncating whatever was there.

* A **`FileBinding`** is where this session writes back to, in one of three kinds. **Service
  present ⇒ Save writes to the occupancy service** (where the binding took an `ETag`); **handle
  present ⇒ Save overwrites that file**; **neither ⇒ Save downloads a new generation.** `rr-app`
  holds it; New clears it, Save As re-points it, Open sets it **only once the bytes parse** — a
  binding to a file that failed to load aims the next save at an archive this session never held —
  and the service's own archive binds it at page start, from the check in § An occupancy service is
  found at `/live`.
* **The write order, and what it is snapshotted from, are the format's** — `R49Archive.writeChanges`
  puts each added image, then `manifest.json`, then deletes each name the base held that the manifest
  no longer names, taking the manifest as it stood when it was called. `serviceArchive.ts` supplies
  only the `ArchiveWriter` that pair of verbs goes over: `PUT` and `DELETE` under `<base>/archive/`
  with each segment percent-encoded, `If-Match` on every request, the `ETag` out of the manifest's
  answer carried into the deletes after it, and a **failed `DELETE` logged rather than fatal** — the
  file stays on the service as an orphan, which rails49/occupancy-service#7 accepts, and r49 forgets
  the name so it is never retried. The order is what keeps the archive readable at every moment in
  between: an image is there before the manifest names it, and a file goes only once the manifest no
  longer does.
* **The `ETag` is the version, and `If-Match` is the whole concurrency story.** It is read from the
  check's answer *before* the manifest is loaded, so a save landing between the two leaves this page
  holding the older version and **this page's** save refused — which is the right way round. A 412
  comes back as `stale`, and `rr-app` says the archive was changed on another page and reloads after
  a few seconds, losing what it had not saved and raising no leave prompt (#381). Any other refusal
  is reported and nothing else: the archive stays dirty and stays bound to the service, the page
  never falls back to a file by itself, and it merges nothing. 422 quotes the rule in the answer's
  `error`, any other status is named, and a network failure is the ordinary `Save failed` toast.
* **No `ETag` means read-only** — a `.r49` zip on the service, or a folder it cannot write. The
  service page turns editing off and says this service does not accept changes (#381), so nothing
  is saved. `writeArchive` still has its route for such a binding, a notice and then the picker or
  the download, and the service page never reaches it.
* **Download writes the archive as a `.r49` file** (`downloadArchive`, #381), the download route's
  timestamped name from `layout.name`. It binds nothing and marks nothing saved: an edit that has not
  reached the service still goes there. It exports, so it fetches each image the page is not
  holding.
* **A save is no longer instant, and four things follow.** The history position is taken when the
  save starts and *that* position is what is marked, so an edit made while the requests were in
  flight leaves the archive dirty — it is not in what went. A Save pressed while one is running does
  nothing. A toast stays up while it runs, except on a save to the service, which says nothing
  unless it fails: it runs every few seconds while the person edits. And **the outcome is applied
  only while the session that was saved is still the current one** (#354): New and Open are not held
  shut while a save runs, and a stale save that re-pointed the binding would aim the next Save at
  what this one wrote with an archive it never held. The success toast is shown either way, because
  the write did land. It is the question `rr-editor-view` asks after each of its awaits, in § An
  image is read when it is needed.
* **The timestamp is the download path's, and only its.** A written-back file keeps its name across
  every overwrite, so a timestamp in the picker's suggestion would assert a save time the file no
  longer has. The format exists so a **lexical sort of the folder is a chronological one** — that,
  not tidiness, is what stops a session re-opening the wrong generation and silently reverting
  labeling work the history cannot recover (`SPEC.md` § Undo and redo: it never survives a reload).
* **The stem is the file's, not the layout's.** It comes from the opened filename, falling back to
  `layout.name` only for an archive that has never been saved — which an archive on a service always
  is — and it does **not** follow a later rename: `layout.name` is metadata stored inside the file,
  not the file's identity.
* **A download counts as saved.** `markSaved()` runs on every route that wrote something — the
  fallback did write a file, and withholding the marker would leave a phone permanently dirty and
  make the discard gate cry wolf on every New. Only a dismissed picker and a refusal mark nothing,
  and the dismissed picker toasts nothing either.
* **Write permission is requested at the first save, never at open**, and a refusal falls through to
  the download rather than failing. An overwrite has **no other safety net**: `createWritable`'s
  atomic swap is the decision, so no `.bak` file and no verification read — re-parsing every image
  on every save costs more than the failure it would guard.
* **Save As is a Shift-click on Save, not a button of its own**, read from `look-press`'s
  `shiftKey`. On a browser without the API a Save As button would do exactly what Save does. The
  tooltip names the modifier only where the browser can honour it.
* **Cmd/Ctrl+S is Save and Cmd/Ctrl+Shift+S is Save As**, in the editor view with an archive open
  (#326). The key cancels the browser's Save Page even when a field has focus. It saves nothing on
  a key repeat. It saves nothing from inside an open dialog either, since a dialog's fields commit
  on blur or Enter. On a service page either key saves to the service at once.

### The service page saves by itself (#381)

`rr-app` saves a writable service page's archive `AUTOSAVE_MS` (10 s) after the last edit, and at
once on a view switch, on `visibilitychange` to hidden, and when the settings dialog closes. An edit is a change of the history's
position, so an undo or a redo counts and a selection or a tool change does not. Each save is the
service route above, with `If-Match`; a trigger while a save runs makes it run once more when it
ends. The service reloads on each save, so an edit reaches the live view and MQTT within seconds, a
half-finished one included. While an edit has not reached the service, `beforeunload` still asks.

## An image is read when it is needed, and a read can fail (#333)

`R49Archive.getImage` used to be a zip lookup that could not fail. An archive opened from a base URL
— which is what an archive on an occupancy service is — reads each image over the network instead,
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
* **Download exports, and exporting fetches what the page has not read**, so the `.r49` it writes
  is complete. The service route does not export at all.
* A 404 is **not** a failed read: it is the archive having a hole in it, which `imageMismatches()`
  is the question for, and it answers `null` exactly as an absent zip entry does. It gets no toast,
  but like a failed read it is not asked for again while the manifest names it.

## Every manifest mutation goes through `history.record`

Each `EditSession` owns one `EditHistory` (`src/history.ts`). **Any code that changes
`ManifestData` must run inside `history.record(label, target, mutate)`** — in the session, each write
picks its own target.

Nothing enforces this. A component that reaches into `.archive` directly still typechecks, still
renders, and leaves a stack that is *wrong* rather than merely short: undo then reverses the edit
before it, which is worse than having no undo. Rules, from entries being scoped snapshots:

* **Declare the subtree you actually touch** (`layout`, one `image`, or the `images` array, whose
  entry also holds `camera.resolution`).
  Mis-declaring it is the only class of bug this design admits; `tests/history.test.ts` fuzzes a
  round-trip specifically to catch it. Cars are per **image** and sensors are per **layout**, so a
  car edit targets `{ kind: 'image', filename }` and a sensor edit targets `layout` — a drag picks
  its target from what the press grabbed.
* **Key on label `id`, never on object identity.** Applying a snapshot replaces objects wholesale.
* An edit that **removes images** must pass `options.retain` with their filenames — the bytes are
  gone from the zip by the time the entry could look for them. Additions are captured automatically.
* **A drag uses `beginGesture`, not `record`**: a drag mutates on every pointer-move and must still
  be one Cmd+Z. Snapshot when the drag starts, mutate freely, `commit()` at pointer-up records one entry
  — or none, when the subtree came back byte-identical. One entry covering several objects falls
  out of the target being a subtree (a coupler drag's two cars share one image record). Undo and
  redo are **refused while a gesture is open** — the drag has already mutated outside the stack —
  so every ending path (a repeated `pointerId`, `disconnectedCallback`, `attach`) must close one.
  `EditSession.undo` refuses before it selects anything, so an undo pressed mid-drag does not move
  the user either.
* **A reveal is three steps in one order** (#37), all in `EditSession.undo` and `redo`: select the
  *pending* entry's image, apply, then tell the listeners what changed. Undo may move the user; it
  may never change something they cannot see. The ordering keeps the snapshot from landing while
  the session still points at the frame being left — it buys no intermediate paint, since Lit
  batches the two into one update, so **the highlight is what actually shows the user what moved**.
* **What an entry changed is diffed from its own snapshots**, never declared by the caller —
  `changedObjects` in `history.ts`. The editor holds those candidates as the history gave them and
  **resolves them on every render** — by `id` for a car or sensor, by pixel for a calibration point,
  which has no id. So an undone **add** lights nothing rather than throwing, and an edit arriving
  while the glow is up cannot leave it on a renumbered crosshair. The glow is `highlight.ts`,
  transient by a timer, and view state: it is written nowhere and survives no image change.
* The rail's Undo and Redo tooltips are **qualified with the image** when the entry lands on another
  one ("Undo delete car — img_3.jpg"). `rr-app` composes the phrase from the session's image on
  screen.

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
rails49/detector's [`SPEC.md` § Parameters live in `config.yaml`](https://github.com/rails49/detector/blob/main/SPEC.md#parameters-live-in-configyaml):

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

A [checked point](../GLOSSARY.md#checked-point) is a person's word that the labels are right at one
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
* The editor sets one with the key that says the label is right, and draws and removes them while a
  findings file is open (#441): § The editor steps through a findings file.

## The calibration gate

* The rail's Tools group chooses the tool a click means and **disables the labeling tools while DPT
  is unresolved, with the reason as their tooltip** — naming DPT, not the width rectangle: car width is derived from DPT
  rather than stored, so an uncalibrated archive cannot draw the rectangle that is the only
  feedback a label covers the car.
* The gate is on **existence, never completion** (`SPEC.md` § Labeling Workflow): `getDPT` returning
  a number *is* the gate. It is enforced twice on purpose — the rail disables the buttons, and
  the session demotes a live tool back to calibration after every change — because DPT can vanish
  through an **undo**, which no disabled button can stop.
* The **sensor** tool is gated with the car tool, one step beyond `SPEC.md` § Labeling Workflow — a
  sensor point needs no DPT to draw, but #31 asked for both. The **track** tool is gated because the
  rule's constants are in gauges, and the **ruler** because a length in mm needs DPT (#415). `needsDpt` is per tool in
  `tools.ts` if that is revisited.
* Sensors are **per layout**, carry **no provenance** (no model can propose where a human wants an
  answer), and their snowflake ids live in a namespace never compared with label ids. A sensor is
  placed unnamed: `name` is optional passthrough, never auto-generated, and the UI shows the `id`
  in its place.

## `rr-viewer` is shared, and that is load-bearing

The same component backs the editor (`src` → `<img>`) and the live view (`stream` → `<video>`).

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
* `srcObject` is set only when the stream changes (#343). Lit sets an object-valued property on every
  render and each set restarts the video's load, so the binding goes through `live()`.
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
  and it survives an image change and a live chain. New and Open drop it.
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
  `@rails49/detector`** rather than implemented here, so the width L1 normalizes with and the
  width the editor draws cannot disagree.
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
`sensorMarker.ts`, `carMarker.ts`, `trackMarker.ts`, `rulerMarker.ts` and `checkedMarker.ts` are
plain-export modules whose exports (renderer, defs where needed, styles) **must be used together** —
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
* `highlight.ts` spans all three: one white glow, on the group, for whichever object a reveal
  points at. Its class and its styles are used together like every other pair here. White because
  each type's own ink is a requirement, so a coloured highlight would read as a fourth kind of
  object.

## Absolute asset paths

`base: '/'` in `vite.config.ts`, and runtime asset paths are hardcoded to match:
`setBasePath('/shoelace')` in `rr-app.ts`, `/ort/`, and `modelAssets.ts`'s
`DETECTOR_MODEL_URL`. Changing `base` means changing all of them.

It was `/ui/` while the app shared the apex with a landing page; the app owns
`occupancy.rails49.org` outright now (rails49/control#47). The hardcoding is the
part that did not change — these are still literals rather than `import.meta.env.BASE_URL`,
because `tests/ortAssets.test.ts` reads the `wasmPaths` assignment as source text.

## Model loading lives in `detectorSession.ts`, and the model is the detector (#85, #87)

`ui/src/detectorSession.ts` is the sole place that calls `loadDetector`. It points
`ort.env.wasm.wasmPaths` at `/ort/` — the same path everywhere, deployed or not (#15) — then
fetches `DETECTOR_JSON_URL` and loads `DETECTOR_MODEL_URL` with it, or rejects at once where the
build pins no model. **The live view opens a session through it**: its local result source
(`localModelResultSource.ts`, #330) runs it per camera frame.

`ort.env` is module-global, so a second view setting the path would mean **mount order decides whether the runtime resolves** — and the failure is a 404 on a hashed
filename in whichever view happened to come up second. `tests/ortAssets.test.ts` now asserts the
assignment exists in exactly one file, and `tests/modelAssets.test.ts` that no `rr-*` view names the
model at all.

What the module does **not** do is decide what a failed load means. It rejects, and the caller
decides — the live view keeps its loop running and reports every sensor `unknown`, because
`occupancy()` is total and that is a state SPEC names. Folding that into the loader would take the
choice away from the caller.

**Which model ships is named by its pins in `ui/modelCopy.ts`** (#430). The build's
`detectorModel` plugin puts each pinned file at `bundlePath(pin)`, and `modelAssets.ts` builds
`DETECTOR_MODEL_URL` and `DETECTOR_JSON_URL` from the same function, so the build-time copy and the
run-time fetch name the same files. `modelCopy.ts` imports nothing, so `vite.config.ts` and the
browser can both read it. It also names the two files a model tag gives, which the tests import. `tests/modelAssets.test.ts` builds the UI
against a local HTTP server to check that a sha256 that differs stops the build, and that the files,
the license and the model tag URL land in `models/`.

**The CNN is retained but not loaded, and the bundle no longer carries it.** The classifier
is in rails49/detector ([SPEC § CNN crops, for the classifier](https://github.com/rails49/detector/blob/main/SPEC.md#cnn-crops-for-the-classifier)), but `ui` does not depend on it and Vite
copies no `model_int8.ort`. L1 is a pure function of L0 (`SPEC.md` § Occupancy Output), so the
per-sensor answer is a geometric consequence of the detector's boxes and there is nothing left for a
second model to say — one model, one ORT session, one vocabulary, settled in #7. Reintroducing a
classifier load here would be reintroducing a second answer.

**The loop runs even when the model does not load.** `occupancy()` is total: with `detections: null`
it reports every sensor `unknown` / `no-model`, which is a state SPEC names. A guard that skipped
the loop would leave the previous frame's answers on screen instead — the one outcome worse than
saying nothing.

**The ORT runtime is same-origin, and that is what pays for threading.** `ui/public/_headers`
cross-origin-isolates the app's origin, without which ORT silently runs one WASM thread; `require-corp` then
rejects any cross-origin subresource, so the jsDelivr branch that used to serve the runtime is gone
and cannot come back on its own. It existed because the default `onnxruntime-web` entry asks for the
jsep (WebGPU/WebNN) binary, which is 25.02 MiB — 0.02 over Cloudflare's per-file limit. The app
requests `executionProviders: ['wasm']` and needs none of jsep, so `detectorSession.ts` and
`@rails49/detector/browser` both import
**`onnxruntime-web/wasm`**, whose 12.42 MiB binary fits. Those specifiers must stay identical: two
specifiers are two module instances, and the
`ort.env.wasm` set here would not be the one the detector's session reads. Two versions would be
two instances as well, and worse, the WASM files copied from the UI's install would not match the
JavaScript bundled from the detector's: `@rails49/detector` takes `onnxruntime-web` as a peer
dependency, so the UI's own dependency decides the one version (ADR 0019). `ui/ortAssets.ts` holds
the reasoning and the copy targets; `tests/ortAssets.test.ts` holds the chain to them.

**Only two ORT files are copied** — the binary and `ort-wasm-simd-threaded.mjs`, its Emscripten
glue, which ORT resolves against `wasmPaths` exactly like the binary. Everything else in ORT's
`dist/` reaches the browser through Rollup; globbing the directory put 44 MB of webgl, webgpu and
node builds in the bundle that nothing could fetch. `@rails49/detector` sets **no** default
`wasmPaths` and throws if none is set: a library cannot know the app's base path — the old `/ort/`
guess was a 404 under the `/ui/` base this app used to have, and is right today only by coincidence
of `base` being `/` — and `vite.config.ts`'s `dropUnfetchableOrtWasm` removes the copy ORT
would otherwise fall back to — so an unset path fails on a hashed filename with no clue attached.

`rr-editor-view.ts` used to carry a byte-identical copy; it went with the v4 reduction (#19).
**Do not reintroduce it there** — the duplication was a standing hazard, and nothing in the reduced
editor needs inference.

The build puts a model in the bundle only where the pins name one, so builds and typechecks must
keep working with empty pins (`docs/SYSTEM.md` § The model). Without a model the live view starts,
shows the no-model banner and reports every sensor `unknown`.

## L1 lives in `occupancy.ts` (#231)

`occupancy()`, `SensorState` and `UnknownReason` are the UI's, not `@rails49/detector`'s
(ADR 0019). Sensors are authored in the editor and training never reads them, so the per-sensor
answer belongs with the app that reports it, and ADR 0005's bias toward occupied is a rule about
that report. What L1 builds on stays in the package: the `Detection` shape and `carWidthPx`, the
width it substitutes for the predicted one. `covers`, the strict point-in-oriented-box test, sits
beside `occupancy()` because nothing else calls it.

**The box tested is lengthened by the margin, 2 G at each end of its long axis** (#337, SPEC § The
occupancy test), so a box of `length` is tested as `length + 4 × dpt`. The number is
`MARGIN_GAUGES` in this module and nowhere else, and `occupancy()` is the one place it is multiplied
by a DPT, as `driftSession.ts` does with `MAX_DRIFT_TRACK_FRACTION`. `covers` takes a `marginPx`,
not a DPT. The margin is not an input to `occupancy()`. Tests pin two consequences: a sensor either
side of a coupling is inside both boxes, and a gap between uncoupled cars reads clear only over 4 G.

**The service's own L1 cases run against `occupancy()`**, from a copy of its `conformance/l1.json`
in `tests/fixtures/` with the source commit recorded beside it, in
`tests/occupancy.shared.test.ts`. `lib/drift` does the same for the shared drift cases. The test
does not compare the `unknown` reason, which is the vocabulary split below.

It is pure and total — one state per sensor, always — so the live view hands `rr-viewer`'s sensor
markers one answer and never builds an `unknown` itself. Its one caller in the live path is
`localModelResultSource.ts` (#330); the view passes `drifted` and `dpt` in and reads the map back.

**`occupied` carries `confidence`, and the covering `detection` only where there is one.** Geometry
over L0 answers with a box; a classifier answers with P(occupied) and no box at all (ADR 0022), so
the number is the part every occupied state has and the box is the extra. `clear` still carries
nothing.

**The reasons have an order, and the order is the argument.** `drift` is first: everything needed to
answer is present and the answer is withheld because the camera moved (#94). `no-frame` comes above
it, and above `no-calibration` and `outside-frame`, where the turn carried no picture (#345) —
there was nothing to measure a displacement off and nothing for the DPT to resample — but below
`no-model`, which is a session-long fact no frame would have fixed and the one that tells a human
what to fix. `occupancy()` takes `noFrame` for it, beside `drifted`, and both default to `false`
because a caller that passes neither is not claiming either. `tests/occupancy.test.ts` pins the
order.

**`unknown` has two shapes, and that is a compile-time check.** A cause *this page* found is one of
the closed `UnknownReason` set, which `sensorMarker.ts` words in a total `Record` — adding a cause
is a type error there. That set includes the two causes this page finds about a service: its answer
cannot be read (`no-service`), or it named no state for a sensor (`not-reported`). A cause an
occupancy service found arrives as `serviceReason` and is shown as sent (#331): this page cannot
enumerate the service's causes, and rewording them would be inventing a vocabulary for somebody
else's measurement.

## Frames and results come from sources (#330)

`rr-live-view` owns a loop; it no longer owns a camera or a model. The loop asks a **frame source**
for a frame and then a **result source** for that frame's L0 and L1, both declared in
`ui/src/liveSources.ts`:

* `FrameSource` — `start()`, `stop()`, `next()`, plus the `stream` `rr-viewer` shows and the
  `settings` the drift rows record. `next()` resolves with the next frame to run on and with `null`
  once the source has stopped, which is the loop's **one** way out. It is also the loop's pacing:
  the camera waits one animation frame per frame, exactly as the `requestAnimationFrame` loop in the
  view did, and a service would wait on its poll instead. A source that resolved synchronously would
  spin the loop in microtasks and starve every timer on the page.
* `ResultSource` — `open()` answers with the message to show or `null`, `close()` releases the model,
  and `resultFor(frame, { drifted, dpt })` answers with L0, L1 and an optional inference time.
  It **never rejects**: a frame that fails is one frame, and the loop must keep running and report
  `unknown` for it rather than freezing the last answer on screen. The loop does not bet the session
  on that contract either — a rejection is logged and the frame skipped, because a loop that died
  there would leave the last answers on screen for the rest of the session. `open()` after a
  `close()` is a **new session**, not a reversal: a source the app holds across mounts is handed
  back on the next one.

**Nothing is acquired for a session that is over.** The camera is awaited before the loop starts, and
the permission prompt is a dialog the user can walk away from — so `connectedCallback` re-checks
`isConnected` before opening the result source or the drift check, and `cameraFrameSource` stops a
stream granted after its `stop()`. An unstopped track holds the camera until the page is reloaded.

The two implementations are the local ones. `cameraFrameSource.ts` holds the `MediaStream` and reads
the frame back out of the `<video>` **`rr-viewer` mounted** — the viewer is what the user is looking
at, and a second element would decode the same stream twice; it is handed a getter because `@query`
resolves after the first render and the camera is acquired before it. `localModelResultSource.ts`
holds the detector's lifetime, the inference time and the load error, and is the only caller of
`occupancy()` in the live path.

**What stays in the view is its own judgement**: the drift check and the refusal, the three notices,
the recording, `_dpt` — the source's layout's where it brings one, else the `dpt` `rr-app` resolves
from the session's manifest (#166) — the frame rate, and
showing the source's error and inference time. None of it changes with what is answering, which is
the whole point: a video file or a service (#286, #331, rails49/detector#64) reaches the same gate.

**A video file is the other local frame source** (#286). `videoFileFrameSource.ts` plays the file
the person picked through the `<video>` `rr-viewer` mounts — `videoSrc`, a third media branch beside
`src` and `stream` — and reads the frames back out of that element, which is `cameraFrameSource`'s
arrangement with a file where the stream was; the seam onto the element, the animation-frame pacing
and the readiness rule are `viewerVideo.ts`'s, shared by both. The demo it serves is in `SPEC.md`
§ Testing and Demo.

* **One picture is one frame.** A frame is handed over only at a `currentTime` the loop has not run
  on, so a paused file **holds** the loop instead of re-detecting one still per animation frame, and
  a seek runs the frame it landed on whether the file is playing or paused.
* **A pick during the camera prompt or the model load joins the loop it already started.** The
  Video file button is live through both. `connectedCallback` takes `_frameRun` before the prompt
  and hands it to `_run`, which opens the result source and the drift check, finds `_frameRun`
  moved on, and starts no loop of its own. Two loops over one source would read it twice and write
  two sets of answers into one view.
* **The frame source is swapped in place; the session is not.** `sources` is still read on connect,
  because a service *is* a different session — a video file is not. `rr-live-view._openFrames`
  stops the old source, starts the new one and restarts the loop, and leaves the result source, its
  model, the drift check, the archive and the recording where they are: a pick must not reload the
  detector to answer the same sensors. `_frameRun` is bumped per swap, because the old loop's
  `resultFor` may still be in flight and must not write the camera's last answer over the file's
  first. The drift reading is dropped, and a sample still in flight is checked against `_frameRun`
  too: both were measured against other pixels.
* **Four optional `FrameSource` fields** carry what only a file has: `videoSrc` (the object URL,
  created and released by the source, as the owner of a `SourceFrame.src` is), `playback` (play,
  pause, seek, with every reading a **getter** read at render time, because the element is moving),
  `error` (why no frames are coming) and `name` (what to call the file, which the transport shows).
  `name` is the source's because the source holds the `File`: the view kept a `_videoName` beside
  every `_openFrames` call until #359, which was a second place for one fact.
* **The transport is `rr-video-bar`'s, not the `<video>`'s** (#359). The overlay covers the picture
  and takes every pointer, so a native `controls` bar under it could not be pressed. The element
  reads a `Playback` and a name and acts on the `Playback`; which file to run on and going back to
  the camera leave it as `rr-video-pick` (the `File`) and `rr-camera-use`, because swapping the
  frame source is the view's job and nothing about the controls (#359). A paused file hands over no
  frames, so the bar re-renders on its own triggers: Play and the slider call `requestUpdate()`, and
  so does `rr-viewer`'s `rr-video-pause` — through the view — which covers a file reaching its end.
* **`playback` is declared `hasChanged: () => true`, and that is load-bearing.** The view hands the
  bar the **same object** on every frame, because every reading on it is a getter over a `<video>`
  that is moving; Lit re-renders a child only when a property changes, so the default identity check
  would render the bar once, when the file was opened, and leave the clock and the slider there
  while the picture ran on. The refusal is passed as `playback: null` rather than as a second input:
  there is nothing to play, and the picker stays to choose another file with.
* **The view's frame source is reactive state** (#366). `_playback` and `_framesName` are getters
  over it, read at render time, so a swap re-renders at once: pressing Camera takes down the file's
  name, Pause, slider and clock before `getUserMedia` resolves, with or without an archive open.
* **A file the browser cannot play is refused, in a danger bar naming it.** iPhone video is HEVC in a
  `.mov` by default, which not every browser decodes.
  `next()` polls the element's own `MediaError` and answers `null` — the loop's one way out — and
  the view reads `FrameSource.error` when a `null` arrives while the loop is still live. Where no
  archive is open there is **no loop** — nothing is being asked about the pixels — so the view reads
  the frames itself and drops them (`_drainFrames`): a file that cannot play must not leave a black
  rectangle and no explanation, and the transport's clock is rendered from the element, so without a
  turn per frame it would sit where the file was opened while the picture ran on. Both loops take
  their turns from `_frameTurns` (#359), which is the one place that tells a `null` the view caused
  by stopping the source from a source that ran out on its own and has a refusal to show — and so
  the one place `_framesError` is read off the source.
* **The file is read locally and goes nowhere.** It is an object URL on a `<video>`, and this package
  has no backend to send it to.
* **Frame size is the element's intrinsic size**, exactly as it is for the camera
  (`viewerVideo.decodedFrame`). A 4K clip against an archive declared at 1080p runs the way a 4K
  camera stream does: `detect` is asked to answer in `camera.resolution` and given the DPT in the
  frame's own pixels, and the drift grab reads the real pixels. #273 settled the same reading for a
  capture — `drawImage` blits the element at exactly that size, so nothing may size a canvas from
  anything else.
* **Not offered in service mode**: the frames there are the service's, and choosing a source for
  them would be this page deciding what it is only relaying.

**A source may show a picture, and may bring its own layout** (#331). Two optional fields carry
that, and both exist because a service is one object answering both halves:

* `SourceFrame.src` is an object URL `rr-viewer` shows through its `src`. The **source** created it
  and the source releases it; the view holds only what to show, and nothing reads pixels back out of
  the viewer. A stream source sets nothing and `FrameSource.stream` is the handover as before.
* `ResultSource.layout` is the sensors, the `resolution` and the DPT the answers are about, and it
  is a **getter the view reads every frame**. A service re-reads its manifest whenever its event
  stream reconnects, and a sensor that moved has to reach the viewer along with the state keyed on
  it. With a layout present the view takes sensors, resolution and DPT from there instead of from
  `archive` — which is why an unsaved edit in the editor cannot move what the live view draws.
* **In service mode the `archive` is no fallback for it** (#353). A service with no layout yet — on
  mount before its first `open()` returns, and for as long as its manifest will not read — draws
  **no sensors**, gets DPT `null` and the default resolution, whatever archive is bound. The
  fallback to `archive` is the camera path's, where that archive is what the model answers about.
  Since #333 the archive bound while the live view watches a service **is that service's own copy**,
  carrying whatever the editor has not saved, so a fallback to it would publish an unsaved edit as
  the service's answer — the one thing the paragraph above says cannot happen. The layout arriving
  later, on the first `open()` or on a reconnect's re-read, is drawn as it always was.

**`SourceFrame.fresh: false` is a turn that carried no new picture.** The service answered, and the
answer held no frame: it has none, or the request failed. The last picture stays up, the rate reads
**0** rather than the last measurement, no drift sample is grabbed from it — there are no new pixels
to measure — and the answers that came with it are written as usual. That last part is the point:
every sensor reads `unknown` with the source's reason instead of the previous frame's answers
freezing on screen, which is the failure mode #341 named for a source that cannot answer.
`FrameResult.notice` is the reason, rendered as a notice and cleared by the next answer, and
`FrameResult.detections` **absent** means no L0 was published at all — no boxes and no car count —
where an empty list means a model looked and found none.

**The camera sends those turns too** (#345). `cameraFrameSource.next()` resolves once per animation
frame whether or not the `<video>` can be read, and marks the turn `fresh: false` where it cannot —
before the first picture, after frames stop, and where camera access was refused. It used to wait
instead, so the loop took no turn at all and the rate kept its last value: 7.2 for twelve seconds
with `readyState` 0 (#343). `null` after `stop()` stays the loop's one way out, so a turn with no
frame cannot end it. `localModelResultSource` answers such a turn without calling `detect` — nothing
may read pixels from it — with every sensor `unknown` / `no-frame`, no L0 and no inference time. The
video-file source still holds the loop on a `null` from `viewerVideo.decodedFrame`: a paused or
seeking file has a picture that is simply not new, and the rate there is the loop's speed.

**Service mode is sources that declare themselves a service's** (#331, #333, `_judging`). In it the view runs no
drift check and shows no drift banner, recorder, alignment readout, or model and DPT notices: the
service publishes states this page cannot withhold (drift in service mode is #336). The stats bar
shows only the service delay from the service's `delays`: the max, the median / mean, and Since, the
local time of `since` (rails49/occupancy-service#188). With no `delays` it shows no row and hides
itself. The page's frame rate, Cars and Occupied are not shown there; the page still computes its
rate for the camera path. The service bar holds Details, Freeze and Reset, and a detector interval
field in seconds shown only while the service's `detector` is `ok` with `every_s`, which it shows.
Reset sends `POST /live/delays/reset`. The field sends `PUT /live/detect-every` on Enter or when it
loses focus, unless it holds the interval in use; an empty or non-numeric entry sends nothing and
the field shows the interval in use again. A refused or failed write shows a refusal notice, in the
danger colours, with the service's `error`, or its status where it sent none. That notice stays
until the next write, not only until the next answer, and a refused interval puts the one in use
back in the field. The camera
path, with or without an archive, is as it was, and is the
cloud page's: a service page always hands in the service (#381). The source's `open()` error is still shown
either way, in the words that fit who failed.

**Cars is shown only with an L0** (#362). The row is the length of the L0 the source published
and absent where it published none, so the camera path withholds it before its first inferred frame and on any later turn that carried no
frame. It read `0` there between #331 and #362, which asserted a count nothing had taken.

**Only a path where the model looked publishes an L0** (#368). `localModelResultSource` leaves
`detections` absent on all four paths that measured nothing — no model loaded, no DPT to resample
by, a `detect` that threw for this frame, and a turn that carried no frame. The first two also raise
a notice; on the other two only the sensors reading `unknown` say so. It publishes an empty list
only where the model ran and found nothing, and
Cars reads `0` there. The first three published `[]` between #330 and #368, which is the same
untaken count #362 fixed on the view side. `occupancy()` still gets its own argument per path, and
the sensor states are unchanged: `null` with no model and for a failed frame, `[]` with no DPT, so
L1 still reads `no-model` and `no-calibration` as it did.

**`sources` is read on connect.** The loop, the drift check and the result source's lifetime all hang
off one mount; swapping a source mid-session would mean tearing down and rebuilding all three, and a
different source is a different session.

**`ResultContext` is live, and that is load-bearing.** `drifted` is a *getter* over the view's
refusal, so a source reads it when it is about to answer rather than when it was called. Drift is
sampled beside the loop and lands whenever the check finishes, so a sample that lands while this
frame is being inferred refuses *this* frame — which is what the gate did while the loop and the
model were one file. Destructuring `drifted` in a parameter list reads it on entry and costs the
refusal a frame; `tests/rr-live-view.test.ts` is what catches that.

**One object may be both sources.** A service answers with a frame and its results together, so #331
hands the same object in twice; a frame may carry data only its own source reads, which is why
`SourceFrame` is a floor and not a ceiling.

The frame check used to have an image branch, reading `rr-viewer`'s `getImageElement()`. It is gone:
the live view never sets `src`, so it could not run. `getImageElement()` itself stays on the viewer
with no caller.

`tests/rr-live-view.video.test.ts` is the third live-view suite, and it drives the **real** video
file source through the view: the control offered on the camera path and withheld in service mode,
a pick that plays the file and lets the camera go, the loop and the drift check running on its
frames with one model loaded for the session, the refusal with and without an archive open, the
transport, and Camera going back. The `<video>` is stood in for, as it is in the two files below:
jsdom plays nothing, so that a frame of a real `.mp4` reaches the detector is measured by hand in
Chromium. Its assertions survived the transport moving into `rr-video-bar` unchanged — what moved is
where a control is looked for, through one helper that reaches into the bar's shadow root — and
`tests/rr-video-bar.test.ts` covers the bar on its own, against a `Playback` the test moves by hand.

`tests/rr-live-view.sources.test.ts` drives the view with **fake** sources — each result reaching the
viewer and the stats bar, `drifted` and `dpt` reaching `resultFor`, leaving the view stopping both,
and (since #331) a source shaped like a service: the picture through `src`, the layout re-read every
frame, a turn with no new frame, and none of the page's own notices — and
`tests/rr-live-view.test.ts` is unchanged but for the `SensorState` shape, which is the evidence that
the camera and the shipped detector still behave the way they did through the same loop. jsdom decodes no video, so the camera
path is driven there with a stand-in `<video>` and measured by hand in Chromium.

## An occupancy service is found at `/live` and read in one place (#331, #333)

The page asks `/live/archive/manifest.json` once, when `rr-app` connects. **Only a JSON content type
counts as a service**: the deployed copy answers every unknown path with 200 `text/html`, so
`response.ok` alone would find one on a static host. A JSON 404 whose `error` is `archive/none` is a
service with no archive (#382). Any other answer, and any network failure, is no service and the page
is what it has always been, with no toast. `liveContract.ts`'s `findService` returns a `FoundService`,
not a boolean; for an archive it carries the **`Response`**, so the version in its `ETag` is read
before anything is loaded.

`/live` is one constant and not a setting. A cross-origin service is out of scope, everything the app
fetches comes from origin anyway (ADR 0006), and a base somebody could type would be a second way for
the page to be wrong about what it is watching.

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
detector's rates: the page's own rate is not shown in service mode.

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

**The page opens the archive the service serves** (#333), in `rr-app._lookForService`: the service's
`archive/` is a base URL, and `R49Archive.load` takes one. The check's answer gives the `ETag` and
the load reads the manifest again — two reads, deliberately, since the version has to be the one this page is saving *against*
and a save landing between them is exactly what `If-Match` is for. Images follow one at a time, as
they are asked for, and § Saving is three routes has where a save goes. A manifest that will not
load is a failed load like any other, with the same toast; the live view still watches the service,
since finding one and loading its archive are different questions.

**A service with no archive gets a fresh one** (#382). `findService` reads the manifest's 404,
`{"error": "archive/none"}`, as `FoundService`: `railroad` a name, absent where the archive's path
does not depend on the railroad, or `null` with none loaded. With none loaded, `rr-app` hands the
editor `NO_RAILROAD_MESSAGE` and opens nothing. Otherwise it reads one frame through
`serviceCamera.next()`, sizes it with `imageSize`, and opens a fresh archive named for the railroad
(empty without one) at that size, bound with `create`; with no frame it says so instead. The
required-metadata gate opens the settings dialog, and `rr-settings-close`, sent on the dialog's
`sl-hide`, saves at once. A fresh archive is not saved while the dialog is open or the gate still
asks for something. Its first save is `createOnService`:
the archive exported whole, `PUT /live/archive.r49` with `If-None-Match: *`. `R49Archive.writeChanges`
writes only an archive loaded from a base URL, so after the create `rr-app` loads the archive again
from the service and binds it to the `ETag` the create answered with, and later saves are the
service route above. The history starts again there. A frame added while the create runs waits
for it (`_created`) and goes into the reopened archive; any other edit made meanwhile is not in it,
and `rr-app` says so with `LOST_EDIT_MESSAGE`. A 412 on the create says another page created it
first and reloads; a 422 quotes its rule.

**A service page holds only the service's archive** (#381). It offers no New, no Open, no Add Images
from Files, no video file and no device camera, so nothing leaves the service. A New or an Open
pressed before the check answered keeps the page a cloud page: `_leftService` ignores a manifest
answer — or a load — that arrives afterwards.

**The live view on a service page always uses the service.** `LiveSources.service` says what the sources are, because nothing
else can: the service's own archive is bound and the view must still show the service's judgement
rather than measure drift against it.

**Freeze adds the frame on screen to the archive** (#334). The source holds each frame's bytes
beside the object URL the picture is shown through (`FrameSource.shownFrame`, with the answer's
`frame_id`), and replaces both at the moment the next frame takes the screen — so a press while a
newer answer is still decoding adds the picture the person is looking at, and a press needs no
second read of a frame the page already has. `rr-live-view` renders Freeze beside Details, reads
**the frame it last rendered** rather than whatever the source holds now, and sends it up as
`rr-frame-add`; it owns no session, so it neither judges nor records the add. `rr-app` does both,
through `imageAdd.ts` under a `capture_<id>.jpg` name, which is Capture from Camera's path exactly.

**A frame from the service is stored in the reference image's pose** (#410). Before the add,
`rr-app` sends the frame through `serviceAlign.ts` to the service's `POST /live/align`, and stores
the JPEG it answers, so a picture from a camera that has moved lines up with the sensors and tracks
drawn in the first image's pixels. The answer is the frame's size, so the size rule still holds.
With nothing to measure against, as in an archive with no first image, the service answers the frame
unchanged, and it becomes the reference image. The service aligns against its own copy of the
archive, so until autosave writes, a frame added after an unsaved first image, or after deleting
`images[0]`, is aligned against what the service holds. A refusal adds nothing and is a warning toast naming
the service's reason. The align makes no history entry, so one press is still one.

Three things follow from that split, and all three are deliberate. The button is **disabled while
the current answer carried no frame** — before the first, on a `json`-only answer, on a failed
request — because the last picture stays on screen in all three and is out of date. The add is
**one history entry**, which autosave writes, and the toast names the file. And **what the live view
draws does not change** until that save: it draws the service's manifest. A second press on one
frame id adds nothing, and neither does a press while an add is running; `rr-app` holds both,
because it is what knows an add is in flight. A read-only service adds nothing and says why.

**The editor's camera button adds the service's next frame** (#381). On a service page
`rr-editor-view` sends `rr-frame-capture` for it instead of opening the device camera, and
`rr-app` takes the frame from `serviceCamera.ts` and adds it the way it adds a Freeze, align included.
`serviceCamera.next()` asks `latest` with `after` set to the last `frame_id` it saw, and asks again
on an answer repeating that id, so the frame is newer than any the page has seen. Its `watch` asks
every `WATCH_INTERVAL_MS` whether the answer carries a frame, which is what disables the button; it
runs only while the editor is shown on a writable service page. It decodes nothing.

`bin/live-stub.mjs` is a stand-in service for checking this by hand on a device, and serves the built
page from the same origin because `/live` has to be. It is not the service — rails49/occupancy-service
is — and `README.md` § Checking the live view against a service has the commands.

## Camera drift lives in `driftSession.ts`, and only the live view measures it (#89, #252)

`ui/src/driftSession.ts` is the drift path's `detectorSession.ts`: the sole place that holds a
canvas for it. `@occupancy/drift` takes a `GrayPlane` and not an `ImageData` on purpose — the
benchmark is a Node program and a first-class consumer, so making the browser's type the boundary
would lock out the thing that proves the check works — which leaves somebody to do the decoding, and
this is that somebody. It exports `openDriftCheck(archive)`, `grabPlane(source, w, h)` and
`planeFromBytes(bytes)`.

**One image defines the pose: `images[0]`, the first thumbnail in the strip** (#118). What shipped
first made every image a reference and scored the minimum over them, which had a hole — an image
captured from a moved camera and kept anyway joined the reference
set, so the drifted pose then scored ~0 and the refusal never fired again. One accepted warning
permanently widened the accepted pose.

Position 0 closes it: dragging a thumbnail to the front re-points the comparison. Since the editor
stopped showing drift, nothing on screen shows that change (ADR 0020).

**References are decoded at their native resolution, and that is load-bearing.** `displacementPx` is
reported in the frame of the *first* reference, so handing the check pre-shrunk images silently
rescales every number — while the tolerance is expressed in `camera.resolution` pixels. The check
clamps to its own working resolution internally; letting it do that is what keeps the number meaning
one thing.

**The tolerance is a fraction of a track width, and `maxDriftPx(dpt)` here is the only place that
multiplies.** `MAX_DRIFT_TRACK_FRACTION`, a constant beside it, times the layout's DPT — which *is* pixels per
track gauge — gives the tolerance in the frame the sensors were authored in. A fraction rather than a
pixel count because the failure is geometric: occupancy breaks when a sensor stops sitting on the car
it reads, and both boundaries for that (falling off the box, sliding onto a neighbouring track's car)
sit near one whole track width. The same *pixel* count would mean five times as much drift at DPT 18
as at DPT 90. `null` DPT yields `null` and the verdict is withheld: those sensors already read
`unknown` / `no-calibration`, and a fabricated tolerance would be a second wrong answer in a quieter
voice.

The fraction's basis is [`docs/research/drift-tolerance-basis.md`](research/drift-tolerance-basis.md).

> This replaced an absolute `max_drift_px` of 0.5 — the check's own quantum. That number conflated a
> **detection floor** with a **tolerance**: it was unreachable without precision mounting and said
> nothing about when occupancy actually breaks. The fraction that followed, 0.25 of a track width,
> was argued from geometry and sat under one step of the check on a 48 MP frame
> ([`docs/research/drift-tolerance-basis.md`](research/drift-tolerance-basis.md)).

**`DriftSession` carries one `refName`.** With a single reference, `DriftResult.refIndex` is always 0
and callers ignore it; what they want to name is the image the measurement was taken against.

**The live view refuses L1 and keeps L0** (#94). Past `maxDriftPx(dpt)` every sensor reads
`unknown` / `drift` — `occupancy()` takes a `drifted` flag and builds those states, so no view
assembles an unknown-map of its own — while the detector goes on running and the boxes go on
being drawn. The boxes are computed *in the live frame* and are true of it; what a moved camera
invalidates is their mapping onto sensors authored in the archive's frame. Sensor diamonds visibly
off the track beside correct boxes is the clearest available statement of why the view is refusing.
Occupancy is machine-consumable, so withholding it is the honest response where a banner alone is
not — the banner is for the human, and it carries the displacement in **both pixels and track
widths**, the image matched, and a **"classify anyway" override**. The override is not sticky across a
remount: a new session should start by telling the truth again.

**`rr-stats-bar` carries the alignment continuously, and the split from the banner is the point.** The
banner is an *event* — it appears when something is wrong. Alignment is a *continuous measurement*,
and someone aiming a camera has to watch it move: a number that only appeared once it was already too
large would leave them adjusting a mount blind, and "how much margin is left" is the question the
banner cannot answer. The row shows measurement against tolerance, like a gauge with a red line, and
renders `—` rather than `0.0` before the first sample — this is the one readout where a zero is a
claim rather than an initial value. No row at all when no tolerance resolves.

Drift is sampled on an interval (`DRIFT_SAMPLE_INTERVAL_MS`, 3 s), never per frame — a check measures
**~0.27 s** against the single 1920x1080 reference on the 2017 i7 in Chrome (~0.13 s to build its
spectra once, dominated by resampling rather than by FFTs), and it measures something that changes on
the timescale of somebody knocking a tripod. Both figures were ~7x and ~3x worse when every archive
image was a reference; #118's single reference bought that back as a side effect of a correctness fix. The sample is **not awaited by the loop**: the
check yields to the host between references, which is what its async signature was reserved for, so
the loop keeps drawing and keeps reporting the *previous* verdict while the next is computed.
Sampling continues while refusing — putting the camera back is the fix, and a gate that stopped
measuring the moment it fired could not see it happen.

> ⚠️ **The yield primitive is `MessageChannel`, and it was measured, not assumed.** `lib/drift` first
> yielded with `setTimeout(0)`; browsers clamp a timer nested more than five deep in a
> non-foreground page to roughly a second, and these yields are nested by construction, so the same
> 0.53 s of arithmetic took **6 s** wall-clock in a backgrounded tab — the exact case a phone puts the
> live view in. `MessageChannel` is not subject to timer throttling. Do not "simplify" it back.

**The editor measures no drift** (ADR 0020).

## `diagnostics.ts` matches the model's boxes to the labels (#87)

`ui/src/diagnostics.ts` is the scoring, and it is pure — same reason `geometry.ts` is: jsdom lays
nothing out, so anything left in a Lit element is untestable. Rules that are decisions rather than
implementation:

* **It is not in `@rails49/detector`.** That package's root is the car-box geometry both sides of
  the model need. Scoring belongs to whoever is evaluating, and here that is the editor's findings
  queue — the package's own interface note says to add a `./node` entry point "when something
  wants to score a corpus offline, not before", and the same restraint applies to the scoring
  itself.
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
  suppresses nothing, at fp32 and INT8 alike. `@rails49/detector`'s decode now suppresses duplicates
  before returning L0, so this count should read near zero against a current model — **keep the kind
  anyway**. It is the only thing that would show the suppression regressing, and it distinguishes
  the two faults that a single "false positive" number cannot.
* **The polygon IoU is `@rails49/detector`'s**, not this module's. It moved down when the decode
  became a second consumer, which is the bar that package sets for promoting anything; two copies of
  a winding rule is exactly how a matcher and a suppressor come to disagree about what overlaps.
* **Matching is width-normalized**, the same substitution `occupancy()` makes and for the same
  reason: a label's width is *derived* from DPT rather than authored, so scoring the predicted width
  would charge the model against no ground truth. The raw ratio is reported, never matched on.
  Matching keeps the raw length: L1's margin (#337) is not added here.
* **`AGREE_IOU` is 0.7, deliberately not mAP50's 0.5.** At 0.5 a box half the car's length scores as
  agreement — two equal-width rectangles sharing half their length have exactly IoU 0.5 — and nobody
  looking at that picture would say the model agreed. It is a legibility threshold; no published
  figure depends on it, and it is **not** the automated model gate SPEC says not to invent.
* **The vocabulary is "agreed", never "correct" or "accurate".** This measures one model against one
  archive's labels. rails49/detector's `SPEC.md` § Accuracy makes a generalization estimate a property of a held-out
  protocol over a corpus that does not exist yet.
* **`KIND_COLOR` lives here**, not in a component's `static styles`: the same hues colour the
  findings queue's card **and** the ink passed to `rr-viewer` as a value, so they cannot come from a
  stylesheet.

## The editor steps through a findings file (#439)

A person who labels opens a run's predictions file, its scored-positions file, or both
(`../docs/SYSTEM.md` § Findings files) beside the archive and steps from finding to finding with
every editing tool live.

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
  those whose box, at the archive's DPT, holds one of its positions. `strike` compares those labels
  with the manifest as it is now, for the findings in the queue and those a checked point hides
  (`hiddenStretches`). A finding with a label under it added, moved, deleted or given another class
  is struck: `findingsQueue` leaves it out for the session, even once the label is back.
* A finding covered by a checked point of its image is left out and counted (`hiddenByChecked`,
  #441). A point covers a miss or a pose-off when it lies in the label's box at the archive's DPT
  (`carCovering`), a phantom when it lies in the box the model gave, at the model's width, and a
  classifier finding when it lies within one patch width of one of the stretch's positions. The
  patch width is the patch's extent across the track, the scored-positions file's `patch.across_g`,
  times the archive's DPT. One point can cover findings of both models.
* Images go in order of their highest-scoring finding of either model, and findings within an image
  in order of score. The two models' findings are never merged with each other.

A `QueuePlace` is the image on screen, its current finding, and the rank the image holds or last
held in the queue. `settle` puts the place on the image on screen after the queue or the image
changed: the same image keeps its finding, down to its last; another image starts at its first. A
`step` past an image's last finding goes to the next image's first, and back before its first goes
to the image before's last. From an image outside the queue, which is where an image whose last
finding was fixed ends up, a step on goes to the image now at its old rank and a step back to the
one before. `queuePosition` counts the place's finding among all of the queue's, and `sameFinding`
tells whether two findings of queues made one after the other name the same place.

`rr-app` holds at most one file of each model and passes them down to `rr-editor-view` as
`findingsFiles`, with the last refusal as `findingsRefusal` (§ State: props down, events up). The
editor holds the struck findings and the place. On every update it strikes against the last queue
and makes the queue again, so an edit that ends a finding takes it out at once. While a drag is in
progress it does neither: the place and the zoom stay, and the drag strikes on what it leaves when
it ends, as § Checked points says for the points. A stretch a car only passed over, and one under a
cancelled drag, stays in the queue. Whenever the current finding changes, by a step, an image chosen
from the strip or an edit, the zoom is set to `queuedFindingBounds` of it: for a detector finding
`findingBounds`'s framing of label and box together, and for a classifier finding the same
padding around the stretch's positions. The viewer draws the labels as usual, plus a detector
finding's box in its kind's colour from `KIND_COLOR` and a missed label in the miss colour, or a
classifier finding's stretch as a line a gauge wide along its positions. A false clear takes the
miss colour and a false occupied the phantom colour (`FINDING_COLOR`). `rr-findings-queue` shows
each open file's r49 commit and its count for other archives, the finding's kind, score and
description, and steps with its buttons, `↓`/`j` and `↑`/`k`. The rail's Review group in `rr-app`
opens either file.

The label is right (#441): `c` with no modifier, or the bar's **Label is right** button, sets a
checked point at `findingCentre` of the current finding, through `EditSession.addCheckedPoint`, and
goes to the first finding after it that is still in the queue (`nextStillQueued`). The centre is the
label's middle for a miss or a pose-off, the box's centre for a phantom, and the stretch's middle
position for a classifier finding, so the point covers the finding it was set on. It is one history
entry; an undo takes the point away and the finding is back in the queue. The bar shows the
archive's count of findings hidden by checked points. While a file is open the viewer draws the
image's checked points, a white tick in a dark disc over the sensors, and a right-click within the
grab radius of one names it before anything else; the menu's **Remove checked point** removes it
through `removeCheckedPoint`. With no file open checked points are neither drawn nor reachable by
the menu. A file opened replaces the one of its model, and a scored-positions file starts with no
finding struck. A file the reader refuses closes the open one of its model, and its error stays in a
bar until the next file is opened. The files stay open when the archive is replaced, which forgets
the struck findings and the place, and `rr-app` closes them on a switch to another view.

That a finding lands on the pixel it names and that the zoom frames it is checked by hand.

## What the two views draw, and why the viewer holds all of them

`rr-viewer` takes the editor's authored objects (`calibrationPoints`, `sensors`, `cars`,
`tracks`), the live view's per-frame answers (`detections` for L0, `sensorStates` for L1), and the
editor's findings queue's per-object inks (`carInks`, `detectionInks`) — and computes none of it. The live
view draws tracks and calibration points only in service mode while Details is open, from the
service's manifest (#332, #409); local mode and a closed panel draw neither.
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
  that answered no sensor, which `occupancy()` cannot produce — it is total.
* **Shape carries identity, colour carries state.** A diamond is a sensor whatever it reads, so
  `data-state` moves only the `--sensor-ink` literal and the whole symbol recolours together (the
  same one-override mechanism `.car.unknown-class` uses). Red is `occupied` and green is `clear`,
  mirroring prototype signalling and SPEC's deliberate bias where a failure shows occupied.
* **A detection draws at the model's own width, an authored car at the DPT-derived one.** L0 is the
  pose exactly as emitted; substituting the constant would draw a box the model never produced and
  hide the error the raw one shows. L1 *does* substitute it — inside `occupancy()`, where a sensor
  is tested. That is why `renderDetection` takes a `Detection` and `renderCar` takes a DPT, and why
  both live in `carMarker.ts`: a detection is the same object seen from the other side, and giving
  it its own module would mean a second copy of the ink.

`ui/src/geometry.ts`'s `carWidthPx` is **re-exported from `@rails49/detector`, not implemented**.
It was a second copy of the same arithmetic until the live view started drawing detections beside
labels; two copies would let a sensor read `occupied` while sitting visibly outside its rectangle.

## The panes follow the theme (#151)

**The work panes follow the theme** (#151). Every surface and ink in `rr-app`, `rr-thumbnail-bar`,
`rr-stats-bar`, `rr-video-bar`, `rr-live-view` and `rr-editor-view`'s `.main-content` is an `--sl-*` neutral, which inverts when the operating system's
preference changes. The vocabulary is the one `rr-editor-view` and `index.html` already used, and
new code takes it rather than picking a fresh step: `neutral-0` a pane, `neutral-50` a raised card,
`neutral-100` a bar, `neutral-200` a hairline, `neutral-500`/`600`/`700` graded ink, `neutral-900`
the primary ink.

**Warning and fault are Shoelace's too.** The notice bars and the alignment row past
tolerance are `--sl-color-warning-100`/`-800`, and a refusal `--sl-color-danger-100`/`-800`
— the pair `rr-editor-view`'s readout bars already used. They invert like the neutrals, so neither
needs a second amber written for one theme; and both ends of those scales sit clear of the marker
inks, which are saturated mid-tones stroked onto the photograph rather than a filled bar in a pane.

**A finding's colour is text in one place** — the kind on `rr-findings-queue`'s bar — and
`diagnostics.ts`'s `KIND_COLOR` is one vocabulary shared with the boxes drawn on the photograph,
where a saturated mid-tone is right against any image. As small text on a white pane it is not:
amber is 1.9:1 there. The bar mixes it 65% toward
`--sl-color-neutral-1000`, which is black under one preference and white under the other, so one
declaration darkens it in light and lightens it in dark. A swatch, a bar segment and a border take
it **undiluted** — a filled shape carries at any lightness, and diluting it would put two greens on
one screen.

**What the panes still state outright is three things, and all three sit off the pane.**
`src/matte.ts`'s `--photo-matte` is the black a photograph or a video frame is matted against —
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
[`@rails49/look`](https://github.com/rails49/look), a git dependency pinned to a tag. A tag there
opens a bump pull request here
([rails49/look#10](https://github.com/rails49/look/issues/10)).

* `rr-app` declares the chrome on look's elements. `look-band` names the UI, "occupancy", and holds
  `look-about` (the layout's name and scale, absent with nothing loaded), a `look-reading` naming
  the bound file once Save would overwrite it, and `look-gear` for the settings dialog. `look-rail` holds the two
  views, then, in the editor only, File, History and, while a manifest is loaded, Tools. Live has
  the views alone. On a service page File is Download alone, and a read-only
  service has no History or Tools (#381).
* The rail is `rr-app`'s and the tool state is the session's. The rail reads the tool, whether DPT
  resolves and the image on screen from the session, and a press calls `session.selectTool`.
* Status text is a toast, `rr-app`'s own `sl-alert`. There is no unsaved mark and no source link.
* The settings, calibration and sensor dialogs are `look-dialog`s (`medium`, `small`, `small`),
  still opened with `show()`. The unsaved-changes dialog before New and Open is a `small`
  `look-dialog` too, opened with `ask()`.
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
  reach the paint. #108's leak lived in a component that owned a loop, a detector session's
  lifetime and every blob URL on screen with nothing exercising any of it, and writing its tests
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

* **jsdom has no File System Access API**, which is the honest baseline — it is the fallback path,
  and it is what Safari and every phone run. `tests/persistence.test.ts` covers the write-back
  routes by installing fakes on `window`, so it proves the module *routes* correctly and **not**
  that Chromium's API behaves as documented, which nothing in jsdom could show. The service route
  (#333) needs no handle, so it is the one write-back route jsdom runs end to end, against a
  stubbed `fetch` — `tests/serviceArchive.test.ts` asserts the requests, in order, with their
  headers.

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
* The detector session is pinned from **two sides**, and they are different checks:
  `tests/ortAssets.test.ts` reads `detectorSession.ts` as source text — that the `wasmPaths`
  assignment exists, names `/ort/`, and appears in no view — because the link it guards runs
  between a build-time copy target and a run-time fetch, which neither the typechecker nor the build
  can see. `tests/detectorSession.test.ts` runs the module instead, and asserts the setup actually
  fires, fires once per page, and reaches `loadDetector` with the assets module's URL. An assignment
  behind a condition that never fires would pass the first and fail the second.
