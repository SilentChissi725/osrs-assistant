FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY tsconfig.json ./
COPY src ./src
# The image is not made if a test fails.
RUN npm test && rm dist/*.test.js && npm prune --omit=dev

FROM node:22-slim
WORKDIR /app
COPY --from=build /app/package.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist
ARG APP_VERSION=dev
ENV NODE_ENV=production APP_VERSION=$APP_VERSION
LABEL org.opencontainers.image.source=https://github.com/SilentChissi725/osrs-assistant \
      org.opencontainers.image.description="Private Discord assistant for Old School RuneScape"
# "nobody:users", the normal user for files on Unraid. The bot does not need root.
USER 99:100
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD ["node", "dist/healthcheck.js"]
CMD ["node", "dist/main.js"]
