# Shared base image: ghcr.io/slaclab/lume-model-api-base
# OS, conda (the only Python), EPICS Base and p4p. Nothing model- or side-specific:
# the accelerator and photon images build FROM this and install lume-model-api themselves.
#
#   docker build --platform linux/amd64 -t lume-model-api-base images/
#   docker run --rm --platform linux/amd64 lume-model-api-base bash /etc/lume-image/smoke_base.sh
#
# EPICS comes from conda-forge epics-base plus PyPI p4p, not a source build. See the EPICS
# spike result in shared-image-lineage-plan.md section 3.
ARG MINIFORGE_VERSION=26.9.4-2
ARG PYTHON_VERSION=3.12
ARG EPICS_BASE_VERSION=7.0.10.0

FROM --platform=linux/amd64 debian:bookworm-slim
ARG MINIFORGE_VERSION
ARG PYTHON_VERSION
ARG EPICS_BASE_VERSION

LABEL org.opencontainers.image.source="https://github.com/slaclab/lume-model-api" \
      org.opencontainers.image.description="Shared base for LUME model images: conda Python, EPICS Base, p4p" \
      io.slac.lume-image.python="${PYTHON_VERSION}" \
      io.slac.lume-image.epics_base="${EPICS_BASE_VERSION}"

# git and build-essential are for the side images, which install git-URL packages and may
# build sdists. The rest is for debugging inside a pod.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        ca-certificates curl bzip2 git build-essential tzdata \
        procps iproute2 netcat-traditional dnsutils vim-tiny \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL -o /tmp/miniforge.sh \
        "https://github.com/conda-forge/miniforge/releases/download/${MINIFORGE_VERSION}/Miniforge3-${MINIFORGE_VERSION}-Linux-x86_64.sh" \
 && bash /tmp/miniforge.sh -b -p /opt/conda \
 && rm /tmp/miniforge.sh \
 && /opt/conda/bin/conda config --system --add channels conda-forge \
 && /opt/conda/bin/conda config --system --set channel_priority strict \
 && /opt/conda/bin/conda install -y "python=${PYTHON_VERSION}" pip "epics-base=${EPICS_BASE_VERSION}" \
 && /opt/conda/bin/conda clean -afy

# conda's epics-base activate.d script sets EPICS_BASE, EPICS_HOST_ARCH and PATH, but
# containers don't source it. PYEPICS_LIBCA points pyepics at EPICS Base's libca rather
# than the copy bundled in its wheel. App knobs (thread counts, LUME_*, EPICS addressing)
# belong in the side Dockerfiles and overlays, not here.
ENV PATH=/opt/conda/epics/bin/linux-x86_64:/opt/conda/bin:$PATH \
    EPICS_BASE=/opt/conda/epics \
    EPICS_HOST_ARCH=linux-x86_64 \
    PYEPICS_LIBCA=/opt/conda/epics/lib/linux-x86_64/libca.so \
    MALLOC_ARENA_MAX=2 \
    HDF5_USE_FILE_LOCKING=FALSE \
    TZ=America/Los_Angeles \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_ROOT_USER_ACTION=ignore

# pip_check.sh and smoke_side.py are for the side images, so each runs the version matching its base.
COPY constraints.txt pip_check.sh smoke_base.sh smoke_side.py /etc/lume-image/

RUN python -m pip install -c /etc/lume-image/constraints.txt p4p \
 && python -m pip check \
 && test "$(which python)" = /opt/conda/bin/python \
 && python -c "import p4p, p4p.server; print('p4p', p4p.__file__)"
