# The `web` service's image, `control-web`: node builds the UI, nginx serves
# what came out (rails49/.github#71 decision 6). A box then needs no node or
# pnpm, and `ui/dist` is no longer mounted from the clone.
#
# The context is this folder, so the build sees `ui/` and `deploy/`.
# `.dockerignore` keeps the host's `node_modules` and a previous `dist` out.
#
# look is a second build context named `look`: the `look` folder beside this
# one (`additional_contexts` in `compose.yaml`). The UI takes it as
# `file:../../look`, so the stage lays the two out as they are in the
# checkout, `ui/` at `/src/control/ui` and look at `/src/look`. Only look's
# `package.json` and its committed `dist` are copied, which is what pnpm
# installs of it.

FROM node:24-alpine AS build

# The pnpm major the workflow installs with (the root `.github/workflows/ci.yml`).
RUN npm install -g pnpm@11

WORKDIR /src/control/ui

# The dependencies in a layer of their own, ahead of the sources, which change
# far more often than the lock file.
COPY --from=look package.json /src/look/
COPY --from=look dist /src/look/dist
COPY ui/package.json ui/pnpm-lock.yaml ui/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY ui/ ./
RUN pnpm run build

FROM nginx:alpine

# `index.html` with `Cache-Control: no-cache` (#1123).
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=build /src/control/ui/dist /usr/share/nginx/html

# The commit this was built from (dccex ADR-0005 d.4), last so a new commit
# rebuilds nothing above. Empty where nobody named one.
ARG CONTROL_COMMIT=
LABEL org.opencontainers.image.revision=$CONTROL_COMMIT \
    org.opencontainers.image.source=https://github.com/rails49/control
