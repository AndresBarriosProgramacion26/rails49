# The occupancy page: node builds the UI, and nginx serves what came out. The
# build context is the occupancy folder. The build context named `look` is the
# folder beside it.
#
# The base images are pinned by digest, the tag kept beside it, as
# service.Dockerfile says.

FROM node:24-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS build

# The folders lie as in the checkout, so ui/'s file:../../look resolves.
WORKDIR /src/occupancy
COPY --from=look package.json /src/look/
COPY --from=look dist /src/look/dist
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY ui/package.json ui/

# pnpm at the version package.json names.
RUN corepack enable && pnpm install --frozen-lockfile

COPY tsconfig.json tsconfig.base.json ./
COPY ui/index.html ui/railroad.png ui/tsconfig.json ui/vite.config.ts ui/
COPY ui/public ui/public
COPY ui/src ui/src
RUN pnpm --filter @occupancy/ui build

FROM nginx:stable-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce

# This repository's commit, which compose.yaml passes. Empty for a build that
# names none.
ARG OCCUPANCY_SERVICE_COMMIT=
LABEL org.opencontainers.image.revision=$OCCUPANCY_SERVICE_COMMIT
LABEL org.opencontainers.image.source=https://github.com/rails49/rails49

COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/occupancy/ui/dist /usr/share/nginx/html
