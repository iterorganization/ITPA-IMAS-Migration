# itpea-container: the ITPEA service in one container

One container with the landing site, the Data Explorer and the Parquet tables of the four databases.
Read-only, no login: start it and open the browser.

The single image has no SimDB dashboard, SimDB API or MCP server (their links answer "not in this container");
the full stack below adds them.

**Licences.** `tau_e_hmode` and `p_lh_metal` are CC BY 4.0. `p_lh` and `tau_e_lmode` have no open licence yet:
an image with them (the default, `DATASETS=all`) is for local and internal use only and must not be
published. To build a publishable image, prepare the data with `DATASETS=open` (CC BY databases only).

## Files

```
prepare_data.py          copies the tables of a lake into data/ (all four, or `open`: the CC BY ones) and
                         filters explorer.json, dictionary.json and _manifest.json to them (standard library only)
Dockerfile               stage 1 builds the site (Zensical), stage 2 serves it with nginx
Dockerfile.dockerignore  sends only landing/ sources, nginx.conf and data/ to the build
nginx.conf               read-only server: site, /data/, friendly 404 for the tools not included
sample_data.py           synthetic data instead, to build and test without real data (CI)
check.sh                 checks the main URLs of a running container; fails on any unexpected status
Makefile                 data / data-archive / sample / image / run / check / stop
data/                    prepared data (not in git)
```

## Build and test

Needs Docker and a lake directory (the server's is `/srv/itpa-lake`). From the repository root:

```bash
make -C itpea-container data LAKE=/srv/itpa-lake   # all four databases into itpea-container/data/ (DATASETS=open: CC BY only)
make -C itpea-container image                      # docker build (add sudo if your Docker needs it)
make -C itpea-container run                        # http://localhost:8080/
make -C itpea-container check                      # status of the main URLs (200 expected, 404 for what is not included)
make -C itpea-container stop
```

To try the image on another computer (e.g. a laptop with Docker), without the repository or any data:

```bash
docker save itpea-container:local | gzip > itpea-container.tar.gz     # where it was built
docker load < itpea-container.tar.gz                             # on the other computer
docker run --rm -p 8080:80 itpea-container:local                 # then open http://localhost:8080/
```

## What to check in the browser

- Home page, the database table, the pages in the menu
- Data Explorer: the included databases in the dataset filter; plot, table and details work
- The Parquet links of the included databases download; the others answer "not included"

## Built by GitHub Actions

`.github/workflows/itpea-container.yml` builds the image and runs `check.sh` on every pull request that changes
the site or this folder, and on pushes to `develop`. Without data it uses `sample_data.py` (synthetic numbers):
the image is checked but not published.

To publish the image with real data (`ghcr.io/<owner>/itpea-container`, tags `develop`, `latest`, `sha-…`, and
`1.0` for a tag `itpea-container-v1.0`):

1. Prepare the data where the lake is, **CC BY databases only**, and pack it:
   `make -C itpea-container data LAKE=/srv/itpa-lake DATASETS=open && make -C itpea-container data-archive`
2. Create a GitHub release (e.g. tag `itpea-container-data-2026-12-15`) and attach
   `itpea-container/itpea-container-data.tar.gz` to it. Anyone who can read the repository can download it:
   the data owners must agree, as for the image itself.
3. Set the repository variable `ITPEA_CONTAINER_DATA_TAG` to that tag (Settings → Secrets and variables →
   Actions → Variables), or give it as `data_tag` when running the workflow by hand (Actions → Run workflow).

The first published image is private: make the package public in its settings on GitHub if it should be
pulled without logging in. Each image records the data release it contains (label `itpea.data-release`).

The workflow never publishes an image whose data contains `p_lh` or `tau_e_lmode` (listed as `restricted`
in `_manifest.json`): it builds and checks it, then stops with a warning. The repository is public, so do
not attach data with those two databases to a release either.

## Full stack: everything (compose.yml)

`compose.yml` adds the SimDB dashboard, the SimDB API with a **snapshot of the production SimDB** (all entries
and their IMAS HDF5 files) and the MCP server, behind the same nginx on one port. No login, read-only: only
the web container publishes a port, and it lets only GET/HEAD through to the dashboard and the API.

```
web        itpea-container image with nginx-stack.conf: site, explorer, /data/, and proxies to:
simdb      SimDB server (published SimDB image, authentication none, snapshot files inside)
simdb-db   PostgreSQL with the snapshot dump, restored on first start, personal data removed (90-sanitize.sql)
redis      needed by the SimDB server
dashboard  SimDB dashboard (image built from SimDB-Dashboard, as on the server)
mcp        itpea-mcp, no login, with the Parquet tables inside
```

On the server VM (it has the production SimDB, the dashboard and itpea-mcp images):

```bash
cd ~/ITPA-IMAS-Migration/itpea-container
make data LAKE=/srv/itpa-lake                       # Parquet tables (all four databases)
sudo make snapshot                                  # production SimDB database dump → snapshot/ (files: mounted)
sudo docker ps --filter name=simdb-systemd-web --format '{{.Image}}'   # the production SimDB image
sudo make stack-build SIMDB_IMAGE=<that image>      # same SimDB version as production
sudo make stack-up PORT=8080                        # first start restores the database (minutes)
make stack-check PORT=8080                          # 200 for site/data/dashboard/API/MCP, 403 for writes
sudo make stack-down
```

On the VM the SimDB container reads the production upload folder directly, read-only (`compose.vm.yml`), so no
copy of the HDF5 files is needed. A portable stack needs them inside the image: `sudo make snapshot
SNAPSHOT_FILES=yes` copies them, and the build needs about three times their size free; do that on a machine with
enough disk, not on the server. `sudo make stack-save` writes all the stack's images to `itpea-container-stack.tar.gz`; on another computer:
`docker load -i itpea-container-stack.tar.gz` and `docker compose -f compose.yml up -d` (with this folder's
`compose.yml`), then open http://localhost:8080/.

The snapshot holds every entry of the production SimDB, including `p_lh` and `tau_e_lmode`: the stack and its
saved images are for internal use only. Personal data (watchers' e-mail addresses, uploaders' names) is removed
when the database is restored; `snapshot/` itself still contains it and stays on the server (mode 0700).
