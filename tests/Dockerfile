# Verifier image: the pinned task image with the held-back tests baked in.
# tests/ is the build context; the agent never sees this container. The FROM
# tag matches task.toml's [environment].docker_image exactly.
FROM us-docker.pkg.dev/afterquery-compute/compute-images/gold-repo-truthlens-ai-powered-fake-news-detection-sys-a5av1x:v7

# Build the verifier as root. The environment image is the expert's own and may
# end on a non-root USER, which this stage would otherwise inherit - the chmod
# below and any package step would then fail. A Dockerfile cannot read the
# inherited USER, so it is not restored afterwards; root is also the right
# posture here, since the verifier is a separate container the agent never sees
# that has to apply the held-back test patch and write /logs.
USER root

# The grader is Python (tests/grader.py, invoked by tests/test.sh). The pinned
# base image for this project already ships python3, but fall back to a package
# manager if a future rebuild of the base ever drops it, so the build fails
# loudly here rather than as a silent collection error later.
RUN command -v python3 >/dev/null 2>&1 || \
    { { apt-get update && apt-get install -y --no-install-recommends python3 \
        && rm -rf /var/lib/apt/lists/*; } \
      || apk add --no-cache python3 \
      || microdnf -y install python3 || dnf -y install python3 || yum -y install python3 \
      || { echo "PLATFORM ERROR: no python3 and no apt-get/apk/dnf/yum to install it. The grader cannot run in this image."; exit 1; }; }

# This task's held-back tests need pytest (already in the pinned base image),
# the standard library, and the web stack the base image already installs for
# the FastAPI app (fastapi, uvicorn, python-jose, pydantic). The f2p suite
# drives src.api.app through fastapi.testclient and test.sh's D2 check starts
# uvicorn against it; both use packages the base image already ships. Nothing
# to pip install here.

COPY test.sh /tests/test.sh
COPY test.patch /tests/test.patch
COPY grader.py /tests/grader.py
COPY config.json /tests/config.json
RUN chmod +x /tests/test.sh
