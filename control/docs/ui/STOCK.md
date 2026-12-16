# Stock view

The view a person makes cars and trains in: what the railroad owns, and the
rakes made up from it ([#393](https://github.com/rails49/control/issues/393)).
It is one of the app's views of the loaded railroad, the
[run view](PANEL.md), the [throttle](THROTTLE.md) and the [editor](EDITOR.md)
being the others
([ADR-0038](../adr/0038-the-ui-is-one-app-with-views-of-one-railroad.md)), and
it edits the railroad's **roster** and the installation's **catalogue** over
the two store routes those documents have
([#388](https://github.com/rails49/control/issues/388),
[#392](https://github.com/rails49/control/issues/392)). Terminology follows
[GLOSSARY.md](../../GLOSSARY.md), **Stock**.

Until this view existed a person could draw a railroad and save it and then
not put a train on it: the flow the app exists for stopped one step short.

## The screen

As [stock-mockup.html](images/stock-mockup.html) lays it out, in the
throttle's visual style ([#978](https://github.com/rails49/control/issues/978)).

**A bar across the top**: *Stock*, the loaded railroad's name, and what is
unsaved. It says *Everything is saved*, *<n> unsaved changes*, *Saved* for a
moment after a save lands while the view is on screen, or the refusal
standing: a field's, the save's own (an edit that waits for power off, a
train with nothing in it, nothing loaded), or the store's. There is no Save button: the view saves
when it is left ([When it saves](#when-it-saves)).

**Two columns below it**: the list, `minmax(300px, 380px)` until its divider
is dragged, and the editor of the item chosen in it. The 16px space between
the two boxes holds a divider a person drags with a mouse or a finger to set
the list's width
([#1401](https://github.com/rails49/control/issues/1401)). It is look's
`look-gap` ([rails49/look#62](https://github.com/rails49/look/issues/62)), in
the middle of the space. Nothing is drawn there at rest, and under the pointer
and while dragged the divider takes look's hover colour. The list has a
least width, and a greatest that leaves the editor a least width of its own;
both are in `ui/src/model/divider.ts`, and they hold when the window changes
size. The width is kept in the browser's `localStorage`, under `tc49.stock`,
and a reload brings it back. Where the view is narrower than 760 px — its own
width, read with a container query — it is one column with no divider: the
list, and pressing a card stands the editor in its place, with a back button.

**The editor's head** says what kind of item it edits — *Model*, *Car* or
*Train* — with its own press at the right. It does not repeat the item's name:
the Name field below is the one place the name appears.

**The list** has three tabs, **Trains · Cars · Models**, each with its count, a
*New train* / *New car* / *New model* button, and one card per item: a photo
frame 10:3 wide, the name, and a line of facts. A model: kind, scale, length,
*decoder*. A car: its model's name where it is not the car's own, its address
as `#12`, *camera*. A train: how many cars, its length, its kind, its
priority; its name has a dot in the train's colour before it. **Cards are in order of kind, then name**, case aside: locomotive,
passenger, freight, special, then a train's mixed and light engine, and
anything without a kind last
([#1035](https://github.com/rails49/control/issues/1035)). A car's card shows its model's photo and a train's its first
locomotive's. **Every photo is shown whole**
(`object-fit: contain`) on white: train cars are wide and low, and a crop cuts
off the end that tells two apart. Product photos are shot on white, so the
space beside or above the photo matches it in either theme.

**Cars are few because they are yours.** A locomotive you own, with its
address, written once and never restated. **Models are what anything is made
of**, and ten identical hoppers are one card rather than ten
([ADR-0061](../adr/0061-stock-with-nothing-of-its-own-is-named-by-its-model.md)).

A **train** is a name and an ordered list of entries, each with a
forward/reverse toggle (`lib/roster.py`, `Coupled`). Its **length, kind and
functions are derived and never authored**
([ADR-0045](../adr/0045-the-railroad-owns-cars-and-a-train-is-an-ordered-list-of-them.md)):
they are shown under the cars and are not offered for editing. They are
derived *here* as well as by the store, because a train being made up has not
been saved and so has no `/rosters/<railroad>/trains` answer to read; the two
derivations say the same thing, and `ui/test/composing.test.ts` pins them
together.

## What it does

**A model without a decoder goes in as a model entry**: an **anonymous
item**, the entry naming the model and there being nothing else to say about
it (ADR-0061). Where the railroad has a car of that model in no train, the
picker asks whether that car or a model entry goes in. **A model with a decoder goes in as a car**, because its address
belongs to one item: the picker makes the car or picks the one there is (the
train editor, below). An address is the physical identity, and having one is
exactly what puts an item on `cars`. Two locomotives of one product get two
cars and two addresses, written once, and neither is restated the next time a
rake is made up.

**A car can exist in no train**: a locomotive you own and have not made up a
rake for. Unmaking a train leaves its cars on the roster — composing a train
and owning the stock are two things.

**The picker fills one train, and it is always a train there is**: the train
**chosen** — the card last pressed, or the train last made up — whose editor
is shown. Unmaking that train chooses the first train left; unmaking the last
leaves nothing to add to, and the editor says *Nothing here yet. Press New
train.* **Renaming that train carries the choice with it**: you renamed the
train you were composing, not another one
([#416](https://github.com/rails49/control/issues/416)).

Which train is chosen is held as a **name**, and a name is not a hold on the
train: the roster can stop having it. So it is resolved against the roster
wherever it is read and falls back to the first train there — one rule, rather
than a move written at each press that can take the train away
([#445](https://github.com/rails49/control/issues/445)).

**Names take any character** — `Ae 6/6`, `Re 4/4 II`, `S 1/S 2` — a model's, a
car's and a train's alike. None is a topic level or a path unencoded: a
model's key is minted and hidden (below), and `GET /picture/<railroad>/<train>`
percent-encodes the train. An empty name is refused: *A car needs a name.*,
*A train needs a name.*

**Kind never implies an address.** A powered van is a real thing
(`layout/interface.py`), so a car whose model has no decoder is still offered
an address (*Fitted one to this car?*), and none is assumed from what the
model is.

**A car's camera sits under its address**, in the car editor: the URL of
the MJPEG stream of the camera riding in that car, as
`http://192.0.2.58/media/?action=stream`, checked by the rules
`lib/stock.py` checks it by ([LAYOUT.md](../store/LAYOUT.md#roster-schema),
[ADR-0082](../adr/0082-the-camera-cars-picture-is-relayed-by-the-camera-app.md)).
Emptying the field takes the camera off and keeps the car. A URL those rules
refuse is refused with why, as *'cam-1.local' is not the URL of a camera's
stream — it must start http://* or *'http://admin@cam/' is not the URL of a
camera's stream — leave the login out: the camera app has it*, and a camera
another car carries with *car 'van-1' already carries camera
'http://cam-1/'*:
one camera in two cars would put one picture on two trains, which the store
refuses as well (`lib/stock.py`). It reaches the store with the next save, in the whole
`PUT /rosters/<railroad>`, and it does not wait for power off: it moves
nothing the dispatcher fits.

**Composing a train and placing it are two actions**
([ADR-0039](../adr/0039-a-train-may-be-off-the-layout.md)): a rake is durable
and lives in the roster; where it stands belongs to the run. You make it up
here and put it on the layout in the run view.

### When it saves

**The view saves when it is left**, at the moments the editor saves the
drawing ([ADR-0085](../adr/0085-the-editor-saves-when-it-is-left-and-a-railroad-can-be-named-without-being-built.md),
decision 1; [#1233](https://github.com/rails49/control/issues/1233)): when
another view is chosen, when the page is hidden or closed (`visibilitychange`
to hidden, `pagehide`), before ON, and before a railroad is picked, made or
copied in the settings dialog. There is no Save button and no timer. A save
asked for while one is in flight is that one. With nothing unsaved nothing is
written.

The page hidden or closed sends the models and the roster with `keepalive`, so
they outlive the page. A photo goes without it: `keepalive` caps request bodies
at 64 KiB, so a photo may not be written when the page closes.

**A save that is refused writes nothing**: a train with nothing in it, a
function number listed twice, a function with no name. The edits stay on the
page, the bar shows the refusal, the band marks the roster *unsaved*, and the
next leave tries again. A save the store refuses or does not answer is marked
the same way. Closing the page loses edits that could not be saved. The band
says nothing about edits a leave would save.

**ON with unsaved roster edits saves them first.** Where one changes a field
the apps built from
([Edits that wait for power off](#edits-that-wait-for-power-off)), power
comes on once the apps have built what was saved, as ON does for the
drawing; otherwise it comes on once the save lands. A save that does not land
turns nothing on. **A pick, New or Copy loaded as… in the settings dialog saves
the roster first** as it saves the drawing; a save that does not land loads
nothing, and the dialog says *the roster could not be saved, so nothing was
loaded*.

**A save writes the roster whole.** `PUT /rosters/<railroad>` is the document, so
a car left out is a car removed and removing one needs no verb. The store
validates it against the catalogue and writes nothing where it does not
validate, so a refusal arrives in the validator's own words and is shown on the
screen that caused it. An edit made while a save is writing stays an edit for
the next one ([#723](https://github.com/rails49/control/issues/723)).

**A train with nothing in it cannot be saved.** Making one up and leaving the
view is the order of work this screen invites, so the screen refuses that save
itself, before the `PUT`, naming the train: *train 'ore' has nothing in it —
press Add to put a car or a model in it, or unmake it*. The store refuses the same
document — an empty `cars` list names no cars (`lib/stock.py`) — so a roster
it takes is always one `/rosters/<railroad>/trains` can answer, and the roster
on disk is unchanged either way. The edits stay: there is still something
to give the store once the train is filled
([#412](https://github.com/rails49/control/issues/412)). A hand-edited file can
say the same train the other way — naming no `cars` at all — and the
store refuses that in the same words, so the screen catches it in the same
sentence: the guard reads a train with nothing in it rather than the key it is
written with ([#447](https://github.com/rails49/control/issues/447)).

**A restore is refused over unsaved edits.** The railroad is the app's and
both its documents go with it, so a restore is refused while either is
unsaved, in words naming which document is at stake: *the drawing*, *the
roster*, or *the drawing and the roster* (#703). A load in the settings dialog
saves both first instead ([When it saves](#when-it-saves)); it was refused over
the roster until #1233 (#733). A railroad arriving on `tc49/layout/state/railroad` is **not**
refused: it is what the apps are running, not a press of this page's, and the
page follows it (#371, ADR-0060); a row naming `""` is no railroad, and this
view holds none for it. A rake composed and not saved used to go with no
trace, the guard reading only the drawing
([#415](https://github.com/rails49/control/issues/415)). The words are
the loaded railroad's, as the documents are: `ui/src/model/railroad.ts` holds
the `Stock` and the filing both, says which of them holds edits, and the app
hands the Backup tab what to refuse over (#758). **Switching view
changes no railroad**, so nothing is read again and the rake comes back as it
was left. Closing or reloading the browser is not refused; neither is the
drawing.

**A refused edit puts the field back.** A refusal changes the document by
construction not at all, so the field is written back to what the document
holds while the words say why: rename a model to one another model has and the
name goes back to the one it had. It used to keep the typed value, so the screen
displayed a name, an address or a length nothing had (#416).

**The field an edit was typed into, and no other.** The write-back is the
render that edit asked for, and it names the field it came from. A frame about
the railroad is not news about what somebody is typing: this view redraws for
reasons that have nothing to do with the field being typed in — the app hands
it `placed`, and every new status the session answers replaces the run state
whole — and a person half way through correcting a length lost it to whoever
pressed GO on the panel ([#444](https://github.com/rails49/control/issues/444)).
A refusal on one field leaves an edit standing in another alone for the same
reason: what was not typed there was not refused.

**Refusals name what holds a thing.** A car a train is made of cannot be
removed: its Remove is disabled, the reason beside it naming the train. A car
already in a train is greyed in every train's picker: one item cannot stand
in a train twice, nor in two trains, which the store refuses as well (`lib/stock.py`,
[#1067](https://github.com/rails49/control/issues/1067)). A model's editor says what uses
it — the cars that are one, then the trains whose entries do — read there
rather than run into, and its Delete is disabled while anything does.

**No session.** Like the editor, this is a document view, and the bus carries
nothing about what a railroad owns
([ADR-0010](../adr/0010-asset-store-serves-coarse-read-only-documents.md)).
**It reads no document itself.** The roster and the catalogue are read, held
and saved by the loaded railroad (`ui/src/model/railroad.ts`), which every view
shares, so no view can hold a railroad the row no longer names
([#758](https://github.com/rails49/control/issues/758)). What this screen
sends itself is a model's `DELETE` and a picture asked of the camera.

## The model editor

From the top, as the mockup draws it.

**The photo**, in a frame 10:3 wide, below.

**Name**: any characters. Refused when empty — *A model needs a name.* — or
when another model has it — *There is already a model 'Ae 6/6'.* — and the
field is put back. The store refuses a second model of one name too
(`AssetStore.put_model`). A document that states no name reads as its key.

**Kind**: Locomotive · Passenger · Freight · Special. **Scale**: a select of Z,
N, TT, H0, S, 0, 1, G (`lib.roster.SCALES`). **Length over buffers**, with
the hint *On every item of this product.*, under
[Edits that wait for power off](#edits-that-wait-for-power-off), as are
the decoder and its functions. **Notes**: a textarea; emptied, the key goes
from the document.

On a locomotive only, two rows sit below the length
([#1567](https://github.com/rails49/control/issues/1567),
[#1632](https://github.com/rails49/control/issues/1632)). **Maximum speed**,
in km/h, stands alone on the first, one field wide. **Acceleration** and
**Deceleration**, in km/h per second, and **Full power** share the second,
in that order. A deceleration is the rate a train slows at while its brake is
held (GLOSSARY.md, **Brake**), and the ceiling of the slowing `layout` drives.
Under the rows the page says so: *Deceleration is the rate a train slows at
while its brake is held, and the ceiling of the slowing control drives.*
([#1916](https://github.com/rails49/rails49/issues/1916)). Maximum speed, acceleration and deceleration are each empty
where the model gives none, with the default as its placeholder: 60, 30 and
45. Emptied, the key goes from the document (`max_speed`, `acceleration`,
`deceleration`, [store/LAYOUT.md](../store/LAYOUT.md)). A value that is not
a number above 0 and at most 500 is refused, the field named — *Maximum
speed must be a number above 0 and at most 500.* — and the field is put
back. They wait for power off, as the length does.

**Full power**, in % of maximum speed, last on the second row: the
model's full-power speed (GLOSSARY.md, **Full-power speed**;
[#1579](https://github.com/rails49/control/issues/1579)). Empty where the
model gives none, with the default, 33, as its placeholder. Emptied, the key
`full_power` goes from the document. A value that is not a number above 0
and at most 100 is refused the same way — *Full power must be a number above
0 and at most 100.* — and it waits for power off as the other three do.

**Speed graph**, a button beside Maximum speed on the first row, dead while
the four wait for power off
([#1636](https://github.com/rails49/control/issues/1636)). It opens a dialog
*Speed graph* at the values in force: each field's own value, or what it reads
as empty. The graph is speed in km/h on the throttle's test: the speed asked
at 0 s, and 0 asked 2 s after the speed reaches it. It has two lines: the
speed in blue and the speed asked in grey. Full power % at 100 shows the
same locomotive with no full-power limit
([#1648](https://github.com/rails49/control/issues/1648)). Above it a choice sets the horizontal
axis ([#1646](https://github.com/rails49/control/issues/1646)): *Time, s*,
*Model, mm* or *Prototype, m*. It opens on *Time, s*. Distance is how far the
locomotive has gone from standing.
*Model, mm* is the prototype distance divided by the scale's ratio, 87 in H0;
it is dead, with the reason beside it, where the model has no scale. Under the
graph stand, in the axis's unit, how long or how far to reach the speed
asked and to stop. The speed follows `layout`'s rule
([layout/README.md](../layout/README.md), "How soon"), from the page's copy in
`ui/src/model/momentum.ts`, the fall to 0 being at the deceleration, as with the
brake held. Under the graph are four sliders with their
numbers. *Speed asked* runs from 1 to the maximum speed in force and opens
there; it moves no full-power speed, which stays full power % of the maximum
speed. *Up* and *Down* run from 1 to 100 and *Full power %* from 1 to 100
([#1682](https://github.com/rails49/control/issues/1682)). A rate above 100,
up to the field's limit of 500, opens with its slider at the right end, the
rate in the number beside it and in the graph. The graph redraws as one
moves. **Apply** writes Up, Down and Full power into the fields as if typed,
with the same limits and the same wait for power off, and the view's save
writes them when it is left. It never writes
the maximum speed. A field whose slider has not moved is left as it was.
**Cancel** and the dialog's close change nothing.

**Decoder**: a switch. Turning it on with no functions adds F0 *Headlights*;
turning it off drops the functions, a function being a bit on a decoder and
the store refusing functions on a model without one (`lib/stock.py`).
**Functions**, while it is on: one row each — the number F0–F68, the name,
**Toggle · Hold · Off** (`latching` · `momentary` · `off`, GLOSSARY.md
**Function**) and a remove. *Add a function* takes the lowest number not in use.
A number listed twice says *F2 is listed twice. One number names one function.*
under the rows, and the save is refused while it stands; so is a function with
no name, *F1 needs a name.* A latching function's document says nothing about
its mode, absent reading as latching. Off is for a key that changes how the
decoder drives, such as a shunting or momentum key: `layout` writes it off each
time the railroad is built, and no throttle shows it.

**Used by**: the loaded railroad's cars of this model, then its trains with
entries naming it. **Delete model** is disabled while the list is not empty.
Pressed, it asks *Delete <name>? Its photo goes with it. A backup can bring it
back.* and sends `DELETE /catalogue/<model>` at once
([#976](https://github.com/rails49/control/issues/976)). The store reads every
railroad's roster for it, so a model no car or train here uses can still be
refused for a railroad that is not loaded: that refusal is said under the
button in the store's words, and the model stays. A model made here and not
yet saved goes from the page alone; the store has never had it.

**New car**, at the top right, makes a car of this model, named after it —
*Ae 6/6*, then *Ae 6/6 (2)* — with no address, and shows it in the Cars list.
The Cars list's own New car asks *New car of which model?* first. Where the
model has a decoder, the car editor asks for the address at once (below).
An empty Cars list says *no cars yet — press New car on a model to make one*.

## The car editor

From the top, as the mockup draws it
([#979](https://github.com/rails49/control/issues/979)).

**The model's photo**, read-only: a car has no photo of its own (ADR-0061).

**Name**: any characters. Refused when empty — *A car needs a name.* — or when
another car on the railroad has it — *There is already a car 'Re 460 001'.* —
and the field is put back. Renaming a car renames it in every train naming it.

**Model**: a button with the model's name that opens it in the Models list.

**The address**, the number programmed into the car's decoder, where the
model has a decoder or the car already has one. Committed when the field is
left, and written without leading zeros. Refused, the field put back, where it
is not a number from 1 to 10239, the field's words saying so, and where
another car has it: *Car Re 460 001 already has address 460.* — two cars on one
address both answer the same packet, which the store refuses too. Where the
model has no decoder and the car no address it says *<model> has no decoder.*
and offers *Fitted one to this car? Give it an address*, which shows the
field. Emptying the field takes the address off and keeps the car.

**Camera address**, always shown, under the address: as above, empty where
the car carries no camera.

**Decoder**, where the car is a locomotive with an address
([#1481](https://github.com/rails49/control/issues/1481),
[#1537](https://github.com/rails49/control/issues/1537)): a section of its
own after the fields above and before *Different from the model*, with the
parts *Setup*, *Top speed* and *CV*
([The Decoder section](#the-decoder-section)). It reads the installation's
record for that address, `GET /decoders/<addr>`, when it is shown, when the
curve row's highest speed measured, its top, its estimated top speed or its
count of measurements changes, and when an action on the decoder ends
`done`. Where the record cannot be read the store's words stand under the
heading.

**Different from the model.** *Length over buffers*, empty meaning the
model's, with the model's length as its placeholder and waiting for power off
like the address and the functions. On a car of a locomotive, in the model
editor's two rows: *Maximum speed* alone on the first, then *Acceleration*,
*Deceleration* and *Full power* on the second, with the same words under them. Each is empty meaning the
model's, with the model's value as the placeholder, or the default where the
model gives none, refused the same way and waiting for power off. *Speed
graph* stands beside Maximum speed as on the model: it opens at the car's own
values where set and its model's elsewhere, and *Apply* leaves a field empty
where its value is the model's, so a car that matches its model carries no
override.
**Functions**, where the model has a decoder or the car an address: the model's
shown as chips — number, name, *hold* on a momentary one and *off* on one that
is off — and *This car's decoder is different: give it its own functions*, which
copies them onto the car as function rows edited as the model editor's are, the
save refused the same way while a number is listed twice or a function has no
name. *Use the model's functions again* takes the car's own off. **Notes**: the
model's shown above, read-only, and a textarea for the car's own `notes`, kept
apart from the model's ([#975](https://github.com/rails49/control/issues/975));
emptied, the key goes.

**In trains**: each train whose entries name the car, as a link that opens it
in the Trains list.

**Remove**, at the top right, takes the car off the roster. It is disabled
while a train holds the car, the reason beside it naming the train: *In train
IC. Take it out of the train first.*

**A new car of a model with a decoder is asked for its address at once**:
*Address for <car>* — *<model> has a decoder. Type the address programmed into
this car's decoder.* — with **Later**, which leaves it with none, and **Set
address**, refused in the field's words with the question left standing.

## A locomotive's decoder

control changes a train's speed gradually itself (GLOSSARY.md, **Momentum**),
so the decoder's own momentum is off, both its acceleration and its
deceleration. A decoder whose own momentum is on as well runs on past where
`layout` stops it, and that adds to every stop.

A decoder top speed a little above the fastest speed the railroad asks for
gives finer slow speeds: every fraction `layout` writes then falls in the part
of the range that is used. Decoder setup writes both, the momentum off and
the top speed (GLOSSARY.md, **Decoder setup**).

Each locomotive's speed curve is measured as it runs: every steady pass
through a block with one locomotive in the train is a measurement, and there
is no separate measuring run. A pass under 1 s is not counted. A locomotive
with no measurement runs on a curve that assumes 250 km/h at full. Above the
highest speed measured the curve is assumed. A locomotive slower than 250 km/h
at full runs slower than asked there, and its stops fall short of the sensor.
One faster than that runs faster than asked there until its first pass. Each
pass moves the measured part up.
The measurements are the installation's, one record per address, shared by
every railroad whose roster has a car at that address, and backed up with the
store.

### The Decoder section

A locomotive with an address has a section headed **Decoder** in its car
editor, after the fields at the top and before *Different from the model*.
It has three parts, each under its own subheading: **Setup**, **Top speed**
and **CV**. The `curves` app does the work of Setup and Top speed and writes
the decoder's record; the view sends the press and shows what `curves` says.
While the record is being read, or cannot be read, Setup and Top speed are
not shown.

**Setup** reads *Not set up* where the record has no CVs, else *Set up,
<make>*: the record's make by the name the makes row gives it, such as *Set
up, Lenz Silver+ mini*, or as the record writes it. **Make**, beside the
setup button, chooses what the next setup is told: *Recognise it*, where
`curves` reads the make off the decoder, or one of the makes control ships,
for a decoder it cannot tell.
The choice stays as it is until another car is chosen, a setup that failed
included. Before the makes row arrives the list holds *Recognise it* alone.
**Set up decoder**, or **Set up again** on a decoder that is set up, asks for
a setup with the make chosen. Under the two, the make's hint, then the
button's: *The locomotive stands on the programming track, and nothing else
does.* Under **Set up again** a second hint: *Set up again starts the
measurements again.*

**Top speed** gives the numbers on one line: *Up to 57 km/h measured, 7
passes, 3 since the top speed was last written. Estimated top speed 81 km/h.
Maximum speed 75 km/h.*, with *1 pass* for one. The highest speed measured
is the curve row's, in whole scale km/h rounded down as the throttle's lever
rounds it, and the passes are the record's count of measurements. Those since
the top speed was last written are the ones whose `at` is later than the
record's `set_at`, the passes an adjustment works from; a decoder not set up
has no `set_at`, and that count is left out. The line starts *Not measured yet.* instead
where the record has no measurement, the curve row gives no highest speed
measured, or the settings row has not said the scale. The estimate is the
curve row's `estimated`, in whole scale km/h rounded down, fitted to the
passes made since the top speed was last written. It is shown before setup
too, from all the passes, and left out where there is none. The maximum
speed is the car's own, else its model's, as the editor shows it.

On a decoder that is set up a line under the numbers says how the top speed
stands:

| Line | When |
|---|---|
| *Within 75 to 99 km/h.* | the estimated top speed is from the car's maximum speed to 10% above the speed `adjust` brings it to, both included, here for a maximum speed of 75 km/h (#1852) |
| *Outside 75 to 99 km/h. Press Adjust top speed.* | the estimated top speed is outside that |
| *No pass since the top speed was last written. Run the locomotive.* | no pass has been timed since the top speed was last written, or the settings row has not said the scale |

**Adjust top speed** asks for an adjustment of the top speed, with the hint
*The locomotive stands anywhere on the railroad, power on.* On a decoder that
is not set up, *Set up the decoder first.* stands in place of the button and
its hint. It is disabled where the curve row gives no estimate, *Run the
locomotive first.*: on a decoder that is set up there is then no pass since
the top speed was last written, and `curves` would refuse the adjustment.

What `curves` last said of an action on this decoder, from
`tc49/curves/state/setup/<addr>`, stands under the button of that action:
*Setup on the programming track: running* under Setup, *Adjustment on the
main: done* under Top speed. The row's detail is under it, such as *CV 5 from
255 to 96*, or the step a failed action ended at and why. A failed action
leaves the record as it was. Nothing stands there for a decoder with no
action since `curves` last built the railroad.

The buttons are disabled while any decoder's action is running, *A decoder
action is running.*, since `curves` runs one at a time. They are disabled
too where `curves` has no curve row for the address, *The running railroad
has no locomotive at address 460.*: a car added or given its address here is
not in the running railroad until the roster is saved and the railroad
built. The reason stands beside each button shown. A row left `running` by
an app that stopped goes when the railroad is next built.
The order of a whole setup is in the [owner's guide](../OWNER.md#decoder-setup).

### Reading and writing a CV

The **CV** part of a locomotive's Decoder section has a CV **Number** from 1 to 1024, a **Value** from 0 to 255,
the **Track**, *Programming track* or *Main*, and **Read** and **Write**. A
press sends one request to `layout` and shows what came of it under the
buttons.

On the programming track a request reads or writes whichever decoder stands
there, whatever its address, and the answer is what that decoder
acknowledged: *CV 8 is 151.*, or *CV 5 is 84. The decoder confirmed the
write.* On the main a request writes to the car's address wherever the
locomotive stands. Nothing tells whether the decoder took it, so the answer
says only that it was sent: *Sent 84 to CV 5 at address 460. A decoder on the
main does not confirm a write.* **Read** works on the programming track only,
and is disabled with the main chosen, the reason beside it.

A request that fails says why in the words of whatever refused it: *Writing 84
to CV 5 failed: track power is not on*. `layout` refuses a write on the main
while power is not on, and while that locomotive moves. A request with no
answer within 15 s has failed: *Reading CV 8 failed: no answer within 15 s*.
Under the simulator nothing answers. A number or a value out of range is
refused under the buttons, and nothing is sent. While a request waits both
buttons are disabled. Choosing another car empties the section.

**Write** is refused, and nothing is sent, for a write the decoder's make
lists as never to be made: *Not sent: Lenz Silver+ mini refuses any write of
CV 8.* A make may list one value of a CV instead of every write of it. The
make is the one in the decoder's record, on either track; a decoder with no
make in its record has no such refusal.

A CV written here is not kept in the decoder's record.

### Measuring a new locomotive

A new locomotive can be measured over its whole range in a few minutes. Take
it on a throttle and, on a granted move, run it through a few blocks at a
slow, a medium and a near-full lever, each held steady through a whole block.
The Top speed numbers then read up to the fastest of them. This
is a choice: a locomotive not driven so measures itself in `automatic`,
coming up to the speed limits of the blocks it runs through over its first
passes.

## The train editor

From the top, as the mockup draws it
([#980](https://github.com/rails49/control/issues/980)).

**The picture**: the first locomotive's model photo, or *No photo*.

**Name**: any characters. Refused when empty — *A train needs a name.* — or
when another train has it — *There is already a train 'IC 721'.* — and the
field is put back.

**Priority**: a whole number, 1 the highest, empty meaning the lowest: *1 is
highest. Empty is lowest.* Anything else is refused and put back: *'0' is not a
priority. Use a whole number: 1 is highest.*

**Colour**: a dropdown of the ten train colours in list order, each with its
swatch and its name ([LAYOUT.md](../store/LAYOUT.md#roster-schema)). It is
what the train's route and marks wear on the run view. No running program
reads it, so it is written at any track power.

**Cars**, labelled *← Head* and *Tail*: one tile per entry, head first, in a
row that scrolls sideways. The row takes the editor's width, and the editor's
other sections are at most 760 px wide. A tile has the model's photo, mirrored
where the entry is reversed; the car's name or, for a model entry, the model's;
a line saying its address, *no address* or *by model*, *camera* where the car
carries one, and its length. **Forward / Reversed** flips the entry's
`orientation` (`reverse` written, `forward` the key taken off) and **×** takes
the entry out.
A model entry of a model with a decoder — a roster written that way, or a
model whose decoder was turned on while a train used it — has no address, so
nothing drives it; its tile has a third button, **Give it an address**
(`Stock.carFor`, #993). Pressed, a car of that model is made as New car makes
one (*Ae 6/6 (2)* where the name is taken) and takes the entry's place, same
position and same `orientation`, in one edit; then *Address for <car>* is
asked, with Later / Set address, as the picker asks it for a car it made.
**Tiles are dragged to reorder**, with HTML drag and drop, which iPadOS has: a
tile dropped on another takes its place. A tile held within 40 px of the
strip's left or right edge scrolls the strip that way until it is moved off
the edge or dropped, so a long train can be reordered end to end on a narrow
screen ([#1088](https://github.com/rails49/control/issues/1088)). A last tile, **Add**, opens the
picker.

**What follows from the cars**: length, kind and functions, derived as above;
a momentary function's chip says *hold*, and a function that is off has no
chip, as the trains route leaves it out.

**Unmake**, at the top right: the train goes and its cars stay on the roster,
as the hint beside it says.

**New train** makes *New train* (*New train (2)* where that is taken), chooses
it, and opens the picker. It gives the train the colour the fewest trains in
the roster have, the first in list order where several have as few. When the first locomotive goes in, a train still
under that name takes the locomotive's name, *(2)* added where another train
has it, in the same edit and still chosen
([#1005](https://github.com/rails49/control/issues/1005)). A name typed by hand
stays.

### The picker

*Add to <train>*, with two tabs, **Models** and **Cars**. It opens on Models,
from Add and from New train alike
([#1036](https://github.com/rails49/control/issues/1036)).

- **A car** goes in as itself, at the tail. A car already in a train is
  greyed, its facts line reading *in <train>* in place of its other facts.
- **A model without a decoder**:
  - where the railroad has a car of it that is in no train, *Which <model>?*
    lists every car of it, those already in a train greyed, and a card
    *No name*. The car pressed goes in; *No name* puts in a model entry
    ([#1592](https://github.com/rails49/control/issues/1592));
  - otherwise it goes in as a model entry.
- **A model with a decoder goes in as a car**:
  - where every car of it is in another train, nothing goes in and the view
    says *<car> is in <train>. Take it out of that train first.*, the car
    editor's words;
  - otherwise, where the railroad has no car of it that is in no train, a
    car is made, named after the model as New car names one, and its address
    is asked for at once, as New car asks;
  - where it has exactly one such car, that car goes in, and the view says
    *Added <car>, your only <model>.* for a moment;
  - where it has several, *Which <model>?* lists every car of it, those
    already in a train greyed, and the one pressed goes in.

Placing the train is the run view's
([ADR-0039](../adr/0039-a-train-may-be-off-the-layout.md)).

## Saving

**One save**, made when the view is left ([When it saves](#when-it-saves)):
each changed model's document with `PUT /catalogue/<model>`, then
each changed photo with `PUT /catalogue/<model>/photo` under `image/jpeg`,
then the roster with `PUT /rosters/<railroad>`. That is the order the store
takes them in: it refuses a photo of a model it has not got, and a roster
naming one, whole (`lib/stock.py`, [#630](https://github.com/rails49/control/issues/630)).
A refusal stops the save where it happened, as
[#718](https://github.com/rails49/control/issues/718) has it: what was written
stays written, and what was not is still an edit for the next save.

**A new model is written by the save**, no longer the moment it is made. *New
model* adds *New model* — *New model (2)* where that is taken — to the list,
chosen, with its name selected to be typed over: a passenger car in H0, 200 mm,
with no decoder. It is put in trains and given cars like any other before it is
saved, and the roster that names it is written after it.

**Its key is minted at that first write** from its name and never changes:
lower-cased, accents dropped (NFKD), every run of characters other than
`a–z0–9` turned into `-`, `-` trimmed from both ends, `model` if nothing is
left, then `-2`, `-3` … until no model has it. `Ae 6/6` is `ae-6-6`. The key
is the file's name and what every car names; it is never shown
([ADR-0023](../adr/0023-internal-names-are-minted-and-hidden.md)). Until that
write the model is held under a key no document can have, and the roster's
references move with it when it is minted.

## A model's photo

**Every card shows a photo** — an `<img>` on `GET /catalogue/<model>/photo`,
where one model's picture hangs below its document
([#630](https://github.com/rails49/control/issues/630)). Where that answers
anything but `200` the frame reads *No photo*: nothing on a model's document
says whether there is one, so an image that did not load is the whole of how
this screen learns there is none. **A car shows its model's photo**, and a
train its first locomotive's: the picture says what the product looks like,
and ten identical hoppers have one between them
([ADR-0061](../adr/0061-stock-with-nothing-of-its-own-is-named-by-its-model.md)).

**In the model editor, dropping an image file on the frame, at any time, makes
it the model's photo**; with none, the frame says *Drop a picture here*. Under
it, **Choose file…** — the browser's own `<input type="file"
accept="image/*">` — and **Take photo**, **Retake photo** where the model has
one.

**A dropped or chosen file is decoded by the browser and written again as a
JPEG at most 1600 px wide, quality 0.88, never cropped**, by `toJpeg` in
`ui/src/model/photo.ts`: a phone's photo is several megabytes and a frame
shows a fraction of that, and the store keeps a JPEG and nothing else. A file
that is not an image: *That file is not a picture.* One the browser cannot
decode — HEIC on most desktops: *This browser cannot read that picture. Try a
JPEG or PNG.* Either is said under the frame and changes nothing.

**Take photo fetches `GET /camera/snapshot`** and keeps the camera's bytes as
they are. That route is a **photo camera's and the store never answers it**:
on a box its own stack claims `/camera`, while in development vite proxies the
prefix to the port a photo camera listens on ([SYSTEM.md](../SYSTEM.md),
[DEPLOY.md](../DEPLOY.md), [#629](https://github.com/rails49/control/issues/629)).
While the camera is waited on the frame reads *Taking a picture…* and the press
is disabled. **Any status but `200` means no picture** — there is nothing else for
a caller to read out of it — and is said under the frame as *no picture:*
followed by the status and its text, or by what the fetch said, with the press
live again: a camera plugged in a minute later is a picture a minute later.

**A photo chosen, dropped or taken is the page's until a save writes it**, shown
in the frame and on the card meanwhile and counted among the unsaved changes.
Once written the card asks for `?v=<n>`, because the bytes at that URL have
changed and the browser is holding the ones from before; the store drops a
query string, so it is the same route (#630). A photo the store refuses stays
on the page for the next save.

**A photo is the model's and never the car's.** An item with a photo of its own
would be a second kind of picture to keep, and what a person is telling apart
on this screen is products ([#628](https://github.com/rails49/control/issues/628)).

## Edits that wait for power off

`layout` and the dispatcher read a train's cars and their fields when the
railroad is built, or once for a train they have not got, and keep what they
read until the next build
([ADR-0092](../adr/0092-an-app-reads-the-roster-again-for-a-train-it-has-not-got.md)).
These are the fields:

| Field | Read by | Kept from the build |
|---|---|---|
| a car's or a model's length | dispatcher | the train's length it fits into blocks |
| a car's or a model's acceleration, deceleration, maximum speed or full power | `layout` | the train's momentum, its maximum speed and its full-power speed |
| a train's cars: added, removed, moved, or a model entry given a car | dispatcher, `layout` | the train's length; the cars driven |
| a car's Forward / Reversed in a train | `layout` | the direction each car is told |
| a car's address | `layout` | the address each car is told |
| a model's or a car's functions: rows added, removed, renamed, renumbered, mode changed; the model's decoder turned on or off; *This car's decoder is different* / *Use the model's functions again* | `layout` | the number a pressed function name is written to, and the functions written off at the build |
| a train's priority | dispatcher | its priority |

A length lives on the **model** as well as on the **car** — `stock._car` takes
`model.length` unless the car overrides it — so correcting a product's length
changes every item of that product, including the one under a train the
dispatcher is fitting into blocks right now. No app drives by any other field:
names, kind, manufacturer, scale, description, notes, photos and a train's
colour. The camera
app reads the store on every request, so a car's camera URL is read
fresh.

So **every edit to one of these fields is disabled while track power is on or
draining**, with the reason drawn beside the control: the field or button
keeps its box and takes the hint colour, and `track power is on — turn it off
to change this` is drawn beside it, once for the function rows and once for
a train's tiles. A control that vanished would leave a person looking for it.
That covers the length fields, the acceleration, deceleration, maximum
speed and full power fields, the address field, the priority field, the
decoder switch, the function rows with their add and remove buttons, *This car's decoder is different* and *Use the
model's functions again*, and on a train the Add tile, each tile's Forward /
Reversed, ×, and *Give it an address*, and dragging a tile. With power off,
each edit can be made whether or not a train is placed
([ADR-0071](../adr/0071-a-rebuild-under-the-same-name-keeps-the-placements.md)).

They are **disabled as well while the page has not heard which railroad is
loaded** and still holds a roster, the reason `the layout has not said
whether the track has power, so this cannot be changed`. A page that has lost the
broker keeps the roster it was editing, but cannot know whether the track has
power: its link can drop while the broker, `layout` and the dispatcher go on
running trains by what they hold. The guard keys on the row naming the
railroad and not on power reading nothing, which a joined page whose drawing
is invalid also reads, and whose fields stay editable. Nothing is
latched: once the row is heard again with power off, the fields are editable
(#804).

**An item made on this page and not yet saved is outside the guard**: a car, a
model or a train the store did not hold when the roster was read or last
saved. No app has built from it. So a person can make up a new train during a
run, from new or existing cars — add, move, remove and turn them, set its
priority, give a new car its address and length — leave the view, and place
it (ADR-0092). Its edits are not edits the apps built from, so they do not hold
the save. Once a save writes it, it waits for power off like any other item.

An edit is an edit to the page, and reaches the store with the roster's
next save. While power is on or draining, **nothing is written if the unsaved
edits include one of these** — all of them wait — and the bar says `an edit
needs the railroad loaded again — turn track power off to save`: the layout
builds only with power off, so the edit saved then could not be built. While
the row naming the railroad is not heard the same edits wait, the bar saying
`an edit needs the railroad loaded again — the layout has not said whether
the track has power`. Either way the band marks the roster *unsaved*, and the
edits are written the next time the view is left with power off (#1233).
Since ON saves first and the fields are disabled with power on, this hold is
only reached when power came on from another page. Other roster edits save
with power on. **A save that changed one of these fields names the loaded
railroad again** on `tc49/layout/railroad_wanted`, so the apps read what was
written; a train now longer than its block stays in it
([#1597](https://github.com/rails49/control/issues/1597)). A save made while the broker was up that lands after it has
gone owes the request: it is sent once the broker is back, the row names the
same railroad and power reads off, and dropped if the row names another
railroad or none (#803).

A **model** changed in its editor is written by that save too, with
`PUT /catalogue/<model>`, before the roster: each changed model once, as it
then stands, then the roster
([#718](https://github.com/rails49/control/issues/718)). A refusal stops the
save where it happened and is said in the bar. A model already written stays
written; what was not written is still an edit, and the next save writes it. If
a model was written before the refusal and the save holds one of these edits,
the railroad is named again all the same: power is off, and the apps must not
go on by a value the store no longer holds. A model's length or functions
name the railroad again whether or not the loaded roster uses that model; a
model written for its name, kind, scale or notes alone names nothing.

This is a **UI guard in one browser**. `tc-app.ts` holds the run state — track
power, and which trains the session says are placed — and passes it down, the
same path the throttle's cabs take. A second browser editing stock during a run
is not covered, and the store enforces none of it (ADR-0071).

## With nothing loaded to write into

This view is one of the app's views of the loaded railroad (ADR-0038), and
nothing is loaded until the broker names a railroad
([ADR-0060](../adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).
Until then there is no roster and no catalogue, and **the presses that write
are disabled** — the New buttons. The bar says the reason: *load a railroad
first* where none has been named, *the roster and the catalogue are not read
yet* where one has and its read has not landed, or which of the three ways
that read failed, below.

New model was once the press left open: on a box with an empty store its
dialog opened, every field took input, and Create did nothing at all — no
document written, no refusal shown, no request out of the browser
([#565](https://github.com/rails49/control/issues/565)). So **a press on this
screen either does what it says or says why it cannot**. New train says its
reason before it asks for a name rather than after; a prompt cancelled or left
empty stays a person's own no, as it is everywhere in the app.

## When the store does not answer with a document

A read or a write fails in **three ways, and the words say which**
([#411](https://github.com/rails49/control/issues/411)). *Nothing answered* —
`fetch` rejects, the connection refused — is *the store is not answering — run
`tc49 serve`*. *An answer that is not the store's* — a status with a body that
is not JSON, which is what a proxy's own 404 page or a 502 from one whose
upstream is down looks like from here — says what was asked and what came back:
*GET /catalogue answered 404*, with the status text where the browser gives
one. It guesses at no cause; this screen does not know there is a proxy. *The
store's refusal* is the validator's own words, as above. Which of the three it
was is decided once in `ui/src/model/store.ts`, and this screen shows the
result rather than a message of its own: it used to name `tc49 serve` for all
three, and told a person to start a store that was up and answering
([#405](https://github.com/rails49/control/issues/405)).

**The read is made again after the first two**, on `RETRY_MS`, argued in
`ui/src/model/store.ts` — and the message goes when a read lands. Both are
things to wait out: the store starting, or whatever is in front of it learning
where it is. A refusal is not, the store having answered, and nothing is read
again after one. There is nothing on this screen to press, so without the try
the message stood until somebody reloaded the page. The try is the loaded
railroad's, one timer for the drawing, the roster and the trains, made whichever
view is current, and dropped when the row names another railroad. So is what
was being composed: a roster edited for the railroad that was open goes when
another is loaded, the app having saved it first (#1233). A save still in
flight then writes its answer onto nothing the new railroad shows (#758).

**A save that did not land leaves everything it did not write**, with the
message in the bar — *PUT /catalogue/hopper answered 404* — so a model made
here, its photo and the roster naming it are all still there to write again
once the store is reachable.

## The run view beside it

**The trains are read again when the run view becomes the current view.** The
store is not on the bus, so nothing publishes a roster change: a person who
adds a locomotive here and switches to Run must see it.

**Every page reads the trains again when the railroad is built again under the
same name**: a `tc49/layout/state/railroad` row naming the railroad it holds,
with an `at` other than the last one it heard. A save of an edit the apps build
from, such as a train's length, does that, so a train made up on one page
reaches the throttle on another without a reload. The first row after a connect
is not a rebuild, nor is the same row replayed, nor a row saying `built: false`.
Otherwise a page keeps the trains it last read: an edit that causes no rebuild,
such as a camera added to a car already in a train, reaches another page on its
next load or Run view.

Only the roster. The session is joined, the socket is open and every retained
topic has been replayed, so re-joining would take a live picture down to bring
back a document.

## What it is not

**Not a place where a train is placed.** Where a train stands is the run's, and
the run view's roster pane is where a rake goes onto the rails (ADR-0039).

**Not where the address is written to the decoder.** The address field is the
number already programmed into that decoder, recorded here so the roster can
say which item is which, and changing it writes nothing to the decoder. What
this screen writes to a decoder is one CV at a time, on a press in a
locomotive's CV section
([Reading and writing a CV](#reading-and-writing-a-cv)), and what `curves`
writes at decoder setup when asked here
([The Decoder section](#the-decoder-section)). Which function number
a name sits on is a fact about the product, kept for the translator and never
shown by a view (ADR-0045).

**Not a count of what the railroad owns.** A train may name more hoppers than
there are, and the number drifts the moment an item is bought or broken with
nothing able to tell the software (ADR-0061, *what was rejected*).

## Implementation

`ui/src/ui/tc-stock.ts`, a Lit component in the shape the other views take,
with its styles beside it. It works nothing out: every length, kind, function,
minted name and refusal is `ui/src/model/stock.ts`'s answer, which holds the
two documents and every edit to either and knows nothing about the DOM.

The fields are the browser's own `input`, `select` and `textarea`, and the
questions Delete and a new car's address ask, and the picker, are look's `look-dialog`, the way the properties dialog
is. The view's layout, the bar, the tabs and the cards follow the mockup; its
colours are the app's palette.

`ui/src/model/stock.ts` holds the edits a save writes: each changed model, each
photo waiting, and the function rows a document keyed by number cannot hold
while a number is listed twice. `ui/src/model/railroad.ts` mints the keys and
writes them in the store's order. A model's `DELETE` is `ui/src/model/store.ts`'s,
beside the routes the rest of this screen reads, as are where a model's photo
is, saving one, and taking a picture. The last of those is not a store call and
is the only call in the app that is not, which is why what it does with a
status is its own: a `200` is the picture and anything else is none.
`ui/src/model/photo.ts` is the one conversion of a picture file into the JPEG
the store keeps. A picture waiting to be saved is held as a `data:` URL rather
than an object URL — an object URL is a handle that has to be given back, and
a model whose picture is chosen three times would leak two. In development `ui/vite.config.ts` proxies `/camera`
to a photo camera the way it proxies the store's prefixes, so the page fetches both on its own
origin.

`ui/src/ui/tc-decoder.ts` is a locomotive's decoder section in the car editor,
a component of its own because it is the one part of this view that reads a
document: `readDecoder` in `ui/src/model/store.ts`, `GET /decoders/<addr>`.
The view hands it the car's address and maximum speed, the settings row's
scale, and the decoder's status at the address: the app hands the view
`RunStatus.decoders`, and the view hands the section what its `of(addr)`
answers. `ui/src/model/decoders.ts` keeps that status from the bus, whether
or not the drawing is valid: the curve row's top, highest speed measured,
count of measurements and estimated top speed, the setup row, the makes,
whether any action is running, the last answer to a CV request of this page,
and a count of the times `curves` may have written the record, which goes up
when a figure of the curve row changes or the setup row says `done`. The
section reads the record again when that count changes, and shows the
store's words where it cannot read it.
It hands the record and the curve row's figures to
`ui/src/ui/tc-decoder-setup.ts`, which shows the Setup and Top speed parts
and sends a press up as a `decoder-wanted` event, which the app hands to
`Session.pressDecoder`. The car editor gives the section its heading, and
`tc-decoder` the CV part its subheading.
`ui/src/model/decoder-setup.ts` reads the two rows, works out how the top
speed stands and words everything the two parts show. `decoderWanted` in
`ui/src/model/trace.ts` is the frame.

`ui/src/ui/tc-cv.ts` is a locomotive's CV section, a component of its own
because it is, with `ui/src/ui/tc-decoder-setup.ts`, one of the two parts of
this view whose presses are published on the bus. The decoder section hands
it the car's address, the last answer to a CV request of this page
(`DecoderStatus.cvAnswer`) and the make in the decoder's record, by which it
refuses a write the make lists under `never`. It sends a request up as a
`cv-wanted` event, which the app hands to `Session.pressCv`, and it counts a
request with no answer within 15 s as failed. `ui/src/model/cv.ts` checks the
fields, makes the request's `id`, reads `cv_answered` and words what came of a
request. `cvWanted` in `ui/src/model/trace.ts` is the frame.

The view has no pane of the shell's width. `--pane` is the width of the
strip beside a drawing surface — the editor's palette and the run view's
pane, each until its divider is dragged
([#169](https://github.com/rails49/control/issues/169)) — and this view has no
surface, so it declares its own columns and leaves `--pane` alone. It puts
no commands on the rail either: `RAIL.stock` is empty, there being no viewport
to move, and the view saves when it is left. The views are the whole of this view's rail
([ADR-0064](../adr/0064-the-chrome-is-a-band-and-a-rail.md)).

Its entry in `VIEWS` in `ui/src/model/views.ts` names its glyph,
`train-freight-front`, so the wagon on the rail's selector is part of this
rather than something to remember
([ADR-0073](../adr/0073-the-chrome-comes-from-look.md)).

## Tests

Split the way the app's suites are split. `ui/test/composing.test.ts` drives
the model with no DOM — what a model put in a train goes in as, New train's
names, a car refused a second place in a train, an entry moved, a priority,
New train's colour and a colour edit written with power on or refused off the
list, the derived length, kind and functions, an `off` function left out, what
holds a car or a model, the edits that wait for power off, and the model
editor's rules: New model's names, the key minted from a name and kept, a name
refused, the decoder and its function rows with their mode, a number listed
twice stopping the save, a photo held for the save, a locomotive's acceleration,
deceleration, maximum speed and full power written, emptied and refused out of
range; and the car editor's: an address out of 1 to 10239 or another car's
refused, a car's own notes, and its own functions copied from the model,
stopping the save while one has no name, and taken off again.
`ui/test/railroad.test.ts` has a save write a model made here, its photo and
the roster, in that order and under the key minted; a save asked for during
one being that one; the writes going with `keepalive` where the page is
leaving; every edit waiting with one the apps built from while power is on; and what ON
saves first, naming the railroad once.

`ui/test/making.test.ts` mounts the app in this view against a store with no
`catalogue/` and no roster, and drives the controls: the bar's words and no
Save in it, a model written when the view is left and not before, a model named `Ae 6/6` saved under
`ae-6-6`, a duplicate name refused and put back, a locomotive's acceleration,
deceleration, maximum speed and full power shown with the defaults as
placeholders and what a deceleration is under them, maximum speed alone on the first row and the other three on
the second, on no coach, written, emptied and refused naming the field, full
power 100 written and 0, -5 and 101 refused, the decoder switch and the
function rows reaching the document with `mode`, a duplicate function number
refusing the save, Delete disabled while the model is used, asking and sending
`DELETE` where it is not, and the store's refusal under it; the car editor —
a second car of a decoder model asked for its address and refusing the first
car's, an address refused and put back, a camera URL set, a bare host
refused and the URL emptied, a length override written and removed by emptying it, a
locomotive's four with its model's values or the defaults as placeholders,
in the model editor's two rows, a maximum speed of its own written, refused
and removed, a full power of its own written and refused, the car's own
functions written and removed, its notes reaching the roster document, Remove
disabled while a train holds the car, and its links to its model and its trains;
the train editor — New train and New train (2) with the picker open, a name
refused, a priority written, the card's colour dot and the Colour dropdown's
ten swatches with a colour written, the tiles' words, a decoder model's entry given an
address from its tile and saved as a car in its place, a decoder model added to a
train becoming a new car with its address asked for, the same model added
again reusing that car, a choice offered where there are two, a car refused a
second place in one train, a model without a decoder added as a model entry, or chosen in *Which
<model>?* as its car or *No name* where it has a car in no train,
reorder by drag changing the order in the saved roster, the strip scrolling
while a dragged tile is held near its edge, flip writing
`orientation: reverse`, the *hold* and *off* chips and Unmake; a car named
`Re 4/4 II` and a train named `S 1/S 2` saved; a train made up of a locomotive
and three hoppers, the document that reaches `PUT /rosters/<railroad>` with one
car entry and three model entries, the guard killing a field while track power
is on, the save waiting for power off when an edit the apps built from changed — every edit with
it, the band marking the roster unsaved — and then naming the railroad again, a
corrected model written before the roster and kept for the next save where it
is refused, a refused save marked unsaved on the band, the roster saved on a
switch of view, on the page hidden with `keepalive`, and on ON — power coming
on after the build where such an edit changed and at once otherwise, and not at
all where the save is refused —, the run view showing a train made up here
without a reload, the chosen train moving when the one it named is unmade and
carried when that one is renamed, the field a refusal puts back, the edit
standing in a field that a frame about the railroad leaves alone, the presses
that write being disabled with nothing loaded (#565), and the three ways a call to
the store fails as this screen shows them. The words themselves are
`ui/test/asking.test.ts`'s, at the helper that decides them.

`ui/test/decoders.test.ts` feeds `ui/src/model/decoders.ts` the bus's
events with no DOM: each figure of a curve row, kept, dropped and cleared,
and an older row not taken; the setup rows by address, cleared, and whether
any says `running`; the makes row's list; the answer to a CV request of this
page, and none to another page's, one not read or one said again; the count
of record writes, up for a figure that changes, a cleared row and a setup row
that says `done`, and not for a row said again; a reset; and a snapshot and
each address's status that stay the same object until what they say
changes. `ui/test/session.test.ts` has a curve row show in
`status.decoders` with no panel model, the snapshot say nothing while no
railroad is joined, a row gone when the broker comes back without it, a CV
answer reach the status, and a decoder press published.

`ui/test/decoder.test.ts` mounts the decoder section alone, handed the
Re 460's status at address 460: the Top speed numbers *Not measured yet.*
with no record, with a record of no measurement, with a curve row that gives
no highest speed measured and with no settings row, *Up to <n> km/h
measured, 1 pass* and *<m> passes*, `n` rounded down as the throttle's lever
rounds it, the record read again when the count of record writes changes
and not for another change, nothing of the last record while the next is
read, and a record that cannot be read. `ui/test/curve.test.ts` reads a
row's highest speed measured, and none from a row without one or with one
that is not a finite number above 0.

`ui/test/cv-section.test.ts` mounts the decoder section alone: a read and a
write on the programming track and a write on the main with the request each
sends up and the words its answer shows, a failed answer, another request's
answer ignored, no answer within 15 s and a late answer ignored, a number or
a value out of range refused with nothing sent, Read disabled on the main,
and the section emptied when another car's address is handed down.
`ui/test/cv.test.ts` reads answers and fields with no DOM.

`ui/test/decoder-setup-section.test.ts` mounts the decoder section alone:
the subheadings Setup, Top speed and CV in that order, the labels it shows,
*Not set up* and *Set up, <make>* with their button and hints, the numbers
line in each of its forms, each line under the numbers at and just past the
band's edges and by a car's own maximum speed, *Set up the decoder first.* in
place of Adjust top speed, the make by name and the choice of makes before
and after the makes row, the press each button sends up with and without a
make chosen, the two buttons and no other, the buttons disabled with the
reason beside each with no curve row and while a decoder action runs, Adjust
top speed alone disabled with no estimate, the setup row's state and detail
under the button of its action, the record read again when a row turns
`done`, and a make that stays chosen after a failed setup.
`ui/test/decoder-setup.test.ts` reads the two rows with no DOM.
`ui/test/cv-section.test.ts` has a write a make lists under `never` refused.

`ui/test/decoder-wires.test.ts` mounts the same app with the Re 460 at
address 460, one test for each wire: the Decoder section between the car
editor's fields and *Different from the model*, under its heading, handed
the status of the car's address and its maximum speed, and in no coach's or
unaddressed locomotive's; a CV press published and its answer shown; and a
decoder press published.

`ui/test/photos.test.ts` mounts the same app against a camera, with
`toJpeg` replaced: the photo route a model's, a car's and a train's card show,
*No photo* where it did not load, a dropped and a chosen file reaching
`PUT /catalogue/<model>/photo` as the conversion's output under `image/jpeg`
once the view is left, a file that is no picture and one the browser cannot read refused in
words, the frame while the camera is waited on and the disabled press with it, the
camera's own bytes once the view is left, what a `502` reads as, a model made with a photo
written as the document, the photo and the roster under the key minted, and a
photo the store refused kept for the next save. What the camera answers is the
shell's (`ui/test/support/shell.ts`, `camera`), that route being a photo
camera's and no app of this repository's.

A pick in the settings dialog saving the roster first, and loading nothing
where that save is refused, is `ui/test/picking.test.ts`'s, beside the
drawing's (#1233).
