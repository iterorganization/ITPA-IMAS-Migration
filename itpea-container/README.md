# itpea-container: the ITPEA service in one container

One container with the landing site, the Data Explorer and the Parquet tables of the databases published
under CC BY 4.0 (`tau_e_hmode`, `p_lh_metal`). Read-only, no login: start it and open the browser.

The SimDB dashboard, the SimDB API and the MCP server are not part of it (yet); their links answer
"not in this container". `p_lh` and `tau_e_lmode` have no open licence and are never copied into the image.

## Files

```
prepare_data.py          copies the CC BY tables of a lake into data/ and filters explorer.json,
                         dictionary.json and _manifest.json to them (standard library only)
Dockerfile               stage 1 builds the site (Zensical), stage 2 serves it with nginx
Dockerfile.dockerignore  sends only landing/ sources, nginx.conf and data/ to the build
nginx.conf               read-only server: site, /data/, friendly 404 for the tools not included
Makefile                 data / image / run / check / stop
data/                    prepared data (not in git)
```

## Build and test

Needs Docker and a lake directory (the server's is `/srv/itpa-lake`). From the repository root:

```bash
make -C itpea-container data LAKE=/srv/itpa-lake   # CC BY tables + filtered JSON into itpea-container/data/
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
- Data Explorer: only `tau_e_hmode` and `p_lh_metal` in the dataset filter; plot, table and details work
- A Parquet link of a CC BY database downloads; those of `p_lh` and `tau_e_lmode` answer "not included"
