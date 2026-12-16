# Layout editor

Design for the visual layout editor, decided in #41 and settled in detail
here. Second phase of the UI work, after derivation
([DRAWING.md](../store/DRAWING.md)) and before the [panel](PANEL.md).
Terminology follows [GLOSSARY.md](../../GLOSSARY.md).

Prototype railways use signal boxes (*Stellwerke*) to display track occupancy
and related state; model railroads mimic them. The editor creates and edits
the drawings those displays render.

![SBB signal box](images/stellwerk.png)

RocRail supplies an editor and display, but it is closed source, assumes
control of the layout, and its editor is unpleasant to use, orienting
diagonal pieces in particular. Layouts need editing rarely, so keeping the
editor simple at the expense of some convenience is the design choice
throughout; the panel, which is used constantly, is where polish goes.

![RocRail layout](images/rocrail.png)

The same railroad in this editor. Track is black and a block's rectangle white,
and every pin is drawn.

![The `reversing-loops` fixture in the editor](images/reversing-loops.svg)

## What it is for

Drawing a railroad is the easy half. The hard half is knowing that the picture
means what you think it means, because what the dispatcher runs is not the
picture but the netlist derived from it, and the interesting part of that
netlist is which movements may run at the same time.

The throat at station-A makes the point. Its WX310 is drawn the standard way,
four turnouts and a crossing, and derivation composes 19 transits and 33
concurrent pairs out of them. Nobody can confirm 33 pairs by reading them. So the editor can show
the derived netlist beside the drawing and, for any transit, the way it takes
and the reason it excludes each other transit.

That was once the feature the rest of the editor existed to serve. It is now a
debugging view, opened when something looks wrong rather than kept on screen
while drawing: enough railroads have been drawn that derivation is trusted
([ADR-0024](../adr/0024-the-drawing-shows-its-own-faults.md)). What the editor
is for day to day is the drawing itself, and everything wrong with a drawing is
marked on the drawing.

**The work pane draws what it has to say on the screen**, in this view and in
every other. It has no tooltip, and no `title` attribute or SVG `<title>`: a
tablet shows neither. Why a control is disabled is its reason, drawn beside
it. A button with no word on it has an `aria-label`. `ui/test/titles.test.ts`
reads every component for a title
([#1305](https://github.com/rails49/control/issues/1305)).

## The band

A band across the top of the page carrying **what is true of the whole
system** — as against the rail down the left of the work, which acts on the
current view's document
([ADR-0038](../adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md),
[ADR-0073](../adr/0073-the-chrome-comes-from-look.md)). The editor is one
view of the app and the run view is another ([PANEL.md](PANEL.md)); the band is
the app's and is the same band in both. It is `@rails49/look`'s `look-band`,
and `tc-app` fills it.

The band starts with look's mark and the UI's name, `control`
([org ADR-0019](../../../docs/adr/0019-the-band-starts-with-the-mark-and-the-ui-name.md)).
Its right is the UI's items: the health area and the fast clock, then the
driving control ([PANEL.md](PANEL.md)), track power and the stop sign. Then
the gear, and **Help** last of all
([org ADR-0020](../../../docs/adr/0020-the-bands-right-ends-with-the-gear-and-help.md),
[#873](https://github.com/rails49/control/issues/873)).

**The fast clock is the railroad's time**, drawn off
`tc49/layout/state/clock` and nothing else: a round face about 40 px across
with hour and minute hands and no second hand, and `×8` beside it where the
speed-up is not 1. The face shows the time of day; the clock counts days
([#1363](https://github.com/rails49/control/issues/1363)). No page reads a
wall clock for it, so two tablets whose clocks disagree show one time. With
no railroad loaded or no broker answering the band shows no clock. Pressing
it opens a dialog with the day (a whole number from 0, filled in with the
day the clock is on), the time (`HH:MM`) and the speed-up (a number greater
than 0, decimals allowed); Save publishes `tc49/layout/clock_wanted` with
only the fields the person changed, a changed day or time as one `time`,
day × 86400 plus the time of day, and what the face then shows is
`state/clock` coming back
([ADR-0090](../adr/0090-layout-publishes-the-fast-clock-and-the-railroad-keeps-its-start-and-speed-up.md)).

**The railroad the app has loaded is named here**, as
`tc49/layout/state/railroad` reports it, and the name is not pressed. Loading
another is the **settings dialog's**, behind the gear right of track power
([ADR-0072](../adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md)).
It is not the editor's `File ▸ Open` with the run view guessing separately:
both views are of one railroad, so one control asks for it. The gear is drawn
whether or not a session is joined, and Help after it is the last thing on
the band.

The dialog has three tabs: **Railroad**, **Installation** and **Backup**. The
gear opens it on Railroad and the band's backup note on Backup
([#899](https://github.com/rails49/control/issues/899), #1075). Railroad and
Installation are sections under subheadings in one scrolling panel
([#1238](https://github.com/rails49/control/issues/1238)): Railroad's are kept
with the loaded railroad, and Installation's are the installation's whatever
railroad is loaded, which its first line says.

Railroad, in this order:

- **Load a railroad** lists what the store has, asked again each time the
  dialog opens, and ticks the one that is loaded, with the name field and the
  two presses that make a railroad beneath.
- **Points (turnouts and slips)** sets the point gap
  ([#1128](https://github.com/rails49/control/issues/1128)): one field, *Delay
  between point commands*, in seconds from `0` to `5` in steps of `0.1`, `0`
  being no wait. It shows `point_gap` as `tc49/layout/state/settings` says it
  and is dead, saying `the layout has not said its settings`, until that row
  is heard. A commit — a change, not each keystroke — publishes
  `tc49/layout/settings_wanted` with the gap typed, and nothing where it is
  the gap the row already says; a gap outside `0`–`5`, or no number at all,
  is not sent and the section says why (`settingChange`, `model/settings.ts`,
  each field's bounds, label and payload its `SETTING_FIELDS` entry). The
  field goes on showing the row, not the press, except that a refused commit
  stays in it beside the reason, however often it is committed, until a
  commit is not refused or the row says a different gap
  ([#1137](https://github.com/rails49/control/issues/1137)).
- **Automatic driving** holds two checkboxes and no speed
  ([#1665](https://github.com/rails49/control/issues/1665)). How fast a
  train runs is set per block, by its passing speed and stopping speed
  ([Properties](#properties)). The first checkbox is *Send trains into
  blocks shorter than
  themselves* ([#1288](https://github.com/rails49/control/issues/1288)). It
  shows `short_blocks` from `tc49/layout/state/settings`, is dead with the
  section's hint until the row says it, and when ticked or unticked publishes
  `settings_wanted` with `short_blocks` alone. A second checkbox follows, *Run without sensors*
  ([#1322](https://github.com/rails49/control/issues/1322)): it shows
  `without_sensors` from `tc49/layout/state/settings`, is dead with the
  section's hint until the row says it, and when ticked or unticked publishes
  `settings_wanted` with `without_sensors` alone. Its help text says that
  sensor readings are ignored, each train is driven with a throttle, and
  changing it ends every request.

Installation, in this order:

- **Throttles** sets the throttle silence (#1134, #1142): one field, *Let go of a silent
  throttle's trains after*, in seconds from `2` to `60` in steps of `1`. A
  commit publishes `settings_wanted` with `throttle_silence` alone.
- **Sensors** sets the sensor silence
  ([#1149](https://github.com/rails49/control/issues/1149)), the confirm time
  and the clear hold ([#1455](https://github.com/rails49/control/issues/1455)),
  and the arrival allowance
  ([#1192](https://github.com/rails49/control/issues/1192)): *Call a sensor
  unknown once unheard for*, in seconds from `2` to `60` in steps of `1`;
  *Confirm an occupied reading after* and *Act on a clear reading after*, each
  in seconds from `0` to `5` in steps of `0.1`; then *Stop a train that has not
  arrived after*, in seconds from `5` to `600` in steps of `1`. A commit
  publishes `settings_wanted` with `sensor_silence`, `confirm_time`,
  `clear_hold` or `arrival_allowance` alone.
- **Scale** sets the scale of the installation's trains
  ([#1479](https://github.com/rails49/control/issues/1479)): one select,
  *Scale of the trains*, offering the eight scales in the order `Z`, `N`,
  `TT`, `H0`, `S`, `0`, `1`, `G`. It shows `scale` from
  `tc49/layout/state/settings`, is dead with the section's hint until the
  row says it, and a choice publishes `settings_wanted` with `scale` alone.
  Its hint says that speeds in km/h are scale speeds at this scale.
- **Shutdown** turns the box off (#745). It is there only where the
  installation says this box can be turned off, asked each time the dialog
  opens. Its press asks once more, saying that every app on the box stops and
  that starting it again takes a person at the box, and once the box is going
  it says to unplug it when its lights go out. It is dead while the layout
  has not said whether the track has power; with power on, *Turn off* drains
  the track first, as a load does (below).

Driving, Throttles, Sensors and Scale read as Points does: dead with the same
hint until the row is heard and nothing sent for the value the row already
says. In Driving, Throttles and Sensors a value out of range or no number is
not sent, the field keeping it and saying why.

**Backup** is where the store is backed up and restored, drawn in the tab and
not in a dialog of its own ([Backing the store up](#backing-the-store-up)).

In Load a railroad the tick is all the loaded entry is — pressing it asks
for nothing (#101).
Re-reading the loaded railroad would throw away whatever has been drawn since,
which is a lot to ask of a click that looks like it does nothing.

**Making a railroad is Load a railroad's too** (ADR-0072, decision 3). Beneath the
list a `Name` field has two presses beside it. **New** writes an empty drawing
under the name — no roster and no script, a railroad with neither being an
ordinary one — and **Copy loaded as…** has the store copy every document of
the loaded railroad under it, drawing, roster, script and clock where they exist
(`POST /railroads/<from>/copy`, #729), so the copy has stock to place and a
script to run from the start, which Save As never gave. Each then asks for
what it wrote, the way a press on the list does, and the tick lands on the new
name when the row names it. A name the list already has is refused before the
store sees it, in the editor's words (`'<name>' is already a railroad`,
`model/drawing.ts`); a write the store refuses — a name another page took
since the dialog opened — shows the store's words (`model/store.ts`, `said`).
Either way nothing is asked for, so what is loaded is always something that
was written. Both presses are dead while the name is blank and for the list's
reasons below; Copy is also dead with no railroad loaded, saying
`no railroad is loaded to copy`, that box's first railroad being New's.

**A drawing made with no railroad loaded is New's** (#1225). The Edit view
takes edits on a box with nothing loaded, and they have no railroad to be
saved into: the band reads *unsaved* beside `no railroad loaded`. New then
writes that drawing under the name instead of an empty one, with no save
first, and loads it, so the drawing becomes the new railroad's. A pick from
the list is refused while the drawing is there, since loading another
railroad would throw it away (table below). With no edits New writes an
empty drawing as before.

**Deleting a railroad is Load a railroad's too** (#1074). Every row but two
ends in a trash press, `Delete <name>`: the loaded railroad has none, the
steel runs it and it is deleted by loading another first, and nor has the
drawing the page holds. Pressed, the row gives way to the question the
Shutdown section asks,
`Delete <name>? Its drawing, roster, script, clock and scenarios go.`, with
**Delete** and **Cancel**; one row asks at a time, and Cancel sends
nothing. **Delete** has the store delete the railroad whole
(`DELETE /railroads/<name>`, which backs the store up first, #1073) and the
list is asked for again, so the row goes. A refusal — the railroad loaded on
another page since, or the backup failing — shows the store's words beneath
the presses, and the row stays. The press is dead while the layout has not
said what is loaded, while a pick is on its way and while a write is out, and
waits on nothing about the track, which deleting does not touch.

**It asks and does not load.** Which railroad the apps run is a choice made
while they run, so a press publishes `tc49/layout/railroad_wanted` and stops
there; whichever binding of the layout interface is running answers it and
publishes `tc49/layout/state/railroad`, and that row is the one thing the app
opens a railroad on
([ADR-0060](../adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md),
ADR-0035). The tick moves when the row does. **A pick looks busy until it has
landed** (#902): the picked row wears a spinner from the press — through the
drain, the save and the write New or Copy makes — until the page holds the
new drawing, the row names it and `tc49/dispatch/state/allocation` has arrived
since (`arrived` in `model/settings.ts`). The dialog then closes on the Run
view, or on the Edit view where the row says `built: false`, no dispatcher
being on that railroad to say anything. Where that has not happened 15 s after
the railroad was asked for (`ANSWER_MS`, counted from the ask and not from the
press, a drain having no time limit), the spinner stops and the row says
`the layout did not answer`. The list
and the two presses are dead and say why once beneath the list
(`model/settings.ts`), the first that holds:

| Condition | Words |
| --- | --- |
| the layout has not said which railroad is loaded | `the layout has not said which railroad is loaded` |
| a railroad is loaded and the layout has not said whether the track has power | `the layout has not said whether the track has power` |
| no railroad is loaded and the page holds edits (the list only; New stays live) | `the drawing has no railroad — press New to keep it` |

**An invalid railroad can be picked**
([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md),
decision 4, #900). The list carries no mark for a railroad whose drawing is
not a valid drawing, and refuses it nothing: a pick asks for it like any
other, the row names it with `built: false`, and the page opens its drawing
in the Edit view with the Run view grey and ON refused, as after a restart
([An invalid railroad opens in the editor](#files)). Refusing it would leave
the drawing with no way to be opened, and so no way to be fixed.

**Track power off is the precondition, and the press meets it**
([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md),
decision 5). A pick, New or Copy loaded as… pressed with power `on` asks for
the drain on `power_wanted`, as the band's toggle does, and the tab says
*stopping trains…* with the stop sign beside it; once
`tc49/layout/state/power` reads `off` the drawing is saved where it has edits
([Files](#files)) and the press goes on as it would have with power off.
Pressed while the track is already draining it asks for nothing more and
waits the same way. A drain, not a cut: a train already under a committed
route comes to rest instead of stopping across a turnout. A drain has no time
limit, so the stop sign takes power `off` at once and the press follows.
Closing the dialog abandons the press and leaves power as it is, and ON on
the band, ending the drain, abandons it too. With power `off` a press acts at
once. With no railroad loaded there are no rails built to change, so power is
not asked and a new box loads its first railroad here
(`Drain` in `model/settings.ts`). *Turn off* in the Shutdown section and *Restore*
on the Backup tab wait the same way.

The band reads *unsaved* beside the name only where the drawing or the
roster holds edits that could not be saved: power came on from elsewhere while
this page had edits, the save failed ([Files](#files)), or the roster's save
was refused or waits on power ([STOCK.md](STOCK.md#when-it-saves), #1233). Edits the editor will save when
it is left say nothing; there is no Save button to read them off
([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md)).

**What the app could not do reads here**, in a health area at the right, as a
red chip. The band's faults are one list, and it shows the first as a chip;
a long one is cut short, and pressing the chip shows the whole sentence in a
tooltip under it. With more than one, a second chip counts the rest, `+10`
for eleven, and pressing it lists every fault in the list, one per line
([#1583](https://github.com/rails49/control/issues/1583)). That
is what is wrong that is not the author's doing — the store not answering, or a
broker that is not ([PANEL.md](PANEL.md)) — and what the author has to fix is
marked on the drawing ([Validation](#validation)). A save that did not land
is the one refusal that joins it: nothing on the canvas is wrong
([Files](#files)). It is a region with room in it rather than a string,
because per-container and eventually hardware reachability belong beside
those, and the slot in it is where they go.

**And what the hardware says is wrong with the supply**, in the sentence it
published, beside the trouble above and in the same weight
([#602](https://github.com/rails49/control/issues/602)). The two are wrong in
the same way and differ only in whose: the app could not do something, or the
railroad has a fault on it. A district reaches no bus topic, so a trip the
command station cut itself is named in the free text of
`tc49/layout/state/device/track` and nowhere else — and with the other
districts still carrying trains that frame reads `power: on`, which is what a
railroad with nothing wrong with it reads as
([ADR-0050](../adr/0050-broken-hardware-is-reported-never-worked-around.md),
[BUS.md](../../../bus/docs/BUS.md#device-vocabulary)). So it reads whichever way the supply
stands: the power toggle says where it stands and can say nothing about
this, a toggle at off being a railroad at rest since #585. It is shown verbatim
and nothing branches on it, and it clears when a frame arrives carrying no
reason, the trip being a condition that holds until somebody resets it.

**And a store that is not being backed up**, as a press that opens Settings on
its Backup tab ([Backing the store up](#backing-the-store-up)).
The note is one of *no backup set up* (the store is no repository), *backup
behind* (the copy off this machine is more than a day behind, git's words from
the last push as its tooltip), *backup cannot run* (something backup needs is
missing, the first of them as its tooltip), *backup refused* (the remote
refused the last push, git's words as its tooltip) or *backup is off*
(switched off), the first that holds being the one. A store backing up as it should says
nothing, and so does one inside another repository — a checkout's `bench/`,
which `GET /backup` names in `inside`. The app asks again every hour, so a
page left open shows a copy that fell behind after it loaded; a single push
that got no answer says nothing, `behind` waiting a day
([#691](https://github.com/rails49/control/issues/691),
[#1545](https://github.com/rails49/control/issues/1545)).

**And an installation update the box offers**, as an *Update* press whose
tooltip is *Update to <release> is available*; pressing it opens the box's
status page, `/box/`, in a new tab, where the update is started. The release
is `update` in `GET /box`'s answer, and the press shows only while that is a
string. The app asks when the page loads and every hour after. At
`localhost` nothing answers `/box`, so nothing shows
([#1259](https://github.com/rails49/control/issues/1259)).

**Nothing that is going right reads in it**
([#517](https://github.com/rails49/control/issues/517)). The band was six
entries with five of them saying the ordinary thing — `drawing frozen connected
power on session 12:04` — and a status line that is always full is one nobody
reads, so the entry that matters is not seen either. So the link has no word of
its own at all: connected is ordinary and says nothing, and not connected is the
trouble line naming the broker and asking whether the bus is running. Track
power is the **colour of the power toggle**
([ADR-0041](../adr/0041-the-layout-says-whether-a-train-may-move-and-the-run-holds-when-it-may-not.md),
[ADR-0073](../adr/0073-the-chrome-comes-from-look.md)): green when on, dimmed
when off, red when stopped, its tooltip saying which. A word repeating it would
be the same fact twice. Red on the chrome is a stop or a fault and nothing
else, and a supply switched off is neither
([ADR-0054](../adr/0054-the-railroad-comes-up-at-rest-and-points-replay.md)).
The stop sign beside the toggle is red whatever the supply is doing.

Beside them, one coarse indicator: a chip reading *invalid drawing* when the
drawing is not valid, and nothing when it is. Pressing it shows the store's
refusal from `review`, and does not switch to the
Edit view ([#1303](https://github.com/rails49/control/issues/1303)). It counts
nothing, the canvas being where you
find out where. A drawing with an overlap or a turnout still lacking an address
leaves it clean, both being valid drawings
([ADR-0024](../adr/0024-the-drawing-shows-its-own-faults.md)).

**The band says nothing of a frozen drawing**
([#891](https://github.com/rails49/control/issues/891)). It carried a
*drawing frozen* mark in the editing view, explaining its dead verbs; with
track power on the Edit view no longer opens at all, and the rail's Edit
button says why in its tooltip ([Track power freezes the
drawing](#track-power-freezes-the-drawing)).

**The view selector is on the rail**, not here
([ADR-0064](../adr/0064-the-chrome-is-a-band-and-a-rail.md)). The views are a
list with one current entry, `{id, label, icon}` in `model/views.ts`, drawn as
one `look-view` each with the current one marked; pressing the current one does
nothing. Two of
them were a single icon-button wearing the other one's name — which is what a
toggle is — and the third made it this selector, so a stock screen and a
schedule table add a line rather than force a redesign. Which view is current is
in the location hash, so a reload and a bookmark keep it, and a hash naming no
view is the run view.

The rule this section carried — that the band "shows status and nothing else",
everything pressable staying in the row below — is amended rather than kept.
The line that survives is *what it is about*, not *whether it is pressable*:
the navigation link that stood at this end already broke it, and it has no
answer for track power, which is pressable and is a fact about the whole
railroad. What stood here besides — that the editor and the panel are "separate
entries and separate apps
([ADR-0016](../adr/0016-the-panel-is-a-scheduler.md))" — rested on a claim
[ADR-0036](../adr/0036-the-scheduler-is-an-app-the-panel-is-a-view.md)
reversed, and ADR-0038 retired it.

It costs about 2rem off a full-height grid, and that is accepted: the page is
the band, then the rail beside the work.

## The rail

Down the left of the work, a green column carrying **the current view's
document**: the views at the top, then that view's commands as icon buttons,
then any press of its own. It is `@rails49/look`'s `look-rail`
([ADR-0073](../adr/0073-the-chrome-comes-from-look.md)), and each group of
commands is a `look-group` labelled with its name. It replaced a menu bar
under the band ([ADR-0064](../adr/0064-the-chrome-is-a-band-and-a-rail.md)) — three of the
four views carry no menus at all, so the row was empty or nearly so most of the
time while taking a band's worth of height off the canvas, which is what the
drawing can least spare.

Every command the editor has is a button on it, with the label and the key that
does the same thing in the tooltip a pointer resting there reads. The key is
written in look's `Mod+S` form and shown for the platform.

    views  Run  ·  Throttle  ·  Stock  ·  Edit
    View   Zoom out −  ·  Zoom in +  ·  Fit 0  ·  Netlist N
    File   Export SVG…
    Edit   Undo ⌘Z  ·  Redo ⇧⌘Z

The run view's rail is the views and the three `View` commands; the driving
control is on the band, the railroad's mode being no one view's
([PANEL.md](PANEL.md)). Its
document is a railroad somebody else is running, so
it has no `File` and no `Edit`; the throttle and the stock screen draw no
document with a viewport and have no commands at all, so the views are the whole
of their rail. `RAIL` in `model/commands.ts` is a record keyed by view.

**Rotate, Flip, Delete and Properties are not on it.** They apply to a
selection and read in the right-click menu with their keys beside them; four
buttons that are dead whenever nothing is selected say less than a menu that
opens on the thing they act on.

**There is no `Open`, no `New` and no `Save As`.** Which railroad is loaded
is the whole system's and the settings dialog picks it, with the tick rule the
old `File` menu used to carry ([The band](#the-band)); making one is the
dialog's too (ADR-0072, decision 3), so the editor holds the loaded railroad
and no other, and `File` is what can be done to that one drawing. Backup is
the store's and not the drawing's, so it is there too.

**There is no `Save`** (ADR-0085): the editor saves when it is left
([Files](#files)). `⌘S`, which was Save, and `⇧⌘S`, which was Save As, are
still taken from the browser and do nothing else, so a hand that remembers
them saves no web page either.

**`View` comes first wherever there is one.** Zoom and fit are pressed
constantly — while drawing, and while following a train across a railroad too
large to see at once — and both views draw on the one canvas (#168), so the
three sit in the same place whichever view is up. A person who has learnt where
Fit is does not learn it again on the other view.

**Nothing on the rail takes the keyboard.** A rail has nothing that comes down
over the work, so there is no state in which a bare key belongs to the chrome:
`r`, `f`, `n`, `0`, `+`, `-`, Delete and Backspace reach the canvas whatever the
rail is showing, and Escape clears the selection. Nothing on the band hangs over
the work either. The settings dialog is modal, and while it is up the keyboard
is the dialog's.

**A shortcut is still not a bare key.** `⌘Z` is the editor's and is taken
from the browser, as `⌘S` is, so Chrome's own `⌘S` never offers to save the
page over the app.

**Below a short or narrow window the rail lies down** along the top of the
work, as the occupancy UI's does: a column of twelve buttons does not fit a
phone held either way, and the throttle is used on one. The strip and the
height and width it turns at are look's
([look ADR-0002](../../../look/docs/adr/0002-narrow-window-rail-becomes-a-strip.md)).

What is dead and what is alive is not the rail's to decide. Rotate, Flip and Delete are dead on an empty
selection, Rotate and Flip on one holding only widgets, Properties on anything
but one symbol that has some or one widget, Undo and Redo
at the ends of the snapshot stack, and Export SVG… with nothing to export. The
zoom commands are dead in neither view: both draw on the one canvas, and an
empty sheet still zooms. Those rules
are `model/commands.ts` with a test and no DOM, which is the rule
[below](#tests): the model owns the document, a component owns the DOM, and a
rule that is neither is a module in `model/`. The keyboard asks the same module
the rail does, so a button and the key its tooltip names cannot come to mean
different things. One switch turns the command into the verb it runs, and its
default arm assigns the id to a `never`, so a command added to the union without
an arm fails to compile rather than drawing a live button that does nothing
(#102).

Export SVG… writes the drawing to a file; what it writes is under
[Files](#files).

## Canvas

**There is one canvas and it has two modes.** The editor and the run view are
two views of one railroad
([ADR-0038](../adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md)), and
both are looking at the same drawing: the viewport, the artwork, the wires,
where every symbol sits and how a block is labelled are the same question
twice, so `tc-canvas` answers it once. `mode` decides what only one of them
draws — **edit** has the pins, the face marks a wire in flight asks for, the
ghost and the rubber band; **run** has the live state painted over the
drawing, which arrives as data and is [PANEL.md](PANEL.md)'s. Two components
was an accident of build order, and its price was that the run view had no
zoom and no fit at all ([#168](https://github.com/rails49/control/issues/168)).

**What a press means is the view's, not the canvas's.** Each hands over a
gesture machine (`model/machine.ts`) — the editor's `Gesture`
(`model/gesture.ts`), the run view's `Drag` (`model/drag.ts`) — and the canvas
converts the pointer's pixels into squares, calls one method per event, and
draws what the machine says is in flight. It decides no meaning, which is the
rule this document already states for the model and the DOM
([Tests](#tests)) applied to the pointer. The viewport is the exception in the
other direction: zoom, the wheel and the pan are the same picture-moving in
either view and a machine cannot reach the `viewBox`, so they are the canvas's
own and neither machine is asked.

The canvas is a grid of squares, and the grid is not negotiable. A symbol
occupies one or more whole squares; each square is free or occupied by exactly
one symbol. Pins sit at the centres of square sides, which is why symbols
rotate in 90 degree steps and flip. A turnout also steps by 45 degrees, which
puts its straight road on the diagonal of its two squares with every pin still
on a side centre ([Symbol geometry](#symbol-geometry)). Other diagonal running
comes from wires at angles, not from rotating symbols.

**The squares are not ruled. While a wire is in flight the face centres are
marked instead.** A grey dot sits on every centre of a square side: that is
where every pin sits, and it is exactly where a wire can land a bend, so the
marks and the landing sites are the same set. They are drawn between the click
that starts a wire and the one that ends it and at no other time, that being
when the question is asked; the sheet is otherwise bare.

Ruled lines marked the square corners, which are the one class of point no pin
can occupy and no wire can reach. No shift of a ruled grid could have fixed
that — pins fall on both families of side centre, the ones a whole step across
and half a step down and the ones the other way about, and no one translation
carries both onto the crossings of a square grid. The dots read as a brick
pattern rather than a scatter: along any row they are one square apart, and
the next row is half a square across and half a square down.

A free-standing pin sits at a face centre like any other pin. Being on a
boundary it occupies no square, so a bend may sit against an occupied one.

Placing and dragging keep that invariant. A drop that would cover an occupied
square places nothing, and the ghost says so before the drop by tinting the
squares in the way. A drag of the selection holds its last legal offset while
the pointer is over an obstacle, and follows the pointer again once the offset
is clear.

Rotate and flip are not constrained, since a turned symbol has a different
footprint and can land on a neighbour. An overlap is marked instead, on the
squares that are shared, in the quieter of the two weights, since it derives
fine ([Validation](#validation)). It is computed from the
drawing rather than raised by the action, so it reads the same after an undo or
after opening a file that already had one.

Zoom and pan are the SVG `viewBox`: the wheel zooms about the pointer and the
middle button pans. On a touch screen two fingers do both at once
([#894](https://github.com/rails49/control/issues/894)): each keeps the square
it landed on under it, so spreading or closing them zooms about their midpoint
and moving them together pans. The second finger landing abandons whatever the
first began — a drag, a band, a press — as a cancel, and nothing the fingers do
is a gesture again until the last of them lifts; `model/pinch.ts` has the
arithmetic. A finger or a pen held still for half a second opens the
right-click menu, as on a run (#1275). Both directions of the wheel were there
from the start and neither was findable, so the rail carries a minus and a plus
beside Fit and the keyboard has `+`, `-` and `0`. All of it is both modes': the
run view gained every bit of it by being drawn here. **Fit** frames
`scene.fitBox`, which is also what an exported file is drawn in, so a view
fitted and a file written frame the same thing — the marks that sit on the
sheet without being pins, a lone portal's label among them, included.

A bend is placed by the same two keys as any other symbol, `at` naming a cell
and `rot` turning its one pin onto a face of it
([DRAWING.md](../store/DRAWING.md#geometry)). That makes a bend's `rot` its
orientation rather than a turn, so dragging one cannot translate by whole cells
the way every other symbol does: it would only ever reach faces of the
orientation it was born with. A bend dragged alone snaps to the nearest face
instead, `rot` and all. In a selection of several it translates rigidly with
the rest, where the whole-cell rule is the one that applies.

No committed drawing has any placement, so opening one deals its symbols into
rows to be dragged from. That is not auto-layout and says nothing about the
topology; it is an ordinary edit, undone like any other and saved only if the
drawing is saved.

## Palette

A symbol is dragged out of the palette onto the canvas. There is no armed tool
and no mode: nothing about the editor's state changes what the next click on
the canvas means, which was the trouble with arming a tile — the screen said
the tile was pressed, and nothing said the next click would put a turnout
where you were only trying to select.

The symbol follows the pointer as a ghost drawn on the grid, at the cell it
would land on, in the artwork it will be placed in. Its footprint centres on
the pointer; `at` names a whole cell, so an even-width footprint lands half a
square off, which is as close as the grid allows. Nothing is drawn while the
pointer is off the canvas, there being nowhere to place it there.

`r` turns the ghost and `f` flips it, the same two keys that turn and flip a
selection. `r` steps a turnout by 45 degrees and every other kind by 90. The
orientation is sticky: it carries into the next drag, whatever the kind,
because a rotated run of turnouts should cost one keypress for the run and not
one for each of them. A kind other than a turnout takes the quarter turn below
a turnout's 45 degree step. The tiles keep showing the symbol at 0 degrees;
the ghost shows the truth the moment it is grabbed. Escape, Delete and the
right button abandon the drag.

A portal is placed as a pair. Dropping one puts its mate straight back in
flight, wearing the same label and turned 180 degrees, so the next click lands
the far end. The turn suits track that vanishes and continues the same way
somewhere else, whose two mouths face opposite; `r` turns it for the drawings
that do not. Nothing is asked and nothing is armed: the mate is the same ghost
under the same three keys, and the pair is one undo step, so undo takes both
halves back and undo mid-flight takes the first half and the ghost together.
Abandoning the mate leaves one portal, which is a fault marked on the drawing
rather than an error ([ADR-0020](../adr/0020-a-portal-is-placed-as-a-pair.md)).

Tiles carry no names. Each kind is drawn one way, so the drawing is the name.
The hint line under the tiles reads a tile's name while a pointer rests on the
tile or a finger holds it, and *drag a symbol onto the sheet* otherwise.

The tiles are laid out in five groups, the first four in the order of the
table below, two tiles to a row:

- **Block**, by itself.
- **Points**: the turnout on a row of its own, then the single and the double
  slip side by side.
- **Crossings**: the two 90 degree crossings side by side, then the crossing.
- **Ends**, the two ends of a drawing: the terminal, where track stops, and the
  portal, where it leaves the sheet.
- **Widgets** ([below](#widgets)).

A third tile sits in the left column, so every group shares the same two
columns. Each group is a box of its own, drawn as the throttle panel draws a
function button: the `--body` ground, a `--rule` border and round corners. The
boxes have no headings. A heading would be the only word in the palette,
naming a category the symbols already show. The block takes a whole row rather
than half of one: its 6x1 tile is as wide as the pane allows, and halving it
would draw it smaller than every other symbol when the tiles are all at one
grid square.

**A divider right of the palette sets its width**
([#1401](https://github.com/rails49/control/issues/1401)). The palette, the
drawing and the netlist are panels on the paper colour, and the view's
background is the darker grey `--gap`, as the run view's is
([PANEL.md](PANEL.md)). The divider is a strip of that grey between the
palette and the drawing. A person drags it with a mouse or a finger. It is
look's `look-gap`
([rails49/look#62](https://github.com/rails49/look/issues/62)): clear at
rest, and look's hover colour under the pointer and while dragged. The width
is measured from the view's left edge. It has a least, and a greatest that
leaves the drawing a least width of its own; both are in
`ui/src/model/divider.ts`, and they hold when the window changes size. Until
the divider is first dragged the palette is the shell's `--pane` wide. The
width is kept in the browser's `localStorage`, under `tc49.palette`, and a
reload brings it back. It is not on the bus and not in the store. The drawing
follows its new width as it does when the window changes size, and is not
fitted again.

The placeable symbols, with their semantics defined in
[DRAWING.md](../store/DRAWING.md#symbols). The images are the tiles themselves,
all at one grid square, so a symbol's width here is its footprint; the
dimensions below are normative.

| Symbol | | Notes |
| --- | --- | --- |
| Block | ![block](images/symbol-block.svg) | shows occupancy on the panel; carries a signal and a sensor at each end |
| Turnout | ![turnout](images/symbol-turnout.svg) | |
| Single slip | ![single slip](images/symbol-single_slip.svg) | |
| Double slip | ![double slip](images/symbol-double_slip.svg) | |
| 90° crossing | ![90 degree crossing](images/symbol-crossing_90.svg) | upright, two straight routes |
| 90° crossing, diagonal | ![90 degree crossing, diagonal](images/symbol-crossing_90d.svg) | the same at 45 degrees |
| Crossing | ![crossing](images/symbol-crossing.svg) | |
| Terminal | ![terminal](images/symbol-terminal.svg) | deliberate track end |
| Portal | ![portal](images/symbol-portal.svg) | paired by label; placed as a pair |

Signals and sensors are not palette entries. Every block has both at both
ends, so there is nothing to place.

### Widgets

The fifth group is the widgets: a button, a toggle and a text
([ADR-0087](../adr/0087-a-widget-is-on-the-drawing-and-control-carries-its-payload-without-reading-it.md)).
A widget is not a symbol. It sits in the drawing's own `widgets` mapping
([DRAWING.md](../store/DRAWING.md#widgets)), has no pins, and nothing derives
from it. Each tile shows the face a new one has: a button, a toggle and the
word `text`. The word is drawn at the `large` size so it reads at the tile's
size, while a new text widget starts at `normal`.

A widget is dragged out, selected, moved, rubber-banded, deleted and undone
the way a symbol is. It does not turn: `r` and `f` leave one in flight as it
is, Rotate and Flip leave a selected one alone, and its right-click menu offers
neither, only Properties… and Delete. Nothing keeps a widget off a symbol or
another widget, so its ghost is never blocked; it is drawn over the symbols,
and a press there takes the widget, a pin under it still starting a wire.

A widget moves by half squares when the selection holds only widgets, so it
can sit between two rows of track. A selection that holds a symbol moves by
whole squares, and the widgets in it keep their offset from the symbols.
Symbols, wires and bends stay on whole squares.

A new one lands on the half square nearest the pointer, a toggle's two
squares centred on it, and is named for its kind with the lowest number no widget
has, `text1`, `button1`, `toggle1`. It writes what the store needs and
nothing else: a button's `payload` is its own name, and a toggle's `on` and
`off` are `on` and `off`, which must differ. A text widget's words are left to
the schema's defaults, `normal` and `center`.

On the canvas a widget is its face alone, with no box, name or kind
([#939](https://github.com/rails49/control/issues/939)), and looks the same
as on a run:

- A **text** widget is its words, run from its square the way `align` says
  and cut only at the canvas's edge. The editor shows its default, its codes
  read for bold and colour as on a run ([PANEL.md](PANEL.md#what-it-shows)), or its
  name and a question mark in the hint's colour where it has none, so it can
  be seen and taken: `current?`. A press lands on the words, as wide as the
  characters the codes leave.
- A **button** is a ring round a disc on its one square.
- A **toggle** is a rounded track with a knob across its two squares, shown in
  its default position, or off where it has none.

A selected widget is drawn in the selection's colour. What a widget shows on
a run is the run view's ([PANEL.md](PANEL.md)).

### Units and colours

One grid square is the unit G. Every dimension on the canvas is a fraction
of G, so the drawing scales as one piece; the size of G on screen is the
`viewBox` zoom and is not stored. Track and wire width is W = f·G with
f = 0.15. The fractions and the colours are named constants in one
TypeScript module, the colours as CSS custom properties; configuring the
look is editing that module, not a settings UI.

Each colour has a second value for a dark page. `look.css` carries both
Shoelace themes and `prefers-color-scheme` decides, with no toggle in the page;
the work follows the theme and the chrome — the band across the top and the
rail down the left — keeps one value in both. The chrome's colours, the size of
a rail button and the height the rail turns into a strip at are
`@rails49/look`'s, and this app sets none of them
([ADR-0073](../adr/0073-the-chrome-comes-from-look.md)).

Track is drawn solid, never patterned: wires run at any angle, so a pattern's
spacing would vary with direction. A track stroke ends in a round cap and pins
are round, so track joins seamlessly at any wire angle. Where a run changes
direction the corner is drawn as a curve ([Drawing wires](#drawing-wires)).

Track that ends inside another shape is cut instead, because a round cap would
bulge past a buffer bar or a portal's mouth. Where the end is square the cap is
butt; where it is oblique the stroke is clipped, so the stub still lights and
still widens like any other track rather than reading as a solid.

The signal, the buffer bar and the portal's mouth are proportioned
against the grid square rather than against W. They are marks the size of a
tile, not track that widens with it, so their fractions are of G and stay that
way.

Colours follow the editor's mode. In edit mode track is black and a block's
rectangle is white, and a signal shows all its lamps lit. Run mode, out of
scope for now, recolours by toggling classes: track by route reservation, a
block's rectangle by occupancy, and a signal by dimming the lamps its aspect
does not light, whichever aspect the dispatcher says
([ADR-0025](../adr/0025-a-signal-is-what-the-dispatcher-tells-the-driver.md)).
An aspect is a set of lamps rather than one of them, so the class goes on the
signal's group and never on a lamp. In run mode one lamp is lit, as SBB
system N sets them: `stop` red (Halt), `caution` amber (Warnung) and `clear`
green (Fahrt) ([ADR-0094](../adr/0094-caution-is-warnung-the-panel-draws-system-n-and-the-throttle-system-l.md)).

### Pins

Pins are circles of diameter W. In edit mode every pin is drawn: green when
satisfied, red otherwise, straight from `/review`'s `red_pins` — the front
end computes no topology. In run mode pins are not drawn and track reads as
continuous.

### Symbol geometry

Coordinates in G, origin at the top left of the unturned footprint, pins on
face centres as always. Rotations and flips give the other orientations.

**Block**, 6×1, pins at `(0, 0.5)` and `(6, 0.5)`. A centred rectangle
4G×0.8G, border 0.3W, filled white in edit mode, and a 1G track stub on each
side. The label, the block's name or the train parked in it, is
centred in the rectangle; sensors are not drawn and everything else lives in
the right-click dialog. An A at the rectangle's lower corner on side A marks
that side, at 0.3G in the track's colour and turned as the label is.

The label turns with the block but not inside its artwork: a horizontal block
reads upright and a vertical one bottom to top, at both quarter turns and
under a flip, so a label is never upside down and never mirrored. Which end is
A is shown by the A, not by the label. It is drawn at 0.50G, or at
whatever smaller size makes it fit the rectangle's long side — that being the
width it has to fit whichever way the block stands. The size is estimated from
the name's length rather than measured, since measuring means a second render
pass to read a number the label is already laid out from, and a label a few
percent smaller than it had to be is invisible where a render loop is not.
There is no floor: a name long enough to shrink past legibility is drawn small
rather than clipped, because the zoom rescues small text and nothing rescues
text that is not there.

Each stub carries a signal centred on it, unless nothing ever leaves that end:
a chamfered plaque 0.75G by 0.22G floating 0.09G clear of the track, holding
three lamps 0.11G across at a pitch of 0.22G, with 0.10G of margin at each
end. There is no mast. The A signal hangs below the track, on the left of a
train leaving through A, as the SBB places signals. The B signal is the A
signal turned 180 degrees about the block's centre, above the track with its
lamps in the opposite order, which keeps the symbol point symmetric and makes
rotation and flip read naturally.

**The lamps are ordered by distance from the block's rectangle**: green
furthest, red between, amber nearest. That is the Swiss head — green, red,
amber from the top — laid on its side with its top pointing away from the
block. Distance from the rectangle is the only way to say it that survives a
rotation, a flip and the 180 degrees between the two signals of a block; a
plaque lying along the track has no top of its own.

The plaque grew only in the middle. Its width across, its 0.09G chamfers and
its 0.09G clearance of the track are the two-lamp plaque's, and so are the
lamp pitch and the end margins: `2 x 0.22 + 0.11 + 2 x 0.10` is the 0.75G. At
0.5G from the pin it spans 0.125G to 0.875G of a 1G stub, clear of both the
pin and the rectangle. These numbers were settled by looking at the built run
mode, which is what the earlier draft of this page deferred them to.

**An end nothing leaves carries no signal.** A siding's blind end — station-C
4's B end, which runs into a buffer stop — could only ever show red, and a
signal that can never clear is furniture. Which ends those are is read off the
derived layout: an end appears in a transit or it does not, joints being
transits too, so no topology is computed here. The plaque and every lamp are
omitted rather than dimmed, a dim signal being an aspect and there being no
signal there to show one.

An end goes dark only once its pin is satisfied. An unwired end is in no
transit either, but it is unfinished rather than blind, and a block whose
signals vanished the moment it was dropped — the palette tile and the ghost
having just shown both — would read as a fault in the drawing rather than a
fact about it. An invalid drawing is no answer at all, and every
signal stays.

**Terminal**, 1×1, pin at `(0, 0.5)`. A track stub from the pin to a
vertical bar 0.6G tall and 1.2W wide: the buffer stop. The stub is cut square
at both ends. At the bar the cut keeps it from bulging past it; at the pin the
pin covers the cut in edit mode and the incoming wire's round cap covers it in
run mode.

**Turnout**, 2×1, the footprint a slip has, on three of a slip's four pin
sites. It has two forms, and `rot` picks between them:

| `rot` | `toe` | `straight` | `diverging` | slip pin sites |
| --- | --- | --- | --- | --- |
| 0 | `(0, 0.5)` | `(2, 0.5)` | `(1.5, 0)` | `a1`, `a2`, `b2` |
| 45 | `(0.5, 0)` | `(1.5, 1)` | `(2, 0.5)` | the mirrored slip's |

`rot` is one of 0, 45, 90, 135, 180, 225, 270 and 315: `rot: 45 + 90k` is the
45 form turned `k` quarter turns, and `flip` mirrors either form. That is 16
orientations, each with every pin on a face centre. Not flipped, the straight
road runs along `rot`, clockwise from east, and the diverging road leaves to
its left; flipped, both are mirrored. The frog is `(1, 0.5)`, the face centre
the two squares share, in both forms.

Both roads leave the toe. The straight road is one straight stroke to
`straight`. The diverging road runs in line with the straight road to √2/2 of
a square before the frog, then one quadratic curve with the frog as its
control point to √2/2 of a square past the frog on the diverging side, then in
line to `diverging`. It meets a 45 degree wire, or a horizontal one, in line,
and the straight stroke is what shows which road `closed` takes. A wire
continuing at 45 degrees from the diverging pin of the 0 form reaches the next
row's track line in half a square, which is how turnouts stack between
parallel station tracks.

**Crossing and slips**, 2×1. Route `a` is the horizontal, `a1` at
`(0, 0.5)` to `a2` at `(2, 0.5)`; route `b` is the 45 degree diagonal, `b1`
at `(0.5, 1)` to `b2` at `(1.5, 0)`. They cross at `(1, 0.5)`, the face
centre the two squares share, so the crossing is exactly two turnouts toe to
toe, the second rotated.

All three kinds share this artwork. A slip adds its slip road, drawn between
its two pins as a turnout's diverging road is: one for the single slip
(`a1`–`b2`), both for the double (`b1`–`a2` as well). A slip turns in quarter
turns only.

Each leg is one stroke from pin to pin, so a lit transit lights exactly the
track it traverses: a through route its straight stroke, a slip road its
curve. On a run the roads a point is not set to are faint and drawn under the
solid ones: a thrown double slip shows both curves solid and both through
routes faint, and a closed one the reverse.

**90° crossings.** `crossing_90`, 1×1: two straight routes through the four
face centres, horizontal and vertical. `crossing_90d`, 2×1: the same
crossing drawn diagonally, a symmetric X of two 45 degree routes, `(0.5, 1)`
to `(1.5, 0)` and `(0.5, 0)` to `(1.5, 1)`, crossing at `(1, 0.5)`. They are
two kinds, not two appearances of one, because their footprints and pin
positions differ; a symmetric X through the centre of a square footprint
would need corner pins, which is why the diagonal one is 2×1.

**Portal**, 1×1, pin at `(0, 0.5)`. A track stub whose end is cut at 22
degrees from vertical, and two grey hairlines at that same angle beyond it,
each about 0.53G long: the first crosses the track's centreline at the cut, the
second 0.09G further out.

A portal whose label pairs with nothing wears that label, drawn in red beside
its mouth: 0.30G text, upright at every rotation, beginning at `(1.2, 0.5)` of
the symbol's own coordinates — past the mouth, on the side no wire lands. The
end nearest the mouth is the end that sits on the point, so the label runs
outwards however long it is instead of back across the artwork it marks. The
fit takes the mark into its bounds as well as the pins: a portal's one pin is
on the side away from its mouth, so the outermost thing in a drawing can be
the very mark that wants looking at.

The mark is the label because a lone portal is otherwise invisible twice over —
nothing says it is unpaired and nothing says which label it is looking for — so
the mark names the string to type at the other end
([ADR-0020](../adr/0020-a-portal-is-placed-as-a-pair.md)). Which portals wear
one is `/review`'s answer, not the editor's.

A block's label is the only text a *correct* drawing carries. Nothing else is
named on the canvas, a paired portal and a junction region included; a name is
read in the properties dialog and in the netlist pane. The unpaired portal's
label is a fault mark rather than a name the symbol wears, and it goes away
when the label pairs.

Each kind has exactly one appearance; diagonal legs are always 45 degrees.
The former `angle` property that picked between appearances is removed
(no committed drawing used it), and with it the appearance row in the
properties dialog. The one thing a wire changes is how a symbol's track ends:
where a wire leaves a pin out of line with the track, the track stops short of
that pin and carries on round half of the curve that joins the two
([Drawing wires](#drawing-wires)).

## Drawing wires

Clicking a pin starts a wire: a wireline follows the pointer and ends where
the click would land it — on the pin under the pointer, or on the face centre
a bend would take, which is one of the dots. The line is therefore a statement
about the drop rather than about the mouse. It was once pulled onto multiples
of 15 degrees as an aid for laying parallel track, but the drop always used
the raw pointer, so the angle drawn could be half a square out from the one
the wire got; a wire takes whatever angle its two pins give it. Clicking empty
canvas places a free-standing pin, a bend, and continues; clicking a pin that
can accept the wire ends it.

Several pins can share one point: a bend dragged onto a full pin stays
there, and no wire joins the two. A click lands on all of them, and the wire
ends on the first that accepts it. A click off every pin
lands on the pins of the face centre a bend would take, so a bend is placed
only on a face centre that holds no pin. Where pins are there and none accepts
the wire, the click does nothing
([#1301](https://github.com/rails49/control/issues/1301)).

A wire is drawn straight between its two pins, and where a run changes
direction the corner is drawn as a curve
([#1297](https://github.com/rails49/control/issues/1297)). Where exactly two
tracks meet at a pin out of line, each stops short of the pin and one
quadratic curve with the pin as its control point joins them, as a turnout's
diverging road is drawn round its frog. A track is a wire or a symbol's own,
so that is:

- at a bend, its two wires;
- at a symbol's pin, the symbol's track and the wire leaving it;
- where a pin was dropped on a pin, the tracks of the two symbols. Wired pins
  at one place count as one, so in a drawing opened with a bend joined to the
  symbol's pin under it, the symbol's track and the bend's other wire are the
  two.

A wire stops √2/2 of a square short of the pin, or half its length where it is
shorter, so the corners at its two ends do not overlap. At 45 degrees, with
room on both sides, the corner is a turnout's own curve. A symbol's track
stops as far short as the track it meets, or as far as it is straight where
that is less:

| Track | Straight for |
| --- | --- |
| a block's stub | its whole length, 1 |
| a terminal's stub | its whole length, 0.6 |
| a portal's stub | all but a track width before the mouth, 0.54 |
| a through road | as far as the frog |
| a diverging road or a slip road, at its level end | 0.29, where its own curve begins |
| a diverging road or a slip road, at its 45 degree end | nothing: it is a curve to the pin |

Where the track is a curve all the way to the pin — the diverging pin of an
unturned turnout, the toe of a 45 degree one, the diagonal end of a slip
road — nothing is cut and the corner stays sharp. So does a pin where one
track ends or more than two meet, and one where the two double back.

A curve between two wires is the wires': it wears the lit class of the more
strongly claimed of the two. A curve that begins on a symbol's track is drawn
in two halves that meet at its middle. The symbol draws its own half as the
end of each road that ends at the pin, so that half is lit, faint, selected
or marked as the road is, and the wire's half wears what the wire wears. A
bend the curve passes beside draws no lit dot, and a wire with no length, or
with none left between the curves at its two ends, draws nothing.

The curves are drawing only: nothing is stored and nothing derives from them.
A pin stays where it is, and in edit mode its dot stays on it, beside the
curve. A wire is still picked against the straight line between its pins, and
the wireline of a wire being drawn stays straight. A wire may still run at any
angle.

Dropping a symbol so that one of its pins lands on another's is the fast way
to join them, and it writes a real wire of zero length. Turnouts are usually
built this way. What it does not do is make position meaningful: the wire is
in the file, so dragging the symbol away later stretches the wire instead of
breaking the connection.

A bend joined to another pin on its own point by a wire of no length is
absorbed by that pin
([#1304](https://github.com/rails49/control/issues/1304)): the bend's other
wire, where it has one, is re-pointed to the pin, and the bend and the wire of
no length are deleted. `[x, n1.P]` and `[n1.P, sw1.toe]`, with `n1` on
`sw1.toe`, become `[x, sw1.toe]`. The other pin may be a bend, and then the
one earlier in `symbols` stays, holding the other wires of both. It does not
matter how the wire came to have no length: a symbol placed, moved or turned
onto a bend, a bend dragged onto a pin, or a wire drawn between a pin and a
bend on its point.

- The re-pointed wire keeps its place in `wires`, and the pin takes the
  bend's place in it. A wire in the mapping form keeps its `connection`; one
  with no name takes the deleted wire's.
- A bend whose re-pointed wire would be a second wire between two pins is
  left as it is.
- A wire of no length between two symbols' pins stays. So does a bend on a
  pin that no wire joins it to.
- Placing, moving, rotating or flipping a symbol, dragging a bend and ending
  a wire each take every such bend in the drawing, inside that edit's undo
  step. Opening a drawing that holds one does not change it.
- A bend the pass leaves holding no wire is deleted with it.

Wire geometry is decorative. Wires must not cross symbols or other wires, but
the rule is enforced by warning, never by rejecting the edit: an overlap is a
misleading picture, not a wrong layout, so the offending segments are
highlighted and listed, and derivation proceeds. Rejecting edits would mean
collision detection fighting every drag.

## Editing

Left click selects; drag moves; mouse rubber-band or shift-click selects
groups. Moves rubber-band the wires: a wire carries no geometry and is drawn
from where its two pins are, corners included, so an endpoint attached to a
moved pin stays attached and stretches, a wire whose both owners move
translates rigidly, and a move cannot change the derived layout. Rotate, flip, and delete apply to the
selection, from a right-click menu with key bindings; each selected symbol
turns about its own cell rather than the selection turning as a block.

`r`, `f` and Delete are the whole verb set, so the page carries no bare verb
*button*: a button that duplicates a key it does not teach is a button doing
nothing.

That rule is about buttons, not menus. A menu names the key beside each item,
which is where a shortcut is conventionally learnt, so every verb lives in one
— the right-click menu here, and the [bar](#the-bar) — and a line under the
palette heading covers the drag, which has no menu to hang one on. Cut wire
does not move: no menu that reads the selection can act on a wire, so the
editor keeps both menu systems deliberately.

Click and drag mean different things on a pin, and which one it is is settled
by whether the pointer moves. A click starts or ends a wire; a drag past a few
pixels takes hold of the bend instead. Drawing a wire is click-then-click
rather than a drag, so the threshold cannot steal one.

Deleting a symbol deletes its wires, and the pins at their far ends go red.

A bend is taken out of a run by dragging it onto the pin or bend next to it:
its two wires become one ([Drawing wires](#drawing-wires)). A bend holding
one wire, dragged onto the pin that wire comes from, goes with the wire.

A wire is cut from its own right-click menu, which is the only way to delete
one: a wire has no symbol to select, so no keystroke can take it, and the
verbs above all read the selection. Cutting leaves both pins a wire short and
so red, which is what says where the track now stops. The menu offers the cut
only where no symbol is under the pointer, since a symbol's own wires pass
within a hair of its pins — an abutted one has no length at all — and a click
on a turnout is a question about the turnout.

Undo and redo are snapshot-based: the drawing is a small document, so every
mutation pushes a copy. Copy and paste is not supported; it opens id and
portal-label questions that rare layout editing does not justify.

### Properties

The right-click dialog edits, per kind: a block's name, its length, the address
of the signal at each of its ends and the name each end's sensor is known by,
its passing speed, stopping speed and stop position, a portal's label, a turnout's or a slip's address, and whether that address is
reported.

Beside a turnout's or a slip's address, `Reported` says the hardware at it
reports where the point lies, so the Run view draws it from `device/point` and
a train waits for it
([ADR-0097](../adr/0097-a-reported-point-lies-where-device-point-says-and-a-train-waits-for-it.md)).
Checking it adds the address to the drawing's `reported` list and clearing it
removes the address
([DRAWING.md](../store/DRAWING.md#hardware-ids)). The flag is the address's,
not the symbol's: every symbol wearing the address shows the same state, and
typing another address shows that one's. A symbol given another address does
not carry the flag to it, and an address no symbol wears any more, after a
readdress or a delete, leaves the list, which the store would otherwise refuse.
With no address the box cannot be checked.

**A name is typed only where a person has to say it out loud**
([ADR-0023](../adr/0023-internal-names-are-minted-and-hidden.md)). That is a
block, which the operator names and the bus carries, and a portal label, which
is how a pair of mouths is known to be a pair. Every other name (a turnout, a
slip, a crossing, a pin, a terminal) is minted, hidden, and read in the netlist
pane when it is wanted at all. A turnout was once named on the grounds that it
"has a motor the bus will address"; the bus addresses `addr`, not the key
([ADR-0022](../adr/0022-a-symbol-carries-its-hardware-address.md)), so one
handle on a point is enough and the drawing keeps the one hardware answers to.

A kind left with nothing to set opens no dialog: an empty modal is worse than
none, so a pin, a terminal and a fixed crossing are offered only the transforms.
New names are minted short — `b1`, `sw1`, `n1`, `e1`, `p1` — a key being read in
the wire list far more than anywhere else.

A block is asked for one address per end, `Signal at A` and `Signal at B`: a
signal is fixed wiring standing at one end, so what it answers to is typed here
the way a turnout's address is
([ADR-0022](../adr/0022-a-symbol-carries-its-hardware-address.md),
[DRAWING.md](../store/DRAWING.md#hardware-ids)). An end left empty is an end no
signal stands at, and the field is written out of the document rather than
saved holding nothing, the way a cleared turnout address is.

`Sensor at A` and `Sensor at B` are the name the hardware watching that end
knows its sensor by, for a system that names its own sensors and whose
protocol requires that name
([ADR-0063](../adr/0063-the-desired-half-may-ask-for-what-the-observed-half-cannot-report.md),
[DRAWING.md](../store/DRAWING.md#hardware-ids)). An empty field is the default,
`<block>.<end>`, which the placeholder shows and the block's name follows as it
is typed: an end is watched either way, so an empty field is not an unwatched
end. Left empty it is written out of the document, so the ordinary railroad
carries none of these and cannot drift from the topic.

`Passing speed`, `Stopping speed` and `Stop position` are the block's own, one
set for both directions
([DRAWING.md](../store/DRAWING.md#block-speeds-and-stop-position)). The two
speeds are in scale km/h. An empty `Passing speed` is no limit and an empty
`Stopping speed` is 30, which the placeholders show; an empty speed is written
out of the document and a typed one is written as a number. `Stop position` is
`At the far sensor` or `Centered`; `Centered` is written as
`stop_position: centered`, and `At the far sensor`, which a block that gives
none shows, is written out of the document. Applied untouched, a block writes
back the spec it was opened on.

A block's key is its only name: the one drawn in the block, read in the
netlist, and prefixed to every transit id in a trace. That is why it is minted
short and why renaming one is a real change. **A name the drawing already has is
refused here, where it was typed**, rather than reported afterwards: the dialog
stays open and says so. The dialog is the only place a name is typed, so it is
the only place a collision can be made, and a refusal read across the screen was
telling the author about a keystroke they had just made.

**A length the store would refuse is refused here too.** A block's length is a
positive whole number of millimetres (`tc49.lib.layout.check_length`, said once
for the browser in `model/rules.ts`), and a `0` typed into the field used to be
written onto the drawing and answered with a 400 on the save — the same
keystroke reported from across the network instead of beside the field. The
reason stands beside the Length field the number was typed in, the way a
rejected name's stands beside the Name field, and a bad name and a bad length
are said together rather than one after the other. A speed the store would
refuse, anything but a number above 0 and at most 500
(`check_block_speed`, `speedTrouble` in `model/rules.ts`), is refused beside
its field the same way, and Apply does nothing until every refusal is gone.

A block whose length occupancy measures shows that length in its Length
field, read-only, with the help text "Occupancy measures this block." The
page reads the lengths off `tc49/occupancy/state/block_lengths` as `layout`
reads them ([layout/README.md](../layout/README.md#what-it-reads-and-writes)),
and holds none while the broker is not answering (`blockLengths` in
`model/session.ts`). The editor shows none while no railroad is loaded. The
drawing keeps the length it holds: Apply writes that one back, a length typed
before the row arrived included, and refuses nothing about it. A block the row
does not name has the typed field. When a new row leaves the block out, the
field is typed again and shows the drawing's length.

**A widget's dialog** edits its name and the kind's own fields: a text's
size of words (`small`, `normal`, `large`), alignment (`left`, `center`,
`right`) and Default; a button's Payload; a toggle's On and Off, and its
Default, `none`, `on` or `off`. A widget's name is typed, unlike a
turnout's: it ends the widget's topic, and whoever writes the listener or the
script has to say it. So the
dialog shows the whole topic — `tc49/ui/state/text/<name>`,
`tc49/ui/state/toggle/<name>` or `tc49/ui/button/<name>` — as read-only text
to copy, and it follows the name as it is typed, a rename being a new topic.
A name that is not one topic level (letters, digits, `_` and `-`) or that
another widget has is refused beside the field and the old name stays; a
symbol's name is no clash, the two being apart. A toggle whose On and Off are
the same is refused the same way. A text widget's Default left empty, and a
toggle's Default `none`, are written out of the document.

A text widget's Default takes the ANSI codes a row does, with ESC, which
cannot be typed, written `\e`
([#1280](https://github.com/rails49/control/issues/1280)): the field shows
each ESC of the default as `\e`, each `\e` typed is ESC, and Apply writes ESC
to the drawing. `\e` always means ESC, and other backslashes are kept as
typed. The field's help names the codes: `\e[1m` bold, `\e[22m` bold off,
`\e[31m` red, `\e[33m` amber, `\e[32m` green, `\e[39m` colour off and
`\e[0m` all off. Under it a preview draws the default as a run does, bold and
coloured, following the field as it is typed; an empty default shows none.
Beside it four buttons, **Bold**, **Red**, **Amber** and **Green**, put a
start code before the selected text and its own end code after it —
`\e[1m…\e[22m`, `\e[31m…\e[39m`, `\e[33m…\e[39m`, `\e[32m…\e[39m` — or, with
nothing selected, both at the cursor with the cursor between them. None
inserts `\e[0m`, so bold and a colour overlap without one ending the other. A
button's Payload and a toggle's On and Off are sent as typed and are not read
this way.

Transit names are not edited here. A drawing can still write one on a symbol's
leg and derivation honours it — a name on a turnout's straight leg is taken by
every derived transit that runs through it, and a transit crossing two named
legs is refused, naming both ([DRAWING.md](../store/DRAWING.md)). The dialog
does not offer it: a derived transit is named for the two block ends it joins,
and those names carry the context. Dropping the field is what leaves a fixed
crossing with nothing to set at all.

### Junctions

A junction is a connected group of non-block symbols declaring at least one
transit, which is exactly what derivation computes, so the editor computes it
too rather than asking. Wire a crossing to a turnout and they become one
junction.

**A junction is read in the netlist pane, not tinted on the canvas.** Its name
heads its section there, above the symbols it is drawn from, so a stray wire
that merges two throats shows as one section listing both. Every junction was
once tinted as a region on the sheet, which put shading behind half the
symbols in a drawing while nothing was wrong; the same merged throat is one
section where you expected two, read rather than seen.

A junction in trouble was tinted too: a name another connection also wore, or
two its own symbols disagreed about. No gesture types a connection name, so no
gesture can make that clash, and the tint goes with it
([ADR-0023](../adr/0023-internal-names-are-minted-and-hidden.md)). Colour on the
canvas still means something is wrong; what it means it about is now a pin, a
label, a symbol or a way ([Validation](#validation)).

A region was never named. A junction drawn from one symbol is named after that
symbol, so a name written over the region sat beside the symbol and read as a
label the symbol carried — which is what the canvas reserves for a block.

**A connection's name is nobody's to type.** Names are minted, `j1`, `j2`, and
written into the drawing at once, so a junction always has a valid name and
nothing interrupts a sketch. Minting happens the moment `/review` says which
junctions exist, and folds into the snapshot of the edit that caused it, so one
action stays one undo step. There is no rename anywhere: a connection is not a
thing hardware answers to, so its name is bookkeeping the editor keeps for
itself, and the netlist pane is where it is read for debugging.

**Opening a drawing re-mints every connection name it carries.** A name already
written in one is not honoured: it is replaced before the first review is
drawn, and the drawing is marked as holding unsaved edits, because it does.
That is what makes a name clash impossible rather than rare: a typed name is
one an edit can merge with another, and choosing which half is station-A is not
the editor's decision to make. `reversing-loops`'s `station_a` stays in the
file's comments and in the netlist pane's section headers, under its minted
replacement ([ADR-0023](../adr/0023-internal-names-are-minted-and-hidden.md)).
Nothing about the format changes: a `connection` key is still written and still
read, so a hand-written railroad still loads and still derives.

Deleting a symbol can split a junction in two, and wiring two together merges
them. Either way names end up where derivation refuses them, and either way
the editor settles it. A split re-mints on both sides; a merge collapses to the
lowest minted name already on the junction, so what the diff shows is the other
names coming off. There is never a decision in it: every name being chosen
between is one the editor minted, the load pass leaving no other kind. What
tells a minted name from a typed one is the shape of the name itself, `j` and
digits being one the editor made and anything else one a person typed. The load
pass reads that rule to decide what to replace, and is the only place it is
still needed.

A wire joining two blocks directly is a connection too
([DRAWING.md](../store/DRAWING.md#a-wire-between-two-blocks)). Its name is
minted the same way and settled the same way, and nothing is drawn for it.

## Inspecting the netlist

The derived netlist sits beside the canvas and redraws as you edit. It is the
same content `tc49 layout show` prints: blocks, and per connection its
transits with their two block ends and its concurrent pairs.

**It is opened from `View ▸ Netlist` or by `N`, and closed by default.** Shut,
its column is not declared at all and the drawing has the width, and the item
is dead while no drawing is open — there is nothing derived to consult then,
and the key is dead with it (#90). Shutting the pane unlights whatever transit
was chosen in it, that being the only thing that could unlight one.

**A divider left of the netlist sets its width** while the pane is open
([#1401](https://github.com/rails49/control/issues/1401)). It is a second
`look-gap`, dragged as [the palette's](#palette) is. The width is measured
from the view's right edge. It has a least, and a greatest that leaves the
drawing a least width; both are in `ui/src/model/divider.ts`. Until the
divider is first dragged the netlist is 22rem wide. The width is kept under
`tc49.netlist`.

**With the netlist open the drawing keeps its least width.** The netlist
gives way first, down to its least, and then the palette. In a view too
small for all three the leasts hold. The view's stylesheet holds the two
widths against each other, on a drag and when the window changes size. The
width a drag keeps is held against the view's whole width, so a palette or a
netlist that gave way comes back when there is room again.

It stays a panel and not a popup: its whole advantage over `tc49 layout show`
in a terminal is that clicking a transit lights its way on the drawing, and a
modal over the canvas hides the thing being checked
([ADR-0024](../adr/0024-the-drawing-shows-its-own-faults.md)).

Selecting a transit lights its way on the canvas, symbol by symbol and leg by
leg, **and the wires between those legs**, so a chosen way reads as one
movement rather than as scattered lit frogs — and a way across a joint, which
crosses no symbol declaring a transit, lights at all. Which wires a way runs
over is the store's own rule, transcribed into `model/inspect.ts` and applied
one way at a time; the store proves it exact against every railroad it holds.
The pane also lists every other transit at that connection as either
concurrent or excluded, naming the symbol they share. *Exclusive because both take `sw16`*
is a claim about the drawing that can be checked by looking at it. Selecting a
symbol gives the inverse: every transit through it, split into those that can
run together and those that cannot.

`A3_B__CW_A` lit: out of station-A's track 3, across the throat, into station-C
west. That throat is the one the opening counts 19 transits and 33 concurrent
pairs at; its connection is `j1`, minted
([ADR-0023](../adr/0023-internal-names-are-minted-and-hidden.md)).

![a transit lit across the throat](images/butterfly-transit.svg)

Derivation refusing is shown the same way, at the edit that caused it.

## Files

A drawing is a file, `layouts/<name>.drawing.yaml`, in the installation's
store — `~/tc49/` unless something says otherwise
([#320](https://github.com/rails49/control/issues/320)) — and what keeps a copy
of it is [backup](#backing-the-store-up). **The open drawing is the loaded
railroad's and no other** (ADR-0072, decision 3): the row the layout
interface publishes names it, and `model/filing.ts` opens it off the store.
A row naming `""` — a box with no railroad loaded (#727) — closes it: the
editor holds an empty drawing under no name, the filing reads as saved with
no trouble and no review, Export is dead, and the
[stock view](STOCK.md) beside it holds no railroad either. A read, review or
save of the drawing that answers after the row names another railroad writes
nothing, even where the row has since named the first one again (#798).

**An invalid railroad opens in the editor**
([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md),
decision 4, #885). A loaded railroad whose drawing is not a valid drawing
stays named: after a restart, a save or a pick, the row names it with
`built: false`, and the editor holds its drawing like any other. The page
moves to the Edit view when the row first says so, so the drawing can be
fixed; a person who then goes to another view stays there, and the next
save that builds clears it. Power on keeps the Edit view shut as always
([Track power freezes the drawing](#track-power-freezes-the-drawing)); where
the row says so with power on, the page opens it the first time power reads
`off`, unless the railroad has been built or another named by then (#906).

`File ▸ New…` and
`Save As…`, which left the editor and the stock view on a drawing nothing
runs while the band named what did, went with #734; making a railroad is the
settings dialog's, where New writes an empty drawing and Copy loaded as…
copies every document of the loaded one, and each then asks for what it
wrote ([The band](#the-band)). Deleting or renaming a file stays in git,
where it is reviewable.

**The editor saves when it is left**
([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md),
decision 1). There is no Save button, no `⌘S` and no timer. The drawing is
written, where it has edits and track power reads `off`:

- on leaving the Edit view for another view;
- when the page is hidden or closed (`visibilitychange` to hidden,
  `pagehide`), with `fetch`'s `keepalive` so the write outlives the page;
- before ON, which then waits for the build
  ([Track power freezes the drawing](#track-power-freezes-the-drawing));
- before a railroad is picked, or made with New or Copy loaded as…, in the
  settings dialog, which then loads. The roster is saved there too
  ([STOCK.md](STOCK.md#when-it-saves), #1233). A save that does not land
  loads nothing, and the dialog says which document could not be saved. With no railroad loaded there is nothing
  to save into: New writes the drawing as the new railroad's, and a pick is
  refused (#1225).

A save asked for while one is in flight is that one, so a page hidden and
then closed writes once. Edits made while power is on or draining, which
only reach the page where power came on from elsewhere, are not written:
they stay on the page and the band marks them *unsaved* until the Edit view
is next left with power off. A save that fails reads in the band's trouble
chip and marks the edits *unsaved* the same way. Undo is unchanged: it is in
memory, and runs back across saves.

**Nothing asks before edits are thrown away, because no gesture of a person's
throws them away.** The railroad arrives on the bus as a fact the layout
interface reports (#371), and the row moving over unsaved edits is a load
somebody asked for elsewhere. The settings dialog saves the drawing and the
roster before a load it asks for; it used to refuse one while the roster was
unsaved ([#415](https://github.com/rails49/control/issues/415), #733, #1233).
A restore is refused over either document, in words naming which, *the
drawing*, *the roster* or *the drawing and the roster* (#703). The only
drawing open is one the store gave, so there is nothing unsaved that is not
an edit, and a drawing that arrived needing staging counts, because it has
changes to save.

`File ▸ Export SVG…` downloads the open drawing as a standalone SVG named for
it (#86). The picture is the canvas's own markup, cloned rather than composed
a second time, so the file is what the screen shows and cannot drift from it.
The plate at the top of this page is that export.

Three things change on the way out. The frame is the whole drawing, however
the canvas happens to be panned, and the sheet is redrawn to that frame.
Whatever is only a gesture in progress is left out: the landing marks, a wire
in flight, the rubber band, the ghost, the selection highlight. So the same
drawing exports to the same bytes whatever is under way.

The colours and widths live in the canvas's stylesheet inside its shadow root,
so a clone alone renders as unstyled black. `canvasStyles` itself is inlined at
the top of the document, with the palette written onto the `svg`, a file having
no host to inherit it from. Embedding the object the canvas renders with, and
not a copy of the rules, is what keeps the file and the screen in step.

The file is the user's and not the repo's: a Blob behind an `<a download>`, no
store round trip and no new endpoint. Editor only; the panel's own image is a
screenshot and PANEL.md wants nothing here.

### Backing the store up

`Settings ▸ Backup` is the one place about the store as a whole — every railroad in it rather than the one that is open: where it is,
what has moved since the last backup, what backup has not got, what git last
said, and the backups there are to come back to. The app **drives git and does
not own it**
([ADR-0053](../adr/0053-backup-drives-git-and-does-not-own-it.md),
[store/BACKUP.md](../store/BACKUP.md)): the presses are *Back up now*, the
switch that turns automated backup on, and *Back up to it*, which hands the
address of a repository the person made to the store: an empty one to adopt
([#355](https://github.com/rails49/control/issues/355)), or, on a store with
nothing drawn in it, the one an old box backed up to, whose latest backup it
brings in ([#694](https://github.com/rails49/control/issues/694)). Neither this tab
nor anything behind it runs `git init`, makes a remote or resolves a conflict.

A store nobody has made a repository is the ordinary state of a fresh
installation, so the tab says backup has not been configured and lists the
steps that configure it rather than reading as a fault, the key to paste
into that repository's deploy keys under them, and everything else in the
editor is unaffected ([#1237](https://github.com/rails49/control/issues/1237)).

**It says so when nobody is looking.** The app asks the store where backup
stands when it comes up and every hour after, and the band says what is wrong
as a press that opens Settings on its Backup tab, in every view
([The band](#the-band), #1075): *no backup set up*, *backup behind*, *backup
cannot run*, *backup refused* or *backup is off*
([store/BACKUP.md](../store/BACKUP.md#what-it-does-while-you-draw), #688). A
store inside another repository — a checkout's `bench/` — says nothing.
Settings asks the store afresh each time it opens, so the tab shows what the
store says now and not the note's reading, which may be an hour old.

The tab says the same thing at length: how many backups the other machine
has not been given and how old the oldest is. `Back up now` answers with the
commit, which is the backup and is made at once; the copy off the machine is
the store's own timer's, so it may not have happened yet when the tab
redraws.

**Restoring takes two presses**: the backup to come back to is chosen in the
list, and *Restore* beneath it is what does it. Over documents that have not
been backed up it is refused in words naming them, which arrives the way a
refusal from `/review` does — inside a 200, read rather than caught. The words
in the tab are git's own, kept whether the press worked or not: this app
knows nothing to add to *could not resolve host*.

**Trains on the layout do not freeze a restore**, as they no longer [freeze
the drawing](#track-power-freezes-the-drawing): the rebuild after it keeps
each train whose block is still drawn, and those whose block is gone come off
and are listed as unfit (#710, ADR-0071). With a railroad loaded a restore waits for track power
to read off, draining it first with *stopping trains…* and the stop sign in the
tab as a load does ([The band](#the-band)), and
refuses a backup that does not hold the loaded railroad —
rules the app hands the tab and the store server does not check. Closing
Settings while it waits restores nothing and leaves power as it is. A restore
also waits for the layout to say which railroad is loaded, and whether the
track has power, as a load does: until it has, nothing says the backup holds
the railroad the apps run (#759). After a
restore that worked the app asks for the loaded railroad again and reloads the
page (#688, [store/BACKUP.md](../store/BACKUP.md#restoring)).

## Validation

**Faults are marked on the drawing, not listed beside it**
([ADR-0024](../adr/0024-the-drawing-shows-its-own-faults.md)). A text list is
how a computer says what it found; a person drawing a railroad finds it by
looking, and half the old panel restated a mark the canvas already carried: a
red pin is called that because the canvas draws it red.

| Fault | Mark | Valid? |
| --- | --- | --- |
| A pin short of a wire | the pin, red | no |
| A portal label worn by other than two | the label, red ground | no |
| Derivation refused | the offending way, lit red along its path | no |
| A turnout or slip with no `addr` | the symbol, quiet mark | yes |
| Symbols sharing a square | the shared squares, quiet mark | yes |

Red is what stops derivation; the quieter mark is what derives but is
unfinished. An overlap is cosmetic, and a drawing with no addresses is a valid
layout nobody can drive yet. Without the split, an unaddressed turnout on a
busy layout would look as urgent as a broken one. Saving is allowed throughout.
The band carries the same distinction coarsely, one indicator saying only
whether the drawing is valid ([The band](#the-band)), and the netlist pane
reads *No netlist: the drawing is invalid.*

The two quiet marks share a weight and not a shape. An overlap is about the
squares, so the squares are tinted; a missing address is about the symbol, so
the symbol is ringed — a dashed outline round the squares it covers, which
leaves the artwork the ring is about legible under it. A fixed crossing has no
motor, takes no address
([ADR-0022](../adr/0022-a-symbol-carries-its-hardware-address.md)), and is
never ringed. Whether an address is the right one is not knowable here, so
having none at all is the whole of the check, and it is read off the open
drawing rather than from `/review`: the ring clears as soon as the drawing has
the address, no review asked for. The address is typed into the properties
dialog, which holds it as a draft, so that moment is Apply rather than the
keystroke ([Properties](#properties)).

A refusal is a way, not a sentence. `/review` reports the first `ValueError`
derivation raises, of twelve; five are typed-connection-name faults that can
no longer occur ([ADR-0023](../adr/0023-internal-names-are-minted-and-hidden.md)),
three restate a mark the canvas already carries, and two are reachable only
from hand-written yaml. The two left are both statements about a way: the
way out of a block end leads back into that same block, or two transits at one
connection derive one name. The editor lights that way in red with the
machinery the netlist pane already uses to light a transit — every leg of it,
the wires between them, and both its block ends, in the red that means derivation
stopped rather than the colour a chosen transit wears. Two ways light where two of them derive one name:
neither is the offender.

The way is walked where derivation refuses and comes back with the review
([DRAWING.md](../store/DRAWING.md)), never parsed out of the sentence. A
refusal about anything else is about a symbol, which already carries its own
mark, and lights nothing.

A name the drawing already has is refused in the properties dialog, where it was
typed, and is never a fault of the drawing at all ([Properties](#properties)).
A name no *drawing* can wear is typed in the settings dialog instead, and is
refused there ([The band](#the-band)); a save that did not land reads in the
band — the one thing here said in words.

Two states are prevented at the gesture that would otherwise create
them, rather than only reported once created. A wire in flight does not outlive
the pin it started from (#74), and a portal is placed as a pair, so neither a
stranded bend nor a lone portal accumulates unnoticed. Prevention stops at
placement: deleting one portal of a pair still strands the other, and that is
left to the mark on the canvas, being a deliberate act
([ADR-0020](../adr/0020-a-portal-is-placed-as-a-pair.md)).

## Track power freezes the drawing

**With track power on or draining, the Edit view does not open**
([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md),
decision 3, amending
[ADR-0071](../adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)
decision 5, which kept it open read-only). The run moves trains over what the
dispatcher built, and the drawing must not drift from it; and the layout
builds only with power off, so an edit made then could not be saved until it
is off again. The rail's Edit button is greyed while `state/power` reads `on`
or `draining`, its tooltip *track power is on*, and pressing it does nothing.
A hash naming the view is put back to the one that is current. Power coming
on while the Edit view is open — the band's ON pressed elsewhere — moves the
page to the run view.
Leaving saves nothing with power on, so edits made before stay on the page,
marked *unsaved*, until the Edit view is next left with power off
([Files](#files)). `shut` in `model/views.ts` is the one reading of it. With
power off the view opens and the drawing is editable — trains standing on the
layout included. Nothing moves with power off, and the save brings the apps up
to date.

The drawing is still **frozen** (`frozen` in `model/commands.ts`) with power
on: from the moment power lands until the page has moved, the editor's verbs
and gestures are dead, and what was in flight goes (below).

**A drawing open with no railroad heard is frozen too** (#792). A page that
has lost the broker still holds the drawing, while the broker, the layout and
the dispatcher may well go on and trains with them. The editor holds no
railroad but the one the row last named
([ADR-0072](../adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md),
decision 3), so that drawing is the loaded railroad's, and the page cannot know
whether its track has power; an edit saved then would be drawn by the run view
over a build no app has. A page loaded without a broker holds no drawing, so
it has nothing to freeze. The rule keys on the row and not on power, which
reads nothing too before the layout has said. Power is read off its own row
whether or not the drawing is valid, since it is what says whether the editor
may save. Power then reads nothing, so the Edit view opens, frozen: this is
the one freeze that leaves the Edit view open, and nothing on the band names
it.

This was a freeze on trains placed
([ADR-0038](../adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md),
[#169](https://github.com/rails49/control/issues/169)), back when every rebuild
dropped every placement: an edit meant taking every train off and dragging each
one back. A rebuild under the same name now keeps the trains that still fit
([ADR-0071](../adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)),
so power is what the freeze rests on (#711).

**A save of the loaded railroad names it again.** Saving the drawing the run
has loaded — the name on `tc49/layout/state/railroad` — writes it and then
publishes `railroad_wanted` naming it, so every app builds what was written and
keeps each train whose block is still drawn; those whose block is gone are
listed as unfit. The page does
not reload: it already holds what it saved. The layout builds only with power
off, so the editor saves only with power `off` and never while no railroad is
heard (`owed` in `model/commands.ts`, [Files](#files)). A save that lands after the broker has gone cannot publish,
so the request is owed: it is sent once the broker is back, the row names the
same railroad and power reads off, and dropped if the row names another
railroad or none (#803).

**ON saves first** (ADR-0085, decision 2). The run view draws the open
drawing, so power on with the loaded railroad's edits unsaved would run
trains under track no app built. ON with edits and power off writes the
drawing, names the railroad again, and sends `power_wanted: on` only once the
row comes back naming it from a build after the press. A row saying
`built: false` built nothing, and turns nothing on; nor does a save that did
not land, a row naming another railroad, or a STOP pressed while it waits.
With power on or draining ON never waits.

The freeze replaces the permission this page carried — "Editing and running the same
railroad at once is not prevented. The store snapshots at startup, so a run in
progress keeps the layout it began with and an edit lands for the next one" —
which was safe when editing and running were two pages a person navigated
between deliberately. Behind a toggle it is a trap: move a turnout, switch
view, and the run view paints the store's *current* drawing under a dispatcher
state that refers to the topology the run began with. The picture would be a
lie at exactly the place a person looks to see whether a route is safe.
Serving the run its own snapshot is the more permissive answer and was
rejected there: it needs a second source of every drawing and a way to serve
one, and the freeze is what the railroad does anyway.

**It is a document rule and not a chrome rule.** What is dead is not the rail's
to decide ([The rail](#the-rail)), so the rule sits in `model/commands.ts` with
the rest of them and every command that changes the document is declared
through it — a verb joins the frozen category by wearing it rather than by
someone remembering the condition. The rail and the keyboard are the one path
through that module, so a frozen `r` does nothing wherever it is pressed. Zoom,
fit, Netlist and Export stay alive, a frozen drawing being read-only rather
than gone.

The gestures answer the same rule rather than a second copy of it. The canvas's
machine abandons every press while the drawing is frozen ([Canvas](#canvas)),
so a gesture the freeze lands in the middle of leaves the sheet as it found it
and writes nothing. A palette drag starts on a tile rather than on the sheet,
so this view refuses that one itself and the tiles are greyed while it holds
([Palette](#palette)). The freeze also cancels a wire in flight and a symbol on
its way from the palette, the portal's mate included, since neither is a press
the machine can abandon.

**Power off thaws it.** The rule is read off `state/power` afresh and nothing
latches it, so the band's power toggle asking for off — once the run has
drained — lifts the freeze and opens the Edit view again.
Losing the broker does not lift it: the drawing is still open and no railroad
is heard, which is a freeze of its own. Hearing the row again with power off
does, and with power on it stays. Nothing rests on the last thing the page
happened to hear, which would be a state no reload could reproduce and nothing
could clear.

Track power and which railroad is loaded are the run's knowledge, and they
reach this view through the shell, as everything the two views share does.

**Scenario editing** stood here and is gone with it. Placing trains is the run
view's gesture now, and a train's length belongs to the railroad's roster
([ADR-0039](../adr/0039-a-train-may-be-off-the-layout.md),
[#170](https://github.com/rails49/control/issues/170)) rather than to the
properties dialog that sets a block's.

## Implementation

TypeScript, pnpm, Lit and Shoelace, at `ui/` in the repo root. The drawing
surface is SVG in the DOM: hit-testing, hover and selection come from pointer
events, live state is a CSS class toggle. `reversing-loops` is a few hundred
elements, far below where SVG struggles.

Dragging a symbol out of the palette is pointer events too, not the HTML drag
and drop API, which cannot do it: during a native drag the browser owns the
keyboard, so `r` and `f` never arrive and Escape is spoken for, and the drag
image is one static bitmap, so a ghost cannot turn. The palette and the canvas
are sibling shadow roots and see none of each other's pointer stream, so the
editing view listens on the window and routes.

**The page is one entry**, `index.html`, and `tc-app` is what it holds
(ADR-0038). The app owns the loaded railroad — the `Editor`, the `Filing` that
talks to the store, and the `Backing` that says where backup stands — and the
chrome, which it draws from `@rails49/look`; `tc-editor` is the editing view
and holds what only editing has. Both views stay on the page and the one that is not
current is hidden rather than taken away: taking it away would close the live
session on every toggle, and `visibility` leaves the hidden view its real
shape, so a canvas fitted while hidden fits to what it will be seen at.

The pending placement — the kind and its orientation — lives on the editor
document beside the half-drawn wire, which is the same sort of thing: a gesture
that has said something about the document and not yet written it. Where the
pointer is stays with the canvas and dies with the gesture. That split is what
puts the centring, the footprint a turn transposes, and the refusal over an
occupied square in the tested layer rather than in a component.

The band's and the rail's glyphs are Bootstrap Icons, drawn by Shoelace's
`sl-icon` inside look's elements. Each command and each view names its glyph in
`model/commands.ts` and `model/views.ts`; `throttle` and `rotate` are look's
own. `COMMANDS` is keyed by `CommandId` and `icon` is required, so a command
declared without a glyph is a compile error. Shoelace fetches its glyphs from a
CDN unless a base path is set, and the editor has to work on the railroad's own
network, so the build copies Shoelace's assets to `/shoelace` and `main.ts`
sets that as the base path ([ADR-0073](../adr/0073-the-chrome-comes-from-look.md)).

Diagram libraries (JointJS, GoJS, React Flow) were considered and rejected:
their value is auto-routing and free-form graph models, the first deliberately
absent here and the second replaced by seven fixed symbols, and each brings
its own document model to fight. Canvas engines pay off at thousands of
animated elements, not a few hundred static ones. What the editor needs, cell
snap, a wireline preview, class toggles, `viewBox` zoom, is smaller than any
library's learning curve.

**The front end knows no topology.** Pin degrees, junction membership, the
derived layout and the explanations all come from one endpoint that takes the
current document and returns them. TypeScript owns placement, geometry,
mutation and rendering, and nothing else. A second implementation of the
union-find would eventually disagree with the first, and it would disagree
inside the tool whose job is to be believed.

The server is the store's own HTTP face, `src/tc49/store/server.py`, started
with `tc49 serve`. It belongs to the store because every one of its routes is
a store operation, which keeps `tests/system/test_app_boundaries.py` intact.
The routes are the store's contract
([SYSTEM.md](../SYSTEM.md#asset-store)); this page describes how the editor
uses them.

`review` takes a document rather than a name, because the interesting drawing
is the one being edited: unsaved, and often not yet derivable. It answers with
the red pins, the unpaired portal labels with the portals wearing each, the
junctions as symbol groups each carrying the name its connection takes, the
joints — the ways from one block end to another crossing no connection symbol,
with the wires that may carry a name — the derived layout, its explanation,
the refusal where there is one, and the way or ways that refusal is about
where it is about one. A drawing with a red pin is the normal
state mid-edit, so that comes back as a refusal inside a 200; only a document
that will not load at all is a bad request. Whatever is wrong with a drawing,
the editor reads a status and a reason rather than losing the connection.

A label is unpaired when it is not worn by exactly two portals: worn once, and
worn three times or more, are one fault, because a label pairs exactly two.
The refusal names one label and stops, so the list is what tells the editor
about all of them at once rather than one per fix.

A junction and a joint each report a `name`, `null` where the drawing has not
settled one, and `names`, what the drawing actually writes. That is what tells
the two unnamed cases apart: nothing written is a name to mint, and several
written is a disagreement someone typed, which the editor leaves alone.

A component that declares no transit is not a junction, so a terminal
capping a block end is not among the junctions `review` reports.

The app's session reads the bus off the broker alongside it
([PANEL.md](PANEL.md#implementation)).

Symbol pins and transits are generated into `ui/src/symbols.generated.ts` from
the library in `drawing.py` by `tc49 generate`, with a test asserting the
committed file is current, so a renamed pin is a TypeScript compile error
rather than a wrong drawing. Alongside them go the palette, the rotations, and
the leg-to-position table a motorised kind declares
([DRAWING.md](../store/DRAWING.md#hardware-ids)), which come from the same
declarations. Artwork stays hand-written against those names.

### Tests

The editor's document, symbols and placements and wires and undo snapshots, is
a plain TypeScript module with no DOM, and that is where most of the Vitest
tests are. It is the layer where a bug is invisible on screen and corrupt in the
file: a move that detaches a wire, an undo that half-restores. No browser
automation for now.

A component is not exempt. The model owns the document, a component owns the
DOM, and anything that is neither is a module in `model/` with a test, whichever
file calls it: a rule deciding what a gesture means, what a menu applies to,
which keystroke belongs to the canvas, which command is dead.

This section used to say that Lit components stay thin enough that there is
little in them to test, and that one grows a test when it grows logic. Five of
the six bugs fixed in `ddbefb2..feb1fae` were in `ui/src/ui/`: keys typed into a
dialog field reaching the canvas, a junction overlay reading as a symbol's own
label, a right-click menu drawn empty, no way to cut a wire at all, and a joiner
headed as a connection in the netlist pane. Four of the five were fixable in a
layer that had a seam or could be given one, which is where `keys.test.ts` and
`menu.test.ts` come from. The fifth, the junction overlay, is the only bug of
the six that landed without a regression test, and it is the one that lived
entirely in `tc-canvas.ts`.

Nothing in that component was reachable from a test: every pointer handler
began by converting pixels to grid squares through `getScreenCTM`, which
happy-dom does not implement. The pointer-gesture machine — press, drag, band,
and the right-click rules — is now `model/gesture.ts` (#63). It takes the
editor per call and answers with an outcome the component maps onto rendering
and events; the component keeps the pixel conversion and the viewBox, and
`gesture.test.ts` drives the rules from grid points. `model/machine.ts` is the
interface the component drives it through, so the run view's `Drag` is driven
the same way over the same surface (#168).

The same happened to the app. `tc-editor.ts` had grown a drawing lifecycle —
new, open, save, save as, the names it refuses, and the `/review` it re-asks on
every edit — that six test files could only reach by mounting the component,
stubbing `fetch` and `window.prompt`, and casting through it to its private
`Editor`. It is now `model/filing.ts` (#105), which owns what is open, whether
it is saved, what the store last said, and what went wrong: files and review
together, because a refusal and the unsaved mark are written from both and
splitting them puts the pair back in the shell. It is the app's now, the
railroad being the app's. It takes the store as a
dependency so a test hands it a fake rather than forging an HTTP answer, and
takes the editor per call as `Gesture` does.

The suites that still mount the shell stand it up from one place,
`ui/test/support/shell.ts` (#131): the store behind `fetch`, parameterised per
suite, and the wait. The wait counts no turns for its caller. Five suites each
carried a loop count tuned to the render depth that suite happened to need, so
a component gaining one await turn would have broken whichever had guessed
lowest; it turns the microtask queue until the store has been left alone
instead, under one bound.

That wait is the DOM suites' alone, and it is private to them. The suite
driving `Filing` against a fake store forges no HTTP answer, so there is no
store falling silent for a wait to watch: it awaits the review instead.
`edited` answers with the one it sets off, the shell discarding it because a
DOM handler has nowhere to wait into (#149).

On the Python side: the endpoints, `explain()`, and a round trip asserting a
loaded and saved drawing keeps its comments.

## Order of work

The first cut is what the netlist needs: place, move, rotate, flip, wires,
junction regions, leg naming, the live netlist, the inspector, red pins, undo.
Portals, group selection and overlap warnings come after.
None of them can change a derived netlist, which is why they wait.

No committed drawing has any placement and there is no auto-layout, so each
railroad is drawn once by hand: `facing-pair` first at five symbols, then
`crossover-yard` at fifteen because its scissors crossover is the derivation
that DRAWING.md leans on hardest, then `single-track-meet`, then
`reversing-loops` at thirty-six symbols and forty-four wires. Each drawn
railroad is checked by deriving it and comparing against the layout derived
from the committed file. Structure should match exactly; transit names will
differ wherever a `names:` override has not been re-entered.

`reversing-loops` was last because station-C east had to be drawn from real
symbols to be drawn at all, and that was #35: the netlist and the hand-written
layout disagreed about its geometry. It landed on its own as #58, a topology
change rather than a drawing one, with the trace churn reviewed. The tiles won,
and what they showed is that the station's east end is two throats rather than
one.
