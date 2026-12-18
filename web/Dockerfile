# syntax=docker/dockerfile:1.7
# Build from the repository root:  docker build -f web/Dockerfile --target runtime .
# Targets: dev (Vite dev server for compose), build (static files), runtime (nginx, non-root, port 8080).
# In AWS the SPA is served from S3 + CloudFront; the runtime image is for local preview and image scanning.
ARG NODE_IMAGE=node:22-alpine
ARG NGINX_IMAGE=nginxinc/nginx-unprivileged:1.27-alpine

# checkov:skip=CKV_DOCKER_7:The base image is an ARG whose default is a pinned tag; the scanner cannot resolve ARGs.
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --ignore-scripts

FROM deps AS dev
COPY web/ ./
USER node
EXPOSE 5173
CMD ["npx", "vite", "--host", "0.0.0.0", "--port", "5173"]

FROM deps AS build
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
COPY web/ ./
RUN npm run build

FROM ${NGINX_IMAGE} AS runtime
COPY --from=build /app/dist /usr/share/nginx/html
COPY infra/docker/nginx.conf /etc/nginx/conf.d/default.conf
USER 101
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=4s --retries=3 CMD ["wget", "-q", "--spider", "http://127.0.0.1:8080/healthz"]
