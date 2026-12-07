# syntax=docker/dockerfile:1
#
# The re-distillers of experiment X17 (evaluation/redistill.py): the tools a
# leaker has at hand to rewrite a watermarked copy into a new PDF. Used only by
# that experiment; nothing from the repository is copied in (the data folder is
# mounted at run time). Build and run as the host user:
#
#   docker build -f docker/redistill.Dockerfile -t ldw-redistill .   (context: repo root, all ignored)
#   docker run --rm -u "$(id -u):$(id -g)" -v "$PWD/build/evaluation/x17":/data \
#       ldw-redistill pdftocairo -pdf /data/in.pdf /data/out.pdf
#
# Debian rather than Ubuntu: Ubuntu ships Chromium and Firefox only as snaps,
# which do not run in a container. The base is pinned by digest so that a
# rerun uses the same tool versions as far as the Debian archive allows.

FROM debian:12-slim@sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        poppler-utils \
        ghostscript \
        qpdf \
        mupdf-tools \
        chromium \
        firefox-esr \
        fonts-dejavu-core fonts-liberation2 \
        python3 python3-selenium \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# The browsers want a writable home; the container runs as the host user, who
# has no home in the image
ENV HOME=/tmp/home
WORKDIR /data
