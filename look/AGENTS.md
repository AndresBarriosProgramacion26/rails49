# look

## Gate

The gate runs what CI runs, including the check that the committed `dist/`
matches a fresh build:

gate: pnpm install --frozen-lockfile && pnpm check && pnpm exec playwright install chromium && pnpm test && pnpm build && test -z "$(git status --porcelain dist)"
