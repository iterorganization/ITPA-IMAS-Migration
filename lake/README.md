# ITPA Parquet lake on the server VM

A daily job that turns the migrated datasets in SimDB into one Parquet table per dataset (one row per
time slice), served read-only by the landing page at `https://itpea-db.iter.org/data/<dataset>.parquet`.
Notebooks read it with `sc.load_lake("<dataset>")` instead of querying SimDB pulse by pulse.

```
SimDB server :5000 ◄── landing nginx :8090 (internal, GET only, fixed user lake-exporter)
                                ▲
                              exporter container (itpa-lake-sync.service, daily timer)
                                │  notebooks/export_lake.py: only new pulses, removes deleted/replaced
                                ▼
                         /srv/itpa-lake ──► landing nginx /data/ ──► F5 ──► notebooks
```

- **Metadata** comes from the SimDB API through the landing nginx's internal port (`landing/nginx/templates/internal.conf.template`).
  It is reachable only from containers on the `itpea-landing` Docker network, accepts only GET/HEAD and sends SimDB
  the user `lake-exporter`, so the exporter cannot change SimDB.
- **Per-slice values** of multi-slice pulses come from the same metadata: SimDB keeps a numeric array's values in its
  JSONB metadata (`{min, max, values}`) when the pulse was uploaded with `keep_values`. No IMAS files are
  read, so SimDB's upload folder is not mounted.
- **Typed, self-describing tables**: each table is written with explicit column types (IMAS DD type, or the
  crosswalk's `csv_dtype` for `unmapped.*`) and each column's description, unit, DD path and source column in the
  Parquet field metadata (`notebooks/lake_dictionary.py`). The same is written to `dictionary.json` (served at
  `/data/dictionary.json`, for Python users and AI agents). Descriptions of IMAS columns are the exact DD documentation of the version the data
  was written with (DD 4.1.1); the crosswalk CSVs are copied into the image for the source columns and notes.
- **Explorer data**: each sync that changed a dataset also writes `explorer.json` (one row per time slice of all
  datasets, ~15 common summary quantities, each dataset's selection flag), read by the landing page's `/explore/`.
- **Sync** is incremental by UUID (see `notebooks/export_lake.py`): a re-pushed pulse gets a new UUID and replaces the
  old one; deleted pulses disappear at the next run. Tables are replaced atomically, so `/data/` never serves a
  partial file. `/data/_manifest.json` records when each dataset was synced.

## Layout

```
Dockerfile, Dockerfile.dockerignore   exporter image (Python 3.12, imas-python, SimDB from git, pyarrow, duckdb)
simdb-client.cfg                      SimDB client config in the image (remote itpa-internal)
docker-compose.yml                    one sync run: mounts, user, resource limits
itpa-lake-sync.service / .timer       systemd: oneshot sync, daily at 03:00 (+ up to 30 min)
itpa-lake.env.example                 installed as /etc/itpa-lake/itpa-lake.env
Makefile                              install / update / sync / full / status / logs / uninstall
```

Install and update steps: [DEPLOY.md](DEPLOY.md).
