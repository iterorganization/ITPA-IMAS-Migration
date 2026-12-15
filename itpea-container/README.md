# itpea-container: the ITPEA service in one container

One container with the landing site, the Data Explorer and the Parquet tables of the four databases.
Read-only, no login: start it and open the browser.

The SimDB dashboard, the SimDB API and the MCP server are not part of it (yet); their links answer
"not in this container".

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
