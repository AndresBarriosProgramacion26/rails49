"""Backing an installation's store up with git, driven rather than owned.

The documents somebody's railroad is made of live in one directory — `~/tc49/`
unless they said otherwise (:mod:`tc49.store.root`, #320) — and nothing keeps
a copy of them. A railroad drawn over months, the stock entered item by item
and the addresses the decoders answer to are on one disk.

**The app drives git; it does not own it.** It commits and pushes when asked
and surfaces what git said. It never runs `git init`, never makes a remote,
never resolves a conflict and never moves a branch. Owning the repository
would put a model railroad program in the business of detached heads and
credentials for what is one button; knowing nothing about git would mean
reinventing versioning worse than git already does it (ADR-0053). A store
that starts over a lock file a stopped git left removes it
(:meth:`Backup.unlock`, #1543).

**A store that is not a git repository is a normal state.** Every operation
answers what is missing in words, saving is untouched, and nothing is created
behind anybody's back. The same goes for a store that is not the *top* of its
repository: a checkout's `bench/` is inside the control repo, and backing that
up would commit the research fixtures under somebody's railroad. It is
refused in the same words rather than by a special case.

**A store becomes a repository by adopting one the person made** (#355). On
a layout box there is no terminal to run `git init` in, and this never runs
it anyway. The person makes an empty repository on github.com and gives its
address; :meth:`Backup.adopt` clones it and moves the clone's `.git` under the
store, so the documents already there become the first backup. Neither `init`
nor `remote add` is run: the repository is the person's and the remote came
with the address. The same press is every other way of changing where backup
goes (#688): an empty store given a repository with backups takes the latest
of them, a new box replacing an old one; and a store that is a repository
already, given an empty one, moves there with its whole history. Two
histories are never mixed.

**The push goes out under a key the store made for itself**, where it was
given somewhere to keep one (`keys`). The public half is shown by
:meth:`Backup.status` for the person to paste into that repository's deploy
keys — a key scoped to one repository, so a box on a wireless anybody can
join reaches nothing else of theirs. The private half never leaves the
machine and lives outside the store, so it cannot be committed. **A key is
both halves**: where the private one cannot be read the public one is shown
as no key at all, because a store that reports on a file it can see rather
than on a credential it can use shows a working key and pushes nothing
(#443).

**Commit on idle.** :meth:`Backup.saved` arms a deadline that each further
save pushes out, and :meth:`Backup.due` — the watch thread's tick — commits
once the store has been quiet for `idle_s`. Commit-per-save is history nobody
reads for somebody who saves often, and a fixed interval cuts commits at clock
ticks, so one edit straddles two and a quiet hour still ticks. A quiet store
produces no commits at all, because a commit is made only where git says
something moved. A commit git refuses is tried again on the next timer, and
:meth:`Backup.needs` names it until a backup is made (#1548). A file over
:data:`LARGEST` is left out of every backup and named in the dialog, because
the remote refuses a push that holds one (#1545).

**Push on its own timer**, and never in the way of a save. The local commit is
the backup that matters and the push is the off-machine copy, so an
unreachable remote is logged and retried on the next timer, and no caller
ever waits on the network to write a drawing. A push the remote answered with
a refusal is reported as refused, and one that got no answer is not
(:func:`no_answer`, #1545).
"""

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import yaml

from tc49.store import atomic
from tc49.store.store import LOADED

IDLE_S = 20.0
"""Seconds of quiet after the last save before the store is committed. Long
enough that a burst of saves is one commit and short enough that a person who
walks away has their evening's drawing backed up before they are out the
door."""

PUSH_S = 300.0
"""Seconds between attempts to push, where there is a commit that has not been
pushed. It is the off-machine copy rather than the backup, so it is unhurried;
nothing waits on it and a failure only means the next timer tries again."""

PUSH_TIMEOUT_S = 30.0
"""How long one `git push` is given before it is killed.

A remote that is refusing answers at once; a remote that is simply unreachable
— a laptop off the wifi, a host that no longer resolves — does not answer at
all, and git waits on the operating system's connect timeout, which is minutes.
Nothing is lost by cutting that short: the commit is the backup, the copy is
retried on the next timer, and a session that is being stopped gets to stop.
"""

STALE_S = 24 * 60 * 60.0
"""How long a backup may sit here uncopied before the editor says so.

Each failed copy on its own is not worth interrupting anybody for — a network
comes and goes. A remote that has been unreachable for a day is not a network
blip; it is a remote that moved, or a credential that expired, and the person
who turned backup on believes they have an off-machine copy and does not.
"""

TICK_S = 1.0
"""How often :class:`Watch` lets the two timers above fire. It only bounds how
late a deadline is noticed, so it stays well under either of them."""

KEY = "id_ed25519"
"""The file the store's own deploy key is kept in, under `keys`, with the
public half beside it as `id_ed25519.pub`. Ed25519 because it is short enough
to read back and paste, and the one every host supports."""

SWITCH = "backup.yaml"
"""The file in the store that says whether automated backup is on.

It is kept in the store rather than in the process because *turned on* has to
survive the next restart, and there is nowhere else that belongs to one
installation. It is a document of the installation like the catalogue is, so
it is backed up with everything else — a restored store comes back with
backup still on."""

SKIP_TEMPORARY = ":(exclude,glob)**/.*.tmp"
"""The pathspec that leaves out a store write's temporary file
(`tc49.store.atomic`): one there while a backup runs, or left by a crash, is
not a document and is neither named as moved nor committed (#1223)."""

LARGEST = 50 * 1024 * 1024
"""The largest file a backup holds, in bytes. A file over it is neither named
as moved nor committed, and the dialog names it (#1545)."""

SKIP_FRAMES = ":(exclude)occupancy/frames"
"""The pathspec that leaves out the frames occupancy-service saves for each
row it scores, `occupancy/frames/` beside its archives
(rails49/occupancy-service#130): they are neither named as moved nor
committed. The archives beside the folder are backed up (#1476)."""

SKIP_IMAGES = ":(exclude,glob)occupancy/*.r49/images/**"
"""The pathspec that leaves out an occupancy archive's training images and
their label files, under `images/` in the archive's folder: they are neither
named as moved nor committed. The rest of the archive is backed up (#1690)."""


NOT_CONFIGURED = "backup has not been configured"
"""What a backup press is refused with in a store that is in no repository
and where backup needs nothing else said (#1237)."""


LOADED_RAILROAD = "loaded railroad"
"""What the store's record of the loaded railroad is called where a person
reads it (ADR-0072 decision 5)."""


@dataclass(frozen=True)
class Said:
    """What one git command answered: whether it worked, and its own words.

    Both halves matter. The words are git's and are passed on as they came,
    which is the whole of what this app knows how to say about a conflict, a
    missing remote or a rejected push; `ok` is what the caller branches on so
    that it never has to read them.
    """

    ok: bool
    words: str


class Driver(Protocol):
    """How a git command is run. A seam so the policy above can be tested
    without a repository, and the one place a process is started."""

    def __call__(
        self, root: Path, *args: str, timeout: float | None = None
    ) -> Said: ...


NO_ANSWER = "gave no answer in"
"""The phrase :func:`git` answers a command it killed with, and what
:func:`no_answer` reads."""


def git(root: Path, *args: str, timeout: float | None = None) -> Said:
    """Run one git command in `root` and answer what it said.

    `-C` rather than a working directory, so nothing about this process's own
    directory reaches the command. Both streams are joined because git writes
    its refusals to one and its answers to the other, and the caller wants the
    words rather than the stream they came on.

    `timeout` bounds the wait and is given only to the push, the one command
    here that talks to another machine. A killed command reads as an ordinary
    refusal, in words saying what was waited on, because that is what it is:
    git was asked and did not answer in time.
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return Said(False, f"git {args[0]} {NO_ANSWER} {timeout:.0f}s")
    except OSError as missing:  # no git on this machine, or no such directory
        return Said(False, str(missing))
    return Said(done.returncode == 0, f"{done.stdout}{done.stderr}".strip())


def error_line(words: str) -> str:
    """The first line of a refusal, which says what went wrong —
    `ERROR: Repository not found.`, `git@github.com: Permission denied
    (publickey).` — without ssh's `Warning:` lines before it or git's advice
    after it; all of `words` where there is no such line (#1237)."""
    for line in words.splitlines():
        if line.strip() and not line.startswith("Warning:"):
            return line
    return words


def no_answer(words: str) -> bool:
    """Whether a refusal is the remote not answering rather than refusing: a
    line from ssh, which is how it says it could not resolve or reach the
    host, or a command killed at its deadline (#1545)."""
    return NO_ANSWER in words or any(
        line.startswith("ssh: ") for line in words.splitlines()
    )


def document(path: str) -> str:
    """One changed path, as the store names the document it is.

    A commit message is read by the person who drew the railroad, so it says
    `reversing-loops` where git says `layouts/reversing-loops.drawing.yaml`.
    A path this store does not recognise is passed through as it stands: it is
    something a person put there, and inventing a name for it would say less
    than the path does. A model's photo is no document and is named all the
    same — a picture that changed is something the person reading the list
    wants to see, and `re460 photo` is what they would call it (#626).
    """
    if path.startswith("layouts/"):
        name = path.removeprefix("layouts/")
        if name.endswith(".drawing.yaml"):
            return name.removesuffix(".drawing.yaml")
        if name.endswith(".roster.yaml"):
            return f"{name.removesuffix('.roster.yaml')} roster"
        if name.endswith(".script.py"):
            return f"{name.removesuffix('.script.py')} script"
        if name.endswith(".clock.yaml"):
            return f"{name.removesuffix('.clock.yaml')} clock"
        if name.endswith(".settings.yaml"):
            return f"{name.removesuffix('.settings.yaml')} settings"
    if path.startswith("catalogue/"):
        name = path.removeprefix("catalogue/")
        if name.endswith(".yaml"):
            return f"{name.removesuffix('.yaml')} model"
        if name.endswith(".jpg"):
            return f"{name.removesuffix('.jpg')} photo"
    if path.startswith("decoders/") and path.endswith(".yaml"):
        return f"decoder {path.removeprefix('decoders/').removesuffix('.yaml')}"
    if path.startswith("scenarios/") and path.endswith(".scenario.yaml"):
        return path.removeprefix("scenarios/").removesuffix(".scenario.yaml")
    if path.startswith("timetables/") and path.endswith(".timetable.yaml"):
        name = path.removeprefix("timetables/").removesuffix(".timetable.yaml")
        return f"{name} timetable"
    if path == LOADED:
        return LOADED_RAILROAD
    return path


def documents(porcelain: str) -> list[str]:
    """The documents `git status --porcelain` says have moved, named and in
    order.

    Sorted and deduplicated because a message is a list a person reads and not
    a diff: a drawing saved twice moved once, and a rename that shows as one
    line naming two paths moved the document it arrived at.

    The status column goes by splitting at the first space rather than by
    cutting three characters off, because the text arrives here stripped —
    :func:`git` strips everything it ran — and a first line whose status is
    ` M` has lost its leading space by then. A fixed cut took the first
    character of the name with it, and the list a person reads before pressing
    the button named `ackup.yaml` (#389). Both shapes read the same way round:
    the status letters, then the path, and a rename's second space goes with
    the leading whitespace of the path.
    """
    names: set[str] = set()
    for line in porcelain.splitlines():
        _, _, path = line.lstrip().partition(" ")  # `XY path`, status then name
        path = path.strip()
        if not path:
            continue
        _, arrow, renamed = path.partition(" -> ")
        names.add(document(renamed if arrow else path))
    return sorted(names)


def skipped(paths: list[str]) -> list[str]:
    """The pathspecs that leave each of `paths` out, read as written: a
    name holding `*` or `[` means that name (#1545)."""
    return [f":(exclude,literal){path}" for path in paths]


def ssh_address(url: str) -> str | None:
    """Why `url` is not an address the store can back up to, and `None`
    where it is.

    The store pushes over ssh under a key of its own, so an https address is
    one it has no credential for and fails at the far end with words about a
    password. It is refused before anything is cloned, and the refusal
    carries the ssh form of the same repository to paste instead (#688) —
    in words that do not echo the address, so the three ways github.com's
    https address is copied, with `.git`, without and with a trailing `/`,
    are answered alike (#692).
    A path on this machine, or a `file://` one, is a repository reached with
    no credential at all and is let through.
    """
    scheme, sep, rest = url.partition("://")
    if sep:
        if scheme in ("ssh", "file"):
            return None
        host, _, path = rest.partition("/")
        host = host.rpartition("@")[2]
        path = path.strip("/")
        if scheme in ("http", "https") and host and path:
            if not path.endswith(".git"):
                path += ".git"
            return (
                "that is an https address, and backup pushes over ssh with"
                f" this store's own key — enter git@{host}:{path} instead"
            )
    elif Path(url).is_absolute() or re.match(r"^[^\s/@:]+@[^\s/:]+:\S", url):
        return None
    return (
        f"{url} is not an ssh address — enter it as github.com shows it under"
        " Code ▸ SSH, git@github.com:you/my-railroad.git"
    )


class Backup:
    """Git over one store root: the timers, the refusals, and what to say.

    Constructed for every store the server opens, whether or not that store is
    a repository and whether or not anybody has turned automation on — asking
    is a `git rev-parse`, and a `Backup` that answers *this is not a
    repository* is what lets the UI offer backup and say what it needs.

    The timers are read by the watch thread and armed by the thread serving a
    save, so the state they share is behind a lock. It is held across the
    *commit*: a save arriving mid-commit waits for the subprocess and is then
    counted, where without the lock it would be swallowed by the commit that
    was already running and the drawing would sit unbacked up until the next
    one. A commit is local and takes milliseconds, so nothing waits long.
    The first tick with automation on asks git whether a commit is waiting
    for a push, so commits made before a restart are pushed on the push
    timer (#1544).

    **The push is outside it, and off every thread that serves a request.**
    A `git push` to a host that is not answering takes as long as the
    operating system's connect timeout, and a lock held across it is a lock
    that stops saves: the store's server answers one request at a time, so a
    save waiting on the network is the whole store waiting on the network,
    which #321 forbids. The tick thread is the only one that pushes; the
    button asks for a push and returns once the commit it really wanted is
    made.
    """

    def __init__(
        self,
        root: Path,
        run: Driver = git,
        log: Callable[[str], None] | None = None,
        now: Callable[[], float] = time.monotonic,
        idle_s: float = IDLE_S,
        push_s: float = PUSH_S,
        push_timeout_s: float = PUSH_TIMEOUT_S,
        stale_s: float = STALE_S,
        wall: Callable[[], float] = time.time,
        keys: Path | None = None,
        largest: int = LARGEST,
    ) -> None:
        """`keys` is where this store's own deploy key is kept, and `None`
        where it has none — a workstation, where git pushes with whatever
        the person's ssh already has."""
        self.root = root
        self._run = run
        self._keys = keys
        self._log = log if log is not None else _note
        self._now = now
        self._wall = wall
        self._idle_s = idle_s
        self._push_s = push_s
        self._push_timeout_s = push_timeout_s
        self._stale_s = stale_s
        self._largest = largest
        self._lock = threading.RLock()
        # When the store was last written, `None` where nothing is waiting on
        # the idle timer. A commit clears it, which is what stops a quiet
        # store from ticking.
        self._touched: float | None = None
        # Whether there is a commit here that the remote has not been given,
        # and when a push was last attempted. `None` until git has been asked
        # in this process: the first tick with automation on asks it
        # (:meth:`_waiting`). Pushing on the timer only where there is
        # something to push keeps a quiet store off the network.
        self._unpushed: bool | None = None
        self._pushed_at = now()
        # When the push period last looked for what moved without a save:
        # a file another program keeps in the store (#713).
        self._looked_at = now()
        # A push the button asked for, waiting for the next tick to make it.
        self._push_wanted = False
        # What the last attempt to push said, `None` before there was one.
        # Read by the UI, which is where a copy that keeps failing is said out
        # loud rather than only written to a terminal nobody is watching.
        self._push_said: Said | None = None
        # What the last commit attempted said where git could not make it,
        # `None` where it was made or nothing had moved. Read by
        # :meth:`needs` (#1548).
        self._commit_said: Said | None = None
        # Held for the length of one `git push`, and never waited on: it is
        # what keeps a session ending from pushing over a tick that already
        # is.
        self._pushing_now = threading.Lock()

    # --- what the store is ---------------------------------------------------

    @property
    def automatic(self) -> bool:
        """Whether the timers run. Read from the store each time rather than
        held, because it is the store's own answer: a restore, or a person
        editing the file, changes it under a server that is already up."""
        try:
            said: Any = yaml.safe_load((self.root / SWITCH).read_text())
        except (OSError, yaml.YAMLError):
            # No switch is off, which is what a fresh installation is: backup
            # is optional and nothing turns it on but a person.
            return False
        if not isinstance(said, dict):
            return False
        return cast(dict[str, Any], said).get("automatic") is True

    def switch(self, on: bool) -> None:
        """Turn automated backup on or off, for good and not for this
        session."""
        self.root.mkdir(parents=True, exist_ok=True)
        atomic.write(self.root / SWITCH, yaml.safe_dump({"automatic": on}))

    def repository(self) -> bool:
        """Whether this store is a git repository in its own right.

        The store has to be the *top* of it. A store inside a larger
        repository — a checkout's `bench/`, which is what a developer runs a
        session on — would have its backups land as commits in that
        repository, next to code, under whatever branch happened to be out.
        """
        return self._inside() == self.root.resolve()

    def _inside(self) -> Path | None:
        """The top of the repository this store is in, `None` where git could
        not say — because there is no repository, or because there is no git
        on this machine at all."""
        said = self._run(self.root, "rev-parse", "--show-toplevel")
        if not said.ok:
            return None
        try:
            return Path(said.words).resolve()
        except OSError:
            return None

    def _around(self) -> str | None:
        """The repository this store is inside where that is not the store
        itself, `None` otherwise: a checkout's `bench/`, which is not meant to
        be backed up and about which the UI says nothing (#688)."""
        top = self._inside()
        return str(top) if top is not None and top != self.root.resolve() else None

    def _refusal(self) -> str:
        """Why a press is refused in a store that is no repository: the first
        thing backup needs, or :data:`NOT_CONFIGURED` where it needs nothing
        said."""
        return (self.needs() or [NOT_CONFIGURED])[0]

    def needs(self) -> list[str]:
        """What backup has not got, in the words a person is offered it in.

        A list because two things can be missing at once, and because the
        answer with nothing missing is empty rather than a sentence saying so.

        The three ways of having no repository are told apart, because they
        send a person to different places. A store **inside** another
        repository is not one to adopt into — it is `bench/`, and the
        repository it is in is this checkout. A store that is in none needs
        nothing said here, nor does one whose directory is not made yet: the
        tab draws the steps that set backup up (#1237).
        Where `rev-parse` refuses in other words — git itself missing, say —
        those words are the entry, being the only way to tell.

        A key this store cannot push with is the fourth, and it is appended
        rather than returned on its own: a store may be no repository *and*
        hold a key it cannot use, and neither hides the other.

        A backup git could not make is the last, in the first line git said,
        until a commit is made or nothing has moved (#1548).
        """
        wrong: list[str] = []
        top = self._inside()
        if top is not None and top != self.root.resolve():
            wrong.append(
                f"{self.root} is inside the git repository at {top} rather"
                " than being one, so backing it up would commit into that"
                " repository — back up a store of its own instead"
            )
        elif top is None:
            said = self._run(self.root, "rev-parse", "--show-toplevel")
            if self.root.is_dir() and "not a git repository" not in said.words:
                wrong.append(said.words)
        elif not self._run(self.root, "remote").words:
            wrong.append(
                "no remote, so a backup stays on this machine — `git"
                f" remote add origin <url>` in {self.root}"
            )
        unusable = self._unusable()
        if unusable is not None:
            wrong.append(unusable)
        if self._commit_said is not None:
            wrong.append(
                "the last backup could not be made:"
                f" {error_line(self._commit_said.words)}"
            )
        return wrong

    def outstanding(self) -> list[str]:
        """The documents that have moved since the last backup.

        `-uall` names each file rather than the directory holding them, so a
        store that has never been committed reads as its railroads instead of
        as `layouts/`. Scoped to the root by `-- .`, which says the same thing
        twice for a store that is its own repository and is what keeps this
        honest if that ever stops being required.
        """
        return self._moved(skipped(self.oversize()))

    def _moved(self, skip: list[str]) -> list[str]:
        """:meth:`outstanding`, leaving out the pathspecs `skip` as well."""
        said = self._run(
            self.root,
            "status",
            "--porcelain",
            "-uall",
            "--",
            ".",
            SKIP_TEMPORARY,
            SKIP_FRAMES,
            SKIP_IMAGES,
            *skip,
        )
        return documents(said.words) if said.ok else []

    def oversize(self) -> list[str]:
        """The files under the root over `largest` bytes, which backup leaves
        out: each path relative to the root, in posix form, sorted. Nothing
        under `.git` is listed, and a symbolic link is neither followed nor
        listed (#1545)."""
        found: list[str] = []
        for where, folders, files in os.walk(self.root):
            if Path(where) == self.root and ".git" in folders:
                folders.remove(".git")
            for name in files:
                path = Path(where, name)
                try:
                    held = path.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(held.st_mode) and held.st_size > self._largest:
                    found.append(path.relative_to(self.root).as_posix())
        return sorted(found)

    def backups(self, count: int = 10) -> list[dict[str, Any]]:
        """The last backups, newest first: what to name to :meth:`restore`,
        what it was called, when it was made, and the railroads it holds."""
        said = self._run(
            self.root,
            "log",
            f"-{count}",
            "--format=%h\t%s\t%ad",
            "--date=format:%Y-%m-%d %H:%M",
        )
        if not said.ok:
            return []  # no commits yet, or no repository: nothing to restore to
        made: list[dict[str, Any]] = []
        for line in said.words.splitlines():
            commit, _, rest = line.partition("\t")
            message, _, when = rest.partition("\t")
            made.append(
                {
                    "commit": commit,
                    "said": message,
                    "when": when,
                    "railroads": self._railroads(commit),
                }
            )
        return made

    def _railroads(self, commit: str) -> list[str]:
        """The railroads one backup holds, by their drawings: what the UI
        checks a restore against, so that the apps are never left running a
        railroad the store no longer has (#688)."""
        said = self._run(self.root, "ls-tree", "--name-only", commit, "layouts/")
        if not said.ok:
            return []
        suffix = ".drawing.yaml"
        return sorted(
            line.removeprefix("layouts/").removesuffix(suffix)
            for line in said.words.splitlines()
            if line.endswith(suffix)
        )

    def copy(self) -> dict[str, Any]:
        """How the copy off this machine stands: how many backups the remote
        has not been given, how long the oldest of them has been waiting,
        what the last attempt said, and whether the remote refused it
        (`refused`, #1545).

        Asked of git rather than remembered, so it survives a restart. A
        person who turned backup on, drew for weeks and never opened this
        dialog is exactly who a failing copy has to reach, and a count kept in
        this process would be zero every morning.

        `waiting` is wall-clock seconds since the oldest uncopied backup was
        made, and `stale` is that against :data:`STALE_S`. Both are absent
        where there is nothing waiting. A store with no remote is
        :meth:`needs`'s to talk about, not this; one with a remote and no
        upstream counts its whole branch.
        """
        said = self._run(self.root, "log", "@{u}..HEAD", "--format=%ct")
        if not said.ok and self.remote() is not None:
            # A remote and no upstream: a clone made by hand, whose branch was
            # never pushed. Nothing has reached the remote as far as this
            # repository knows, so every backup on the branch is waiting —
            # where reading the failure as nothing waiting hid a push that
            # had never once worked (#688).
            said = self._run(self.root, "log", "HEAD", "--format=%ct")
        made = [int(line) for line in said.words.split() if line.isdigit()]
        waiting = self._wall() - min(made) if said.ok and made else None
        last = self._push_said
        return {
            "waiting": len(made) if said.ok else 0,
            "since": waiting,
            "stale": waiting is not None and waiting >= self._stale_s,
            "ok": None if last is None else last.ok,
            "said": "" if last is None else last.words,
            "refused": last is not None and not last.ok and not no_answer(last.words),
        }

    def remote(self) -> str | None:
        """Where the copy off this machine goes, `None` where nowhere."""
        said = self._run(self.root, "remote", "get-url", "origin")
        return said.words if said.ok and said.words else None

    def key(self) -> str | None:
        """The public half of this store's own deploy key, made the first
        time it is asked for.

        `None` where the store was given nowhere to keep one, and for a store
        inside another repository, which is nobody's to adopt into. Made
        unasked because it is not a document: it is the box's own identity,
        like the host key sshd makes on first start, and a person cannot
        paste it into a repository's deploy keys before it exists.

        **A key is both halves, and this shows one only where the other can
        be read.** The public half is world-readable, so a store that cannot
        open the private half can still print this — which is a key that
        looks fine in the dialog and is refused by the far end on every push
        (#443). Such a key is `None` here too, and :meth:`needs` is where the
        two are told apart: nowhere to keep a key is silence, a key that
        cannot be used is a sentence saying what to do about it.
        """
        if self._keys is None:
            return None
        public = self._keys / f"{KEY}.pub"
        try:
            shown = public.read_text().strip()
        except OSError:
            pass
        else:
            return None if self._unusable() is not None else shown
        top = self._inside()
        if top is not None and top != self.root.resolve():
            return None
        refused = self._make_key()
        if refused is not None:
            self._log(f"backup: no key could be made: {refused}")
            return None
        return public.read_text().strip()

    def _make_key(self, private: Path | None = None) -> str | None:
        """Make the key pair under `keys` — the private half at `private`,
        the store's own key where that is not given, and the public half
        beside it — and answer why not where it could not be made: no
        `ssh-keygen` on this machine, or a directory this process cannot
        write."""
        assert self._keys is not None
        private = private or self._keys / KEY
        try:
            self._keys.mkdir(parents=True, exist_ok=True)
            done = subprocess.run(
                [
                    "ssh-keygen",
                    "-q",
                    "-t",
                    "ed25519",
                    "-N",
                    "",
                    "-C",
                    "tc49 backup",
                    "-f",
                    str(private),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as missing:  # no ssh-keygen on this machine
            return str(missing)
        if done.returncode != 0:
            return done.stderr.strip()
        return None

    def new_key(self) -> Said:
        """Replace this store's deploy key with a new pair, and answer with
        the new public half.

        What a person does whose key a deleted repository still holds: GitHub
        refuses one key on two repositories, "Key is already in use", and a
        repository deleted without its deploy key removed first takes the key
        with it. The old pair goes for good, so pushes stop until the new
        public half is added to the repository — which the dialog asks a
        person to confirm before pressing (#688).

        The new pair is made beside the old one and moved over it only once
        it is whole, private half first, so a key that cannot be made leaves
        the store the one it had rather than none (#706).

        Refused for a store with nowhere to keep a key, which pushes with
        the machine's own ssh and has no key here to replace; and for a store
        inside another repository, which is nobody's to back up and is
        answered in :meth:`needs`'s words (#693).
        """
        with self._lock:
            if self._keys is None:
                return Said(
                    False,
                    "this store has no key of its own — git pushes with"
                    " whatever this machine's ssh already has",
                )
            if self._around() is not None:
                return Said(False, self.needs()[0])
            made = self._keys / f"{KEY}.new"
            halves = (
                (made, self._keys / KEY),
                (made.with_name(f"{KEY}.new.pub"), self._keys / f"{KEY}.pub"),
            )
            try:
                for new, _ in halves:
                    new.unlink(missing_ok=True)  # ssh-keygen asks before overwriting
            except OSError as shut_out:
                return Said(False, f"no key could be made: {shut_out}")
            refused = self._make_key(made)
            if refused is None:
                try:
                    for new, old in halves:
                        os.replace(new, old)
                except OSError as shut_out:
                    refused = str(shut_out)
            if refused is not None:
                for new, _ in halves:
                    new.unlink(missing_ok=True)
                return Said(False, f"no key could be made: {refused}")
            shown = self.key()
            if shown is None:
                return Said(False, "the new key cannot be read back")
            return Said(
                True,
                "a new key: add it to the repository under Settings ▸ Deploy"
                " keys, with write access, and remove the old one from the"
                " repository that has it, where that repository still exists"
                f" — {shown}",
            )

    def _unusable(self) -> str | None:
        """Why the key kept here cannot be pushed with, and `None` where it
        can — including where there is no key and nowhere to keep one, both
        of which are ordinary states this says nothing about.

        There is one way to be sure the private half can be read, which is to
        read a byte of it. A `keys` volume made before the store ran as the
        person who deployed the box belongs to root, and Docker seeds a named
        volume from the image only while it is empty, so nothing in a later
        deploy re-makes it: the store finds a key it can see and cannot open
        (#387, #443). The words name the file, because a person acting on
        this is at a terminal on the box.
        """
        if self._keys is None:
            return None
        private = self._keys / KEY
        if not (self._keys / f"{KEY}.pub").exists():
            return None
        try:
            with private.open("rb") as half:
                half.read(1)
        except OSError as shut_out:
            return (
                f"the deploy key at {private} cannot be read"
                f" ({shut_out.strerror}), so nothing can push with it — the"
                " `keys` volume it is in was made before the store ran as"
                " this person and is not re-made on its own. Remove it once,"
                " with the stack down, and the store makes itself a new key"
                " to register under Settings ▸ Deploy keys (docs/DEPLOY.md)"
            )
        return None

    def _settings(self) -> list[str]:
        """The git settings every push and every clone passes, as `-c` pairs.

        Two of them. The store's own key as git's ssh command, where it has
        a key and somewhere to keep it, so that git offers that and not
        whatever else the machine has; and `push.autoSetupRemote`, so the
        first push of a branch that has never been pushed sets its upstream
        rather than failing for want of one. Passed on the command line every
        time, because a repository cloned by hand carries neither in its
        config and the push must not depend on how the repository was made
        (#688). A workstation with no place for a key passes only the second
        and pushes with the machine's own ssh key, as it always did.
        """
        settings = ["-c", "push.autoSetupRemote=true"]
        if self._keys is not None and self.key() is not None:
            ssh = f"ssh -i {self._keys / KEY} -o IdentitiesOnly=yes"
            settings += ["-c", f"core.sshCommand={ssh}"]
        return settings

    def status(self) -> dict[str, Any]:
        """The whole of what the UI reads: where the store is, whether it can
        be backed up, whether it is being, what is outstanding and what there
        is to restore to."""
        return {
            "root": str(self.root),
            "repository": self.repository(),
            "inside": self._around(),
            "remote": self.remote(),
            "key": self.key(),
            "automatic": self.automatic,
            "needs": self.needs(),
            "outstanding": self.outstanding(),
            "oversize": sorted(document(path) for path in self.oversize()),
            "backups": self.backups(),
            "copy": self.copy(),
        }

    # --- the timers ----------------------------------------------------------

    def saved(self) -> None:
        """A document was written. Arm the idle deadline, or push it out where
        one is already armed: a burst of saves is one editing session and gets
        one commit."""
        with self._lock:
            self._touched = self._now()

    def due(self) -> None:
        """One tick of the watch. Commit where the store has gone quiet, push
        where the timer is up and there is something to push.

        **Every push period, what moved without a save is committed too** — a
        file another program keeps in the store, DecoderPro's profile under
        `jmri/`, or a document edited by hand (#713). Only where no save is
        waiting on the idle deadline, which is the editing session's to end.

        Both timers are silent where automation is off, which is the state a
        fresh installation is in: nothing is committed until somebody asks for
        it, by the switch or by the button. **A push a press asked for is
        made either way** — *Back up now*, a restore — because the switch
        governs what happens unasked, and a backup somebody asked for that
        never left the box reads a day later as a network fault (#688).
        """
        with self._lock:
            now = self._now()
            automatic = self.automatic
            if (
                automatic
                and self._touched is not None
                and now - self._touched >= self._idle_s
            ):
                self._touched = None
                self._backed_up(self.commit())
            if (
                automatic
                and self._touched is None
                and now - self._looked_at >= self._push_s
            ):
                self._looked_at = now
                if self.repository() and self.outstanding():
                    self._backed_up(self.commit())
            timer = (
                automatic and self._waiting() and now - self._pushed_at >= self._push_s
            )
            pushing = self._push_wanted or timer
            if pushing:
                # Claimed here, under the lock, so that the next tick does not
                # decide the same push is due while this one is still running.
                self._push_wanted = False
                self._pushed_at = now
        if pushing:
            self._pushing()

    def quit(self) -> None:
        """The session is ending: commit what is outstanding and attempt a
        push.

        The one place both happen together. A person closing the lid has said
        everything they are going to say, so there is nothing to coalesce with
        and no timer worth waiting out.
        """
        with self._lock:
            if not self.automatic:
                return
            self._touched = None
            self._backed_up(self.commit())
            pushing = self._waiting()
            if pushing:
                self._pushed_at = self._now()
        if pushing:
            self._pushing()

    def _waiting(self) -> bool:
        """Whether a commit here is waiting for a push. git is asked the
        first time (:meth:`copy`), so commits made before this process
        started count (#1544). After that it is the answer this process
        keeps. Called under the lock."""
        if self._unpushed is None:
            self._unpushed = bool(self.copy()["waiting"])
        return self._unpushed

    # --- driving git ---------------------------------------------------------

    def adopt(self, url: str) -> Said:
        """Back the store up to the repository at `url`: the one way into
        backup, and every way of changing where it goes, from a dialog and
        with no terminal (#355, #688).

        What it does turns on the two things there are to ask, the store
        and the repository:

        | store | repository | answer |
        |---|---|---|
        | empty, no repository | empty | adopt |
        | has documents, no repository | empty | adopt; they are the first backup |
        | empty, no repository | has backups | clone it: the latest backup, here |
        | has documents, no repository | has backups | refused, naming both |
        | its own repository | empty | move: the whole history pushed there |
        | its own repository | has backups | refused |

        **Empty** for a store is no document under it; the backup switch
        alone counts as empty, being written before anything is drawn.
        For a repository it is no refs, asked with `ls-remote` before
        anything else is done; a refusal there is git's :func:`error_line`.
        Two histories are never mixed: a store with
        documents and a repository with backups is a choice between them,
        and the refusal names both rather than guessing.

        Refused before any of that for an address that is not ssh form, an
        https address being answered with the ssh form of the same
        repository (:func:`ssh_address`); for a store inside another
        repository, which is :meth:`needs`'s words; and under a key this
        store cannot read, in the words :meth:`push` uses (#443).

        Every command that reaches the repository passes :meth:`_settings`,
        and the clone writes them into the config it makes. Neither `init`
        nor `remote add` is run: the remote came with the address.

        The one route that waits on the network on the thread serving it,
        because the person who pressed the button is waiting for the answer;
        each command is given the push's deadline.
        """
        with self._lock:
            top = self._inside()
            mine = top == self.root.resolve()
            if top is not None and not mine:
                return Said(False, self.needs()[0])
            url = url.strip()
            if not url:
                return Said(False, "no address was given")
            wrong = ssh_address(url)
            if wrong is not None:
                return Said(False, wrong)
            unusable = self._unusable()
            if unusable is not None:
                return Said(False, unusable)
            self.root.mkdir(parents=True, exist_ok=True)
            listed = self._run(
                self.root,
                *self._settings(),
                "ls-remote",
                "--",
                url,
                timeout=self._push_timeout_s,
            )
            if not listed.ok:
                return Said(False, error_line(listed.words))
            holds = bool(listed.words)
            if mine:
                where = self.remote()
                if holds:
                    return Said(
                        False,
                        f"{url} already holds backups, and backup moves only"
                        " to an empty repository"
                        + (f"; still backing up to {where}" if where else ""),
                    )
                return self._move(url, where)
            if holds:
                drawn = self._documents()
                if drawn:
                    return Said(
                        False,
                        f"refused: this store holds {', '.join(drawn)} and"
                        f" {url} holds backups, and the two are not merged —"
                        " to keep this store, back it up to an empty"
                        " repository; to bring those backups here, start"
                        " from an empty store",
                    )
                return self._clone(url)
            return self._adopted(url)

    def _adopted(self, url: str) -> Said:
        """An empty repository adopted: cloned beside the documents, and its
        `.git` moved in under them so that they read as outstanding and are
        the first backup.

        `git clone` refuses a directory with anything in it, and a store
        worth backing up has drawings in it, so the clone goes to a directory
        of its own inside the store and its `.git` is moved up one level.
        Inside the store rather than in `/tmp`, so the move is a rename on
        one filesystem and never a copy of a repository.
        """
        into = Path(tempfile.mkdtemp(prefix=".adopting-", dir=self.root))
        try:
            said = self._cloned(url, into)
            if not said.ok:
                return said
            if self._run(into, "rev-parse", "--verify", "--quiet", "HEAD").ok:
                # Listed as empty and cloned holding something: somebody
                # pushed in between. Nothing here is changed.
                return Said(False, f"{url} took a backup while it was being adopted")
            (into / ".git").rename(self.root / ".git")
        finally:
            shutil.rmtree(into, ignore_errors=True)
        return Said(True, f"backing up to {url}; nothing is in it yet")

    def _clone(self, url: str) -> Said:
        """The repository's latest backup brought into this empty store: a
        new box taking over an old one's railroad (#688).

        Cloned beside the store and moved in, `.git` and documents both, so
        that the store is exactly what the repository's latest backup held —
        its backup switch with it, which is what turns backup on again on
        the new box without another press. The switch this store held, if
        any, is the one thing in the way and goes; anything else in the way
        is a directory with no document in it.
        """
        into = Path(tempfile.mkdtemp(prefix=".adopting-", dir=self.root))
        try:
            said = self._cloned(url, into)
            if not said.ok:
                return said
            if self._documents():
                return Said(False, f"{self.root} was drawn in while the clone ran")
            for held in into.iterdir():
                there = self.root / held.name
                if there.is_dir() and not there.is_symlink():
                    shutil.rmtree(there)
                elif there.exists() or there.is_symlink():
                    there.unlink()
                held.rename(there)
        finally:
            shutil.rmtree(into, ignore_errors=True)
        made = self._run(self.root, "rev-parse", "--short", "HEAD")
        return Said(True, f"restored {made.words} from {url}")

    def _cloned(self, url: str, into: Path) -> Said:
        """`url` cloned into `into`, under the store's settings, which the
        clone writes into the config it makes."""
        return self._run(
            self.root,
            "clone",
            "--quiet",
            *self._settings(),
            "--",
            url,
            str(into),
            timeout=self._push_timeout_s,
        )

    def _move(self, url: str, was: str | None) -> Said:
        """Back up to the empty repository at `url` from now on, the whole
        history pushed there first (#688, #698).

        **The address changes only once the push has worked**, so a move
        that fails partway — the key not added there yet, the network gone —
        leaves the store backing up where it did. Then the branch follows
        `origin/<branch>`, its record set to what was just pushed, which is
        what the push to `origin` would have written and costs no second
        trip to the network; the copy's report reads it, and reads nothing
        waiting.

        A store that has not made its first backup has nothing to push, and
        only its address changes; the first push sets the upstream.

        The store still never makes a remote: one with none has nothing to
        move, and is :meth:`needs`'s words.
        """
        if was is None:
            return Said(False, self.needs()[0])
        branch = self._run(self.root, "symbolic-ref", "--short", "HEAD")
        if not branch.ok:
            return Said(False, f"still backing up to {was}: {branch.words}")
        head = self._run(self.root, "rev-parse", "--verify", "--quiet", "HEAD")
        if head.ok:
            pushed = self._run(
                self.root,
                *self._settings(),
                "push",
                "--quiet",
                "--",
                url,
                f"{head.words}:refs/heads/{branch.words}",
                timeout=self._push_timeout_s,
            )
            if not pushed.ok:
                return Said(False, f"still backing up to {was}: {pushed.words}")
        moved = self._run(self.root, "remote", "set-url", "origin", url)
        if not moved.ok:
            return Said(False, f"still backing up to {was}: {moved.words}")
        if not head.ok:
            return Said(True, f"backing up to {url}, with no backups yet")
        tracking = f"refs/remotes/origin/{branch.words}"
        self._run(self.root, "update-ref", tracking, head.words)
        self._run(self.root, "branch", f"--set-upstream-to=origin/{branch.words}")
        made = self._run(self.root, "rev-list", "--count", head.words)
        count = "1 backup" if made.words == "1" else f"{made.words} backups"
        return Said(True, f"backing up to {url}, with {count}")

    def _documents(self) -> list[str]:
        """The documents under the store, named as the store names them: what
        makes a store not empty. The backup switch is not one — it is
        written before anything is drawn — and neither is anything with a
        part whose name starts with `.`: a repository's own files, a clone
        being made here, or the `.DS_Store` Finder leaves wherever a person
        looks (#706)."""
        found: set[str] = set()
        if not self.root.is_dir():
            return []
        for path in self.root.rglob("*"):
            relative = path.relative_to(self.root)
            if any(part.startswith(".") for part in relative.parts):
                continue
            if path.is_dir() or relative.as_posix() == SWITCH:
                continue
            found.add(document(relative.as_posix()))
        return sorted(found)

    def unlock(self) -> None:
        """Remove the lock files a git that was stopped left in this store's
        repository: every `*.lock` directly in `.git` and under `.git/refs`.

        Called when the store starts (:meth:`Watch.start`). None of the
        store's git commands is running then, and the store is the one
        program that runs git in its repository, so a lock file found there
        belongs to a git that is gone (#1543). Each removal is logged. A store
        that is no repository is left as it is.
        """
        if not self.repository():
            return
        held = self.root / ".git"
        for lock in (*held.glob("*.lock"), *(held / "refs").rglob("*.lock")):
            name = lock.relative_to(self.root)
            try:
                lock.unlink()
            except OSError as refused:
                self._log(f"backup: {name} could not be removed: {refused.strerror}")
            else:
                self._log(f"backup: removed {name}, left by a git that was stopped")

    def commit(self) -> Said:
        """Commit what has moved, under a message naming the documents.

        Everything under the root and nothing else: the store is what is being
        backed up, and `-- .` is what keeps that true. Nothing outstanding is
        answered rather than committed — an empty commit is the noise the idle
        timer exists to avoid.
        """
        if not self.repository():
            return Said(False, self._refusal())
        skip = skipped(self.oversize())
        changed = self._moved(skip)
        if not changed:
            self._commit_said = None
            return Said(True, "nothing has moved since the last backup")
        staged = self._run(
            self.root,
            "add",
            "-A",
            "--",
            ".",
            SKIP_TEMPORARY,
            SKIP_FRAMES,
            SKIP_IMAGES,
            *skip,
        )
        if not staged.ok:
            self._commit_said = staged
            return staged
        said = self._run(self.root, "commit", "-m", f"backup: {', '.join(changed)}")
        self._commit_said = None if said.ok else said
        if said.ok:
            self._unpushed = True
        return said

    def push(self) -> Said:
        """Hand the commits to the remote. Whatever git makes of the branch
        that is out and the upstream it has — none of that is this app's to
        decide, and a store with no remote reads git's own refusal.

        **Under the store's own settings, whatever the repository's config
        holds** (:meth:`_settings`). A repository adoption made carries them in
        its config already; one cloned by hand does not, and pushed with
        whatever key the machine had and failed on its missing upstream for
        five weeks before anybody looked (#688).

        **Called with no lock held**, and given a deadline, because this is
        the one thing here that waits on another machine.

        **Refused before it starts under a key this store cannot read.** git
        would go to the remote and be told `Permission denied (publickey)`,
        which says nothing about the file on this box; the refusal is
        recorded like any other answer, so the dialog carries it as a copy
        that is failing rather than as silence (#443).
        """
        if not self.repository():
            return Said(False, self._refusal())
        unusable = self._unusable()
        said = (
            Said(False, unusable)
            if unusable is not None
            else self._run(
                self.root, *self._settings(), "push", timeout=self._push_timeout_s
            )
        )
        with self._lock:
            self._pushed_at = self._now()
            self._push_said = said
            if said.ok:
                self._unpushed = False
        return said

    def back_up(self) -> Said:
        """Back the store up now: commit what is outstanding, then attempt a
        push. What the button means, and what :meth:`quit` does on the way
        out.

        The commit is the answer. A push that could not reach the remote is
        logged like any other, because the backup a person just asked for has
        been made either way and a dialog about the network would be about
        something else.
        """
        with self._lock:
            self._touched = None
            said = self.commit()
            self._backed_up(said)
            if said.ok:
                # Asked for rather than made here, and asked for whether or
                # not anything was committed just now: a press means the copy
                # too, and commits an earlier push never delivered are as
                # much the press's as the one it made (#688). The press is answered by
                # the commit, which is the backup; the copy off this machine
                # is the next tick's, so that a remote nobody can reach does
                # not hold this reply — and with it every other route the
                # store serves — open for the length of a connect timeout.
                self._push_wanted = True
            return said

    def restore(self, commit: str = "HEAD") -> Said:
        """Bring the store back to a backup, refusing over a dirty tree.

        **Refused where anything is outstanding.** Restoring writes over the
        documents in the store, and the ones that have not been backed up are
        exactly the ones git could not give back. The refusal names them and
        stops; backing up first is one press, and then the same restore is
        safe.

        What it does is put the store back **as that backup held it**, staged
        as well as in the working tree, so a document made after it goes as
        well as one edited since. Nothing is lost by that: the later backup is
        still in the history, and restoring it is the same one press.

        **Three things make it a complete act** (#688). The backup switch is
        left as it is, because undoing a drawing mistake must not stop
        backups by bringing back an older switch. So is the record of the
        loaded railroad, which says what the railroad is running rather than
        what is drawn: a load since the last backup neither refuses a restore
        nor goes into its commit, and stays outstanding as any change does
        (ADR-0072). The restore is committed at
        once, under a message naming the backup it came from and the
        documents it changed, so that a power cut does not lose it and a
        second restore is not refused over the first. And it asks for a
        push, which the next tick makes whatever the switch says.
        """
        with self._lock:
            if not self.repository():
                return Said(False, self._refusal())
            skip = skipped(self.oversize())
            dirty = self._restorable(skip)
            if dirty:
                return Said(
                    False,
                    "refused: "
                    + ", ".join(dirty)
                    + " changed since the last backup, and restoring would"
                    " write over that — back the store up first",
                )
            said = self._run(
                self.root,
                "restore",
                "--source",
                commit,
                "--worktree",
                "--staged",
                "--",
                ".",
                f":(exclude){SWITCH}",
                f":(exclude){LOADED}",
                *skip,
            )
            if not said.ok:
                return said  # git's words: an unknown commit, a lock, a mode
            moved = self._restorable(skip)
            if not moved:
                return Said(True, f"the store already held {commit}")
            named = self._run(
                self.root,
                "log",
                "-1",
                "--format=%h of %ad",
                "--date=format:%Y-%m-%d %H:%M",
                commit,
            )
            which = named.words if named.ok and named.words else commit
            staged = self._run(
                self.root,
                "add",
                "-A",
                "--",
                ".",
                SKIP_TEMPORARY,
                SKIP_FRAMES,
                SKIP_IMAGES,
                f":(exclude){LOADED}",
                *skip,
            )
            made = (
                self._run(
                    self.root, "commit", "-m", f"restore {which}: {', '.join(moved)}"
                )
                if staged.ok
                else staged
            )
            if not made.ok:
                return Said(
                    False,
                    f"restored {', '.join(moved)} from {which}, but that could"
                    f" not be backed up: {made.words}",
                )
            self._unpushed = True
            self._push_wanted = True
            return Said(True, f"restored {', '.join(moved)} from {which}")

    def _restorable(self, skip: list[str]) -> list[str]:
        """What :meth:`outstanding` names, less the record a restore leaves
        as it is."""
        return [moved for moved in self._moved(skip) if moved != LOADED_RAILROAD]

    # --- saying so -----------------------------------------------------------

    def _backed_up(self, said: Said) -> None:
        self._log(f"backup: {said.words}" if said.words else "backup: done")

    def _pushing(self) -> None:
        """Attempt the push and log what came of it, whatever came of it.

        **A lost network is logged and nothing else** — it never reaches a
        caller and never becomes a dialog. The commit is on this disk, which
        is the backup; the push is the copy off it, and the next timer tries
        again. What a person is told instead is in :meth:`status`: a copy that
        has been failing for a day says so in the editor, because a month of
        silence is the failure backup exists to prevent.

        Skipped where a push is already running, which is a session ending
        over a tick that is still waiting on the network. There is nothing to
        wait for: the copy in flight is carrying the same commits.
        """
        if not self._pushing_now.acquire(blocking=False):
            self._log("backup: a copy is already on its way")
            return
        try:
            said = self.push()
        finally:
            self._pushing_now.release()
        self._log(f"backup: {said.words}" if said.words else "backup: pushed")


class Watch:
    """The thread that lets the idle and push timers fire.

    A thread rather than a scheduled callback because the store's server is a
    blocking `serve_forever`, and a daemon so that a store which never comes to
    a tidy stop cannot keep the process up. It decides nothing: it wakes,
    calls :meth:`Backup.due` and goes back to sleep.
    """

    def __init__(self, backup: Backup, period: float = TICK_S) -> None:
        self._backup = backup
        self._period = period
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._tick, name="backup", daemon=True)

    def start(self) -> None:
        """Remove the lock files a stopped git left (:meth:`Backup.unlock`),
        then start ticking."""
        self._backup.unlock()
        self._thread.start()

    def stop(self) -> None:
        """Stop ticking and wait for the tick in flight. Whatever is
        outstanding is the caller's to commit — :meth:`Backup.quit` is that,
        and it is the caller's so that a session ending on a signal still
        makes it."""
        self._stop.set()
        self._thread.join(timeout=self._period * 2)

    def _tick(self) -> None:
        while not self._stop.wait(self._period):
            self._backup.due()


def _note(words: str) -> None:
    """Where backup talks when nobody said where. Standard error, because a
    session's own output is its banner and its trace, and a push that failed
    is neither."""
    print(words, file=sys.stderr)
