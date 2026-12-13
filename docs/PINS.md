# Pins

How each rails49 pin moves to the newest version or commit of its source.
Renovate, as Mend's hosted GitHub app, opens a bump PR for it. The rules are
one preset, [`renovate-config.json`](../renovate-config.json) at this
repository's root.

## What moves

| Pin | Where | Source |
| --- | --- | --- |
| r49 | `@rails49/r49` in occupancy's pnpm catalog | npm |
| r49, classifier | `rails49-*==<version>` in occupancy-service's `pyproject.toml` | PyPI |
| detector | `ARG DETECTOR_VERSION=<version>` in occupancy-service's `deploy/service.Dockerfile` | PyPI's `rails49-detector` |
| occupancy | `OCCUPANCY_COMMIT: <commit>` in occupancy-service's `compose.yaml` | the head of `rails49/occupancy`'s `main` |
| detector model | the detector's model pins ([`MODELS.md`](MODELS.md#a-consumers-pin)) | `rails49/detector`'s model tags |
| classifier model | the classifier's model pins ([`MODELS.md`](MODELS.md#a-consumers-pin)) | `rails49/classifier`'s model tags |

A look tag ships look through look's own release workflow, not Renovate.

A model pin is a file's URL in its model tag and the file's sha256
([`MODELS.md`](MODELS.md)). A bump PR moves the model tag and the sha256
together, and moves a model's two pins in one consumer together. A model pin
moves only to another model tag, never to the runtime's `vX.Y.Z`.

Renovate moves nothing else: third-party packages, base images, actions and
`rails49-testing` (a test-only git dependency) stay where they are.

The `OCCUPANCY_COMMIT` line carries the full 40-character commit and no
marker:

```yaml
        OCCUPANCY_COMMIT: e1edff24e5440b701b09a6f668c96a35bd603094
```

## A bump PR

- Its title and commit name the source and the new version or commit:
  "Bump r49 to v0.4.0", "Bump occupancy to e1edff2", "Bump detector model to
  model-2026-12-08".
- It updates the repository's lockfile with the pin.
- It merges itself by rebase, through GitHub's auto-merge, once the
  repository's required check passes. Every version jump does, a 0.x minor
  included. A bump PR whose check fails stays open.
- Renovate opens no dependency dashboard issue.
- Renovate runs on Mend's schedule; a bump PR may take hours to appear.

A library ships when it is tagged. Tagging stays a person's decision.

## A repository that pins something

It carries one `renovate.json` at its root, and nothing else in it:

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["github>rails49/.github:renovate-config"]
}
```

Renovate reads the preset from this repository's `main`. A change to the
rules is a PR here; the `validate` check runs Renovate's config validator on
it. To run it locally:

```bash
npx --yes --package renovate -- renovate-config-validator --strict --no-global renovate-config.json
```

## One-time setup

The maintainer does these once, by hand.

1. Merge the `renovate.json` of occupancy and occupancy-service first. A repository without one gets an onboarding PR
   from Renovate when the app is installed; close it.
2. Open <https://github.com/apps/renovate>, choose Install (Configure if it
   is already installed), and pick the rails49 organisation.
3. Choose "Only select repositories", select occupancy and
   occupancy-service, and save. If Mend asks to authorise its
   developer portal with GitHub, accept. When the portal onboards the
   organisation, choose the product "Renovate Only" and the mode "Scan and
   Alert". The default mode, "Scan Only", sets Renovate to silent: it opens
   no PRs. The organisation's page then shows "Dependency Updates
   (Renovate): Interactive".
4. Make `validate` a required check on this repository's `main`, with the
   same rules as the other repositories' `main`:

   ```bash
   gh api -X POST repos/rails49/.github/rulesets --input - <<'EOF'
   {
     "name": "protect main",
     "target": "branch",
     "enforcement": "active",
     "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
     "rules": [
       {"type": "deletion"},
       {"type": "non_fast_forward"},
       {"type": "required_linear_history"},
       {"type": "pull_request", "parameters": {
         "required_approving_review_count": 0,
         "dismiss_stale_reviews_on_push": false,
         "require_code_owner_review": false,
         "require_last_push_approval": false,
         "required_review_thread_resolution": false}},
       {"type": "required_status_checks", "parameters": {
         "strict_required_status_checks_policy": false,
         "required_status_checks": [{"context": "validate"}]}}
     ]
   }
   EOF
   ```

Within a few hours each repository whose pin is behind gets a bump PR.
