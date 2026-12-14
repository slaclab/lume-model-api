# Shared base image

`ghcr.io/slaclab/lume-model-api-base` holds what every LUME model image needs and nothing
model-specific: Debian bookworm-slim, conda as the only Python, EPICS Base from conda-forge
and p4p from PyPI. The accelerator image (`slaclab/lcls-accelerator-online-models`) and the
photon image (`slaclab/lcls-photon-online-models`) build `FROM` it and install lume-model-api
and their own model packages on top.

| File | What it is |
|---|---|
| `Dockerfile` | the base image. Non-PyPI pins (Miniforge, Python, EPICS Base) are `ARG` defaults. |
| `constraints.txt` | PyPI pins shared by every side image, copied into the image at `/etc/lume-image/constraints.txt` |
| `smoke_base.sh` | checks run in CI against the built image, also copied to `/etc/lume-image/` |
| `smoke_side.py` | shared smoke test that each side repo's CI runs against its own image, shipped at `/etc/lume-image/smoke_side.py` |
| `pip_check.sh` | `pip check` that tolerates lume-pva's pcaspy and pvua requirements. Side Dockerfiles use it in place of a bare `pip check`. |
| `demo.Dockerfile` | the smallest side image (base, this checkout's lume-model-api, the demo model), so CI can run `smoke_side.py` |

## Build and test locally

amd64 only, matching the cluster.

```bash
docker build --platform linux/amd64 -t lume-model-api-base images/
docker run --rm --platform linux/amd64 lume-model-api-base bash /etc/lume-image/smoke_base.sh

docker build --platform linux/amd64 -f images/demo.Dockerfile -t lume-model-api-demo .
docker run --rm --platform linux/amd64 lume-model-api-demo python /etc/lume-image/smoke_side.py
```

## What a side image's CI runs

```bash
docker run --rm <side-image> python /etc/lume-image/smoke_side.py
```

It checks that pcaspy and pvua are absent, that `pip_check.sh` passes and that
`lume_pva.variables` imports. It then starts lume-model-api as an eval pod and as a live pod on
the synthetic source. It checks `/healthz`, the model list, an evaluate, that eval refuses
`machine-snapshot`, and two live stream frames. It also compares the served OpenAPI schema with
the `openapi.json` committed at the commit lume-model-api was installed from. `LUME_MODELS`
defaults to `demo`, and `SMOKE_STARTUP_TIMEOUT` (default 300 s) covers real models.

## Tags

CI (`.github/workflows/images.yml`) builds the base, runs `smoke_base.sh` and runs `smoke_side.py`
on the demo image for every PR that touches `images/`, `lume_model_api/`, `pyproject.toml`,
`openapi.json` or the workflow. The demo image installs this checkout's lume-model-api, so a
package or schema change is tested against the base too. It pushes:

- `sha-<7>` on a push to `main` that changes `images/` or the workflow, for dev testing before a
  release
- `<version>` when lume-model-api is tagged `v<version>`. Side images `FROM` this tag only.

Tags are never overwritten. The workflow fails rather than re-push an existing tag. The job
summary prints each tag with its digest, ready to copy into a side Dockerfile's `FROM`.

## Bumping a pin

1. Edit the `ARG` default in `Dockerfile` or the line in `constraints.txt`. A Miniforge bump
   also needs `MINIFORGE_SHA256`, from the release's `.sha256` file.
2. Build and run the smoke test locally, as above.
3. Open a PR. CI builds and smoke-tests it. Sara or Gopika reviews every `images/` PR.
4. After merge, CI pushes `sha-<7>`. Try it in a side image before tagging a release.
5. Tag lume-model-api `v<version>`. Each side repo then bumps its `FROM` tag and digest and
   its lume-model-api pin in one PR.

A constraints change affects every side image, because side builds apply this file as well as
their own. A side pin that disagrees with one here makes `pip install` fail, which is the
intended drift guard.

The Debian image is pinned by digest (`DEBIAN_IMAGE`), but `apt-get install` takes the current
bookworm packages at build time. A rebuild of the same commit can therefore pick up Debian
updates to the apt packages, never a different OS layer.

## Why conda-forge EPICS and not a source build

The Digital Twin built EPICS Base, a patched pvxs fork and p4p from source. A one-day spike on
2026-12-02 showed that conda-forge `epics-base` plus PyPI `p4p` 4.3.0 passes the same checks,
including the DT's `pva_leak` tests, and that the fork's channel-cache fix is in upstream pvxs
1.5.3, which p4p 4.3.0 bundles. Details are in the image plan (`shared-image-lineage-plan.md`,
section 3).

conda's `epics-base` activation script is not run in containers, so the `Dockerfile` sets
`EPICS_BASE`, `EPICS_HOST_ARCH`, `PATH` and `PYEPICS_LIBCA` itself.
