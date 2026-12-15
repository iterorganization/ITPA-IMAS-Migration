# syntax=docker/dockerfile:1
# itpea-container image: landing site + Data Explorer + Parquet tables of the CC BY databases, read-only, no login.
# Build from the repository root after `make -C itpea-container data`:  docker build -f itpea-container/Dockerfile -t itpea-container .

# 1. Build the site (Markdown -> HTML) with Zensical.
FROM python:3.13-slim AS site
WORKDIR /src
COPY landing/requirements.txt landing/zensical.toml ./
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements.txt
COPY landing/content content
COPY landing/overrides overrides
RUN zensical build --clean --strict --config-file zensical.toml

# 2. Serve it with nginx, with the prepared data (itpea-container/data, see prepare_data.py).
FROM nginx:1.27-alpine
LABEL org.opencontainers.image.title="ITPEA container" \
      org.opencontainers.image.description="ITPA databases in IMAS: landing site, Data Explorer and Parquet tables (CC BY 4.0 databases only)" \
      org.opencontainers.image.source="https://github.com/iterorganization/ITPA-IMAS-Migration"
COPY itpea-container/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=site /src/dist/itpea-landing /usr/share/nginx/html
COPY itpea-container/data /usr/share/nginx/data
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
