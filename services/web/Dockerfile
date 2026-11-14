# Build context: the repo root (see docker-compose.yml).
# Phase 0 runs the Vite dev server; a production build comes with the chat (Phase 7).
FROM node:24-slim

# Run unprivileged. The app folder belongs to the node user so Vite can write its cache.
RUN mkdir /app && chown node:node /app
WORKDIR /app
USER node

COPY --chown=node:node services/web/package.json services/web/package-lock.json ./
RUN npm ci
COPY --chown=node:node services/web/ ./

EXPOSE 5173
CMD ["npm", "run", "dev"]
