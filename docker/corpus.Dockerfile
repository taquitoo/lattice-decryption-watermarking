# syntax=docker/dockerfile:1
#
# The corpus generator (DECISIONS.md F7): real PDF producers, used only to
# (re)generate the test corpus in corpus/pdf/ from the project's own sources
# in corpus/src/. The PDFs and corpus/manifest.json are committed, so tests
# never need this image. Run it through Compose (profile "corpus"):
#
#   docker compose -f docker/compose.yaml --profile corpus run --rm corpus
#
# Debian rather than the dev image's Ubuntu 22.04: Ubuntu ships Chromium only
# as a snap, which does not run in a container.

FROM debian:12-slim

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        texlive-latex-base texlive-latex-recommended texlive-latex-extra \
        texlive-xetex texlive-luatex texlive-lang-cjk texlive-lang-chinese \
        fonts-noto-cjk fonts-dejavu-core fonts-liberation2 \
        libreoffice-writer-nogui \
        chromium \
        ghostscript \
        poppler-utils \
        python3 python3-reportlab \
    && rm -rf /var/lib/apt/lists/*

# LibreOffice and Chromium want a writable home; the container runs as the
# host user, who has no home in the image
ENV HOME=/tmp/home
WORKDIR /workspace
CMD ["python3", "corpus/generate.py"]
