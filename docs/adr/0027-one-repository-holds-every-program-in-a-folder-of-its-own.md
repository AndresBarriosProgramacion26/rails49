# One repository holds every program, in a folder of its own

*Superseded in part by [#1829](https://github.com/rails49/rails49/issues/1829): the folder list has `bus` and no `occupancy-service`.*

*Rule 6 superseded by [#1785](https://github.com/rails49/rails49/issues/1785): a folder named only in another's `image_from` selects no gate of that folder.*

Resolves [#1697](https://github.com/rails49/rails49/issues/1697). Supersedes
[ADR-0008](0008-the-dcc-ex-ui-and-its-python-share-a-repository-of-their-own.md),
[ADR-0009](0009-the-door-and-the-page-are-the-installations-in-a-repository-of-their-own.md)
and
[ADR-0023](0023-a-box-runs-an-installation-release-of-published-images.md).

The rails49 code was in eleven repositories. Ten of them reached each other
through pins: a look tag, npm and PyPI versions, model tag URLs, a commit of
occupancy, and git dependencies on control and testing. Each pin moved by a
bump pull request. In the 30 days before the move, about one commit in six
outside control was a bump. A look change reached a UI only after a tag and a
bump in each consumer. A change to the r49 format took up to four releases in
order. A change that spanned two repositories could not land as one pull
request, and no gate ran the two sides together. An installation release
named a commit of each stack, and getting the newest of every stack into one
release took care in several repositories.

ADR-0008 and ADR-0009 put dccex and the installation in repositories of their
own, and ADR-0023 rule 5 built each stack at a commit of its own repository.
The move ends all three. This ADR restates what stands of them.

What ran:

- The history of each former repository was rewritten into its folder and
  appended to one branch of control, one repository after another. Commits
  kept their authors and dates, and a bare `#n` in an imported message names
  its repository in full. Control's own history was not rewritten: one
  commit moved its files into `control/`. No tag was imported.
  [`IMPORTS.md`](../../IMPORTS.md) names the commit each folder came from.
- On that branch, every folder's gate, the import check and every image
  build passed, and CI's required check passed on a draft pull request
  against `main` ([#1715](https://github.com/rails49/rails49/issues/1715)).
- `main` moved once, by fast-forward to the tip of that branch. The ruleset
  let the admin role bypass it for that one push, and the bypass was removed
  right after. Control was then renamed `rails49`. `rails49/control` now
  redirects here, and `rails49/rails49` no longer redirects to occupancy
  ([#1716](https://github.com/rails49/rails49/issues/1716)).
- One ruleset on `main` requires the check `gate`, pull requests and linear
  history, and nobody can bypass it. A pull request that changed only the
  root README passed `gate` without running a folder's gate.
- The `rails49-release` App was granted this repository, with its client ID
  and private key set here. Each GHCR package grants this repository write
  access for Actions. The `rails49-look` App, which opened look's bump pull
  requests, was kept for r49's bump pull request and reaches this repository.
  Renovate was uninstalled from the organisation.
- The open issues of the former repositories and of `.github` were
  transferred here, each with the label of its folder
  ([#1717](https://github.com/rails49/rails49/issues/1717)). An old address
  opens the moved issue. GitHub rewrote most bare references on transfer, and
  the rest were rewritten by hand. Every sub-issue and blocking link was
  between control's issues, and the rename kept them.
- Each former repository got a README notice naming its folder, merged by
  pull request, and was archived
  ([#1718](https://github.com/rails49/rails49/issues/1718)). Its tags,
  releases and closed issues stay readable there. `.github` keeps the
  organisation profile and no docs.
- r49's release workflow ends by opening the pull request here that moves the
  r49 pin, and sets it to merge when `gate` is green
  ([#1719](https://github.com/rails49/rails49/issues/1719)).
- The current detector and classifier models were published again here under
  model tags, with the files of the former repositories' releases, and the
  pins moved to them by pull request
  ([#1720](https://github.com/rails49/rails49/issues/1720)).
- The first installation releases were made with no input. Each built every
  stack from the head of `main`, and the check job passed on amd64 and arm64.
  The release made after the model pins moved ships those models. A test box
  installed a release from its own files and updated through its own update,
  and the installation's deploy script built and started its stack there from
  one checkout. The release was marked full. The layout's box, a 2018 Mac
  mini, was installed fresh with it on its existing store
  ([#1720](https://github.com/rails49/rails49/issues/1720)).

## Decision

### The repository

1. **`rails49/rails49` holds every rails49 program and site, each in a
   top-level folder named after the repository it was.** Nothing was merged
   or regrouped. r49, CommandStation-EX and `.github` stay repositories of
   their own. The root [README](../../README.md) lists the folders.
2. **The repository is control, renamed.** Control's issue and pull request
   numbers hold, so every `#n` in its history still points at the right one.
   Open issues of the other repositories moved here. Closed ones stay in the
   archived repositories.
3. **A folder takes a sibling by path.** No pin and no bump pull request
   stand between two folders. The pins left are the r49 format and the models
   ([PINS.md](../PINS.md)).
4. **One list says which folder may import which, and the gate fails on any
   other import.** Control imports nothing from a translator. A translator
   imports only control's bus modules. The list is
   [`allowed-imports.toml`](../../allowed-imports.toml).
5. **Each folder keeps its own gate, lockfile, environment, licence, ADRs and
   glossary.** There is no root pnpm or uv workspace. The root licence is MIT,
   and the root README says which folder is under which licence. The
   organisation's ADRs, glossary and shared docs are at the root.
6. **CI runs the gate of each folder a pull request touches and of each
   folder that takes it.** One required check, `gate`, always reports, and
   fails if a folder's gate failed. The root gate command picks folders the
   same way.
7. **dccex is the command station's project:** its UI and the two processes
   that talk to the station, in one folder, MIT. **The installation is what a
   box installs before any railroad:** the door, the page, the box's
   declaration of itself and the install instructions. Their READMEs describe
   each.

### The installation release

8. **A box runs one installation release.** It pins every stack's images by
   digest and carries each stack's box files with those digests written in. A
   box runs the stacks it declares from one release, and no stack is released
   on its own. A box needs no clone, git, node or build tool.
9. **A release is one commit of this repository.** Every stack's images are
   built from that commit, each by its own image workflow. With no input the
   commit is the head of `main`.
10. **Images are built in CI only when a release is made,** natively for
    amd64 and arm64. No pull request or merge builds or pushes an image.
11. **Images are published, public, on GHCR.** Each is named by the commit it
    was built from, never moves, and carries the commit as
    `org.opencontainers.image.revision` and this repository as its source.
    This is
    [dccex ADR-0005](../../dccex/docs/adr/0005-the-image-is-named-by-the-commit-it-was-built-from.md)
    d.1 and d.4 for every stack, with the GHCR name. A box pulls without a
    credential.
12. **One image serves every box.** Nothing about a box is built into an
    image.
13. **A release is checked twice before a box is offered it.** CI starts it
    from its own files on both architectures, with the simulator; a failure
    means no release. Then it is a pre-release, installed by hand and run with
    trains. Marking it a full release offers it to every other box.
14. **The development loop still builds on the box.** Each stack keeps its
    deploy script, which builds on a box from one checkout of this repository.
    A CI outage blocks a release, never a deploy.

The steps of a release are in installation's
[README](../../installation/README.md#making-a-release). Models are releases
of this repository under model tags ([MODELS.md](../MODELS.md)).

## What this changes in earlier ADRs

- [ADR-0016](0016-the-chrome-comes-from-look.md). A UI takes look from the
  look folder, not by a tag. Look has no releases, so rule 4's bump pull
  requests are gone; a look change runs the gates of the folders that take
  it. Rules 2 and 3 stand.
- [ADR-0022](0022-the-r49-format-is-r49s-and-each-consumer-pins-it.md). This
  repository pins r49 once. An r49 release moves that pin by the pull request
  r49's release workflow opens, and a format change that needs consumer
  changes moves it in the pull request that carries them.

## Consequences

- A change that spans folders is one pull request, and the gates of both
  sides run on it.
- A look change does not select occupancy-service's gate, although its page
  image builds from look. Folder selection follows only the direct edges of
  the allowed list ([#1731](https://github.com/rails49/rails49/issues/1731)).
- Some folders do not turn red on a stale sibling dependency: occupancy's
  pnpm version passes a frozen install
  ([#1732](https://github.com/rails49/rails49/issues/1732)), control's UI
  names no pnpm version
  ([#1733](https://github.com/rails49/rails49/issues/1733)), and control's
  gate rewrites its `uv.lock`
  ([#1734](https://github.com/rails49/rails49/issues/1734)).
- The issue numbers of the former repositories stay in their archives. A
  reference to a closed issue there names its repository. A moved issue has
  a new number here.
- Installation releases and model releases share one list of releases.
  Three readers fetch only its first 100
  ([#1736](https://github.com/rails49/rails49/issues/1736)). GitHub made the
  first model release its latest release, although the publishing command
  asks it not to. Marking an installation release full and latest moved it
  back.
- The deploy scripts on a box share one checkout. dccex's and
  occupancy-service's switch it to the branch they deploy, and leave it there
  for the next deploy of control or the installation
  ([#1720](https://github.com/rails49/rails49/issues/1720)).
- The detector and classifier packages on npm and PyPI are not yet marked as
  no longer maintained
  ([#1718](https://github.com/rails49/rails49/issues/1718)).
- No r49 release has run since its release workflow opens the bump pull
  request here, so that pull request has not yet been seen
  ([#1719](https://github.com/rails49/rails49/issues/1719)).
- The bus modules stay in control
  ([#1695](https://github.com/rails49/rails49/issues/1695)), and each folder
  keeps its own TypeScript and vitest versions
  ([#1696](https://github.com/rails49/rails49/issues/1696)).

## Considered

- **A new repository instead of renaming control.** Control's issue and pull
  request numbers would change, and every `#n` in its history would point at
  the wrong issue.
- **A root pnpm workspace or uv workspace.** One folder's dependencies would
  enter another folder's tests, and a folder's gate would change in the move.
  With each gate unchanged, a red gate after the move pointed at the move.
- **Merging or regrouping folders,** such as occupancy-service into
  occupancy. The move was to change nothing a program does, so any regrouping
  is its own issue.
- **r49 as a folder.** People who train on its corpus install its readers
  from npm and PyPI without the corpus, and r49 publishes them.
  CommandStation-EX is a fork of upstream's GPLv3 firmware. `.github` holds
  the organisation profile, which GitHub reads from a repository of that name.
- **Moving `main` in steps.** `main` moved once, when the gate was green on
  the branch that held the whole move, and nothing on GitHub changed before.
  A failed attempt would have left every repository as it was.
