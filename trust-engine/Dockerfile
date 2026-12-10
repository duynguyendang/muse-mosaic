# Trust-engine image: Go service with manglekit linked in-process
# (pinned via trust-engine/go.mod; ManglekitVersion in adapter.go matches).
# Evaluation runs in memory by default — no mkit binary is shipped.
# TRUST_EVAL_MODE=cli remains available for local debugging only.

FROM golang:1.25-alpine AS build

WORKDIR /src
COPY trust-engine/go.mod trust-engine/go.sum ./
COPY trust-engine/*.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/trust-engine .

FROM alpine:3.22

RUN adduser -D -u 10001 app
WORKDIR /app
COPY --from=build /out/trust-engine /usr/local/bin/trust-engine
COPY trust-engine/policies ./policies
COPY data/mock/taxonomy ./taxonomy-baked
COPY trust-engine/entrypoint.sh /usr/local/bin/entrypoint.sh

ENV TAXONOMY_DIR=/app/taxonomy

EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
