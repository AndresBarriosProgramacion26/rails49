# rails49.org

The landing page served at the apex of `rails49.org`, and where the project's
end-user documentation will grow.

## Why this repo exists

It started as a directory inside the occupancy repo, and it was never
documentation: `bin/deploy.sh` rsynced `ui/dist/` into it and uploaded the
result, so it was a deploy staging directory that happened to hold a landing
page. Three of that repo's 95 commits ever touched it.

Splitting it out gives occupancy an origin of its own, `occupancy.rails49.org`,
and the apex to the landing page and the docs. That also dissolves a standing
tension in the old setup: the
occupancy app needs `Cross-Origin-Embedder-Policy: require-corp` so onnxruntime
can use more than one WASM thread, and this page loads Google Fonts
cross-origin, which `require-corp` blocks. Sharing an origin meant scoping the
header to `/ui/*` and keeping the two halves out of each other's way. On
separate origins each simply sets what it needs, and this repo needs no
`_headers` at all.

The control UI is not one of the project's own sites: each installation serves
it at `control.<box name>` or on its UI port (org
[ADR-0024](https://github.com/rails49/.github/blob/main/docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md)).

See [rails49/control#47](https://github.com/rails49/control/issues/47).

## The look

The band across the top is not this site's to draw. Both pages load
[look](https://github.com/rails49/look)'s single-file build from
`/look/look.bundle.js`, with `/look/look.css` linked ahead of it so the first
paint is already styled, and put `look-band` in a `look-shell`, so a person
clicking from here to `occupancy` sees the same band. There is no rail: the
site offers nothing to press. The rest of each page is the site's own.

CI runs `look-check`, from the look folder beside this one, on `site/`. It
fails on a selector naming a `look-` element, on setting one of look's tokens or a `--sl-*` property, and on
`sl-*::part()`. To run it locally:

```
./scripts/check.sh
```

The gate also checks that no page names look by a CDN URL or a tag, and that
the folder the deploy uploads holds look's files at the paths the pages name.

## Deploying

Direct upload to Cloudflare Pages, with no git connection:

```
./deploy.sh
```

Which is a `wrangler` upload, plus the part that is easy to forget:
the Cloudflare credential is an API token in 1Password, read at the point of
use. Wrangler's own `login` is not involved, so a stale OAuth token in
`~/Library/Preferences/.wrangler` says nothing about whether a deploy will
work.

What ships is `site/` with look's `look.css` and `look.bundle.js` added at
`/look/`, copied from look's committed build in `look/dist/`
(`scripts/assemble.sh`). Nothing is built. To look at the pages styled before
a deploy, assemble the folder and serve it:

```
scripts/assemble.sh /tmp/rails49-org && python3 -m http.server -d /tmp/rails49-org
```

Nothing outside `site/` is served besides those two files: `README.md` at the
root is not served, and anything added beside it is not served either. Put a file in
`site/` and it is public. The exception is `site/_redirects`, which Cloudflare
reads as configuration and does not serve: it sends `/install` to the
[installation](https://github.com/rails49/installation)'s install script.

## License

MIT; see [LICENSE](LICENSE). It sits at the root, outside `site/`, so it is not
served.
