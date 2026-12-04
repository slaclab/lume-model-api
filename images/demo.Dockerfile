# Smallest side image: the base plus lume-model-api from this checkout, hosting the demo model.
# CI builds it to run smoke_side.py against each base change. Build context = repo root:
#
#   docker build --platform linux/amd64 -f images/demo.Dockerfile -t lume-model-api-demo .
#   docker run --rm --platform linux/amd64 lume-model-api-demo python /etc/lume-image/smoke_side.py
ARG BASE_IMAGE=lume-model-api-base
FROM ${BASE_IMAGE}

COPY pyproject.toml README.md openapi.json /src/
COPY lume_model_api/ /src/lume_model_api/

# The same two lines a side Dockerfile uses, with a local path in place of the git tag.
RUN python -m pip install -c /etc/lume-image/constraints.txt /src \
 && python -m pip install -c /etc/lume-image/constraints.txt --no-deps lume-pva \
 && bash /etc/lume-image/pip_check.sh

# Installed from a path, so pip records no commit to fetch the schema from.
ENV SMOKE_OPENAPI=/src/openapi.json
