FROM node:24.24.0-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS builder
WORKDIR /build
RUN npm install --ignore-scripts --no-fund --no-audit --global pnpm@11.25.0
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY apps/web/index.html ./
COPY apps/web/src src
RUN pnpm exec vite build

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS server
FROM scratch AS web
COPY --from=server /usr/bin/caddy /usr/bin/caddy
COPY --from=builder /build/dist /www
COPY deploy/images/Caddyfile /etc/Caddyfile
ENV XDG_CONFIG_HOME=/tmp/config XDG_DATA_HOME=/tmp/data HOME=/tmp
ARG REVISION
ARG VERSION
LABEL org.opencontainers.image.revision=$REVISION \
      org.opencontainers.image.version=$VERSION \
      org.opencontainers.image.source="https://github.com/RamonOliveira26/AgenteForge"
ENV AF_BUILD_REVISION=$REVISION AF_BUILD_VERSION=$VERSION
USER 65532:65532
STOPSIGNAL SIGTERM
EXPOSE 8080
CMD ["/usr/bin/caddy","run","--config","/etc/Caddyfile","--adapter","caddyfile"]
