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
[ADR-0024](../docs/adr/0024-each-ui-has-an-origin-of-its-own-at-a-label-or-a-ui-port.md)).

See [rails49/control#47](https://github.com/rails49/control/issues/47).

## The look

The landing page is a public site, not a rails49 UI, so it takes nothing from
[look](../look/): no band and no rail. Both pages share one stylesheet,
`site/style.css`. The theme follows the operating system's light or dark
setting.

The gate checks that no page names look by a CDN URL or a tag:

```
./scripts/check.sh
```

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

What ships is `site/`, as it is. Nothing is built. To look at the pages
before a deploy, serve the folder:

```
python3 -m http.server -d site
```

Nothing outside `site/` is served: `README.md` at the root is not served, and
anything added beside it is not served either. Put a file in `site/` and it is
public. The exception is `site/_redirects`, which Cloudflare reads as
configuration and does not serve: it sends `/install` to the
[installation](../installation/)'s install script.

## License

MIT; see [LICENSE](LICENSE). It sits at the root, outside `site/`, so it is not
served.
