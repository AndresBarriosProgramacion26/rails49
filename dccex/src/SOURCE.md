# Where this package came from

`src/dccex_usb` is a copy. It was written in
[`rails49/control`](../../control/) and moved here by
rails49/dccex#11, under #10, because the app is about a command station and
nothing in `control` is.

- **Repository:** `rails49/control`
- **Commit:** `deee7b6f54d0215f4e02c128e60f50322fd0978c`
- **Copied:** 2026-09-22

The copy keeps `control`'s file names so that a diff against that commit shows
the bus coming out and, since `control`'s copy was deleted, the fixes listed
under *What has been fixed here* below. What to run to see it:

```
git clone https://github.com/rails49/rails49 /tmp/control
git -C /tmp/control checkout deee7b6f54d0215f4e02c128e60f50322fd0978c
diff -u /tmp/control/src/tc49/dccex_usb/station.py src/dccex_usb/station.py
```

The class names are `control`'s too: the mirror is `Station`, in `station.py`.

## What came from where

| In `control` at `deee7b6` | Here |
| --- | --- |
| `src/tc49/dccex_usb/framing.py` | `src/dccex_usb/framing.py` |
| `src/tc49/dccex_usb/station.py` | `src/dccex_usb/station.py` |
| `src/tc49/dccex_usb/firmware.py` | `src/dccex_usb/firmware.py` |
| `src/tc49/dccex_usb/__init__.py` | `src/dccex_usb/__init__.py` |
| `src/tc49/dccex_usb/__main__.py` | `src/dccex_usb/__main__.py` |
| `tests/dccex_usb/*` | `tests/dccex_usb/*` |
| `docs/dccex_usb/README.md` | `docs/dccex_usb/README.md` |

## What the copy changed

This is what the copy landed as. What has changed since is the section under
it.

`framing.py` came across untouched. `station.py` differs in two lines: the
import it spends on `framing`, and the docstring on `Station.run`, where
`python -m tc49.dccex_usb` became `python -m dccex_usb` — the package cannot
be run under the old path, so leaving it would have shipped a false statement.
The rest is the bus being cut, which is
[ADR-0001](../docs/adr/0001-the-mirror-leaves-the-bus-for-a-face.md):

- `__main__.py` is not a copy. It was built on `tc49.lib.startup.command_line`,
  which did not come, so it was rewritten around the same arguments less
  `--broker` and `--id`.
- `firmware.py` lost the two topics, the payload reader, the subscription, the
  bus it was constructed on and the row it refused on. A refusal is logged now
  and goes nowhere else.
- The tests came across with it. `test_firmware.py` lost the cases that were
  about the payload and the row; `test_main.py` was adapted with `__main__.py`.

## What has been fixed here

`rails49/control#567` merged on 2026-09-22 and deleted `src/tc49/dccex_usb`
and `tests/dccex_usb/`. There is no copy there any more, so a defect in this
package is fixed here rather than upstream and re-copied
([ADR-0003](../docs/adr/0003-the-copy-has-no-original-left-and-is-fixed-here.md),
superseding this repository's ADR-0002). The commit above still says where the
package came from and the diff still runs; what it no longer says is that the
two files are the same. Each change made here since is listed, newest last, so
a reader sorting the diff is told which side of it is ours:

- **#23** — `station.py` and the tests for it: client streams were closed
  where the write buffer may never drain, which hung `Station.close()` and
  held the device with it. The three sites that closed one abort it now —
  shutting down, the per-client handler's teardown, and the grace ending an
  outage — which is what the cut-off, the fourth place a client is let go of,
  already did. What the handler's abort costs is the least of the four: a
  client that is reading has taken what was fanned to it, so what goes is
  nothing, or the tail of one fan-out it had not taken on its way out. Three
  tests hold two of the three shut; the handler's teardown was held later, by
  #35.
- **#24** — `station.py` and the tests for it: a client's message being
  written when the device was let go — the flash handover, or a cable pulled
  — was parked on a descriptor closed underneath it and never woken, so it
  held the write lock for the life of the process and every client's message
  queued behind it. The descriptor is taken off the loop and the parked write
  woken with a private `DeviceGone` before it is closed; the message is
  dropped like anything else sent into an outage. Two tests hold it.
- **#26** — `station.py` and the tests for it: a handover that ended on a
  station which had been closed meanwhile started a fresh watcher, which
  reopens and holds the device of a mirror nobody is using — reachable on a
  signal mid-flash, and a leak rather than a stuck device only because the
  event loop's task cleanup happened to cancel it. The station records that it
  has been closed, and the handover asks before it takes the device back. One
  test holds it.
- **#34** — `station.py` and the tests for it: #24's fix woke a parked write
  by handing it an exception, and passed over one the selector had already
  woken. That write resumed with nothing to tell it the device had gone, so it
  took the closed number for its own — unregistering a writer from it and
  writing a client's command bytes into whatever the OS had handed it to next,
  while reporting the message sent. The open device is an object of its own now,
  `Device`: it holds the descriptor, the write lock and whatever is parked, no
  `os.read`, `os.write`, `os.close` or loop registration happens outside it, and
  a write asks it whether the number is still the device's rather than inferring
  that from how it was woken. `Station` lost three fields with it. One test
  holds it, and it goes red against the shape #24 left.
- **#12** — `firmware.py`, in its prose alone: three sentences said the flash
  would have a caller once the face was written. The face is written and
  answers what releases the source carries; what will ask for a flash is the
  route #13 adds to it, so they say that instead. No behaviour, no numbers,
  and nothing in the file's code moved.
- **#13** — `firmware.py` and the tests for it: a refusal was a line in the
  log and nothing else, which is a refusal addressed to nobody. `wanted` is
  awaited now and answers a `Wrote` — a `Refusal` or nothing, and the sentence
  that says which — so the face can turn it into a status and a reason for
  whoever asked. The flash is still a task of its own and the ask is shielded
  from the caller going away, so a browser that closed its tab cannot leave a
  station half written. The box still gets every line it got. The ordering,
  the timeout and the numbers are untouched.
- **#1** — `station.py` and the tests for it, in the prose and the suite
  alone: nothing said that the mirror originates nothing, so nothing held it
  to it. The module docstring says it now, and one test runs the app's whole
  life against a device that never goes away — the open, a client arriving,
  the station talking and being fanned out, a client typing, clients leaving,
  the shutdown — and asserts the only bytes that ever reached the device are
  the one message a client sent. What asks the station anything is the page,
  on its own schedule
  ([ADR-0010](../docs/adr/0010-the-page-polls-and-the-mirror-originates-nothing.md)).
  No behaviour, and nothing in the file's code moved.
- **#128** — the package's prose alone: it came across citing `control`'s
  decisions the way prose in `control` cites them, bare, and this repository
  has decisions of its own numbered from 0001. A reader following a bare
  number landed on a file that is not here, and would land on the wrong
  decision the day this repository reaches 0042. Every citation of a decision
  made in `control` names `control` now, in the five modules that were
  carrying one; the citations that are this repository's are left bare, which
  is what a bare number means here. `tests/test_adr_numbers_resolve.py` holds
  the rule over this package, the glossary and the pages of `docs/`, which is
  as far as it read until #150. Docstrings and comments only: nothing in any
  file's code moved, and no decision says anything different than it did.
- **#150** — the suites' prose alone: the same defect one tree over. #128
  fixed the package, and the check it left behind did not read `tests/`, so four
  of the suites that came across with the package went on citing `control`'s
  decisions bare, the way #128 found the package citing them — eight citations
  in `test_face.py`, seven in `test_firmware.py`, five in `test_station.py` and
  two in `test_main.py`. `test_stream.py`'s two already named `control` and
  `test_framing.py` cites nothing; both are untouched. Each of the twenty-two
  names `control` now, and `tests/test_adr_numbers_resolve.py` reads `tests/`
  along with every other tree a reader reads, so the next one is red in the gate
  rather than found by a range review. Docstrings only: nothing in any file's
  code moved, and no decision says anything different than it did.

# Where the translator came from

`src/dccex` is a copy too. It was written in `control` and moved here by #180,
because it is about a command station. Unlike the mirror it stays on the bus,
through `control`'s `tc49` package, which is a dependency and not a copy
([ADR-0014](../docs/adr/0014-the-translator-is-on-the-bus-through-controls-package.md)).

- **Repository:** `rails49/control`
- **Commit:** `d3176157229cf848ae2dd74195ddb2c0068d2911`
- **Copied:** 2026-09-30

`uv.lock` pinned `tc49` at the same commit when the copy was made, so the
library the translator was copied against is the one it first ran on here.

## What came from where

| In `control` at `d317615` | Here |
| --- | --- |
| `src/tc49/dccex/*` | `src/dccex/*` |
| `tests/dccex/*` | `tests/dccex/*` |
| `docs/dccex/README.md` | `docs/dccex/README.md` |
| `tests/brokers.py` | `tests/brokers.py` |
| `tests/ports.py` | `tests/ports.py` |

## What the copy changed

The first commit of #180 is the copy untouched. The second:

- `tc49.dccex` became `dccex`, in imports, in the command line's name and in
  the prose.
- Every decision of `control`'s the prose cites names `control`, and the
  page's relative links into `control`'s tree point at `control` on GitHub.
  The issue numbers in the prose are `control`'s and are left as they are.
- `tests/dccex/test_main.py` carries the `broker` marker, and the imports are
  sorted where `ruff` sorts them.

`tests/dccex/test_layout_to_station.py` and
`tests/dccex/test_what_it_imports.py` are this repository's.

#388 deleted `tests/ports.py` and `Broker`, the `broker` fixture, `listening`,
`until` and `no_broker` from `tests/brokers.py`. They come from the
`rails49-testing` dev dependency.

`control` deletes its copy in control#587. From then on a defect in the
translator is fixed here (ADR-0003).

## What was copied from `tc49` later

The `bus` folder holds `bus.bus`, `bus.mqtt`, `bus.clock` and `bus.inventory`
(control ADR-0075 declared them for another repository), and the translator
imports only those (#299). What it
took from the rest is copied from `control` at `8950c92`:

| In `control` at `8950c92` | Here |
| --- | --- |
| `src/tc49/lib/payload.py`: `commanded_power`, `desired_speed`, `desired_position`, `desired_aspect`, `desired_function` | `src/dccex/rows.py` |
| `src/tc49/lib/startup.py`: `connected`, `retained`, `command_line`, `PERIOD_S`, `BROKER_S`, `RETAINED_S`, `TICK_S` | `src/dccex/__main__.py` |
| `src/tc49/lib/loading.py`: `RAILROAD` | `src/dccex/translator.py` |

`command_line` takes `--broker` only; `__main__.py` adds `--store` itself.
The docstrings are shortened.
`tests/dccex/test_layout_to_station.py` is deleted. It ran `control`'s
`tc49.layout` against this app; `tests/dccex/test_main.py` covers this side
of `wanted/track`.

#431 copied a reader from `control` at `cd1e949`:

| In `control` at `cd1e949` | Here |
| --- | --- |
| `src/tc49/lib/cv_request.py`: `CvRequest`, `cv_request`, `_text`, `_whole` | `src/dccex/rows.py` |

`cv_request` reads `track` against `MAIN` and `PROGRAMMING` and takes
`CV_MAX` and `VALUE_MAX` from `commands`. `readable_id` is this repository's.
