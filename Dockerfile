# The model server (llama.cpp, server-cuda). A fixed version, so that an update of the bot does not download it again.
# This version worked on the RTX 2000E on 2026-12-29. To change it, test the new version on the server first.
ARG LLAMA_IMAGE=ghcr.io/ggml-org/llama.cpp@sha256:c86fa61ea944d5a68a27d83233419965f3db31ffb688e202bbbfd5b8958a4b98

FROM node:22-slim AS build
WORKDIR /build
COPY bot/package.json bot/package-lock.json ./
RUN npm ci
COPY bot/tsconfig.json ./
COPY bot/src ./src
# The image is not made if a test fails.
RUN npm test && rm dist/*.test.js && npm prune --omit=dev

# The same base as the final image, so that the Python libraries fit.
FROM ${LLAMA_IMAGE} AS python
USER 0:0
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip openssl && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/osrs/wiki-sync
COPY wiki-sync/requirements.txt ./
COPY api/requirements.txt /opt/osrs/api/
RUN pip3 install --no-cache-dir --only-binary=:all: --target /opt/osrs/python -r requirements.txt -r ../api/requirements.txt
COPY wiki-sync ./
COPY api /opt/osrs/api
COPY tests/samples /opt/osrs/tests/samples
ENV PYTHONPATH=/opt/osrs/python
RUN python3 -m unittest && (cd ../api && PYTHONPATH=/opt/osrs/python:/opt/osrs/wiki-sync python3 -m unittest) && rm -rf tests ../api/tests \
    && find . ../api -name __pycache__ -prune -exec rm -r {} +

FROM ${LLAMA_IMAGE}
USER 0:0
RUN apt-get update && apt-get install -y --no-install-recommends python3 openssl && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/node /usr/local/bin/node
WORKDIR /opt/osrs
COPY --from=python /opt/osrs/python ./python
COPY --from=python /opt/osrs/wiki-sync ./wiki-sync
COPY --from=python /opt/osrs/api ./api
COPY --from=build /build/package.json ./
COPY --from=build /build/node_modules ./node_modules
COPY --from=build /build/dist ./dist
ARG APP_VERSION=dev
ENV NODE_ENV=production \
    APP_VERSION=$APP_VERSION \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    LLAMA_ARG_HF_REPO=unsloth/gemma-4-12B-it-qat-GGUF:UD-Q4_K_XL \
    LLAMA_ARG_CTX_SIZE=16384
LABEL org.opencontainers.image.source=https://github.com/SilentChissi725/osrs-assistant \
      org.opencontainers.image.description="Discord assistant for Old School RuneScape, with its own language model"
# Only the upload server listens for other computers.
EXPOSE 8443
# "docker exec OSRS-Assistant assistant-check" shows how the model thinks and answers, with an invented player.
RUN printf '#!/bin/sh\ninstall -d -o 99 -g 100 /data/Check && cd /opt/osrs/api && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/osrs/python:/opt/osrs/wiki-sync exec setpriv --reuid 99 --regid 100 --clear-groups python3 -m assistant.check "$@"\n' > /usr/local/bin/assistant-check && chmod 755 /usr/local/bin/assistant-check
# "docker exec OSRS-Assistant assistant-compare" asks two models the same questions. The answers go to /data/Compare.
RUN printf '#!/bin/sh\ninstall -d -o 99 -g 100 /data/Compare && cd /opt/osrs/api && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/osrs/python:/opt/osrs/wiki-sync exec setpriv --reuid 99 --regid 100 --clear-groups python3 -m assistant.compare "$@"\n' > /usr/local/bin/assistant-compare && chmod 755 /usr/local/bin/assistant-compare
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD ["node", "/opt/osrs/dist/healthcheck.js"]
# start.js runs as root only to prepare /data. All other programs run as user 99:100.
USER 0:0
ENTRYPOINT ["node", "/opt/osrs/dist/start.js"]
CMD []
