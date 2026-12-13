"""Backing an installation's store up with git (#321).

Two halves, and the split is deliberate. The **policy** — when a commit is
made, what its message says, what is logged and what is refused — is driven
through a fake git whose clock the test moves, so a burst of saves inside the
idle window is one assertion and not a wait. The **driving** is then exercised
against a real repository in `tmp_path`, because what this app knows about git
is exactly that its commands mean what git says they mean, and a fake could
agree with a mistake.

Nothing here reaches the network. The remote a push is tested against is a
bare repository beside the store, and the unreachable one is a path that is
not there — which is what a laptop off the wifi looks like to `git push`,
minus the wait.
"""

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from tc49.store import AssetStore
from tc49.store.backup import (
    KEY,
    PUSH_TIMEOUT_S,
    SWITCH,
    Backup,
    Said,
    Watch,
    document,
    documents,
    error_line,
    git,
    ssh_address,
)

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="the app drives git, and there is none here"
)

keygen = pytest.mark.skipif(
    shutil.which("ssh-keygen") is None, reason="the store's key is ssh-keygen's"
)


# What `git rev-parse` answers in a directory that is in no repository.
NOT_A_REPOSITORY = (
    "fatal: not a git repository (or any parent up to mount point /)\n"
    "Stopping at filesystem boundary (GIT_DISCOVERY_ACROSS_FILESYSTEM not set)."
)


class FakeGit:
    """A git that answers what the test says and remembers what it was asked.

    `porcelain` is the working tree as far as `status` is concerned, so a test
    says what has moved rather than making files move.
    """

    def __init__(self, toplevel: str | None = None, porcelain: str = "") -> None:
        self.toplevel = toplevel
        self.porcelain = porcelain
        self.pushes = Said(True, "")
        self.calls: list[tuple[str, ...]] = []
        # The deadline the last push was given, so a test can say that the one
        # command here that waits on another machine is bounded.
        self.deadline: float | None = None
        # What `log @{u}..HEAD --format=%ct` answers: the backups the remote
        # has not been given, newest first, as unix seconds.
        self.uncopied: list[int] = []
        # Whether `@{u}` resolves: a clone made by hand has a remote and no
        # upstream, and `log @{u}..HEAD` is then a refusal.
        self.upstream = True
        # Every commit on the branch, as `log HEAD --format=%ct` answers.
        self.branch: list[int] = []
        # The `-c` settings each push was handed, in order.
        self.settings: list[tuple[str, ...]] = []
        # What `ls-remote` answers: an empty repository by default.
        self.listed = Said(True, "")
        # What `commit` answers where it is refused, `None` where it works.
        self.refusing: Said | None = None

    def __call__(self, root: Path, *given: str, timeout: float | None = None) -> Said:
        settings, args = said_with(given)
        self.calls.append(args)
        if args[0] == "push":
            self.settings.append(settings)
        if args[0] == "rev-parse":
            if self.toplevel == "":
                return Said(False, NOT_A_REPOSITORY)
            top = self.toplevel if self.toplevel is not None else str(root)
            return Said(True, top)
        if args[0] == "status":
            # Stripped, because `git` strips what it ran before anybody sees
            # it: a first line whose status is ` M` arrives without its
            # leading space, and a double that kept it would not be git (#389).
            return Said(True, self.porcelain.strip())
        if args[0] == "remote":
            return Said(True, "origin")
        if args[0] == "commit":
            if self.refusing is not None:
                return self.refusing
            self.porcelain = ""
            return Said(True, "[main 0000000] " + args[2])
        if args[0] == "push":
            self.deadline = timeout
            return self.pushes
        if args[0] == "ls-remote":
            return self.listed
        if args[0] == "log" and "@{u}..HEAD" in args:
            if not self.upstream:
                return Said(False, "fatal: no upstream configured for branch 'main'")
            return Said(True, "\n".join(str(made) for made in self.uncopied))
        if args[0] == "log" and "HEAD" in args:
            return Said(True, "\n".join(str(made) for made in self.branch))
        return Said(True, "")

    @property
    def messages(self) -> list[str]:
        return [call[2] for call in self.calls if call[0] == "commit"]


def said_with(given: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A command split into the `-c` settings it was handed and the rest,
    which starts with the git subcommand."""
    settings: list[str] = []
    rest = list(given)
    while len(rest) >= 2 and rest[0] == "-c":
        settings.append(rest[1])
        rest = rest[2:]
    return tuple(settings), tuple(rest)


class FakeClock:
    """Seconds, moved by the test. `Backup` reads it through the `now` it was
    handed, so a twenty-second idle window costs no time at all."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def backing(
    root: Path, run: FakeGit, clock: FakeClock, log: list[str] | None = None
) -> Backup:
    """A `Backup` over a store with automation on, which is what every policy
    test below is about. Off is its own test."""
    backup = Backup(
        root,
        run=run,
        log=(log if log is None else log.append),
        now=clock,
        idle_s=20.0,
        push_s=300.0,
    )
    backup.switch(True)
    return backup


# --- what a path is called ---------------------------------------------------


def test_a_changed_path_is_named_as_the_document_it_is() -> None:
    """The message is read by the person who drew the railroad, so it says
    what the store calls the document and not what git calls the file."""
    assert document("layouts/reversing-loops.drawing.yaml") == "reversing-loops"
    assert document("layouts/reversing-loops.roster.yaml") == "reversing-loops roster"
    assert document("layouts/reversing-loops.script.py") == "reversing-loops script"
    assert document("layouts/reversing-loops.clock.yaml") == "reversing-loops clock"
    assert document("layouts/reversing-loops.settings.yaml") == (
        "reversing-loops settings"
    )
    assert document("catalogue/re460.yaml") == "re460 model"
    assert document("catalogue/re460.jpg") == "re460 photo"
    assert document("scenarios/reversing-loops/meet.scenario.yaml") == (
        "reversing-loops/meet"
    )
    assert document("timetables/reversing-loops/evening.timetable.yaml") == (
        "reversing-loops/evening timetable"
    )
    assert document("decoders/11.yaml") == "decoder 11"


def test_a_path_the_store_does_not_know_is_passed_through() -> None:
    """Something a person put in the store themselves. Inventing a name for it
    would say less than the path does."""
    assert document("notes/wiring.txt") == "notes/wiring.txt"


def test_the_documents_of_a_status_are_sorted_and_counted_once() -> None:
    """A drawing that moved twice moved once, and a rename moved the document
    it arrived at."""
    porcelain = (
        " M layouts/reversing-loops.drawing.yaml\n"
        "?? layouts/reversing-loops.roster.yaml\n"
        " D layouts/crossover-yard.drawing.yaml\n"
        "R  layouts/old.drawing.yaml -> layouts/new.drawing.yaml\n"
    )
    assert documents(porcelain) == [
        "crossover-yard",
        "new",
        "reversing-loops",
        "reversing-loops roster",
    ]


@pytest.mark.parametrize(
    "first",
    [
        " M layouts/reversing-loops.drawing.yaml",
        "?? layouts/reversing-loops.drawing.yaml",
        "A  layouts/reversing-loops.drawing.yaml",
        "MM layouts/reversing-loops.drawing.yaml",
        "R  layouts/old.drawing.yaml -> layouts/reversing-loops.drawing.yaml",
    ],
)
def test_the_first_document_is_named_in_full_whatever_its_status(first: str) -> None:
    """`git` strips what it ran, so a first line whose status column starts
    with a space — ` M`, the commonest of them — reaches the parser one
    character shorter than git wrote it. Read both ways round, because the
    status column is what is being dropped and not a fixed three characters
    (#389)."""
    porcelain = f"{first}\n?? catalogue/re460.yaml\n"
    named = ["re460 model", "reversing-loops"]
    assert documents(porcelain) == named
    assert documents(porcelain.strip()) == named


# --- the idle timer ----------------------------------------------------------


def test_a_burst_of_saves_inside_the_window_is_one_commit(
    tmp_path: Path, clock: FakeClock
) -> None:
    """Each save pushes the deadline out, so an editing session is one commit
    covering it rather than one per keystroke's worth of work."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock)

    for _ in range(5):
        backup.saved()
        clock.now += 5.0
        backup.due()
    assert run.messages == []

    clock.now += 20.0
    backup.due()
    assert run.messages == ["backup: reversing-loops"]


def test_the_message_names_the_documents_that_moved(
    tmp_path: Path, clock: FakeClock
) -> None:
    """A timer commit with a generic message is the noise the timer exists to
    avoid, and this costs one line."""
    run = FakeGit(
        porcelain=(" M layouts/reversing-loops.drawing.yaml\n?? catalogue/re460.yaml\n")
    )
    backup = backing(tmp_path, run, clock)
    backup.saved()
    clock.now += 20.0
    backup.due()
    assert run.messages == ["backup: re460 model, reversing-loops"]


def test_a_quiet_store_produces_no_commits(tmp_path: Path, clock: FakeClock) -> None:
    """Nothing was saved and nothing moved, so an hour of ticks says
    nothing."""
    run = FakeGit(porcelain="")
    backup = backing(tmp_path, run, clock)
    for _ in range(60):
        clock.now += 60.0
        backup.due()
    assert run.messages == []


def test_a_file_moved_without_a_save_is_committed_on_the_push_period(
    tmp_path: Path, clock: FakeClock
) -> None:
    """DecoderPro writes its profile into `jmri/` and never through a route,
    so nothing arms the idle deadline. The push period commits it and the
    push takes it off the box (#713)."""
    run = FakeGit(porcelain=" M jmri/roster/e10.xml\n")
    backup = backing(tmp_path, run, clock, [])
    clock.now += 299.0
    backup.due()
    assert run.messages == []
    clock.now += 1.0
    backup.due()
    assert run.messages == ["backup: jmri/roster/e10.xml"]
    assert ("push",) in run.calls


def test_a_save_waiting_on_the_deadline_is_left_to_it(
    tmp_path: Path, clock: FakeClock
) -> None:
    """The push period passing mid-session does not cut the session in two:
    the idle deadline commits it, once (#713)."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock, [])
    clock.now += 290.0
    backup.saved()
    clock.now += 10.0
    backup.due()
    assert run.messages == []
    clock.now += 10.0
    backup.due()
    assert run.messages == ["backup: reversing-loops"]


def test_a_file_moved_without_a_save_waits_for_the_switch(
    tmp_path: Path, clock: FakeClock
) -> None:
    """With automated backup off only a press commits, whoever wrote the
    file (#713)."""
    run = FakeGit(porcelain=" M jmri/roster/e10.xml\n")
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock, push_s=300.0)
    for _ in range(10):
        clock.now += 300.0
        backup.due()
    assert run.messages == []


def test_a_save_that_moved_nothing_is_not_committed(
    tmp_path: Path, clock: FakeClock
) -> None:
    """A drawing saved as it already stood. git says nothing moved, and an
    empty commit is history nobody can read."""
    run = FakeGit(porcelain="")
    backup = backing(tmp_path, run, clock)
    backup.saved()
    clock.now += 20.0
    backup.due()
    assert run.messages == []


def test_the_timers_are_silent_until_somebody_turns_backup_on(
    tmp_path: Path, clock: FakeClock
) -> None:
    """Automated backup is optional and off until it is asked for: a store
    nobody has switched on commits nothing, whatever is saved into it."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock, idle_s=20.0)
    assert not backup.automatic
    backup.saved()
    clock.now += 100.0
    backup.due()
    backup.quit()
    assert run.messages == []


def test_the_switch_outlives_the_process(tmp_path: Path) -> None:
    """Turned on has to stay on: the switch is a document of the installation
    and is kept in the store, not in the server that happened to be up."""
    Backup(tmp_path, run=FakeGit()).switch(True)
    assert Backup(tmp_path, run=FakeGit()).automatic
    Backup(tmp_path, run=FakeGit()).switch(False)
    assert not Backup(tmp_path, run=FakeGit()).automatic


# --- quitting and pushing ----------------------------------------------------


def test_quitting_commits_what_is_outstanding_and_pushes(
    tmp_path: Path, clock: FakeClock
) -> None:
    """A person closing the lid has said everything they are going to say, so
    there is nothing left to coalesce with and no timer to wait out."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock)
    backup.saved()
    backup.quit()
    assert run.messages == ["backup: reversing-loops"]
    assert ("push",) in run.calls


def test_an_unreachable_remote_is_logged_and_nothing_else(
    tmp_path: Path, clock: FakeClock
) -> None:
    """The commit is the backup and the push is the copy off this machine, so
    a lost network leaves the backup made, the reason on the log and no
    exception for a save to trip over."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    run.pushes = Said(False, "fatal: unable to access 'origin': could not resolve host")
    log: list[str] = []
    backup = backing(tmp_path, run, clock, log)

    backup.saved()
    backup.quit()

    assert run.messages == ["backup: reversing-loops"]
    assert any("could not resolve host" in line for line in log)


def test_a_push_that_failed_is_tried_again_on_the_next_timer(
    tmp_path: Path, clock: FakeClock
) -> None:
    """The commit is still only on this disk, so the copy off it is still
    owed. Nothing waits on that, and nothing asks about it again."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    run.pushes = Said(False, "fatal: could not read from remote repository")
    backup = backing(tmp_path, run, clock, [])

    backup.saved()
    clock.now += 20.0
    backup.due()
    pushes = run.calls.count(("push",))

    run.pushes = Said(True, "")
    clock.now += 300.0
    backup.due()
    assert run.calls.count(("push",)) == pushes + 1

    clock.now += 300.0
    backup.due()
    assert run.calls.count(("push",)) == pushes + 1  # nothing left to push


def test_a_quiet_store_stays_off_the_network(tmp_path: Path, clock: FakeClock) -> None:
    """The push timer runs on its own, but there is nothing to hand over until
    something has been committed."""
    run = FakeGit(porcelain="")
    backup = backing(tmp_path, run, clock)
    for _ in range(10):
        clock.now += 300.0
        backup.due()
    assert ("push",) not in run.calls


def asked_what_waits(run: FakeGit) -> int:
    """How many times git was asked which backups the remote has not got."""
    return sum(call[:2] == ("log", "@{u}..HEAD") for call in run.calls)


def test_a_backup_waiting_from_before_a_restart_is_pushed_on_the_first_timer(
    tmp_path: Path, clock: FakeClock
) -> None:
    """This process committed nothing. git says one backup is waiting, so
    the push timer pushes it (#1544)."""
    run = FakeGit(porcelain="")
    run.uncopied = [1]
    backup = backing(tmp_path, run, clock, [])
    clock.now += 300.0
    backup.due()
    assert run.calls.count(("push",)) == 1


def test_git_is_asked_what_waits_once(tmp_path: Path, clock: FakeClock) -> None:
    """Nothing is waiting, so nothing is pushed, and later ticks do not ask
    again (#1544)."""
    run = FakeGit(porcelain="")
    backup = backing(tmp_path, run, clock)
    for _ in range(3):
        clock.now += 300.0
        backup.due()
    assert ("push",) not in run.calls
    assert asked_what_waits(run) == 1


def test_git_is_not_asked_what_waits_with_automatic_backup_off(
    tmp_path: Path, clock: FakeClock
) -> None:
    run = FakeGit(porcelain="")
    run.uncopied = [1]
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock, push_s=300.0)
    clock.now += 300.0
    backup.due()
    assert ("push",) not in run.calls
    assert asked_what_waits(run) == 0


def test_quitting_pushes_a_backup_waiting_from_before_a_restart(
    tmp_path: Path, clock: FakeClock
) -> None:
    run = FakeGit(porcelain="")
    run.uncopied = [1]
    backup = backing(tmp_path, run, clock, [])
    backup.quit()
    assert run.calls.count(("push",)) == 1


# --- a copy off this machine never waits in front of a save -------------------


class SlowGit(FakeGit):
    """A git whose push does not come back until the test lets it.

    What every other fake here cannot be: instant. The requirement #321 states
    — "a lost network must never block a save" — is about how long something
    takes, so a fake that answers at once tests the outcome and never the
    waiting, which is how the defect shipped.
    """

    def __init__(self, porcelain: str = "") -> None:
        super().__init__(porcelain=porcelain)
        self.pushing = threading.Event()
        self.release = threading.Event()

    def __call__(self, root: Path, *args: str, timeout: float | None = None) -> Said:
        if said_with(args)[1][0] == "push":
            self.pushing.set()
            self.release.wait(timeout=5.0)
        return super().__call__(root, *args, timeout=timeout)


def test_a_save_does_not_wait_for_a_copy_that_is_going_nowhere(
    tmp_path: Path, clock: FakeClock
) -> None:
    """The store's server answers one request at a time, so a save that waits
    on `git push` is every route waiting on it: the drawing does not come back
    and the panel cannot read a roster. Against a host that is unreachable
    rather than refusing, that is the operating system's connect timeout."""
    run = SlowGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock, [])

    backup.saved()
    clock.now += 20.0
    backup.due()  # commits, and the copy is not owed until the push timer
    clock.now += 300.0
    copying = threading.Thread(target=backup.due, daemon=True)
    copying.start()
    assert run.pushing.wait(timeout=5.0), "the copy never started"

    began = time.monotonic()
    backup.saved()  # the save the editor is waiting on
    waited = time.monotonic() - began

    run.release.set()
    copying.join(timeout=5.0)
    assert waited < 0.5, f"a save waited {waited:.2f}s on a copy off the machine"


def test_the_button_answers_with_the_commit_and_leaves_the_copy_to_the_timer(
    tmp_path: Path, clock: FakeClock
) -> None:
    """`Back up now` runs on the thread serving the request, so a push made
    there blocks the store's whole face for as long as the network takes. The
    commit is what was asked for and is made; the copy is the next tick's."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock)

    said = backup.back_up()

    assert said.ok
    assert run.messages == ["backup: reversing-loops"]
    assert ("push",) not in run.calls

    backup.due()  # the tick the press asked for, with no timer left to wait
    assert ("push",) in run.calls


def test_a_press_pushes_with_automatic_backup_off(
    tmp_path: Path, clock: FakeClock
) -> None:
    """The switch governs what happens unasked: the idle commit and the push
    timer. A backup somebody pressed for is pushed as well as committed, or
    it reads a day later as a network fault (#688)."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock)
    assert not backup.automatic

    assert backup.back_up().ok
    backup.due()

    assert run.messages == ["backup: reversing-loops"]
    assert ("push",) in run.calls


def test_the_timers_still_wait_for_the_switch(tmp_path: Path, clock: FakeClock) -> None:
    """What a press does with the switch off is the press's: nothing pushes
    on the timer for a store whose backup is off."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock)
    backup.saved()
    clock.now += 1000.0
    backup.due()
    assert run.messages == []
    assert ("push",) not in run.calls


def test_the_push_timer_waits_for_the_switch_with_commits_unpushed(
    tmp_path: Path, clock: FakeClock
) -> None:
    """A commit nobody pressed for — made here by hand — leaves something to
    push, and with the switch off the push period passing pushes none of it
    (#690)."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock, push_s=300.0)
    assert not backup.automatic
    assert backup.commit().ok
    clock.now += 1000.0
    backup.due()
    assert run.messages == ["backup: reversing-loops"]
    assert ("push",) not in run.calls


def test_every_push_names_the_stores_settings(tmp_path: Path, clock: FakeClock) -> None:
    """Whatever the repository's own config holds: a clone made by hand
    carries neither the key nor the upstream setting, and pushed under the
    machine's key into a missing upstream for five weeks (#688)."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock)
    backup.saved()
    backup.quit()
    assert run.settings == [("push.autoSetupRemote=true",)]


@keygen
def test_a_store_with_a_key_pushes_under_it(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    run = FakeGit()
    backup = Backup(tmp_path / "tc49", run=run, keys=keys)
    assert backup.push().ok
    assert run.settings == [
        (
            "push.autoSetupRemote=true",
            f"core.sshCommand=ssh -i {keys / KEY} -o IdentitiesOnly=yes",
        )
    ]


def test_a_branch_with_no_upstream_is_waiting_in_full(tmp_path: Path) -> None:
    """A remote and no upstream is a branch never pushed. Read as nothing
    waiting, a push that never once worked showed nothing (#688)."""
    day = 24 * 60 * 60
    run = FakeGit()
    run.upstream = False
    run.branch = [10 * day - 60, 10 * day - 2 * day]
    backup = Backup(tmp_path, run=run, log=lambda _: None, wall=lambda: 10 * day)

    copy = backup.copy()

    assert copy["waiting"] == 2
    assert copy["since"] == 2 * day
    assert copy["stale"]


def test_a_copy_is_given_a_deadline(tmp_path: Path, clock: FakeClock) -> None:
    """A remote that refuses answers at once; one that is simply unreachable
    does not answer at all, and git waits on the connect timeout. A session
    being stopped has to be able to stop."""
    run = FakeGit(porcelain=" M layouts/reversing-loops.drawing.yaml\n")
    backup = backing(tmp_path, run, clock)
    backup.saved()
    backup.quit()
    assert run.deadline == PUSH_TIMEOUT_S


def test_a_command_that_gives_no_answer_reads_as_a_refusal(tmp_path: Path) -> None:
    """The real driver, and the only branch of it a fake cannot stand in for:
    what a killed command says. It is a refusal like any other, in words
    saying what was waited on."""
    said = git(tmp_path, "status", timeout=0)
    assert not said.ok
    assert "no answer" in said.words


def test_a_copy_that_has_been_failing_for_a_day_says_so(
    tmp_path: Path, clock: FakeClock
) -> None:
    """Each failed copy on its own is not worth interrupting anybody for. A
    remote unreachable for a day is a remote that moved, and the person who
    turned backup on believes they have a copy off this machine and does not.

    Asked of git rather than remembered, so a restart does not forget it.
    """
    day = 24 * 60 * 60
    run = FakeGit(porcelain="")
    backup = Backup(
        tmp_path, run=run, log=lambda _: None, now=clock, wall=lambda: 10 * day
    )

    run.uncopied = []
    assert backup.copy() == {
        "waiting": 0,
        "since": None,
        "stale": False,
        "ok": None,
        "said": "",
        "refused": False,
    }

    run.uncopied = [10 * day - 3600, 10 * day - 60]
    an_hour = backup.copy()
    assert an_hour["waiting"] == 2
    assert an_hour["since"] == 3600
    assert not an_hour["stale"]

    run.uncopied = [10 * day - 2 * day]
    assert backup.copy()["stale"]


def test_a_push_the_remote_refused_is_said_to_be_refused(tmp_path: Path) -> None:
    """A remote that refuses will refuse again, so the band says so without
    the day's wait (#1545)."""
    run = FakeGit()
    run.pushes = Said(False, "ERROR: Repository not found.\nfatal: Could not read")
    backup = Backup(tmp_path, run=run, log=lambda _: None)
    backup.push()
    assert backup.copy()["refused"]


@pytest.mark.parametrize(
    "answer",
    [
        "Warning: ...\nssh: connect to host github.com port 22: Network is unreachable",
        "timeout",
        "",
    ],
)
def test_a_push_that_got_no_answer_or_worked_is_not_refused(
    tmp_path: Path, answer: str
) -> None:
    run = FakeGit()
    if answer == "timeout":
        run.pushes = git(tmp_path, "push", timeout=0)
        assert not run.pushes.ok
    elif answer:
        run.pushes = Said(False, answer)
    backup = Backup(tmp_path, run=run, log=lambda _: None)
    assert not backup.copy()["refused"]
    backup.push()
    assert not backup.copy()["refused"]


# --- a store that is not a repository ----------------------------------------


def test_a_store_that_is_not_a_repository_needs_nothing_said(
    tmp_path: Path,
) -> None:
    """A normal state and not a fault: the store works, and the tab draws the
    setup steps itself, so `needs` has nothing to add (#1237). Nothing here
    runs `git init` (ADR-0053)."""
    backup = Backup(tmp_path, run=FakeGit(toplevel=""))
    assert not backup.repository()
    assert backup.needs() == []
    for refused in (backup.commit(), backup.restore(), backup.push()):
        assert refused == Said(False, "backup has not been configured")


@keygen
def test_a_store_with_a_key_that_is_not_a_repository_needs_nothing_said(
    tmp_path: Path,
) -> None:
    """The key the tab shows under its steps adds nothing to `needs` either
    (#1237)."""
    backup = Backup(tmp_path / "tc49", run=FakeGit(toplevel=""), keys=tmp_path / "keys")
    assert backup.key() is not None
    assert backup.needs() == []


def test_git_refusing_for_another_reason_is_what_backup_needs(
    tmp_path: Path,
) -> None:
    """Only git's "not a git repository" is the ordinary state; any other
    refusal of `rev-parse` is passed on in git's words (#1237)."""

    class Refusing:
        def __call__(
            self, root: Path, *args: str, timeout: float | None = None
        ) -> Said:
            return Said(False, "git: command not found")

    assert Backup(tmp_path, run=Refusing()).needs() == ["git: command not found"]


def test_a_store_inside_a_larger_repository_is_not_one(tmp_path: Path) -> None:
    """A checkout's `bench/` is what a developer runs a session on, and
    committing there would land the store's backups in the control repository
    beside code, under whatever branch was out."""
    backup = Backup(tmp_path / "bench", run=FakeGit(toplevel=str(tmp_path)))
    assert not backup.repository()
    # Not `git init` here, which is the answer to the other way of having no
    # repository: this one is in one, and it is the checkout.
    assert "is inside the git repository at" in backup.needs()[0]
    assert str(tmp_path) in backup.needs()[0]


def test_a_repository_with_no_remote_says_the_backup_stays_here(
    tmp_path: Path,
) -> None:
    """It backs up, and what it has not got is the copy off this machine."""

    class NoRemote(FakeGit):
        def __call__(
            self, root: Path, *args: str, timeout: float | None = None
        ) -> Said:
            if args[0] == "remote":
                return Said(True, "")
            return super().__call__(root, *args)

    backup = Backup(tmp_path, run=NoRemote())
    assert backup.repository()
    assert "no remote" in backup.needs()[0]


# --- a backup that cannot be made (#1548) ------------------------------------

REFUSED_COMMIT = Said(
    False, "fatal: unable to write new index file\nhint: is the disk full?"
)


def test_a_backup_the_timer_could_not_make_is_what_backup_needs(
    tmp_path: Path, clock: FakeClock
) -> None:
    run = FakeGit(porcelain=" M jmri/roster/e10.xml\n")
    run.refusing = REFUSED_COMMIT
    backup = backing(tmp_path, run, clock, [])
    clock.now += 300.0
    backup.due()
    assert backup.status()["needs"] == [
        "the last backup could not be made: fatal: unable to write new index file"
    ]


def test_a_backup_with_nothing_to_make_clears_the_failure(tmp_path: Path) -> None:
    run = FakeGit(porcelain=" M jmri/roster/e10.xml\n")
    run.refusing = REFUSED_COMMIT
    backup = Backup(tmp_path, run=run, log=lambda _: None)
    assert not backup.commit().ok
    assert backup.needs() != []
    run.porcelain = ""
    assert backup.commit() == Said(True, "nothing has moved since the last backup")
    assert backup.needs() == []


def test_a_store_that_is_no_repository_says_no_backup_failed(tmp_path: Path) -> None:
    backup = Backup(tmp_path, run=FakeGit(toplevel=""))
    assert not backup.commit().ok
    assert backup.needs() == []


# --- against a real repository -----------------------------------------------


def run_git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return done.stdout


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A store that is a git repository, with an identity of its own so that
    nothing about the machine running the suite decides whether a commit can
    be made."""
    root = tmp_path / "tc49"
    (root / "layouts").mkdir(parents=True)
    run_git(tmp_path, "init", "-q", "-b", "main", str(root))
    run_git(root, "config", "user.email", "suite@example.invalid")
    run_git(root, "config", "user.name", "The Suite")
    run_git(root, "config", "commit.gpgsign", "false")
    return root


def drawn(root: Path, name: str, text: str) -> None:
    (root / "layouts" / f"{name}.drawing.yaml").write_text(text)


def test_it_commits_what_a_person_drew(repository: Path) -> None:
    """The whole of the app's dealings with git: everything under the store,
    named as documents, in one commit."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None)
    backup.switch(True)

    assert backup.outstanding() == ["backup.yaml", "reversing-loops"]
    assert backup.commit().ok
    assert backup.outstanding() == []
    assert "backup: backup.yaml, reversing-loops" in run_git(
        repository, "log", "--format=%s"
    )


def test_a_file_left_by_a_write_is_neither_named_nor_committed(
    repository: Path,
) -> None:
    """A store write goes through `.<name>.<random>.tmp` beside the document
    (#1223). One that is there while a backup runs, or that a crash left
    behind, is not a document: it is not offered as moved and not committed."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    for left in (
        repository / "layouts" / ".reversing-loops.drawing.yaml.abc123.tmp",
        repository / ".installation.yaml.def456.tmp",
    ):
        left.write_text("drawing: rever")
    backup = Backup(repository, log=lambda _: None)

    assert backup.outstanding() == ["reversing-loops"]
    assert backup.commit().ok
    assert run_git(repository, "ls-files") == "layouts/reversing-loops.drawing.yaml\n"
    assert backup.outstanding() == []


def test_occupancy_services_frames_are_neither_named_nor_committed(
    repository: Path,
) -> None:
    """occupancy-service keeps its archives in the store's `occupancy/` and
    saves a frame per scored row in `occupancy/frames/` (#1476). The archives
    are backed up; the frames are not."""
    archive = repository / "occupancy" / "layout.r49" / "manifest.json"
    frame = repository / "occupancy" / "frames" / "20261202T201405.123456Z.jpg"
    for path in (archive, frame):
        path.parent.mkdir(parents=True)
        path.write_text("{}")
    backup = Backup(repository, log=lambda _: None)

    assert backup.outstanding() == ["occupancy/layout.r49/manifest.json"]
    assert backup.commit().ok
    assert run_git(repository, "ls-files") == "occupancy/layout.r49/manifest.json\n"
    assert backup.outstanding() == []


def test_an_archives_images_are_neither_named_nor_committed(
    repository: Path,
) -> None:
    """An occupancy archive keeps its training images and their label files
    under `images/` (#1690). The rest of the archive is backed up; the images
    are not."""
    archive = repository / "occupancy" / "layout.r49"
    kept = ["manifest.json", "ref.jpg", "ref.jpg.json", "sensors.json"]
    for name in [*kept, "images/a.jpg", "images/a.jpg.json"]:
        (archive / name).parent.mkdir(parents=True, exist_ok=True)
        (archive / name).write_text("{}")
    backup = Backup(repository, log=lambda _: None)
    expected = [f"occupancy/layout.r49/{name}" for name in kept]

    assert backup.outstanding() == expected
    assert backup.commit().ok
    assert run_git(repository, "ls-files").splitlines() == expected
    assert backup.outstanding() == []


def test_a_modified_document_is_named_in_full(repository: Path) -> None:
    """The whole path from git to the list a person reads before pressing the
    button: a tracked document that has been edited is ` M` in git's words,
    and the leading space of that status does not survive `git` (#389)."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None)
    assert backup.commit().ok
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")

    assert backup.outstanding() == ["reversing-loops"]


def test_a_script_is_backed_up_and_restored_with_the_rest(repository: Path) -> None:
    """A railroad's translator script is a document of the store like its
    drawing: it goes into the same commit, is named for its railroad in the
    message a person reads, and comes back with everything else (#586). The
    backup has nothing of its own to do about it — which is the whole of what
    is being claimed here."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    script = repository / "layouts" / "reversing-loops.script.py"
    script.write_text("SPEED_STEPS = 128\n")
    backup = Backup(repository, log=lambda _: None)

    assert backup.outstanding() == ["reversing-loops", "reversing-loops script"]
    assert backup.commit().ok
    assert "backup: reversing-loops, reversing-loops script" in run_git(
        repository, "log", "--format=%s"
    )
    yesterday = backup.backups()[0]["commit"]

    script.write_text("SPEED_STEPS = 28\n")
    assert backup.commit().ok
    assert backup.restore(yesterday).ok
    assert script.read_text() == "SPEED_STEPS = 128\n"


def test_the_backups_are_offered_newest_first(repository: Path) -> None:
    """What a person picks from to restore: the message names what moved, so
    the list reads as the editing sessions it records."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    drawn(repository, "crossover-yard", "drawing: crossover-yard\n")
    backup.commit()

    made = backup.backups()
    assert [one["said"] for one in made] == [
        "backup: crossover-yard",
        "backup: reversing-loops",
    ]
    assert all(one["commit"] and one["when"] for one in made)


def test_a_restore_over_a_dirty_tree_is_refused_in_words(repository: Path) -> None:
    """The documents that have not been backed up are exactly the ones git
    could not give back, so the refusal names them and stops."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None)
    backup.commit()
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")

    said = backup.restore()
    assert not said.ok
    assert "reversing-loops" in said.words
    assert "back the store up first" in said.words


def test_a_restore_over_a_clean_tree_brings_the_documents_back(
    repository: Path,
) -> None:
    """The editing session a person wants undone was itself backed up, which
    is why restoring names an earlier backup rather than the last one."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None)
    backup.commit()
    yesterday = backup.backups()[0]["commit"]

    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")
    backup.commit()

    said = backup.restore(yesterday)
    assert said.ok, said.words
    assert "reversing-loops" in said.words
    path = repository / "layouts" / "reversing-loops.drawing.yaml"
    assert path.read_text() == "drawing: reversing-loops\n"


def test_a_restore_puts_the_store_back_as_that_backup_held_it(
    repository: Path,
) -> None:
    """A railroad drawn after that backup goes with the rest, and nothing is
    lost by it: the later backup is still in the history and restoring it is
    the same one press."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    yesterday = backup.backups()[0]["commit"]
    drawn(repository, "crossover-yard", "drawing: crossover-yard\n")
    backup.commit()
    today = backup.backups()[0]["commit"]
    yard = repository / "layouts" / "crossover-yard.drawing.yaml"

    assert backup.restore(yesterday).ok
    assert not yard.exists()

    assert backup.commit().ok  # the restore, backed up like any other change
    assert backup.restore(today).ok
    assert yard.exists()


def test_a_restore_is_backed_up_and_keeps_the_switch(repository: Path) -> None:
    """A restore is a complete act: committed at once under a message naming
    the backup it came from, so a power cut does not lose it and a second
    restore is not refused over the first; with backup switched as it was
    before, so undoing a drawing mistake never stops backups; and with a
    push asked for (#688)."""
    backup = Backup(repository, log=lambda _: None)
    backup.switch(False)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    yesterday = backup.backups()[0]["commit"]
    backup.switch(True)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")
    backup.commit()
    today = backup.backups()[0]["commit"]

    said = backup.restore(yesterday)

    assert said.ok, said.words
    assert backup.automatic
    assert backup.outstanding() == []
    last = backup.backups()[0]["said"]
    assert last.startswith(f"restore {yesterday} of ")
    assert last.endswith(": reversing-loops")
    assert backup.restore(today).ok  # a wrong pick costs one more press
    assert (
        "symbols"
        in (repository / "layouts" / "reversing-loops.drawing.yaml").read_text()
    )


def test_a_restore_to_a_backup_without_the_switch_leaves_it_on(
    repository: Path,
) -> None:
    """A backup made before backup was ever switched holds no `backup.yaml`;
    restoring it does not delete the one the store has since (#695)."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    first = backup.backups()[0]["commit"]
    assert "backup.yaml" not in run_git(repository, "ls-tree", "--name-only", first)
    backup.switch(True)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")
    backup.commit()

    assert backup.restore(first).ok
    assert backup.automatic
    assert (repository / SWITCH).exists()
    assert backup.outstanding() == []


def loaded(root: Path, railroad: str) -> None:
    AssetStore(root).put_loaded(railroad)


def test_the_loaded_railroad_is_backed_up_as_a_document(repository: Path) -> None:
    """Named for what it is in the list a person reads (ADR-0072)."""
    loaded(repository, "reversing-loops")
    backup = Backup(repository, log=lambda _: None)

    assert backup.outstanding() == ["loaded railroad"]
    assert backup.commit().ok
    assert "backup: loaded railroad" in run_git(repository, "log", "--format=%s")


def test_a_restore_leaves_the_loaded_railroad_as_it_is(repository: Path) -> None:
    """The record says what the railroad is running, which a restore of the
    documents does not change — whatever the picked backup holds, or whether
    it holds one at all."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    bare = backup.backups()[0]["commit"]
    loaded(repository, "reversing-loops")
    backup.commit()
    held = backup.backups()[0]["commit"]
    drawn(repository, "crossover-yard", "drawing: crossover-yard\n")
    loaded(repository, "crossover-yard")
    backup.commit()

    assert backup.restore(held).ok
    assert AssetStore(repository).loaded() == "crossover-yard"
    assert backup.restore(bare).ok
    assert AssetStore(repository).loaded() == "crossover-yard"
    assert backup.outstanding() == []


def test_a_load_since_the_last_backup_does_not_refuse_a_restore(
    repository: Path,
) -> None:
    """Loading a railroad is not editing one: the record is not restored, so
    there is nothing a restore would write over (ADR-0072). The load stays
    outstanding, to be backed up as any change is."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    loaded(repository, "reversing-loops")
    backup.commit()
    yesterday = backup.backups()[0]["commit"]
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")
    backup.commit()
    loaded(repository, "crossover-yard")

    said = backup.restore(yesterday)

    assert said.ok, said.words
    assert "loaded railroad" not in said.words
    assert AssetStore(repository).loaded() == "crossover-yard"
    assert backup.outstanding() == ["loaded railroad"]


def test_a_restore_over_a_changed_document_is_refused_without_the_load(
    repository: Path,
) -> None:
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")
    loaded(repository, "reversing-loops")

    said = backup.restore()

    assert not said.ok
    assert "reversing-loops" in said.words
    assert "loaded railroad" not in said.words


def test_restoring_the_backup_the_store_holds_commits_nothing(
    repository: Path,
) -> None:
    """Nothing moved, so there is nothing to back up (#695)."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    held = backup.backups()[0]["commit"]

    said = backup.restore(held)

    assert said.ok, said.words
    assert [one["commit"] for one in backup.backups()] == [held]


def test_a_restore_asks_for_a_push(tmp_path: Path, clock: FakeClock) -> None:
    """Whatever the switch says: it is a press, and the backup it makes
    leaves the box on the next tick (#688)."""

    class Restoring(FakeGit):
        def __call__(
            self, root: Path, *args: str, timeout: float | None = None
        ) -> Said:
            if args[0] == "restore":
                self.porcelain = " M layouts/reversing-loops.drawing.yaml"
            return super().__call__(root, *args, timeout=timeout)

    run = Restoring()
    backup = Backup(tmp_path, run=run, log=lambda _: None, now=clock)
    assert backup.restore("a1b2c3d").ok
    assert [message.split(":")[1] for message in run.messages] == [" reversing-loops"]
    backup.due()
    assert ("push",) in run.calls


def test_each_backup_names_the_railroads_it_holds(repository: Path) -> None:
    """What the UI checks a restore against: a backup lacking the railroad
    that is loaded would leave the apps running one the store no longer
    has (#688, #697). A roster beside a drawing is no railroad of its own."""
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "a", "drawing: a\n")
    drawn(repository, "b", "drawing: b\n")
    (repository / "layouts" / "a.roster.yaml").write_text("trains: {}\n")
    backup.commit()
    drawn(repository, "c", "drawing: c\n")
    backup.commit()

    assert [one["railroads"] for one in backup.backups()] == [
        ["a", "b", "c"],
        ["a", "b"],
    ]


def test_a_store_says_which_repository_it_is_inside(tmp_path: Path) -> None:
    """`bench/` in a checkout: the repository it is inside is said, so that
    the UI says nothing about backing up a store not meant to be (#688)."""
    run_git(tmp_path, "init", "-q", "-b", "main", str(tmp_path / "checkout"))
    bench = tmp_path / "checkout" / "bench"
    bench.mkdir()
    assert Backup(bench).status()["inside"] == str((tmp_path / "checkout").resolve())


def test_a_store_that_is_its_own_repository_is_inside_none(repository: Path) -> None:
    assert Backup(repository).status()["inside"] is None


def test_a_store_in_no_repository_is_inside_none(tmp_path: Path) -> None:
    """A fresh installation: nothing around it, and the UI reads that as no
    backup set up rather than as a checkout's `bench/` (#691)."""
    assert Backup(tmp_path, run=FakeGit(toplevel="")).status()["inside"] is None


def test_a_restore_to_a_backup_that_is_not_there_reads_gits_own_words(
    repository: Path,
) -> None:
    """The app surfaces what git said and adds nothing: it is git that knows
    what a commit-ish is."""
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None)
    backup.commit()

    said = backup.restore("nosuchcommit")
    assert not said.ok
    assert "nosuchcommit" in said.words


def test_it_pushes_to_a_remote_and_says_when_it_cannot(
    repository: Path, tmp_path: Path
) -> None:
    """A bare repository beside the store is a remote in every way that
    matters here, and no network is touched. The unreachable one is a path
    that is not there, which is what a laptop off the wifi looks like to
    `git push`, minus the wait."""
    remote = tmp_path / "remote.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    run_git(repository, "remote", "add", "origin", str(remote))

    log: list[str] = []
    backup = Backup(repository, log=log.append)
    backup.switch(True)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    # By hand, because the app never makes a branch or a remote of its own
    # (ADR-0053): what it does from here is `git push` and whatever git makes
    # of the branch that is out.
    run_git(repository, "push", "-q", "--set-upstream", "origin", "main")

    drawn(repository, "crossover-yard", "drawing: crossover-yard\n")
    backup.saved()
    backup.quit()
    assert "backup: crossover-yard" in run_git(remote, "log", "--format=%s")

    run_git(repository, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    drawn(repository, "facing-pair", "drawing: facing-pair\n")
    backup.saved()
    backup.quit()

    assert "backup: facing-pair" in run_git(repository, "log", "--format=%s")
    assert any("gone.git" in line for line in log)


def test_a_clone_made_by_hand_pushes_and_gets_an_upstream(
    repository: Path, tmp_path: Path
) -> None:
    """A store cloned by hand onto a box with no upstream branch: the first
    push sets one rather than failing with "no upstream branch", and until
    it does every backup on the branch counts as waiting (#688)."""
    remote = tmp_path / "remote.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    run_git(repository, "remote", "add", "origin", str(remote))
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    assert backup.commit().ok
    assert backup.copy()["waiting"] == 1

    said = backup.push()

    assert said.ok, said.words
    assert "backup: reversing-loops" in run_git(remote, "log", "--format=%s")
    assert backup.copy()["waiting"] == 0


def test_a_store_cloned_from_an_empty_repository_pushes_its_first_backup(
    tmp_path: Path,
) -> None:
    """A layout server's own case: `git clone` of a repository made empty in a web
    form, with none of the settings adoption writes. The clone has a remote
    and no branch on it, and the store's first push is what makes one (#689)."""
    remote = tmp_path / "remote.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    root = tmp_path / "tc49"
    run_git(tmp_path, "clone", "-q", str(remote), str(root))
    run_git(root, "config", "user.email", "suite@example.invalid")
    run_git(root, "config", "user.name", "The Suite")
    run_git(root, "config", "commit.gpgsign", "false")
    assert "sshCommand" not in run_git(root, "config", "--list", "--local")
    (root / "layouts").mkdir()
    drawn(root, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(root, log=lambda _: None)
    assert backup.commit().ok

    said = backup.push()

    assert said.ok, said.words
    assert "backup: reversing-loops" in run_git(remote, "log", "--format=%s")


def test_the_watch_lets_the_timers_fire(repository: Path) -> None:
    """The thread decides nothing; what is asserted is that it ticks at all,
    and that stopping it stops the ticking."""
    ticked = threading.Event()

    class Counted(Backup):
        def due(self) -> None:
            self.ticks += 1
            ticked.set()

        ticks = 0

    backup = Counted(repository, log=lambda _: None)
    watch = Watch(backup, period=0.01)
    watch.start()
    assert ticked.wait(5.0)
    watch.stop()
    stopped = backup.ticks
    time.sleep(0.05)
    assert backup.ticks == stopped


@pytest.mark.parametrize("lock", [".git/index.lock", ".git/refs/heads/main.lock"])
def test_a_lock_a_stopped_git_left_is_removed_and_the_backup_is_made(
    repository: Path, lock: str
) -> None:
    """A git that is killed during a commit leaves its lock file, and git
    refuses every commit after it until the file is gone (#1543)."""
    log: list[str] = []
    backup = Backup(repository, log=log.append)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    assert backup.commit().ok
    left = repository / lock
    left.touch()
    drawn(repository, "crossover-yard", "drawing: crossover-yard\n")

    refused = backup.commit()
    assert not refused.ok
    assert left.name in refused.words

    backup.unlock()

    assert log == [f"backup: removed {lock}, left by a git that was stopped"]
    assert backup.commit().ok
    assert "crossover-yard" in run_git(repository, "log", "-1", "--format=%s")
    assert not left.exists()


def test_starting_the_watch_removes_a_lock_a_stopped_git_left(
    repository: Path,
) -> None:
    left = repository / ".git" / "index.lock"
    left.touch()
    watch = Watch(Backup(repository, log=lambda _: None), period=0.01)
    watch.start()
    watch.stop()
    assert not left.exists()


def test_a_store_that_is_no_repository_has_nothing_removed(tmp_path: Path) -> None:
    left = tmp_path / ".git" / "index.lock"
    left.parent.mkdir()
    left.touch()
    log: list[str] = []
    Backup(tmp_path, log=log.append).unlock()
    assert left.exists()
    assert log == []


def test_a_document_named_like_a_lock_is_kept(repository: Path) -> None:
    notes = repository / "layouts" / "notes.lock"
    notes.write_text("notes\n")
    log: list[str] = []
    Backup(repository, log=log.append).unlock()
    assert notes.exists()
    assert log == []


# --- a file too large to back up (#1545) -------------------------------------

LARGEST = 100
SMALL = "small\n"
LARGE = "x" * (LARGEST + 1)


def placed(root: Path, path: str, text: str) -> Path:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    return file


def test_a_file_over_the_size_is_left_out_and_named(repository: Path) -> None:
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    placed(repository, "trainlog/samples.jsonl", LARGE)
    backup = Backup(repository, log=lambda _: None, largest=LARGEST)

    assert backup.outstanding() == ["reversing-loops"]
    assert backup.commit().ok
    assert run_git(repository, "ls-files") == "layouts/reversing-loops.drawing.yaml\n"
    assert backup.oversize() == ["trainlog/samples.jsonl"]
    assert backup.status()["oversize"] == ["trainlog/samples.jsonl"]


def test_a_file_over_the_size_alone_makes_no_backup(repository: Path) -> None:
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None, largest=LARGEST)
    assert backup.commit().ok
    made = run_git(repository, "log", "--format=%h")

    placed(repository, "trainlog/samples.jsonl", LARGE)

    assert backup.commit() == Said(True, "nothing has moved since the last backup")
    assert run_git(repository, "log", "--format=%h") == made


def test_a_file_that_grows_past_the_size_keeps_its_last_small_backup(
    repository: Path,
) -> None:
    """The file on disk is not touched, a restore is not refused over it and
    does not write over it, and once it is small again it is backed up."""
    log = placed(repository, "trainlog/samples.jsonl", SMALL)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup = Backup(repository, log=lambda _: None, largest=LARGEST)
    assert backup.commit().ok
    first = backup.backups()[0]["commit"]

    log.write_text(LARGE)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\nsymbols: {}\n")
    assert backup.commit().ok
    assert run_git(repository, "show", "HEAD:trainlog/samples.jsonl") == SMALL
    assert log.read_text() == LARGE

    said = backup.restore(first)
    assert said.ok, said.words
    assert "reversing-loops" in said.words
    assert log.read_text() == LARGE

    log.write_text("smaller\n")
    assert backup.commit().ok
    assert run_git(repository, "show", "HEAD:trainlog/samples.jsonl") == "smaller\n"


def test_a_path_with_pathspec_characters_is_left_out_as_it_is_named(
    repository: Path,
) -> None:
    placed(repository, "logs/a [1].log", LARGE)
    placed(repository, "logs/a 1.log", SMALL)
    backup = Backup(repository, log=lambda _: None, largest=LARGEST)
    assert backup.oversize() == ["logs/a [1].log"]
    assert backup.commit().ok
    assert run_git(repository, "ls-files") == "logs/a 1.log\n"


def test_a_file_under_git_and_a_link_are_not_named_too_large(
    repository: Path, tmp_path: Path
) -> None:
    placed(repository, ".git/big", LARGE)
    outside = placed(tmp_path, "big", LARGE)
    (repository / "big.log").symlink_to(outside)
    assert Backup(repository, log=lambda _: None, largest=LARGEST).oversize() == []


def test_a_backup_git_could_not_make_is_said_until_one_is_made(
    repository: Path, tmp_path: Path
) -> None:
    """A full disk, a repository with no author identity and a `.git` the
    store cannot write all stop every backup in git's words (#1548)."""
    run_git(repository, "remote", "add", "origin", str(tmp_path / "remote.git"))
    backup = Backup(repository, log=lambda _: None)
    assert backup.needs() == []
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    objects = repository / ".git" / "objects"
    objects.chmod(0o555)
    try:
        if os.access(objects, os.W_OK):
            pytest.skip("this user writes a read-only directory")
        refused = backup.commit()
    finally:
        objects.chmod(0o755)
    assert not refused.ok
    assert backup.needs() == [
        f"the last backup could not be made: {error_line(refused.words)}"
    ]

    assert backup.commit().ok
    assert backup.needs() == []


def test_a_machine_with_no_git_says_that_rather_than_run_git_init(
    tmp_path: Path,
) -> None:
    """A container built without git is the case this is really about: the
    words are git's own, so what a person is sent to is installing it rather
    than a command they have not got."""

    class NoGit:
        def __call__(
            self, root: Path, *args: str, timeout: float | None = None
        ) -> Said:
            return Said(False, "[Errno 2] No such file or directory: 'git'")

    backup = Backup(tmp_path, run=NoGit())
    assert not backup.repository()
    assert "No such file or directory: 'git'" in backup.needs()[0]


# --- adopting a repository the person made (#355) -----------------------------


@keygen
def test_a_store_makes_a_key_of_its_own_on_first_ask(tmp_path: Path) -> None:
    """The public half is what the dialog shows and the person pastes into the
    repository's deploy keys; it is made the first time it is asked for and is
    the same key every time after. The private half stays beside it, outside
    the store, where no commit can reach it."""
    keys = tmp_path / "keys"
    backup = Backup(tmp_path / "tc49", run=FakeGit(toplevel=""), keys=keys)
    shown = backup.key()
    assert shown is not None and shown.startswith("ssh-ed25519 ")
    assert backup.key() == shown
    assert (keys / "id_ed25519").exists()
    assert backup.status()["key"] == shown


def test_a_store_given_nowhere_to_keep_a_key_has_none(tmp_path: Path) -> None:
    """A workstation: git pushes with whatever the person's ssh already has."""
    assert Backup(tmp_path, run=FakeGit(toplevel="")).key() is None


@keygen
def test_no_key_is_made_for_a_store_inside_another_repository(
    tmp_path: Path,
) -> None:
    """`bench/` is nobody's to adopt into, so there is nothing for a key to
    push."""
    backup = Backup(
        tmp_path / "bench", run=FakeGit(toplevel=str(tmp_path)), keys=tmp_path / "k"
    )
    assert backup.key() is None
    assert not (tmp_path / "k").exists()


def unreadable(path: Path) -> bool:
    """Take every mode bit off `path` and say whether that hid it from this
    process. Root reads a file with no bits at all, and a suite run as root
    would otherwise assert the opposite of what it means."""
    path.chmod(0o000)
    try:
        path.read_bytes()
    except OSError:
        return True
    return False


@keygen
def test_a_key_the_store_cannot_read_is_not_a_working_key(tmp_path: Path) -> None:
    """The fault a box carries across #387: the `keys` volume was made before
    the store ran as the person, so it and the key in it are root's, and the
    store — uid 1000 — sees a public half it can read beside a private half it
    cannot. The public half is what the dialog used to show, so the dialog
    said the key was fine while every push under it was refused by the far end
    (#443). It is no key at all here, and what backup needs says why."""
    keys = tmp_path / "keys"
    run = FakeGit()
    backup = Backup(tmp_path / "tc49", run=run, keys=keys)
    assert backup.key() is not None  # made on first ask, both halves ours
    if not unreadable(keys / KEY):
        pytest.skip("this process reads a file with no mode bits of its own")

    assert backup.key() is None
    assert backup.status()["key"] is None
    said = backup.push()
    assert not said.ok
    assert str(keys / KEY) in said.words
    assert "push" not in [call[0] for call in run.calls]
    assert [need for need in backup.needs() if str(keys / KEY) in need]
    # The one place a copy that keeps failing is said out loud (#321).
    assert backup.copy()["ok"] is False


@keygen
def test_a_key_whose_private_half_is_gone_is_not_a_working_key(
    tmp_path: Path,
) -> None:
    """The same defect with the file removed rather than made unreadable: the
    store reports on a credential it can use, not on a file it can see."""
    keys = tmp_path / "keys"
    run = FakeGit()
    backup = Backup(tmp_path / "tc49", run=run, keys=keys)
    assert backup.key() is not None
    (keys / KEY).unlink()

    assert backup.key() is None
    assert not backup.push().ok
    assert "push" not in [call[0] for call in run.calls]


@keygen
def test_a_repository_is_not_adopted_under_a_key_that_cannot_be_used(
    tmp_path: Path,
) -> None:
    """`adopt` clones over ssh under the same key, so it is refused in the
    same words rather than reaching the network to be told `Permission
    denied` — or quietly cloning under whatever else the machine has."""
    keys = tmp_path / "keys"
    run = FakeGit(toplevel="")
    backup = Backup(tmp_path / "tc49", run=run, keys=keys)
    assert backup.key() is not None
    (keys / KEY).unlink()

    said = backup.adopt("git@github.com:somebody/railroad.git")
    assert not said.ok
    assert str(keys / KEY) in said.words
    assert "clone" not in [call[0] for call in run.calls]


@keygen
def test_a_key_the_store_can_read_is_pushed_with_as_it_always_was(
    tmp_path: Path,
) -> None:
    """The ordinary case, unchanged: a key made unasked the first time it is
    asked for, the same key every time after, the public half shown, nothing
    missing, and the push attempted."""
    keys = tmp_path / "keys"
    run = FakeGit()
    backup = Backup(tmp_path / "tc49", run=run, keys=keys)

    shown = backup.key()
    assert shown is not None and shown.startswith("ssh-ed25519 ")
    assert backup.key() == shown
    assert backup.status()["key"] == shown
    assert backup.needs() == []
    assert backup.push().ok
    assert ("push",) in run.calls


def empty_remote(tmp_path: Path) -> str:
    """What github.com hands over once the form is submitted: a bare, empty
    repository, here on disk so nothing reaches the network."""
    bare = tmp_path / "somebody-railroad.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    return str(bare)


def test_a_store_adopts_an_empty_repository_and_keeps_its_documents(
    tmp_path: Path,
) -> None:
    """The ordinary case: the store has been drawn in for weeks before anybody
    thinks about backup. `git clone` refuses a directory with anything in it,
    so the clone's `.git` is moved in under the documents, which then read as
    outstanding and become the first backup — and the first push lands
    without a branch ever being named here."""
    root = tmp_path / "tc49"
    (root / "layouts").mkdir(parents=True)
    drawn(root, "reversing-loops", "drawing: reversing-loops\n")
    remote = empty_remote(tmp_path)
    backup = Backup(root, log=lambda _: None)
    assert not backup.repository()

    said = backup.adopt(remote)

    assert said.ok, said.words
    assert backup.repository()
    assert backup.remote() == remote
    assert backup.needs() == []
    assert backup.outstanding() == ["reversing-loops"]
    assert (root / "layouts" / "reversing-loops.drawing.yaml").exists()
    assert [p.name for p in root.iterdir() if p.name.startswith(".adopting")] == []

    run_git(root, "config", "user.email", "suite@example.invalid")
    run_git(root, "config", "user.name", "The Suite")
    run_git(root, "config", "commit.gpgsign", "false")
    assert backup.commit().ok
    assert backup.push().ok, backup.push().words
    assert "backup: reversing-loops" in run_git(Path(remote), "log", "--format=%s")


def identified(root: Path) -> None:
    """An identity for commits made in `root`, so that nothing about the
    machine running the suite decides whether one can be made."""
    run_git(root, "config", "user.email", "suite@example.invalid")
    run_git(root, "config", "user.name", "The Suite")
    run_git(root, "config", "commit.gpgsign", "false")


def held(tmp_path: Path) -> str:
    """A repository holding an old box's backups: a drawing, and the switch
    that box had on. Made by pushing from a store of its own, as the old box
    did."""
    bare = tmp_path / "old-box.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    old = tmp_path / "old-box"
    (old / "layouts").mkdir(parents=True)
    run_git(tmp_path, "init", "-q", "-b", "main", str(old))
    identified(old)
    drawn(old, "reversing-loops", "drawing: reversing-loops\n")
    Backup(old).switch(True)
    run_git(old, "add", "-A")
    run_git(old, "commit", "-q", "-m", "backup: backup.yaml, reversing-loops")
    run_git(old, "push", "-q", str(bare), "main")
    return str(bare)


def test_a_store_with_documents_is_not_filled_from_a_repository_with_backups(
    tmp_path: Path,
) -> None:
    """Which of two stores wins is a question this does not answer: two
    histories are never mixed. The refusal names both, and the store is left
    as it was: no `.git`, no clone lying about (#688)."""
    root = tmp_path / "tc49"
    (root / "layouts").mkdir(parents=True)
    drawn(root, "crossover-yard", "drawing: crossover-yard\n")
    remote = held(tmp_path)
    backup = Backup(root, log=lambda _: None)

    said = backup.adopt(remote)

    assert not said.ok
    assert "crossover-yard" in said.words
    assert remote in said.words and "holds backups" in said.words
    assert not (root / ".git").exists()
    assert sorted(p.name for p in root.iterdir()) == ["layouts"]


def test_an_empty_store_takes_a_repositorys_latest_backup(tmp_path: Path) -> None:
    """A box replacing another: its old repository's address entered on the
    new box's empty store brings the railroad in, with no terminal. The
    switch comes with it as the old box had it, and the store pushes from
    here on as any adopted one does (#688)."""
    root = tmp_path / "tc49"
    remote = held(tmp_path)
    backup = Backup(root, log=lambda _: None)
    backup.switch(False)  # a switch alone is an empty store

    said = backup.adopt(remote)

    assert said.ok, said.words
    assert said.words.startswith("restored ") and remote in said.words
    assert backup.repository()
    assert backup.remote() == remote
    assert backup.automatic
    assert (root / "layouts" / "reversing-loops.drawing.yaml").exists()
    assert backup.outstanding() == []
    assert [p.name for p in root.iterdir() if p.name.startswith(".adopting")] == []
    assert run_git(root, "config", "push.autoSetupRemote").strip() == "true"

    identified(root)
    drawn(root, "crossover-yard", "drawing: crossover-yard\n")
    assert backup.commit().ok
    assert backup.push().ok
    assert "backup: crossover-yard" in run_git(Path(remote), "log", "--format=%s")


def test_an_empty_store_takes_the_loaded_railroad_over_with_the_rest(
    tmp_path: Path,
) -> None:
    """A box replacing another comes up on the railroad the old one had
    loaded, once its binding next starts (ADR-0072)."""
    remote = held(tmp_path)
    old = tmp_path / "old-box"
    loaded(old, "reversing-loops")
    run_git(old, "add", "-A")
    run_git(old, "commit", "-q", "-m", "backup: loaded railroad")
    run_git(old, "push", "-q", remote, "main")
    root = tmp_path / "tc49"
    backup = Backup(root, log=lambda _: None)

    said = backup.adopt(remote)

    assert said.ok, said.words
    assert AssetStore(root).loaded() == "reversing-loops"
    assert backup.outstanding() == []


def held_twice(tmp_path: Path) -> str:
    """The old box's repository with a second backup on top of :func:`held`'s:
    a drawing changed and another added, so the latest backup is not the
    only one."""
    bare = held(tmp_path)
    old = tmp_path / "old-box"
    drawn(old, "reversing-loops", "drawing: reversing-loops\nchanged: true\n")
    drawn(old, "crossover-yard", "drawing: crossover-yard\n")
    run_git(old, "add", "-A")
    run_git(old, "commit", "-q", "-m", "backup: crossover-yard, reversing-loops")
    run_git(old, "push", "-q", bare, "main")
    return bare


def test_an_empty_store_becomes_the_repository_at_its_latest_backup(
    tmp_path: Path,
) -> None:
    """A new box restored from a repository holding two backups: the store is
    its own repository at the repository's head, holding what that backup
    held, both backups offered for a restore, and the answer names the
    backup it brought in (#694)."""
    root = tmp_path / "tc49"
    remote = held_twice(tmp_path)
    head = run_git(Path(remote), "rev-parse", "HEAD").strip()
    backup = Backup(root, log=lambda _: None)

    said = backup.adopt(remote)

    assert said.ok, said.words
    assert backup.repository() and backup.needs() == []
    assert run_git(root, "rev-parse", "--show-toplevel").strip() == str(root.resolve())
    assert run_git(root, "rev-parse", "HEAD").strip() == head
    short = run_git(root, "rev-parse", "--short", "HEAD").strip()
    assert said.words == f"restored {short} from {remote}"
    assert (root / "layouts" / "crossover-yard.drawing.yaml").exists()
    assert (
        "changed: true"
        in (root / "layouts" / "reversing-loops.drawing.yaml").read_text()
    )
    assert backup.outstanding() == []
    assert [b["said"] for b in backup.backups()] == [
        "backup: crossover-yard, reversing-loops",
        "backup: backup.yaml, reversing-loops",
    ]


@keygen
def test_a_store_restored_with_a_key_keeps_it_in_its_config_and_pushes(
    tmp_path: Path,
) -> None:
    """The clone writes the store's key into the config it makes, so the
    repository it leaves behind pushes under that key even read by hand; and
    the next backup reaches the repository it came from (#694)."""
    root = tmp_path / "tc49"
    keys = tmp_path / "keys"
    remote = held_twice(tmp_path)
    backup = Backup(root, log=lambda _: None, keys=keys)
    assert backup.key() is not None

    said = backup.adopt(remote)

    assert said.ok, said.words
    ssh = run_git(root, "config", "--local", "core.sshCommand").strip()
    assert ssh == f"ssh -i {keys / KEY} -o IdentitiesOnly=yes"
    identified(root)
    drawn(root, "staging-yard", "drawing: staging-yard\n")
    assert backup.commit().ok
    pushed = backup.push()
    assert pushed.ok, pushed.words
    assert "backup: staging-yard" in run_git(Path(remote), "log", "--format=%s")


def test_a_store_holding_only_the_switch_is_empty(tmp_path: Path) -> None:
    """`backup.yaml` is written before anything is drawn, so a store holding
    it alone takes the repository's backups — whose own switch replaces it
    (#694)."""
    root = tmp_path / "tc49"
    remote = held_twice(tmp_path)
    backup = Backup(root, log=lambda _: None)
    backup.switch(False)
    assert sorted(p.name for p in root.iterdir()) == [SWITCH]

    said = backup.adopt(remote)

    assert said.ok, said.words
    assert backup.automatic  # the old box's switch, not this one's


def test_a_store_holding_the_switch_and_a_hidden_file_is_empty(
    tmp_path: Path,
) -> None:
    """Finder leaves a `.DS_Store` wherever a person looks, and a file whose
    name starts with `.` is nobody's drawing: the store still takes the
    repository's backups (#706)."""
    root = tmp_path / "tc49"
    remote = held(tmp_path)
    backup = Backup(root, log=lambda _: None)
    backup.switch(False)
    (root / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")

    said = backup.adopt(remote)

    assert said.ok, said.words
    assert (root / "layouts" / "reversing-loops.drawing.yaml").exists()


def test_a_drawn_store_with_a_hidden_file_is_still_drawn(tmp_path: Path) -> None:
    """A hidden file does not make a store empty either: the drawing beside
    it is what is named, and the store is left as it was (#706)."""
    root = tmp_path / "tc49"
    (root / "layouts").mkdir(parents=True)
    drawn(root, "crossover-yard", "drawing: crossover-yard\n")
    (root / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
    remote = held(tmp_path)
    backup = Backup(root, log=lambda _: None)

    said = backup.adopt(remote)

    assert not said.ok
    assert "crossover-yard" in said.words and ".DS_Store" not in said.words
    assert remote in said.words and "holds backups" in said.words
    assert not (root / ".git").exists()


def test_a_drawn_store_is_not_restored_over_and_stays_no_repository(
    tmp_path: Path,
) -> None:
    """A store with a drawing given a repository with two backups: refused in
    words naming the drawing and the repository, and the store left exactly
    as it was, not a repository (#694)."""
    root = tmp_path / "tc49"
    (root / "layouts").mkdir(parents=True)
    drawn(root, "staging-yard", "drawing: staging-yard\n")
    remote = held_twice(tmp_path)
    backup = Backup(root, log=lambda _: None)
    before = {
        p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()
    }

    said = backup.adopt(remote)

    assert not said.ok
    assert "staging-yard" in said.words and remote in said.words
    assert not backup.repository()
    assert not (root / ".git").exists()
    assert {
        p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()
    } == before
    assert sorted(p.name for p in root.iterdir()) == ["layouts"]


def test_backup_moves_to_an_empty_repository_with_its_whole_history(
    repository: Path, tmp_path: Path
) -> None:
    """Moving is entering the new address in the dialog of a store already
    backed up: every earlier backup is pushed there, so each stays
    restorable, and the store backs up there from then on (#688)."""
    old = empty_remote(tmp_path)
    run_git(repository, "remote", "add", "origin", old)
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    drawn(repository, "crossover-yard", "drawing: crossover-yard\n")
    backup.commit()
    assert backup.push().ok
    new = tmp_path / "new.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(new))

    said = backup.adopt(str(new))

    assert said.ok, said.words
    assert backup.remote() == str(new)
    assert run_git(new, "log", "--format=%s").split("\n")[:2] == [
        "backup: crossover-yard",
        "backup: reversing-loops",
    ]
    assert backup.copy()["waiting"] == 0
    drawn(repository, "facing-pair", "drawing: facing-pair\n")
    backup.commit()
    assert backup.push().ok
    assert "backup: facing-pair" in run_git(new, "log", "--format=%s")
    assert "facing-pair" not in run_git(Path(old), "log", "--format=%s")


def test_a_move_that_fails_leaves_backup_where_it_was(
    repository: Path, tmp_path: Path
) -> None:
    """A move refused partway — here a repository that lists empty and then
    takes no push — changes nothing: the store still backs up to the old
    address (#688)."""
    old = empty_remote(tmp_path)
    run_git(repository, "remote", "add", "origin", old)
    backup = Backup(repository, log=lambda _: None)
    drawn(repository, "reversing-loops", "drawing: reversing-loops\n")
    backup.commit()
    new = tmp_path / "new.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(new))
    hook = new / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refused by the far end\nexit 1\n")
    hook.chmod(0o755)

    said = backup.adopt(str(new))

    assert not said.ok
    assert f"still backing up to {old}" in said.words
    assert backup.remote() == old


def backed_up_three_times(repository: Path, tmp_path: Path) -> tuple[Backup, str]:
    """A store backed up to bare repository A with three backups, every one
    of them pushed: what a layout server had when its repository went (#698)."""
    old = str(tmp_path / "a.git")
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", old)
    run_git(repository, "remote", "add", "origin", old)
    backup = Backup(repository, log=lambda _: None)
    for name in ("reversing-loops", "crossover-yard", "facing-pair"):
        drawn(repository, name, f"drawing: {name}\n")
        assert backup.commit().ok
    assert backup.push().ok
    return backup, old


def test_a_store_backed_up_moves_to_an_empty_repository_from_the_dialog(
    repository: Path, tmp_path: Path
) -> None:
    """Moving to empty repository B: B is given all three backups, `origin`
    names it, the branch follows `origin/main` at once rather than on the
    next push, and the next backup goes there (#698)."""
    backup, _ = backed_up_three_times(repository, tmp_path)
    new = tmp_path / "b.git"
    run_git(tmp_path, "init", "-q", "--bare", "-b", "main", str(new))

    said = backup.adopt(str(new))

    assert said.ok, said.words
    assert said.words == f"backing up to {new}, with 3 backups"
    assert run_git(repository, "remote", "get-url", "origin").strip() == str(new)
    assert run_git(new, "log", "--format=%s").split("\n")[:3] == [
        "backup: facing-pair",
        "backup: crossover-yard",
        "backup: reversing-loops",
    ]
    head = run_git(repository, "rev-parse", "HEAD").strip()
    assert run_git(repository, "rev-parse", "@{u}").strip() == head
    assert run_git(repository, "rev-parse", "--abbrev-ref", "@{u}").strip() == (
        "origin/main"
    )
    assert backup.copy()["waiting"] == 0
    drawn(repository, "staging-yard", "drawing: staging-yard\n")
    assert backup.commit().ok
    assert backup.push().ok
    assert "backup: staging-yard" in run_git(new, "log", "--format=%s")


def test_a_store_does_not_move_to_a_repository_holding_a_backup(
    repository: Path, tmp_path: Path
) -> None:
    """B holding a commit of its own: refused in words naming B and saying it
    holds backups, `origin` still A, and nothing pushed to B (#698)."""
    backup, old = backed_up_three_times(repository, tmp_path)
    new = held(tmp_path)
    before = run_git(Path(new), "for-each-ref")

    said = backup.adopt(new)

    assert not said.ok
    assert f"{new} already holds backups" in said.words
    assert run_git(repository, "remote", "get-url", "origin").strip() == old
    assert run_git(Path(new), "for-each-ref") == before


def test_a_store_does_not_move_to_a_repository_it_cannot_reach(
    repository: Path, tmp_path: Path
) -> None:
    """B not there at all: refused in git's own words, `origin` still A
    (#698)."""
    backup, old = backed_up_three_times(repository, tmp_path)
    gone = tmp_path / "no-such.git"

    said = backup.adopt(str(gone))

    assert not said.ok
    assert str(gone) in said.words
    assert "does not appear to be a git repository" in said.words
    assert run_git(repository, "remote", "get-url", "origin").strip() == old


@pytest.mark.parametrize(
    ("given", "offered"),
    [
        (
            "https://github.com/somebody/railroad",
            "git@github.com:somebody/railroad.git",
        ),
        (
            "https://github.com/somebody/railroad.git",
            "git@github.com:somebody/railroad.git",
        ),
    ],
)
def test_an_https_address_is_answered_with_its_ssh_form(
    tmp_path: Path, given: str, offered: str
) -> None:
    """The store pushes over ssh under its own key, so an https address is
    one it has no credential for. It is refused before anything reaches the
    network, with the address to paste instead (#688)."""
    run = FakeGit(toplevel="")
    said = Backup(tmp_path, run=run).adopt(given)
    assert not said.ok
    assert offered in said.words
    assert [call[0] for call in run.calls if call[0] in ("clone", "ls-remote")] == []


def test_an_https_address_is_refused_before_any_clone_with_its_ssh_form(
    tmp_path: Path,
) -> None:
    """The address github.com offers first, under Code ▸ HTTPS (#692)."""
    run = FakeGit(toplevel="")
    said = Backup(tmp_path, run=run).adopt("https://github.com/you/r.git")
    assert not said.ok
    assert "git@github.com:you/r.git" in said.words
    assert "clone" not in [call[0] for call in run.calls]


def test_an_https_address_gives_the_same_words_however_it_ends(
    tmp_path: Path,
) -> None:
    """With `.git`, without it, and with a trailing `/` the repository is the
    same one, and so is what the person is told to paste (#692)."""
    words = {
        Backup(tmp_path, run=FakeGit(toplevel="")).adopt(given).words
        for given in (
            "https://github.com/you/r.git",
            "https://github.com/you/r",
            "https://github.com/you/r/",
        )
    }
    assert len(words) == 1
    assert "git@github.com:you/r.git" in words.pop()


@pytest.mark.parametrize(
    "given", ["git@github.com:you/r.git", "ssh://git@github.com/you/r.git"]
)
def test_an_ssh_address_is_not_refused_for_its_form(given: str) -> None:
    """Both ssh forms pass the check on form, and what becomes of them is the
    far end's to say (#692)."""
    assert ssh_address(given) is None


def test_an_address_that_is_no_address_is_refused(tmp_path: Path) -> None:
    run = FakeGit(toplevel="")
    said = Backup(tmp_path, run=run).adopt("somebody/railroad")
    assert not said.ok
    assert "not an ssh address" in said.words
    assert "clone" not in [call[0] for call in run.calls]


@keygen
def test_a_new_key_replaces_the_old_one(tmp_path: Path) -> None:
    """What a person whose key a deleted repository still holds presses: the
    old pair goes, a new one is made, and the answer carries its public half
    to paste (#688)."""
    keys = tmp_path / "keys"
    backup = Backup(tmp_path / "tc49", run=FakeGit(toplevel=""), keys=keys)
    old = backup.key()
    assert old is not None

    private = (keys / KEY).read_bytes()

    said = backup.new_key()

    assert said.ok, said.words
    shown = backup.key()
    assert shown is not None and shown != old
    assert shown in said.words
    assert (keys / KEY).read_bytes() != private


@keygen
def test_a_new_key_that_cannot_be_made_keeps_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new pair is made beside the old one and only then moved over it,
    so an `ssh-keygen` that fails leaves the store the key it had rather
    than none (#706)."""
    keys = tmp_path / "keys"
    backup = Backup(tmp_path / "tc49", run=FakeGit(toplevel=""), keys=keys)
    assert backup.key() is not None
    before = {p.name: p.read_bytes() for p in keys.iterdir()}
    failing = tmp_path / "bin"
    failing.mkdir()
    script = failing / "ssh-keygen"
    script.write_text(
        '#!/bin/sh\nfor f; do :; done\necho half > "$f"\n'
        'echo "no entropy" >&2\nexit 1\n'
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(failing))

    said = backup.new_key()

    assert not said.ok
    assert said.words == "no key could be made: no entropy"
    assert {p.name: p.read_bytes() for p in keys.iterdir()} == before


@keygen
def test_a_new_key_says_where_it_goes_and_what_comes_off(tmp_path: Path) -> None:
    """The old public half is still listed on whichever repository has it, so
    the answer says to add the new one with write access and to remove the
    old one where that repository still exists (#693)."""
    backup = Backup(tmp_path / "tc49", run=FakeGit(toplevel=""), keys=tmp_path / "k")
    words = backup.new_key().words
    assert "Settings ▸ Deploy keys" in words
    assert "write access" in words
    assert "where that repository still exists" in words


def test_a_store_with_nowhere_to_keep_a_key_gets_no_new_one(tmp_path: Path) -> None:
    root = tmp_path / "tc49"
    said = Backup(root, run=FakeGit(toplevel="")).new_key()
    assert not said.ok
    assert "no key of its own" in said.words
    assert list(tmp_path.iterdir()) == []


def test_a_store_inside_another_repository_gets_no_new_key(tmp_path: Path) -> None:
    """`bench/` in a checkout is nobody's to back up, so it has no key to
    replace, and none is made under `keys` on the way to saying so (#693)."""
    keys = tmp_path / "k"
    backup = Backup(tmp_path / "bench", run=FakeGit(toplevel=str(tmp_path)), keys=keys)
    said = backup.new_key()
    assert not said.ok
    assert "is inside the git repository at" in said.words
    assert not keys.exists()


def test_an_address_that_cannot_be_reached_is_refused_in_gits_words(
    tmp_path: Path,
) -> None:
    root = tmp_path / "tc49"
    backup = Backup(root, log=lambda _: None)

    said = backup.adopt(str(tmp_path / "nowhere.git"))

    assert said == Said(
        False,
        f"fatal: '{tmp_path / 'nowhere.git'}' does not appear to be a git repository",
    )
    assert not (root / ".git").exists()
    assert list(root.iterdir()) == []


def test_a_refused_address_is_answered_by_gits_error_line(tmp_path: Path) -> None:
    """git's first line says what went wrong; ssh's warnings before it and
    git's advice after it are left out (#1237)."""
    run = FakeGit(toplevel="")
    run.listed = Said(
        False,
        "Warning: Permanently added 'github.com' (ED25519) to the list of known"
        " hosts.\nERROR: Repository not found.\nfatal: Could not read from remote"
        " repository.\n\nPlease make sure you have the correct access rights\nand"
        " the repository exists.",
    )
    said = Backup(tmp_path, run=run).adopt("git@github.com:somebody/railroad.git")
    assert said == Said(False, "ERROR: Repository not found.")


def test_a_key_github_does_not_know_is_answered_by_sshs_line(
    tmp_path: Path,
) -> None:
    """The setup step most often missed: the key not yet on the repository,
    which GitHub answers at login (#1237)."""
    run = FakeGit(toplevel="")
    run.listed = Said(
        False,
        "git@github.com: Permission denied (publickey).\nfatal: Could not read"
        " from remote repository.\n\nPlease make sure you have the correct"
        " access rights\nand the repository exists.",
    )
    said = Backup(tmp_path, run=run).adopt("git@github.com:somebody/railroad.git")
    assert said == Said(False, "git@github.com: Permission denied (publickey).")


def test_adopting_nowhere_is_refused(tmp_path: Path) -> None:
    said = Backup(tmp_path, run=FakeGit(toplevel="")).adopt("  ")
    assert not said.ok
    assert not (tmp_path / ".git").exists()
