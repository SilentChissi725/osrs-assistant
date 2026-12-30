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

FROM ${LLAMA_IMAGE}
COPY --from=build /usr/local/bin/node /usr/local/bin/node
WORKDIR /opt/osrs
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
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD ["node", "/opt/osrs/dist/healthcheck.js"]
# start.js runs as root only to prepare /data. The model and the bot run as user 99:100.
USER 0:0
ENTRYPOINT ["node", "/opt/osrs/dist/start.js"]
CMD []
