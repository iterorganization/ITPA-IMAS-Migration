# Landing page for itpea-db.iter.org

A static page plus a small nginx reverse proxy that puts the whole service behind one host and port:

| Path | Served by |
|---|---|
| `/` | this landing page (built from `content/`) |
| `/dashboard/` | SimDB dashboard (default `host.docker.internal:80`) |
| `/scenarios/api/` (also `/api`, `/scenarios`, `/swaggerui`) | SimDB server (default `host.docker.internal:5000`), with the prefix stripped and passed as `X-Forwarded-Prefix` |
| `/explore/` | explorer page (`content/explore/`, template `overrides/explorer.html`): filters, scatter plot and table of every time slice, from `/data/explorer.json`; each point links to `/dashboard/uuid/<uuid>`. Plotly is self-hosted in `content/explore/vendor/` (MIT) |
| `/mcp` | MCP server for AI agents (`../itpea-mcp`) |
| `/data/` | Parquet tables of the migrated datasets (`/srv/itpa-lake`, written by [`../lake`](../lake/README.md)), GET only |

`nginx/templates/internal.conf.template` adds a read-only SimDB API on port 8090, reachable only from
containers on the `itpea-landing` Docker network (the lake exporter);

The API rules copy the SimDB dashboard's own proxy
(`docker/nginx/templates/snippets/location-simdb_proxy.conf.template` in SimDB-Dashboard),
so the API behaves the same as through `/dashboard/`.

API access rules: `nginx/templates/simdb-acl.conf.template`. The site-specific entries live on the VM in
`/etc/itpea-landing/acl/*.map` (not in git); apply changes with `sudo make update`.

## Layout

```
content/index.md                the page, in Markdown (edit this to change the page)
content/pipeline.md, tables.md, mcp.md, notebooks.md   documentation pages (Ingestion pipeline, Parquet tables,
                                AI assistants, Notebooks); the home page lists the databases and the tools
content/explore/                the Data Explorer: index.md (page), explore.js, vendor/ (Plotly)
content/stylesheets/            extra.css (styling on top of the Zensical theme), explore.css (explorer)
overrides/explorer.html         the explorer page template: theme header, then the full-window workspace
zensical.toml                   site name, menu, theme; requirements.txt: Zensical version
nginx/templates/                upstreams + HTTP server, envsubst-processed at container start
nginx/snippets/locations.conf   routes (/, /dashboard/, /scenarios/api/, /data/), shared by HTTP and HTTPS
nginx/https/https.conf          optional HTTPS server (443)
docker-compose.yml              nginx:1.27-alpine, publishes LANDING_PORT (default 8081)
docker-compose.https.yml        optional overlay: publishes 443 and mounts the TLS certificate
itpea-landing.service           systemd unit (runs docker compose from /opt/itpea-landing)
itpea-landing.env.example       ports/hosts, installed as /etc/itpea-landing/itpea-landing.env
Makefile                        site (build) / install / update / uninstall
```

## Install on the server VM

Prerequisites: the SimDB server (`simdb-server.service`, port 5000) and dashboard
(`simdb-dashboard.service`, port 80) are running. The landing page listens on port 8081, so open
it in the VM firewall and point the F5 for `itpea-db.iter.org` at `<vm-ip>:8081`.
(If the F5 points at port 80 instead, visitors land directly on the dashboard.)

```bash
git clone https://github.com/iterorganization/ITPA-IMAS-Migration.git
cd ITPA-IMAS-Migration/landing
sudo make install
sudo systemctl start itpea-landing
curl -s http://localhost:8081/healthz     # ok
sudo firewall-cmd --add-port=8081/tcp --permanent && sudo firewall-cmd --reload
```

If the dashboard or SimDB use other ports, set them in `/etc/itpea-landing/itpea-landing.env`
and run `sudo systemctl restart itpea-landing`.

## HTTPS listener (F5 forwarding to the backend on 443/TCP)

The F5 for `itpea-db.iter.org` forwards to the backend over HTTPS on port 443. Enable the
HTTPS listener next to the HTTP one:

```bash
sudo make -C landing update             # copies the https files to /opt/itpea-landing
sudo make -C landing tls-selfsigned     # /etc/itpea-landing/tls/server.{crt,key}, kept if present
echo 'COMPOSE_FILE=docker-compose.yml:docker-compose.https.yml' | sudo tee -a /etc/itpea-landing/itpea-landing.env
sudo systemctl restart itpea-landing
curl -sk https://localhost/healthz      # ok
sudo firewall-cmd --add-port=443/tcp --permanent && sudo firewall-cmd --reload
```

The F5 terminates the public TLS and normally does not verify the backend certificate, so a
self-signed one is enough; if IT requires a CA-signed certificate, put it in
`/etc/itpea-landing/tls/server.crt` and `server.key` instead.

## Update the page

Edit `content/index.md` (Markdown), commit, then on the VM:

```bash
git pull
sudo make -C landing update     # builds the page, copies it and nginx/ to /opt/itpea-landing, reloads
```

The page is built with [Zensical](https://zensical.org) into `dist/itpea-landing/` (not in git). `make site`
uses `zensical` when it is installed, otherwise a temporary `python:3.13-slim` container, so the server needs
only Docker. To preview while editing, with Zensical installed (`pip install -r landing/requirements.txt`):

```bash
zensical serve --config-file landing/zensical.toml     # http://127.0.0.1:8000/, reloads on save
```

## Run locally

```bash
cd landing
make up                         # builds the page, then http://localhost:8081/
make down
```
