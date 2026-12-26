FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS node
FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS tools
COPY --from=node /usr/local/bin/node /usr/local/bin/
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && apt-get update && apt-get install -y --no-install-recommends git curl \
 && rm -rf /var/lib/apt/lists/*
ARG TARGETARCH
RUN case "$TARGETARCH" in \
      amd64) arch=x64; sha=fc0f81522aceeabac47693d88389efa2bc517ce74c2c38fd6967819fcc6e4d3b ;; \
      arm64) arch=arm64; sha=3207fb5cdec448d479242c0f1a14f4f7bdfcad3a79209b5eb8f9003725e93711 ;; \
      *) exit 1 ;; \
    esac \
 && curl -fsSL --retry 3 "https://github.com/anomalyco/opencode/releases/download/v2.3.0/opencode-linux-$arch.tar.gz" -o /tmp/oc.tgz \
 && echo "$sha  /tmp/oc.tgz" | sha256sum -c - \
 && tar -xzf /tmp/oc.tgz -C /usr/local/bin opencode && rm /tmp/oc.tgz
RUN echo 'uv==0.11.6 --hash=sha256:bfb107b4dade1d2c9e572992b06992d51dd5f2136eb8ceee9e62dd124289e825 --hash=sha256:0b096311b2743b228df911a19532b3f18fa420bf9530547aecd6a8e04bbfaccd --hash=sha256:904d537b4a6e798015b4a64ff5622023bd4601b43b6cd1e5f423d63471f5e948' \
 | pip install --no-cache-dir --require-hashes --only-binary=:all: -r /dev/stdin

FROM tools AS pack
WORKDIR /work
COPY LICENSE ./
COPY plugins/synapse/bootstrap.py plugins/synapse/requirements.txt plugins/synapse/
COPY plugins/opencode/ plugins/opencode/
COPY src/synapse/skills/synapse-code-context/ src/synapse/skills/synapse-code-context/
COPY research/navigation/oc_0[2-7].py research/navigation/opencode_09x_09.py research/navigation/
RUN --network=none python -c 'from pathlib import Path; from research.navigation.oc_07 import stage; stage(Path("/out"))'

FROM tools
ENV HOME=/tmp/user UV_CACHE_DIR=/tmp/user/uv
USER 10001:10001
COPY plugins/synapse/requirements.txt /opt/pin.txt
RUN uv --no-config --no-python-downloads venv --no-project --python /usr/local/bin/python /tmp/user/cli \
 && uv --no-config --no-python-downloads pip install --no-build --link-mode copy \
    --default-index https://pypi.org/simple --python /tmp/user/cli -r /opt/pin.txt
COPY --from=pack /out/0.9.*.txt /opt/
# Resolve each rollback wheel in a separate environment before going offline.
RUN set -eu; for pin in /opt/0.9.*.txt; do \
    env="/tmp/user/$(basename "$pin" .txt)"; \
    uv --no-config --no-python-downloads venv --no-project --python /usr/local/bin/python "$env"; \
    uv --no-config --no-python-downloads pip install --no-build --link-mode copy \
        --default-index https://pypi.org/simple --python "$env" -r "$pin"; \
    done
WORKDIR /check
COPY --from=pack /out/synapse-opencode-0.2.0.tgz ./
COPY --from=pack /work/research/navigation/ research/navigation/
COPY --from=pack /out/0.9.3/synapse-opencode-0.2.0.tgz 0.9.3.tgz
COPY --from=pack /out/0.9.4/synapse-opencode-0.2.0.tgz 0.9.4.tgz
CMD ["python", "-B", "-m", "research.navigation.oc_07"]
