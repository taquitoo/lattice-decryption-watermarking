# syntax=docker/dockerfile:1
#
# Stages (DECISIONS.md F1):
#   openfhe  OpenFHE built from source, static and shared, into /opt/openfhe
#   dev      the development environment (repo mounted; see ../dev, compose.yaml)
#   build    builds the ldw-engine and ldw wheels from the repo
#   runtime  a slim image that only runs the `ldw` command:
#              docker build -f docker/Dockerfile --target runtime -t ldw .
#
# The build context is always the repo root.
#
# Ubuntu 22.04 / Python 3.10 / GCC 11 match the original development machine
# (DECISIONS.md F3).

ARG UBUNTU_VERSION=22.04

# ---------------------------------------------------------------------------
FROM ubuntu:${UBUNTU_VERSION} AS openfhe

ARG OPENFHE_VERSION=v1.5.1
# OpenFHE's heavy templates need ~1 GB per compiler process
ARG JOBS=6

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential cmake git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch ${OPENFHE_VERSION} --recurse-submodules --shallow-submodules \
        https://github.com/openfheorg/openfhe-development.git /src/openfhe

# Defaults kept as on the original machine: MATHBACKEND=4, NATIVE_SIZE=64,
# OpenMP on. Static libraries are what the Python module links (F2); they
# must be position-independent to go into a shared object.
RUN cmake -S /src/openfhe -B /src/openfhe/build \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX=/opt/openfhe \
        -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
        -DBUILD_SHARED=ON -DBUILD_STATIC=ON \
        -DBUILD_UNITTESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_BENCHMARKS=OFF \
        -DBUILD_EXTRAS=OFF -DGIT_SUBMOD_AUTO=OFF \
    && cmake --build /src/openfhe/build -j${JOBS} \
    && cmake --install /src/openfhe/build

# ---------------------------------------------------------------------------
FROM ubuntu:${UBUNTU_VERSION} AS dev

# Match the host user so files written into the mounted repo stay theirs
ARG UID=1000
ARG GID=1000

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential cmake ninja-build git ca-certificates less \
        python3 python3-dev python3-venv \
        vim ripgrep tree \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /uvx /usr/local/bin/
COPY --from=openfhe /opt/openfhe /opt/openfhe

# The venv lives outside the mounted repo (it never touches the host's .venv)
# and is always active. Wheel builds go to a cache outside the repo too, so
# host and container builds never share a CMake cache.
ENV CMAKE_PREFIX_PATH=/opt/openfhe \
    LD_LIBRARY_PATH=/opt/openfhe/lib \
    LDW_OPENFHE_STATIC=ON \
    VIRTUAL_ENV=/opt/venv \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/bin/python3 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    SKBUILD_BUILD_DIR=/home/dev/.cache/ldw-engine-build \
    PATH=/opt/venv/bin:$PATH \
    LANG=C.UTF-8

RUN groupadd -g ${GID} dev \
    && useradd -m -u ${UID} -g ${GID} -s /bin/bash dev \
    && mkdir -p /opt/venv /home/dev/.cache \
    && chown -R dev:dev /opt/venv /home/dev/.cache

COPY docker/dev-entrypoint.sh /usr/local/bin/ldw-dev-entrypoint

USER dev

# Pre-install the third-party Python dependencies from the lockfile; the two
# workspace packages are built from the mounted sources on first entry
COPY --chown=dev:dev pyproject.toml uv.lock /tmp/lock/
COPY --chown=dev:dev engine/pyproject.toml /tmp/lock/engine/
COPY --chown=dev:dev middleware/pyproject.toml /tmp/lock/middleware/
RUN cd /tmp/lock && uv sync --all-packages --no-install-workspace --frozen \
    && rm -rf /tmp/lock

ENTRYPOINT ["ldw-dev-entrypoint"]
CMD ["bash"]

# ---------------------------------------------------------------------------
FROM dev AS build

COPY --chown=dev:dev . /home/dev/src
WORKDIR /home/dev/src
RUN uv build --all-packages --wheel -o /home/dev/dist

# ---------------------------------------------------------------------------
FROM ubuntu:${UBUNTU_VERSION} AS runtime

# OpenFHE is linked statically into the engine module: only OpenMP's runtime
# and Python are needed
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        python3 libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN --mount=from=ghcr.io/astral-sh/uv:0.9.26,source=/uv,target=/usr/local/bin/uv \
    --mount=from=build,source=/home/dev/dist,target=/dist \
    uv venv /opt/venv --python /usr/bin/python3 \
    && uv pip install --python /opt/venv/bin/python --no-cache /dist/*.whl

RUN useradd -m -u 1000 ldw
USER ldw
ENV PATH=/opt/venv/bin:$PATH LANG=C.UTF-8
WORKDIR /data
ENTRYPOINT ["ldw"]
CMD ["--help"]
