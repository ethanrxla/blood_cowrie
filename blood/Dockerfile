# SPDX-License-Identifier: BSD-3-Clause
# Build from the repository root with -f blood/Dockerfile.
FROM rust:1.96-slim-trixie@sha256:31ee7fc65186be7e0e0ccb3f2ca305f14e4739e7642a1ae65753aa5d7b874523 AS tools
ARG TARGETARCH
RUN test "$TARGETARCH" = amd64 || { echo "Only linux/amd64 is validated" >&2; exit 1; }
RUN apt-get update && apt-get install -y --no-install-recommends clang git python3 \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6 \
    https://github.com/anomalyco/blood/releases/download/v0.0.26/blood-0.0.26-linux-x86_64.tar.gz /tmp/blood.tar.gz
RUN mkdir /opt/blood && tar -xzf /tmp/blood.tar.gz -C /opt/blood && rm /tmp/blood.tar.gz
ENV PATH="/opt/blood:${PATH}"
WORKDIR /build/blood
COPY blood/package.blood blood/package.lock ./
RUN blood pkg lock && grep -q '5e39bf1df33b6f948a10ad29dc8060682bf0233d' package.lock

FROM tools AS build
COPY blood/transport-rs/ transport-rs/
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/build/blood/transport-rs/target \
    cargo build --locked --release --manifest-path transport-rs/Cargo.toml \
    && install -Ds transport-rs/target/release/cowrie-bridge /image/bin/cowrie-bridge
COPY src/cowrie/ /build/src/cowrie/
COPY blood/tools/ tools/
COPY blood/src/ src/
RUN BLOOD_CPU=generic python3 tools/build.py --entry cowrie.main -o /image/bin/cowrie \
    && strip /image/bin/cowrie
RUN set -e; for lib in $(ldd /image/bin/* | awk '/=> \//{print $3} $1 ~ /^\// && NF > 1 {print $1}'); do \
        cp -L --parents "$lib" /image; done; \
    install -d -o 10001 -g 10001 -m 0700 /image/log /image/state

FROM scratch
COPY --from=build /image/ /
USER 10001:10001
ENV TOKIO_WORKER_THREADS=2
EXPOSE 2322
HEALTHCHECK --interval=5s --timeout=3s --retries=1 CMD ["/bin/cowrie", "--config", "/state/cowrie.toml", "--log-health"]
ENTRYPOINT ["/bin/cowrie-bridge", "--decoy", "/state/cowrie.toml"]
