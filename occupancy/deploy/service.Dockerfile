# The occupancy service, with OpenVINO, and on amd64 the Intel compute runtime
# for the GPU. The build context is the occupancy folder. Two more build
# contexts are the folders beside it: `classifier`, which the service's
# path source names, and `detector`, whose rails49-detector (AGPL) the image
# installs, with its license text and source URL in
# /usr/share/doc/rails49-detector. Set DETECTOR empty, the image holds no
# detector code.
#
# The model pins, one per file: the root docs/MODELS.md gives their
# shape, and the root's scripts/model.py moves them. deploy/fetch-model.sh puts each
# pinned file in /opt/models (occupancy_service.models). An empty detector pin
# builds an image with no detector model, and the detector off. A set
# DETECTOR_ONNX needs DETECTOR set: the detector model's license, in
# /usr/share/doc/rails49-detector-model with its model tag URL, is the one that
# rails49-detector carries.
#
# The base images are pinned by digest, the tag kept beside it, so the
# registry cache the release workflow writes serves the CI build until a pin
# moves. A newer base is a change to each FROM line that names it, with the
# `Digest:` that `docker buildx imagetools inspect <tag>` prints. The digests
# here are the ones the release of 2026-12-15 was built on.
ARG DETECTOR=yes
ARG CLASSIFIER_ONNX=https://github.com/rails49/rails49/releases/download/classifier-model-2026-12-13/classifier.onnx#sha256=793ba63b47a5a3f557179bf5fa5b76898672aab4fcc78bdde65ae28410818e5b
ARG CLASSIFIER_JSON=https://github.com/rails49/rails49/releases/download/classifier-model-2026-12-13/classifier.json#sha256=30655c3e1fa53c1e09471975dfa4e269b61b3361a33b630ccc756b2732cf2cbe
ARG DETECTOR_ONNX=https://github.com/rails49/rails49/releases/download/detector-model-2026-12-13/detector.onnx#sha256=9e13794cb2438bbe5c39240761759a6fdcdb55e71f2599cc9c0c508c452107fa
ARG DETECTOR_JSON=https://github.com/rails49/rails49/releases/download/detector-model-2026-12-13/detector.json#sha256=899d7d152843ab6777d241c5ee3d9de883862826b1fcaa3aca2f3b55baef7a32

FROM ghcr.io/astral-sh/uv:0.12.6@sha256:88bc6eb1ccd4b82efd0e1b530caffabddf50dc2bf612e66c14ea25b8ee8a4d3d AS uv

FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS models

ARG DETECTOR
ARG DETECTOR_ONNX
RUN if [ -n "$DETECTOR_ONNX" ] && [ -z "$DETECTOR" ]; then \
    echo "service.Dockerfile: DETECTOR_ONNX is set and DETECTOR is empty, so there is" \
    "no license for the detector model" >&2; \
    exit 1; \
    fi

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

ARG CLASSIFIER_ONNX
ARG CLASSIFIER_JSON
ARG DETECTOR_JSON
RUN --mount=type=bind,source=deploy/fetch-model.sh,target=/fetch-model.sh \
    for pin in "$CLASSIFIER_ONNX" "$CLASSIFIER_JSON" "$DETECTOR_ONNX" "$DETECTOR_JSON"; do \
    sh /fetch-model.sh "$pin" /out/opt/models || exit 1; \
    done

# ffmpeg with only what capture.py runs: MJPEG from a V4L2 device, or over HTTP
# or RTSP, copied to MJPEG on stdout. It is LGPL, with its license text and
# source URL in /usr/share/doc/ffmpeg.
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS ffmpeg

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl gcc libc6-dev make xz-utils \
    && rm -rf /var/lib/apt/lists/*

ARG FFMPEG_VERSION=9.0.2
ARG FFMPEG_SHA256=8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e
WORKDIR /src
RUN curl -fsSLo ffmpeg.tar.xz "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz" \
    && echo "$FFMPEG_SHA256  ffmpeg.tar.xz" | sha256sum -c - \
    && tar -xJf ffmpeg.tar.xz --strip-components=1 \
    && ./configure --disable-everything --disable-autodetect --disable-doc \
    --disable-ffplay --disable-ffprobe --disable-x86asm \
    --enable-indev=v4l2 --enable-demuxer=mjpeg,mpjpeg,rtsp \
    --enable-protocol=http,pipe,tcp --enable-decoder=mjpeg \
    --enable-parser=mjpeg --enable-bsf=mjpeg2jpeg --enable-muxer=mjpeg \
    && make -j"$(nproc)" ffmpeg \
    && mkdir -p /out/usr/local/bin /out/usr/share/doc/ffmpeg \
    && install -s ffmpeg /out/usr/local/bin/ \
    && cp COPYING.LGPLv2.1 LICENSE.md /out/usr/share/doc/ffmpeg/ \
    && echo "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz" \
    > /out/usr/share/doc/ffmpeg/SOURCE

# The detector's files, which the image installs only with DETECTOR set.
FROM scratch AS detector-files
COPY --from=detector lib/detector-py/pyproject.toml lib/detector-py/README.md /lib/detector-py/
COPY --from=detector lib/detector-py/src /lib/detector-py/src
COPY --from=detector LICENSE /

FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391

ARG TARGETARCH
# git clones and keeps the box's copy of the corpus.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git \
    $(if [ "$TARGETARCH" = amd64 ]; then echo intel-opencl-icd ocl-icd-libopencl1; fi) \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ffmpeg /out /
COPY --from=models /out /

ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

# The folders lie as in the checkout, so the path source ../../classifier resolves.
WORKDIR /src/occupancy/service
COPY --from=classifier pyproject.toml README.md LICENSE /src/classifier/
COPY --from=classifier src /src/classifier/src

# uv and its cache are mounted for each step, and stay out of the image.
# --frozen: --locked would read every path source in the lock, the dev
# group's ../../testing too. The gate's `uv sync --locked` checks the lock.
COPY service/pyproject.toml service/uv.lock service/.python-version service/README.md ./
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra openvino --no-install-project --no-editable

COPY service/src ./src
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra openvino --no-editable

ARG DETECTOR
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    --mount=from=detector-files,target=/src/detector,rw \
    if [ -n "$DETECTOR" ]; then \
    uv pip install --python /opt/venv/bin/python /src/detector/lib/detector-py \
    && mkdir -p /usr/share/doc/rails49-detector \
    && cp /src/detector/LICENSE /usr/share/doc/rails49-detector/; \
    fi

ARG DETECTOR_ONNX
RUN if [ -n "$DETECTOR_ONNX" ]; then \
    mkdir -p /usr/share/doc/rails49-detector-model \
    && cp /usr/share/doc/rails49-detector/LICENSE /usr/share/doc/rails49-detector-model/ \
    && echo "${DETECTOR_ONNX%/*}" | sed 's|/releases/download/|/releases/tag/|' \
    > /usr/share/doc/rails49-detector-model/SOURCE; \
    fi

# The container runs as the person's uid, which has no home here.
ENV PATH=/opt/venv/bin:$PATH HOME=/tmp

# This repository's commit, which compose.yaml passes. Empty for a build that
# names none, whose detector source URL then names main.
ARG OCCUPANCY_SERVICE_COMMIT=
RUN if [ -n "$DETECTOR" ]; then \
    echo "https://github.com/rails49/rails49/tree/${OCCUPANCY_SERVICE_COMMIT:-main}/detector" \
    > /usr/share/doc/rails49-detector/SOURCE; \
    fi
LABEL org.opencontainers.image.revision=$OCCUPANCY_SERVICE_COMMIT
LABEL org.opencontainers.image.source=https://github.com/rails49/rails49

ENTRYPOINT ["python", "-m", "occupancy_service"]
