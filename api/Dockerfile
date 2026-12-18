# syntax=docker/dockerfile:1.7
# Build from the repository root:  docker build -f api/Dockerfile --target api .
# One image per target (api, worker). Migration and bootstrap tasks reuse the api image with another command.
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
ARG UV_VERSION=0.11.32

# checkov:skip=CKV_DOCKER_7:The base image is an ARG whose default is a pinned 3.12 slim tag; the scanner cannot resolve ARGs.
FROM ${PYTHON_IMAGE} AS builder
ARG UV_VERSION
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PIP_NO_CACHE_DIR=1
RUN pip install "uv==${UV_VERSION}"
WORKDIR /build
COPY api/pyproject.toml api/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

FROM ${PYTHON_IMAGE} AS runtime
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
# WeasyPrint needs pango and fonts. No shell tools beyond the base image are added.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig fonts-dejavu-core shared-mime-info \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv
# RDS CA bundle so database URLs can use ssl=verify-full (asyncpg reads PGSSLROOTCERT).
# The bundle is fetched over HTTPS without a pinned checksum; add --checksum=sha256:<digest> once reviewed.
# checkov:skip=CKV_DOCKER_4:ADD is needed to fetch a remote file with --chmod; the file is a public CA bundle.
ADD --chmod=0644 https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem /etc/ssl/rds/global-bundle.pem
ENV PGSSLROOTCERT=/etc/ssl/rds/global-bundle.pem
WORKDIR /app
COPY api/alembic.ini ./
COPY api/app ./app
COPY api/migrations ./migrations
COPY api/db ./db
COPY api/scripts/seed.py api/scripts/retention.py ./scripts/
COPY infra/scripts/rds_bootstrap.py ./rds_bootstrap.py
USER 10001:10001

FROM runtime AS api
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]
# Proxy headers are trusted only from FORWARDED_ALLOW_IPS (the ALB subnets in AWS), never from "*".
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

FROM runtime AS worker
# checkov:skip=CKV_DOCKER_2:The worker has no HTTP port; ECS and compose track it by process exit and the SQS DLQ alarm.
CMD ["python", "-m", "app.jobs.worker"]
