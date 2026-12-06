FROM node:22-alpine

WORKDIR /app

ARG NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
ENV NEXT_PUBLIC_API_BASE_URL=${NEXT_PUBLIC_API_BASE_URL} \
    NEXT_TELEMETRY_DISABLED=1

COPY packages/contracts /app/packages/contracts
COPY packages/design-tokens /app/packages/design-tokens
COPY apps/web /app/apps/web

RUN npm --prefix apps/web ci && \
    npm --prefix apps/web run build && \
    chown -R node:node /app

USER node

EXPOSE 3000

CMD ["node", "apps/web/node_modules/next/dist/bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
