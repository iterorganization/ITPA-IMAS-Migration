# Parquet tables

Each of the four databases is published as one [Parquet](https://parquet.apache.org/) table with
**one row per time slice**, built every night from the SimDB entries. The tables are the fastest way to
analyse a whole database: one download instead of thousands of SimDB queries. The
[Data Explorer](/explore/) and the [AI assistant server](mcp.md) read the same tables.

## Files

| File | Content |
|---|---|
| [`tau_e_hmode.parquet`](/data/tau_e_hmode.parquet) | ITPA Global H-mode Confinement Database (DB5.2.3) |
| [`tau_e_lmode.parquet`](/data/tau_e_lmode.parquet) | ITER L-mode Confinement Database (LDB3.2) |
| [`p_lh.parquet`](/data/p_lh.parquet) | International Global L-H Threshold Database (IGDBTH v4.7) |
| [`p_lh_metal.parquet`](/data/p_lh_metal.parquet) | Metal-Wall L-H Threshold Database (ITPA TC-26) |
| [`dictionary.json`](/data/dictionary.json) | what every column of every table means (see [below](#column-dictionary)) |
| [`_manifest.json`](/data/_manifest.json) | when each table was last synced, with its number of rows and pulses |

The files are read-only and served with your ITER login, like the rest of this site.

## Columns

- **IMAS columns** are named after their path in the IMAS `summary` IDS, with dots instead of slashes:
  `global_quantities.ip.value` is `summary/global_quantities/ip/value`.
- **`unmapped.<NAME>`** columns are source variables without an IMAS path (for example the paper
  selection flags), under their original name in the database.
- **`simdb_alias`** and **`simdb_uuid`** link each row to its SimDB entry, so any time slice can be
  opened in the [SimDB Dashboard](/dashboard/) or fetched through the SimDB API.
- Each column has an explicit type (floating point, integer or text); an empty cell means the value is
  missing in the source database or was a no-data marker there.

## Column dictionary

[`dictionary.json`](/data/dictionary.json) lists, for every column of every table:

| Field | Meaning |
|---|---|
| `column` | the column name in the table |
| `dd_path` | the IMAS Data Dictionary path (IMAS columns) |
| `description` | the exact Data Dictionary documentation, for the DD version the data was written with (4.1.1) |
| `unit` | the SI unit from the Data Dictionary |
| `type` | the column type |
| `source_column` | the column of the original database table it comes from |
| `status`, `notes` | how it was mapped (`mapped`, `mapped_caveat`, `manifest`, …) and the reasoning or caveats |
| `filled` | the share of time slices that have a value |

The same information is stored in each table's Parquet field metadata, so it travels with a downloaded
file.

## Conventions

- **Units** are the IMAS SI units: A, T, m⁻³, W, J, s. Densities are in m⁻³ (the Data Explorer shows
  10¹⁹ m⁻³).
- **Signs** follow the source data: I<sub>p</sub>, B<sub>0</sub> and q<sub>95</sub> can be negative
  (for example JET and AUG). Use absolute values for magnitudes.
- **`global_quantities.power_loss`** holds the databases' loss power P<sub>LTH</sub>, with
  database-specific conventions (see its `notes`); it is not a measured power through the separatrix.
- **Paper subsets**: each database marks the time slices its reference paper used (for example
  `unmapped.SELEC2024` in `p_lh_metal`). Say which subset you used when you publish a result.

## Reading the tables in Python

With the notebook helper of the
[ITPA-IMAS-Migration repository](https://github.com/iterorganization/ITPA-IMAS-Migration)
(`notebooks/_simdb_common.py`). It logs in like your `itpa` SimDB remote (see
[Access from Python](notebooks.md#access-from-python-or-the-command-line)) and downloads a table again
only when it changed:

```python
import _simdb_common as sc

df = sc.load_lake("p_lh_metal")          # pandas DataFrame, one row per time slice
df.attrs                                 # source and sync time

db = sc.get_lake("itpa")                 # SimDB-like interface over the tables,
sims = sc.query_dataset(db, "p_lh_metal", machine="JET")   # as used by the analysis notebooks
```

The column descriptions are also available offline, from a downloaded table:

```python
import pyarrow.parquet as pq

field = pq.read_schema("p_lh_metal.parquet").field("global_quantities.ip.value")
field.metadata                           # description, unit, DD path, source column
```

## Updates

The tables are rebuilt from SimDB every night. A pulse that was re-uploaded replaces its previous
version, and a deleted pulse disappears at the next sync. [`_manifest.json`](/data/_manifest.json)
shows the sync time of each table; results computed from the tables should quote it.

## Licences and citation

`tau_e_hmode` and `p_lh_metal` are published under CC BY 4.0. `p_lh` and `tau_e_lmode` have no open
licence yet (publication pending): use them only within the ITPA collaboration. In all cases, cite the
reference paper of the database (see [Databases](index.md#databases)).
