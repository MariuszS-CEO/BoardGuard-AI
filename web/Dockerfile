# syntax=docker/dockerfile:1.7
FROM node:20-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
LABEL org.opencontainers.image.title="boardguard-web" \
      org.opencontainers.image.description="BoardGuard AI web app" \
      org.opencontainers.image.source="https://github.com/MariuszS-CEO/BoardGuard-AI" \
      org.opencontainers.image.licenses="MIT"
# API_UPSTREAM / NGINX_RESOLVER are substituted into the template at container start.
ENV API_UPSTREAM=http://api:8000 NGINX_RESOLVER=127.0.0.11
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 8080
