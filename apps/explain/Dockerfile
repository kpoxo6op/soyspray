FROM node:22-bookworm-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5 AS build
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY app/package.json app/package-lock.json ./
RUN npm ci
COPY app/ ./
RUN npm run build && npm test
RUN mkdir -p /opt && mv dist/posture /opt/posture
# A gzip copy beside every text file; nginx serves it as is (gzip_static in nginx.conf).
RUN find dist -type f \( -name '*.html' -o -name '*.js' -o -name '*.css' \) -exec gzip -9 -n -k {} +

FROM nginxinc/nginx-unprivileged:1.30-alpine@sha256:ee7b7bc02a4af72c98d4365151f92d9b380c482c48d8c84bbbe44bd3192ba463
USER root
RUN apk add --no-cache python3
COPY app/posture/server.py /opt/posture.py
COPY --from=build /opt/posture /opt/posture
ARG SOURCE_REVISION=unknown
LABEL org.opencontainers.image.source="https://github.com/kpoxo6op/soyspray" \
      org.opencontainers.image.revision="${SOURCE_REVISION}"
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /build/dist/ /usr/share/nginx/html/
USER 101:101
EXPOSE 8080
