# Pins

The one repository holds two pins: the r49 format and the models. A folder
takes a sibling folder by path, so no other pin exists: a change in one folder
reaches its dependents in the same pull request, and the gate of each runs
([`allowed-imports.toml`](../allowed-imports.toml)).

| Pin | Where | Source |
| --- | --- | --- |
| r49 | `r49.toml`, and each file that names `@rails49/r49` or `rails49-r49` | npm and PyPI, published by `rails49/r49` |
| detector model | the pins in `occupancy-service/deploy/service.Dockerfile` ([`MODELS.md`](MODELS.md#a-consumers-pin)) | a `detector-model-YYYY-MM-DD` release of this repository |
| classifier model | the same file | a `classifier-model-YYYY-MM-DD` release of this repository |

## A sibling folder

A JavaScript folder takes look as `file:../../look` in its `package.json`.
pnpm copies look's `package.json` and committed `dist` into `node_modules`
only when it installs, so a folder's gate installs from its lockfile on every
run and then sees look as it is. A lockfile that records other dependencies of
look than look declares fails that install. A Python folder takes a sibling as
an editable uv path source (`[tool.uv.sources]`).

An image built from a folder gets each sibling it builds from, in the
folder's `takes` or `image_from`
([`allowed-imports.toml`](../allowed-imports.toml)), as a second build context
named after the sibling: `additional_contexts` in the folder's compose file,
`build-contexts` in the workflow. The build stage lays the folders out as they
are in the checkout, each at `/src/<folder>`, so the relative path resolves,
and copies only what the install reads of the sibling: for look, its
`package.json` and `dist`.

## r49

`r49.toml` names one version of `@rails49/r49` and one of `rails49-r49`. Every
folder takes that version.

- `uv run scripts/r49_pin.py check` fails where a file names another version.
  The root tests run it.
- `uv run scripts/r49_pin.py move <version>` sets both packages in
  `r49.toml` and in every file that names one, locks each lockfile again, and
  runs the check. It commits nothing.
- r49 publishes both packages at one version. The last step of its release
  workflow opens the bump PR here, and the PR merges itself once the `gate`
  check is green.

A format change that needs changes in consumers moves the r49 pin in the pull
request that carries those changes. The pull request holds the new format's
consumers and the new pin together, so the gate runs them against each other
([ADR-0022](adr/0022-the-r49-format-is-r49s-and-each-consumer-pins-it.md)
records the pin's origin).

## Models

A model pin is a file's URL in its model tag and the file's sha256
([`MODELS.md`](MODELS.md)). A model's pins in one consumer move together, and
only to another model tag of the same model.

The command that publishes a model opens the pull request that moves its
pins, and sets it to merge when the `gate` check is green. Nothing else moves
a model pin.

## What does not move

Third-party packages, base images and actions stay where they are until a
person moves them. A change in a sibling folder is not a pin: it is in the
checkout.
