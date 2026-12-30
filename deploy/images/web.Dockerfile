FROM node:24.24.0-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS builder
WORKDIR /build
RUN npm install --ignore-scripts --no-fund --no-audit --global pnpm@11.25.0
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts
COPY apps/web/index.html ./
COPY apps/web/src src
RUN pnpm exec vite build

FROM golang:alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS server
WORKDIR /src
COPY deploy/images/static.go deploy/images/static_test.go ./
ENV CGO_ENABLED=0 GOCACHE=/tmp/go-cache GOTOOLCHAIN=local
RUN --network=none --mount=type=tmpfs,target=/tmp go test -p 2 static.go static_test.go && \
    go build -p 2 -trimpath -o /console static.go
FROM scratch AS web
COPY --from=server /console /console
COPY --from=builder /build/dist /www
ARG REVISION
ARG VERSION
LABEL org.opencontainers.image.revision=$REVISION \
      org.opencontainers.image.version=$VERSION \
      org.opencontainers.image.source="https://github.com/RamonOliveira26/AgenteForge"
ENV AF_BUILD_REVISION=$REVISION AF_BUILD_VERSION=$VERSION
USER 65532:65532
STOPSIGNAL SIGTERM
EXPOSE 8080
CMD ["/console"]
