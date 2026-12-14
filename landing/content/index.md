# ITPEA Databases in IMAS

Multi-machine ITPA databases, migrated from their original CSV tables into the
IMAS `summary` IDS, one SimDB entry per pulse.

[Data Explorer](/explore/){ .md-button .md-button--primary }
[Pulse Catalogue](/dashboard/){ .md-button }
[SimDB API](/scenarios/api/){ .md-button }
[Migration Guide](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration.md){ .md-button }
{ .actions }

- **Data Explorer**: plot, filter and compare every time slice of the four databases on one page.
- **Pulse Catalogue**: search for a pulse and open its full SimDB entry (the SimDB dashboard).
- **SimDB API**: the same entries from Python or the command line (see [below](#access-from-python-or-the-command-line)).
- **Migration Guide**: how each CSV column was mapped to IMAS (crosswalks, units, transforms).

## How the data gets here

<div class="grid cards pipeline" markdown>

1. **Source CSV**

    The published database table, one row per time slice.

2. **Crosswalk**

    A per-database workbook mapping each column to an IMAS path, with unit
    transforms, no-data markers and duplicate resolution.

3. **IMAS `summary` IDS**

    Each pulse is written as an IMAS `summary` IDS, following the Data
    Dictionary paths in the crosswalk.

4. **SimDB**

    One entry per pulse, searchable by machine, pulse and metadata.

5. **Parquet tables**

    One table per database, one row per time slice, refreshed daily from SimDB
    for fast analysis.

</div>

## Databases

<div class="grid cards" markdown>

- **ITPA Global H-mode Confinement Database**

    `tau_e_hmode` · DB5.2.3 (HDB5V2.3). The updated ITPA global H-mode confinement database.

    Licence: CC BY 4.0
    { .card-meta }

    G. Verdoolaege *et al.*, Nucl. Fusion 61 076006 (2021).
    { .card-meta }

    [Paper](https://doi.org/10.1088/1741-4326/abdb91) |
    [Data and definitions (OSTI)](https://doi.org/10.11578/1814950) |
    [Parquet table](/data/tau_e_hmode.parquet)

- **ITER L-mode Confinement Database**

    `tau_e_lmode` · LDB3.2. The ITER L-mode confinement database.

    Licence: none yet (publication pending)
    { .card-meta }

    S. M. Kaye *et al.*, Nucl. Fusion 37 (1997) 1303.
    { .card-meta }

    [Paper](https://doi.org/10.1088/0029-5515/37/9/I10) |
    [Parquet table](/data/tau_e_lmode.parquet)

- **International Global L-H Threshold Database**

    `p_lh` · IGDBTH v4.7 (June 2021). The ITPA international L-H power threshold database.

    Licence: none yet (publication pending)
    { .card-meta }

    Y. R. Martin *et al.*, J. Phys.: Conf. Ser. 123 012033 (2008).
    { .card-meta }

    [Paper](https://doi.org/10.1088/1742-6596/123/1/012033) |
    [Parquet table](/data/p_lh.parquet)

- **Metal-Wall L-H Threshold Database (ITPA TC-26)**

    `p_lh_metal` · 2026 publication dataset. Multi-device database for the L-H threshold power
    scaling in metal-wall tokamaks.

    Licence: CC BY 4.0
    { .card-meta }

    E. Delabie *et al.*, Nucl. Fusion 66 036016 (2026).
    { .card-meta }

    [Paper and data](https://doi.org/10.1088/1741-4326/ae39f2) |
    [Parquet table](/data/p_lh_metal.parquet)

</div>

## Access from Python or the command line

Register this server as a SimDB remote once, then list or query entries:

```sh
simdb remote config new itpa https://itpea-db.iter.org/scenarios/api \
    --firewall F5 --username <your ITER login>
simdb remote itpa list
```

The analysis notebooks in the [ITPA-IMAS-Migration repository](https://github.com/iterorganization/ITPA-IMAS-Migration)
read their data from this server through the same API.

## Parquet tables for analysis { #tables }

The [Data Explorer](/explore/) shows every time slice of the four databases on one page: filters, a
scatter plot of any two quantities (e.g. |I<sub>p</sub>| vs |B<sub>0</sub>|), a table, and a link
from each point to its pulse in the Pulse Catalogue.
[`dictionary.json`](/data/dictionary.json) describes every column (IMAS Data Dictionary path and
documentation, unit, type, source column and mapping status), as does each table's Parquet metadata.

Each database is also available as one Parquet table, one row per time slice, with columns named
after their IMAS path (e.g. `global_quantities.ip.value`) or source variable (`unmapped.<name>`),
plus `simdb_alias` and `simdb_uuid` linking each row to its SimDB entry. The tables are rebuilt
from SimDB every night; [`_manifest.json`](/data/_manifest.json) shows when each was last synced.

With the repository's notebook helper (it logs in like your `itpa` SimDB remote and downloads a
table again only when it changed):

```python
import _simdb_common as sc
df = sc.load_lake("p_lh_metal")     # pandas DataFrame
```

## More

- [Crosswalk format and migration script reference](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration.md)
- [Data logbook: known issues in the source tables](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration_data_logbook.md)
- [SimDB](https://github.com/iterorganization/SimDB) and the [SimDB dashboard](https://github.com/iterorganization/SimDB-Dashboard)