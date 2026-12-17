# itpa-imas-migration

This code was extracted from the migration workstream of a fork of IMAS `IDStools` (https://github.com/fionncur/IDStools)

## Layout

```
src/itpa_imas_migration/
    idsmigration.py        # the migration script (CSV -> summary IDS + SimDB manifest)
    generate_crosswalk.py  # authors/regenerates crosswalk workbooks with live DD lookups
docs/                      # migration.md (idsmigration reference), data logbook
resources/mappings/        # crosswalk workbooks (canonical) + csv/ projections
resources/input/           # source CSV databases (untracked)
notebooks/                 # analysis notebooks
```

## Installation

```bash
python -m venv .venv
.venv/Scripts/activate      # Windows
pip install -e .
```

The migration reference (crosswalk specification, SimDB ingestion) is in
[docs/migration.md](docs/migration.md).

## Ingesting into a SimDB server

`idsmigration --remote <name>` sends one entry per pulse straight to a SimDB server from your simdb
configuration (`simdb remote config list`), metadata only (no files are written or uploaded). Numeric
arrays keep all their per-slice values (`{min, max, values}`), so the server needs a SimDB with
`keep_values = True` in its `[server]` configuration; the run stops before sending anything otherwise:

```bash
idsmigration -e p_lh_metal -d nfae39f2supp2.csv -m p_lh_metal_crosswalk.xlsx --remote itpa
```

`-e` is the dataset alias (`p_lh_metal`, `p_lh`, `tau_e_hmode`, `tau_e_lmode`), used as the SimDB `dataset`
value and alias prefix. It can be left out: it defaults to `database.alias` in the crosswalk's sidecar, and a
value that does not match it is rejected.

Pulses already on the server are skipped; `--replace` deletes and re-sends them, which needs the
server's `admin` role. `--uploaded-by` sets the recorded uploader (default: your login name).

To remove a whole dataset from the server, e.g. one uploaded under a former name (`tc26`, `2008`, `hmode`,
`lmode`), use `delete_simdb_datasets`. It only lists the entries unless `--yes` is given, deletes only
aliases starting with `<dataset>/` or `<dataset>-`, and needs the server's `admin` role:

```bash
python -m itpa_imas_migration.delete_simdb_datasets --remote itpa tc26 2008 hmode lmode        # dry run
python -m itpa_imas_migration.delete_simdb_datasets --remote itpa tc26 2008 hmode lmode --yes  # delete
```

Deleted entries cannot be recovered: upload the replacements first and check the dry-run counts.

Through the F5 (`--firewall F5`) the SimDB client sends no SimDB username, so the server sees `anonymous` and
refuses deletes. Run the script on the server VM instead, against `http://localhost:5000` with the built-in `admin`
user (password: `admin_password` in the server's `simdb.cfg`). It only needs the `simdb` package (Python >= 3.11):
`simdb remote config new itpa-local http://localhost:5000 --username admin`, then
`python src/itpa_imas_migration/delete_simdb_datasets.py --remote itpa-local tc26 2008 hmode lmode [--yes]`.

## Analysis notebooks

The notebooks read the Parquet lake described below: one table per dataset, built daily from the SimDB server
and downloaded by `notebooks/_simdb_common.py` only when it changed. Each notebook names its server in its setup
cell (`SIMDB_REMOTE = "itpa"`, a remote from `simdb remote config list`, whose F5 login is reused) and opens it with
`db = sc.get_lake(SIMDB_REMOTE)`. `sc.query_dataset` / `sc.query_selected` and `sim.meta_dict()` then work as with
SimDB, from the table. To query SimDB directly instead, use `db = sc.get_db(SIMDB_REMOTE)`:

Each entry is one pulse, read entirely from its SimDB metadata. SimDB stores a
numeric array as `{min, max, values}` when it was uploaded with `keep_values`, so a pulse with several
time-slices gets its full per-slice arrays; an entry uploaded without it has only `{min, max}`, and
`meta_dict()` raises for it unless it is a single time-slice pulse.

### Parquet lake

`notebooks/export_lake.py` turns a dataset into one Parquet table (one row per
time slice, columns named like `global_quantities.ip.value`, plus `simdb_alias`/`simdb_uuid`), updating only the
pulses that changed. On the server VM it runs daily and the tables are served at
`https://itpea-db.iter.org/data/<dataset>.parquet` ([`lake/`](lake/README.md)). In a notebook:

```python
df = sc.load_lake(sc.P_LH_METAL)   # $ITPA_LAKE if set, else the server's /data/ (re-downloaded only when changed)
```

Every column is described in `https://itpea-db.iter.org/data/dictionary.json` (IMAS DD documentation, unit, type,
source column, crosswalk status and notes, share filled) and in each file's Parquet metadata:
`pq.read_schema(path).field(name).metadata`. Both are meant for Python users and AI agents.

To build a lake yourself: `python notebooks/export_lake.py --lake <dir> [--dataset p_lh_metal]`, then
`export ITPA_LAKE=<dir>`.

### For AI agents: itpea-mcp

`itpea-mcp/` is an MCP server on the VM that lets AI agents (Claude Code, Claude Desktop, …) list the datasets,
look up columns, compute statistics, run read-only SQL, fetch pulses and build explorer links, from the same
typed Parquet tables and `dictionary.json`. Nothing to install: add
`https://itpea-db.iter.org/mcp` to your MCP client and sign in with your ITER login. See [itpea-mcp/README.md](itpea-mcp/README.md).

### In GitHub Codespaces

The notebooks also run unchanged in a [GitHub Codespace](https://github.com/codespaces), set up by
`.devcontainer/`: Python 3.12, `imas-python` (with the `imas-core` HDF5 backend), SimDB from GitHub, the
`notebooks` extra and an `itpa` SimDB remote.

1. Optional, once: add a Codespaces secret `ITER_USERNAME` with your ITER login (GitHub > Settings >
   Codespaces > Secrets, available to this repository). Without it, configure the remote by hand (step 3).
2. On the repository page: **Code > Codespaces > Create codespace on `<branch>`**. The first start installs
   everything (a few minutes).
3. Check in the terminal: `simdb remote config list` shows `itpa`. If not:
   `simdb remote config new itpa https://itpea-db.iter.org/scenarios/api --firewall F5 --username <ITER login> --default`.
4. Open a notebook, pick the Python 3.12 kernel and run it. The first SimDB call asks for your ITER password
   (F5 login); the session cookie is then kept in the codespace.

The codespace keeps its files (and the HDF5 cache) until it is deleted; stop it when done to save the free
monthly hours. The notebooks that read the source CSVs (`original_data`, the CSV cell of `tau_e_lmode_analysis`)
need those files in `resources/input/`, which is not in git.

## License

LGPL-3.0-or-later. See [LICENSE.md](LICENSE.md).
