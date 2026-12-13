# The occupancy page: node builds the occupancy folder, and nginx serves what
# came out. The build context is the occupancy-service folder. The build
# contexts named `occupancy` and `look` are the folders beside it.

FROM node:24-slim AS build

# The folders lie as in the checkout, so ui/'s file:../../look resolves.
WORKDIR /src/occupancy
COPY --from=look package.json /src/look/
COPY --from=look dist /src/look/dist
COPY --from=occupancy package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY --from=occupancy ui/package.json ui/

# pnpm at the version package.json names.
RUN corepack enable && pnpm install --frozen-lockfile

COPY --from=occupancy tsconfig.json tsconfig.base.json ./
COPY --from=occupancy ui/index.html ui/railroad.png ui/tsconfig.json ui/vite.config.ts ui/
COPY --from=occupancy ui/public ui/public
COPY --from=occupancy ui/src ui/src
RUN pnpm --filter @occupancy/ui build

FROM nginx:stable-alpine

# This repository's commit, which compose.yaml passes. Empty for a build that
# names none.
ARG OCCUPANCY_SERVICE_COMMIT=
LABEL org.opencontainers.image.revision=$OCCUPANCY_SERVICE_COMMIT
LABEL org.opencontainers.image.source=https://github.com/rails49/rails49

COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/occupancy/ui/dist /usr/share/nginx/html
