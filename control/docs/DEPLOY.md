# Deployment

The stack is reached at a real name over a real certificate, with nothing
inbound from the internet and nothing on the wire beyond the LAN. Why it is
built this way is [ADR-0042](adr/0042-the-edge-terminates-tls-and-the-lan-is-the-trust-boundary.md);
this page is how to run it.

**The name, the certificate and the door are the installation's.** A box
installs [`rails49/installation`](https://github.com/rails49/installation)
before any railroad. That repository holds the door — the one thing in front
of everything a browser reaches on the box — the certificate for the box's
name, the page listing what the box serves, and the box's declaration of
itself. `control` installs on top of it and carries no proxy, no entry point on
80 or 443, no ACME credential and no route file
([#557](https://github.com/rails49/control/issues/557)): being reachable
stopped being a railroad's business.

What is left to this page is the railroad — the containers and the store's
documents — and the two files on the box they are started against.

**Everyone on the LAN can drive.** There is no authentication, on purpose, and
the reasoning is in the ADR. Do not put this behind a name reachable from
anywhere you would not hand a throttle.

## What the box declares

`/etc/rails49/box.env`, written once when the installation is installed and
read by every stack on the box:

| variable | what it says | for example |
| --- | --- | --- |
| `BOX_DOMAIN` | the name the box is reached at, or empty for a box with no certificate | `example.org` |
| `BOX_UIS` | the UIs it serves, one label each | `control jmri` |
| `BOX_ACME_PROVIDER` | the DNS provider that issues its certificates | `cloudflare` |

So this UI is at `https://control.example.org`, and naming a box is editing one
file on the box rather than forking this repository. Every box, with a
certificate or without, also serves it on its UI port over plain HTTP
([below](#the-ui-port)). An `A` record for the apex and one per label, each
holding the box's LAN address, is the installation's
step and its README is where it is written; a public record holding a private
address is the design rather than a trick, since anyone may resolve the name
and it only works on the LAN.

`/etc/rails49/acme.env` sits beside the declaration and holds the credential
the certificate is renewed with. **The door is the only thing that reads it**,
so handing `control` the declaration does not hand it the box's DNS
credentials — and the declaration stays something you can paste into an issue
while debugging a headless box.

`control` adds one file of its own in that directory,
`/etc/rails49/control.env`: where the store is rooted, and on a box with no steel how long the
simulator takes over a move (#1229): `TC49_SIM_TRANSIT_S`, the seconds from a
move's start to the train's head entering the next block, and
`TC49_SIM_CLEAR_S`, the seconds for its tail to clear each sensor after that.
Both are 5 where unset, so a move takes 15 s. A changed value applies once the
`simulator` container is recreated (`up -d`). How long `layout` waits on a
silent throttle is set in the Settings dialog instead
([below](#a-silent-throttle)). One
directory rather
than two, so the box has one place its settings sit. Which device the command
station is on is the mirror's, `DCCEX_STATION_DEVICE` in
[`rails49/dccex`](https://github.com/rails49/dccex)'s `compose.box.yaml`.

## Working on the app

`scripts/dev.sh` needs none of this. It starts vite on `localhost:5173`, the
store on 8765 and the broker beside them — no name, no certificate and no
door, because `localhost` is a secure context and the browser asks for nothing
more. A developer who wants the real shape runs the installation on their own
machine, writes a declaration for it, and starts this stack against it the way
a box does.

## The layout server

The layout server is a box such as a 2018 Mac mini, Ubuntu 26.04. Any machine
will do that has Docker with compose and git, and takes ssh by key. It needs
no node or pnpm: unlike a development machine it serves a built UI rather than
vite's, and the UI is built inside the `control-web` image. Both run the
broker. The installation is already on it, so the door is up, the certificate
is real, and `https://control.example.org` answers 404 until this stack is
started.

**The ACME credential cannot come from 1Password here.** `op` unlocks through
the desktop app and a headless box has none, while the door has to renew a
certificate months from now with nobody present. So `/etc/rails49/acme.env` is
where that secret sits on disk, owned `root:docker` and mode 640, outside every
clone, written once from a machine that does have `op`. Revoke and rewrite it
rather than editing it in place. It is the installation's file and `control`
never reads it; `control`'s own `/etc/rails49/control.env` beside it holds no
secret at all.

**`rails49` is an ssh alias**, and `scripts/deploy.sh` deploys to it.
`CONTROL_BOX` names another target: `CONTROL_BOX=<user>@<host>
scripts/deploy.sh`. The alias lives in `~/.ssh/config`, a personal file in no
repository, so each developer maps it to their own box and the repository
names none (#1240). A machine without the stanza deploys only once it adds one
or sets `CONTROL_BOX` (#488, #496). `ssh rails49` is also what you type by
hand, here and further down the page:

```ssh-config
Host rails49
    HostName example.org
    User <user>
```

`HostName` is the DNS name rather than `rails49.local` on purpose: the record
is independent of what the box calls itself, so renaming the machine cannot cut
off the deploy.

Who may open a shell on the box depends on the box rather than on this
project's design. [ADR-0042](adr/0042-the-edge-terminates-tls-and-the-lan-is-the-trust-boundary.md)
says everyone on the LAN may drive the railroad; it says nothing about who may
open a shell, which is a separate surface with real authentication. **The box is
key-only.** `PasswordAuthentication no` sits in
`/etc/ssh/sshd_config.d/50-cloud-init.conf`, the file the installer had left at
`yes` ([#497](https://github.com/rails49/control/issues/497)); check it with
`sudo sshd -T | grep -i passwordauthentication`. A new machine gets in by
having its public key added to `~/.ssh/authorized_keys` on the box; there is
no password to fall back on.

**This repository names no box** — the zone is in the box's `box.env`, and
the box and the account are in each developer's `~/.ssh/config` (#1240).

**The box pulls over HTTPS — `https://github.com/rails49/rails49`.** The
repository is public, so an anonymous fetch needs no credential: nothing is
registered on GitHub for this box, there is no key to rotate, and there is no
secret on its disk beyond the door's `acme.env`. `scripts/deploy.sh` exports
`GIT_TERMINAL_PROMPT=0`, so a request for a username fails loudly rather than
reading the rest of the deploy as the answer.

Clone with that URL to `~/rails49`: one checkout of the one repository, which
every stack's deploy on the box shares. The stack is built from its `control`
folder, so the `look` folder beside it comes from the same commit. The box
pulls from the `origin` its clone has.

**The shared network is the installation's**, made under a fixed name every
stack on the box joins — see
[What the containers declare](#what-the-containers-declare). Three of the
containers below join it and compose starts none of them without it, so a box
that has not installed the installation is told so before anything comes up.

```
ssh rails49
cd ~/rails49/control
git status --porcelain    # must print nothing
git pull
mkdir -p "$(scripts/store-root.sh /etc/rails49/control.env)"
export CONTROL_COMMIT=$(git rev-parse HEAD)
export TC49_UID=$(id -u) TC49_GID=$(id -g)
docker compose --env-file /etc/rails49/box.env \
  --env-file /etc/rails49/control.env \
  -f deploy/compose.yaml -f deploy/compose.https.yaml \
  --profile layout --profile steel \
  up -d --build --remove-orphans
```

`deploy/compose.https.yaml` holds the routers on the door's `websecure`
entry point, which need the box's name. On a box with an empty `BOX_DOMAIN`,
leave it out ([below](#what-the-containers-declare)).

`scripts/deploy.sh` is that sequence, run over ssh from a development machine.
It stops on a tree that is not clean.

The images are named by the commit they were built from:
`ghcr.io/rails49/control:<commit>` for the apps and
`ghcr.io/rails49/control-web:<commit>` for the UI, `dev` where no commit is
named. Each carries the commit as `org.opencontainers.image.revision` too. A
deploy builds both on the box under the commit it pulled and pulls nothing,
so a GitHub outage never blocks one. An installation release pulls the same
names from GHCR, built by `.github/workflows/images.yml`
([rails49/.github#71](https://github.com/rails49/.github/issues/71)).

**Two `--env-file`s, because two things are being said.** The first is the
box's declaration, which every stack on the box is started against and which
is where the name in the routers' labels comes from; the second is this
stack's own settings. A box with no declaration is told which variable is
missing. An empty `BOX_DOMAIN` is a box with no certificate and is admitted.

**Every `docker compose` here takes both**, `logs` and `ps` included: compose
reads the whole file before it runs any subcommand, so one without them stops
on the missing name rather than on anything to do with what was asked.

**Two profiles, because a box either has steel under it or stands in for
it.** `layout` is the software every box runs: the store, the built ui, and
the scheduler, dispatcher and `curves`, each its own container
(ADR-0059, decision 5). `steel` adds the layout interface bound to the hardware, on a box
wired to a command station, and the recorder, which appends every message on
the bus to `bus.jsonl` on the volume `record`; `python -m tc49.recorder.trip`
prints what in it led up to a district trip
([#1418](https://github.com/rails49/control/issues/1418)). `sim` adds the
simulator in its place, on a box with nothing attached. Those two are never asked for together, and
`tests/system/test_compose.py` asserts that `layout` and `simulator` share no
profile, so neither ask can start both. Whichever a box asks for is the whole
of what this stack starts — **no translator is this repository's**, the one
that speaks to the command station being
[`rails49/dccex`](https://github.com/rails49/dccex) now, a stack of its own on
this box beside the mirror ([#587](https://github.com/rails49/control/issues/587)).

**Which railroad the apps come up on is the one the store records as loaded**
([ADR-0072](adr/0072-the-railroad-is-loaded-from-a-settings-dialog-and-the-store-records-which.md),
decision 5). The binding of the layout interface writes the record each time
it is built on a railroad and starts on it after a reboot, so a box comes back
on the railroad its rails were built to; every other app follows the row the
binding publishes. Nothing in the env file names one: `TC49_RAILROAD` did until
[#731](https://github.com/rails49/control/issues/731), and a box then came back
on the railroad the env file named, whatever a person had loaded since. A person loads another railroad from the
settings dialog behind the band's gear while the apps run, and every app
follows without a restart
([ADR-0060](adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md)).

**A new box records none, and comes up with no railroad.** An app with none
**stands**: it is up, and it is built on the first railroad named that the
store can give. It publishes nothing, except that the binding of the layout
interface names no railroad (`""`) on `tc49/layout/state/railroad`. So a box
that has done nothing but install reaches a steady state with nothing
restarting, and what it is waiting for is its first railroad, loaded or
created in that settings dialog — see
[the store, and the documents it serves](#the-store-and-the-documents-it-serves).
A default naming a railroad would be a default that cannot resolve: nothing
seeds a store, and the railroads in this repository are fixtures under
`bench/` that are on nobody's box. `gotthard` was `TC49_RAILROAD`'s default
until [#564](https://github.com/rails49/control/issues/564), and it named no
drawing anywhere, so a box following this page ended with four containers in
a restart loop.

`--remove-orphans` is there because a container whose service was renamed
keeps running under the old name and keeps its published port. After
[#299](https://github.com/rails49/control/issues/299) the `station` container
held 2560, and `dccex-usb` could not start until it was gone.

**The containers are `tc49-…`.** The compose file names its own project
([#451](https://github.com/rails49/control/issues/451)) rather than letting
compose take the name from the `deploy/` directory, so `docker logs
tc49-store-1` is the same container on every clone. Addressing a service
rather than a container — `docker compose --env-file /etc/rails49/box.env
--env-file /etc/rails49/control.env -f deploy/compose.yaml logs scheduler` —
needs no name at all.

Nothing starts this at boot but Docker itself: every service is
`restart: unless-stopped` and the daemon is enabled, so a power cut comes back
on its own. There is no systemd unit to forget.

**Nothing runs on that box outside a container**, and there is no Python on it
to run anything else (#354). Every service below but the UI and the broker
runs one image, `control`, built by `deploy/app.Dockerfile`, with a command
of its own. The UI is `control-web`, built by `deploy/web.Dockerfile`.

Nothing here publishes 80 or 443: those are the door's, and it is the
installation's container. What the door serves is a label under the box's
name, and what the containers below publish is on the LAN beside it.

| runs on the layout server | port | reached how |
| --- | --- | --- |
| the app, over the certificate | the door's 443 | `https://control.example.org` |
| the store's HTTP face | 8765, container-only | `/backup`, `/drawings`, `/review`, `/layouts`, `/rosters`, `/catalogue`, `/decoders`, `/railroads`, `/timetables` under that name |
| the broker, native clients | 1883 | the LAN address |
| the broker, a browser | 9001, container-only | `/mqtt` under that name |
| the camera app, a camera car's picture | 8767, container-only | `/picture` under that name |
| a photo camera's picture route | 8766, and not this stack's | `/camera` under that name, claimed by the photo camera's own stack |

The command station is mirrored on 2560 at the LAN address, and that port is
not this file's: it is published by [`rails49/dccex`](https://github.com/rails49/dccex),
a stack of its own on the same box. `/camera` is the same arrangement: a
photo camera, of which none exists yet, claims the prefix under the box's name
with a door label of its own, and neither its container nor that label is in
this repository's compose file
([#629](https://github.com/rails49/control/issues/629)).

### The store, and the documents it serves

The store is always on, because the documents are the one thing there that is
nobody's run: the editor reads and writes them whether or not a railroad is
moving. It is rooted at `~/tc49` on the box, bind-mounted in, which is a
directory rather than a docker volume so it stays somewhere to `cd` into and
push from (#320). `TC49_STORE` moves it, in the env file or in the shell the
deploy runs from.

**The directory and everything in it belong to the person who deployed the
box.** `scripts/deploy.sh` makes it before it runs compose, because a bind
mount whose source is missing is created by the Docker daemon as root, and
that shut the person out of their own documents — no editing, no `git init`,
no catalogue put in by hand (#387). Which directory that is,
`scripts/store-root.sh` answers, the way compose answers it: the deploy
shell's `TC49_STORE` first, then the env file's, then `~/tc49`. Expanding it
in the deploy shell made `~/tc49` on a box that had moved its store in the
env file, and the daemon then made the real one as root after all (#442).
The store then runs as that
person, `TC49_UID` and `TC49_GID` from `id` on the box and uid 1000 where
neither is set, so every drawing the editor saves and every object the backup
commits is theirs on the host too. `cd` into it, edit it, make it a
repository and push from it: the app's git and yours see the same store,
owned by the same person.

A fresh box has no `~/tc49`, and an empty store is an ordinary state and not
a fault — nothing seeds it, by decision — so the server comes up, answers,
and lists nothing until somebody draws. **The apps the deploy starts are up
too**, standing with no railroad rather than exiting over one they cannot
read: draw a railroad in the editor and they are built on it the moment one is
named, and nothing has to be restarted for it
([ADR-0060](adr/0060-the-railroad-is-chosen-while-the-apps-run-not-at-startup.md),
[#564](https://github.com/rails49/control/issues/564)). Until then the only
thing on the bus is the store, which is what makes the editor the way a first
railroad is drawn.

Turning the store into a git repository is offered through the app rather
than needing a terminal (#355): `Settings ▸ Backup` shows the key the store made
for itself and takes the address of an empty repository the person made, or
of the one an old box backed up to (#694). That key lives in the `keys`
docker volume — outside the store, so no commit can carry it, and on no host
path — and GitHub's host keys are in the image, so the first push is checked
against them rather than asked about ([store/BACKUP.md](store/BACKUP.md)).
The volume is made writable by that uid in the image.

**What the uid is called, the image answers.** ssh will not run for a uid it
cannot name — `No user exists for uid 501` — and the store makes its key with
`ssh-keygen` and pushes with `ssh`, so a nameless uid is a backup that cannot
be made at all. The box's own passwd and group tables came into the store
read-only for this, which answered it only on a box that keeps its people in
those files: a mac keeps them in Open Directory, hands the store uid 501, and
the feature was unreachable there
([#566](https://github.com/rails49/control/issues/566)). The store names it
when it starts instead: `store-start` (`deploy/store-start.sh`) writes a
one-line passwd and group file under `/tmp` for the uid and gid it runs as,
and runs `tc49 serve` with `nss_wrapper` reading them. The image is not told
the uid, so one published image serves every box
([#1216](https://github.com/rails49/control/issues/1216)). `/etc/passwd` and
`/etc/group` stay root's and read-only to the store, so nothing running in the
container can add a user to them. **The uid is still the person's** — nothing
about whose the documents are changes. A box whose account changes uid gets
the new name the next time the store starts.

**A key that has to be replaced is replaced from `Settings ▸ Backup`.** A key
GitHub refuses as *Key is already in use* — still held by a repository deleted
without taking it off first — needs no terminal: *New key* in `Settings ▸
Backup` deletes the pair in the `keys` volume and makes a new one, and shows
its public half to add under *Settings ▸ Deploy keys* with *Allow write
access* ([#693](https://github.com/rails49/control/issues/693),
[store/BACKUP.md](store/BACKUP.md#setting-one-up)). The terminal step below is
only for a key the store cannot read, which it cannot delete either.

**A box deployed before the store ran as the person is fixed by removing that
volume once.** Docker fills a named volume from the image only while the
volume is empty, so a `keys` volume made before
[#387](https://github.com/rails49/control/issues/387) is still root's and no
later deploy re-makes it. The store, running as uid 1000, then finds a key it
can see and cannot open: the public half is world-readable, so the backup
dialog used to show a key that looked fine while every push under it was
refused ([#443](https://github.com/rails49/control/issues/443)). It says so
now, and what it asks for is this. The volume is `deploy_keys` on a box
deployed before the project named itself and `tc49_keys` since
([#451](https://github.com/rails49/control/issues/451)); `docker volume ls`
says which. Only the store mounts it, so nothing else comes down:

```
cd ~/rails49/control
docker compose --env-file /etc/rails49/box.env \
  --env-file /etc/rails49/control.env -f deploy/compose.yaml rm -sf store
docker volume rm deploy_keys
docker compose --env-file /etc/rails49/box.env \
  --env-file /etc/rails49/control.env -f deploy/compose.yaml \
  -f deploy/compose.https.yaml up -d --no-deps store
```

The store makes itself a new key on the next `Settings ▸ Backup`, in a volume
seeded from the image and owned by that person. Paste its public half into the
repository under *Settings ▸ Deploy keys* with *Allow write access*, and delete
the old one if it is still listed. The key is the box's identity and nothing
else of yours, so losing it costs that re-registration and nothing more.

**Deploy keys have to be allowed for the organisation that holds the
repository.** `deploy_keys_enabled_for_repositories` off forbids the whole
mechanism for every repository under that organisation, so a box rebuilt into
one gets a key the store can read and GitHub will not accept — a different
fault reaching the same dead backup. It is an organisation setting and not a
repository one, so no amount of work on the box finds it.

### A silent throttle

`layout` releases the trains of a throttle it has not heard from for 5 s, so
a phone gone to sleep does not leave a train running
([ADR-0079](adr/0079-the-railroad-has-one-driving-mode-and-a-train-one-throttle.md)).
It is not a deploy setting: a person sets it in the Settings dialog, from 2
to 60 seconds, and `layout` keeps it in `installation.yaml` at the store
root, the same whatever railroad is loaded and backed up with the rest of the
store ([#1132](https://github.com/rails49/control/issues/1132)). With no
such document it is 5 s.

The sensor silence, how long a sensor may go unheard, is set and kept the same
way, beside it in the same document, and is 3 s where the document says none
([#1149](https://github.com/rails49/control/issues/1149)). So is the arrival
allowance, how long a move may run without arriving, from 5 to 600 seconds and
60 s where the document says none
([#1188](https://github.com/rails49/control/issues/1188)). So are the confirm
time, how long an `occupied` or `unknown` reading must stand, and the clear
hold, how long a `clear` reading must stand, each from 0 to 5 seconds, and
0.3 s and 1 s where the document says none
([rails49/.github#88](https://github.com/rails49/.github/issues/88)). So is
the scale, one of Z, N, TT, H0, S, 0, 1 and G, and N where the document says
none. A hand-written `installation.yaml` quotes `"0"` and `"1"`, which YAML
otherwise reads as numbers
([rails49/.github#90](https://github.com/rails49/.github/issues/90)).

### The camera's login

The camera app reads each camera car's camera with Basic auth
([ADR-0082](adr/0082-the-camera-cars-picture-is-relayed-by-the-camera-app.md)).
Two variables on the camera's service say the login, set in
`/etc/rails49/control.env`:

```sh
TC49_CAMERA_USER=admin
TC49_CAMERA_PASSWORD=
```

An unset or empty user is `admin`, and an unset password is empty. That is
the camera's web login as it ships, and no box gives its camera a password
today, so nothing sets either. Both are read once, as the app starts.

### Typing the block readings

No camera publishes `tc49/layout/sensor` yet, so on a physical
railroad the levels that complete a move are typed by a person. That keyboard
is a client of the broker like any app, and runs from a checkout rather than
from compose — it is one process reading one terminal's input, and nothing
about it wants restarting (ADR-0059, decision 5, #379):

```
ssh rails49
cd ~/rails49/control
uv run tc49 readings --broker 127.0.0.1:1883 \
  --railroad <the railroad the box is running> --store http://127.0.0.1:8765
```

Type `<block>.<end> <level>` a line at a time; it repeats each typed level, and
`ctrl-c` ends it. Ending it silences every sensor it typed: each is listed on
`tc49/layout/state/unknown_sensors` once `sensor_silence` has passed, and its
block is out of use until something reports that sensor again. A sensor nobody
has typed is listed from the start, so its block is out of use from the start.
The apps keep running. They are the compose services above and are already up;
which of `layout` and `simulator` a box runs is what makes it steel or a
simulation, and neither is started by hand.

### The stop test

`stop-test` measures where a train stops past a block's far sensor
([rails49/.github#90](https://github.com/rails49/.github/issues/90)). It takes
a train on a throttle of its own, drives it back and forth between two joined
blocks, and after each stop asks occupancy-service how far past the far sensor
the train stands. Like the keyboard above, it is a client of the broker and
runs from a checkout of control, on any computer that reaches the broker, the
store and occupancy-service.

It needs:

- the railroad in `manual` and the power on,
- a train with one locomotive that has an address, standing in one of two
  blocks a transit joins, and no throttle holding it,
- occupancy-service answering `POST <base>/row`
  ([LIVE.md](https://github.com/rails49/occupancy-service/blob/main/LIVE.md)),
- a person watching the layout.

```
uv run stop-test --broker box:1883 --store http://box:8081 \
  --occupancy http://box:8084/live --train freight --between west east \
  --speed 30 --runs 30 --out docs/research
```

`--store` is where the store's routes are served, the box's door included
([The UI port](#the-ui-port)), and `--occupancy` is occupancy-service's base.
`--speed` is in scale km/h, above 0 and at most 500. It says what stops it
from starting, if anything, then waits for Enter. Where the end the train
faces does not lead to the other block, a run first turns the train, as Turn
around on the panel does. Then it asks for the other block, turns the lever to
a positive speed once the move is granted, and lets `layout` stop the train at
the far sensor. Two seconds after the train stands it puts the lever back to
`0` and asks for the row past that sensor. The run is kept once the train
stands in the block it ran into and its request has ended. A run that has not
arrived 120 s after it started, or a row the service cannot give, ends the
test: a refusal, an answer cut short and no answer are each no row. The
railroad switched out of `manual` and `state/power` leaving `on` end it too,
and the stop a cut makes
is no run.

`ctrl-c` puts the lever to `0`, releases the train, which in `manual` stops it
at once, and ends the test. Every other early end does the same. The end of
the last run releases the train. Each way it writes
`stop-test-<UTC start, %Y%m%dT%H%M%SZ>.csv`, a line per run, and a `.md`
summary of the same name in `--out`, the current directory by default, and
prints both paths. An error in the program releases the train and writes the
two files before it is reported. The summary goes into the research note.

### The router

Most home routers strip private addresses out of answers from upstream DNS —
DNS rebind protection, and it is the one thing that can break this design. A
FritzBox has it under **Home Network → Network**, the **Network Settings**
tab, at the foot of the page behind the **Change Advanced Network Settings**
button, on its **DNS Rebind Protection** tab, where the box's domain goes
in the exception list. It is one field, it survives a reboot, and it rides
along in the configuration backup. AVM exposes no API for it, so this is the
only step here that cannot be scripted.

That button is worth naming because FRITZ!OS 8 removed the global
**Advanced View** switch every older instruction tells you to turn on first.
There is nothing to turn on any more: the advanced settings hide behind a
button on the page that owns them, and the DNS one lands directly on
`#/network/settings/critical/dns-rebind-protection`.

Reserve the layout server's address in the same router while you are there —
**Network Connections**, the device, **Home Network**, *Assign permanent IPv4
address*. The record is then set once rather than maintained.

## What the containers declare

The four containers a browser reaches — the built ui, the store, the broker
and the camera app — carry their own routers as labels on themselves
([#556](https://github.com/rails49/control/issues/556)). What reads them is
the door: one reverse proxy per box, the installation's rather than this
repository's, in front of every stack on the box, taking its routers off
containers rather than out of a file. A UI's paths then change in the same
commit as the UI, and this repository stops owning the routing for UIs it does
not build.

| container | router | what it claims |
| --- | --- | --- |
| `web` | `tc49-app` | the bare host: everything no other router claims |
| `store` | `tc49-store` | `/backup`, `/drawings`, `/review`, `/layouts`, `/rosters`, `/catalogue`, `/decoders`, `/railroads`, `/timetables`, on `:8765` |
| `broker` | `tc49-mqtt` | `/mqtt`, prefix stripped, to the WebSocket listener on `:9001` |
| `camera` | `tc49-camera` | `/picture`, on `:8767` |

Each router has a second one named with `-port` — `tc49-app-port` and so on —
on the UI port ([below](#the-ui-port)).

[`rails49/dccex`](https://github.com/rails49/dccex) uses three of these
names: the service `broker` on `rails49` for native MQTT on 1883, the service
`store` on `rails49` for the face on 8765, and the Traefik service `tc49-mqtt`
for the broker's WebSocket listener
([ADR-0075](adr/0075-another-repository-uses-the-bus-binding-the-inventory-and-three-deploy-names.md)).
`tests/system/test_what_another_repository_uses.py` fails when one changes.

The names are keyed to the stack rather than to the site. The door sees every
stack on the box, so a name has to be unique across all of them, and the site
prefix named a route directory that no longer exists.

**The name comes from the box's declaration.** `/etc/rails49/box.env` holds
`BOX_DOMAIN`, the name the box is reached at, and every stack on the box is
started against that one file, so this UI is at `control.$BOX_DOMAIN` and
naming a box is editing a file on the box rather than forking this repository.
No template is rendered and no file is copied — compose substitutes it. A box
with no declaration yet is refused, and compose says which variable is
missing. A box with no certificate declares `BOX_DOMAIN` empty and has no
`websecure` entry point or `le` resolver, so the routers on them sit in
`deploy/compose.https.yaml`, which only a box with a name loads on top of
`deploy/compose.yaml` ([#1243](https://github.com/rails49/control/issues/1243)).
Without that file the UI port routers serve the UI.

**Each router states its priority.** Traefik's default is the rule's length,
which was legible while every rule sat in one file and is not now that they
sit on four containers: the app's rule is the bare host and matches every
path under it, so the store's, the bus's and the camera's each say outright
that they come first, and nothing shows a reader that shortening one rule
changes what another matches.

**Only what the door reaches joins the shared network.** `web`, `store`,
`broker` and `camera` join `rails49`, the network the installation creates and every stack
on the box shares; `scheduler`, `dispatcher`, the layout interface
and the simulator stay on this stack's own network, because they talk to the
bus and not to browsers. Each of the four is on two networks and names the
shared one again in a label, or the docker provider picks whichever container
address it finds first. That is
[ADR-0001](https://github.com/rails49/installation/blob/main/docs/adr/0001-only-what-the-door-reaches-joins-the-shared-network.md)
in `rails49/installation`. No translator runs in this stack: `rails49/dccex`'s
joins `rails49` from its own stack, and reaches `broker` and `store` there.

The network is the installation's to create, and compose declares it external
here, so a box that has not installed the installation is told so rather than
quietly making a network of its own:

```
network rails49 declared as external, but could not be found
```

**`/mqtt` is on the app's own origin** because a page served over TLS cannot
open a `ws://` socket, and the browser refuses it rather than warning. The run
view is a client of the broker like any other app
([ADR-0059](adr/0059-the-bus-is-a-broker-each-app-is-its-own-process-and-the-bridge-is-deleted.md),
decision 4), and native clients go straight to 1883 and never come through the
door. In development vite proxies the same paths, so the app builds one URL out
of the page's own on both.

| path | development | the layout box |
| --- | --- | --- |
| `/mqtt` | the broker container's websocket listener on `:9001` | the same, as the `broker` container |
| `/backup`, `/drawings`, `/review`, `/layouts`, `/rosters`, `/catalogue`, `/decoders`, `/railroads`, `/timetables` | vite's own proxy to the store | the store, `:8765` |
| `/picture` | vite's own proxy to the camera app on `:8767` | the `camera` container, `:8767` |
| `/camera` | vite's own proxy to a photo camera on `:8766` | the photo camera's own stack, under the same name |
| everything else | vite, `:5173` | the UI built into `control-web`, through nginx |

`/camera` is the one row no container of this stack answers: the photo route
is a photo camera's, outside this repository ([SYSTEM.md](SYSTEM.md)), and vite's
entry for it lands with the view that fetches it
([#631](https://github.com/rails49/control/issues/631)).

**A handshake from a page on another origin is answered 403 before the
upgrade**, so a foreign page gets no socket at all. A WebSocket has no
preflight, so this is the whole of what stands between a page somebody's
browser visits and the gestures a client may publish
([ADR-0056](adr/0056-the-browsers-way-onto-the-bus-refuses-a-foreign-origin.md),
[#349](https://github.com/rails49/control/issues/349)). Mosquitto has no
`Origin` setting, so the check stands in front of it: both `/mqtt` routers,
on `websecure` and on the UI port, carry the installation's
`same-origin@docker` middleware
([rails49/installation](https://github.com/rails49/installation#a-page-on-another-origin),
[#1212](https://github.com/rails49/control/issues/1212)). It admits a
handshake with no `Origin`, or one whose `Origin` host and port equal its
`Host`, so the page works at any name or address it was opened at. Unlike
`lib/origin.py` at the store's face, it does not admit a loopback `Origin`
whatever the `Host`. A native client sends no
`Origin`, and one on 1883 does not pass this way at all. 9001 is not
published, so the door is the only way a browser reaches the bus.

The built UI needs nginx behind the door because the door proxies and does not
read files. That is the whole of what `web` is: nginx with the UI built into
its image, and one line of its own config, `deploy/nginx.conf`: `index.html`,
which is also what `/` serves, is sent with `Cache-Control: no-cache`, so a
browser asks the box again on every load rather than starting the build
before. The files under `assets/` are
named by a hash of their contents and are sent as nginx sends them
([#1123](https://github.com/rails49/control/issues/1123)).

## The UI port

Every box serves `control` over plain HTTP on its UI port, 8081, at
`http://<hostname>.local:8081` and `http://<address>:8081`. The installation
owns the port and the door's entry point `control` that listens on it
([rails49/installation#53](https://github.com/rails49/installation/issues/53)).
On a box with no certificate this is the only way in; on a box with a certificate
it keeps the UI reachable when DNS or the certificate fails.

Each `websecure` router has a second router on `control` with the same rule
minus `Host(...)`, the same service, middlewares and priority, and no TLS.
`tc49-app-port`'s rule is ``PathPrefix(`/`)``.

Over plain HTTP a page is not a secure context, and the screen wake lock stops
working. A phone that sleeps while holding a train stops sending
`throttle_alive`, and `layout` releases its trains
([above](#a-silent-throttle)). Set a longer screen timeout on the phone.

## When it does not work

**`network rails49 declared as external, but could not be found`** — the
installation is not up on this box. It creates that network, and every stack
that serves a UI joins it.

**Compose stops on an unset `BOX_DOMAIN`** — it was run without
`--env-file /etc/rails49/box.env`. The message names the variable it wanted.

**`https://control.example.org` answers 404** — the door is up and this stack
is not, or its containers are not on the shared network. `docker compose
--env-file /etc/rails49/box.env --env-file /etc/rails49/control.env -f
deploy/compose.yaml ps` says which.

**The name resolves to nothing, or to `0.0.0.0`** — DNS rebind protection at
the router, above. `dig control.example.org @1.1.1.1` answers correctly while
the router does not, which is how to tell this apart from a wrong record.

**No certificate, or the door's log says a challenge failed** — the
installation's, not this stack's: its README is where the credential and the
provider are written.

**The internet is down mid-run** — a `hosts` line covers the operating
console, and a phone cannot have one, so hand-held throttles are off the
layout until the name resolves again. A long TTL on the record is the whole
mitigation.
