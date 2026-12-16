# Ingestion pipeline

How the published ITPA database tables become the IMAS data served here. Each step is repeatable:
re-running it with a corrected source table or crosswalk replaces the affected pulses.

<div class="flow" markdown>

1. **Source CSV**

    CSV table
    { .flow-tag }

    The published database table, one row per time slice.

2. **Crosswalk**

    Excel workbook
    { .flow-tag }

    Maps each column to an IMAS path, with unit transforms, no-data markers and duplicate
    resolution.

3. **IMAS `summary` IDS**

    HDF5
    { .flow-tag }

    Each pulse is written as an IMAS `summary` IDS, following the Data Dictionary paths in the
    crosswalk.

4. **SimDB**

    Database
    { .flow-tag }

    One entry per pulse, searchable by machine, pulse and metadata.

5. **Parquet tables**

    Parquet
    { .flow-tag }

    One table per database, one row per time slice, refreshed daily for fast analysis.

</div>

## 1. Source CSV

The database as published with its reference paper: one CSV table, one row per time slice, with the
column names, units and no-data markers of the original database. The tables themselves are not
redistributed by the repository. Known problems in them (typos, duplicate rows, unit mismatches) are
recorded in the [data logbook](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration_data_logbook.md).

## 2. Crosswalk

A reviewed workbook per database maps every source column to its IMAS path, with a status:

| Status | Meaning |
|---|---|
| `mapped` | written to the IMAS path given in the crosswalk |
| `mapped_caveat` | written there, with a known caveat recorded in the notes |
| `manifest` | no IMAS path: kept in a `temporary` IDS under its original name |
| `derived` / `discard` | not written |

A small configuration file next to each workbook holds the database-wide settings: no-data markers,
per-machine error bars, how to resolve values that disagree between time slices of the same pulse,
and the reference paper. The [Migration Guide](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration.md) describes the
format in full.

## 3. IMAS `summary` IDS

The migration script groups the rows by machine and pulse and writes, for each pulse, an IMAS
`summary` IDS (Data Dictionary 4.1.1) plus a `temporary` IDS for the quantities without an IMAS path.
Values are converted to the Data Dictionary's SI units; no-data markers and values of the wrong type
are left empty rather than written as numbers.

## 4. SimDB

Each pulse becomes one SimDB entry, named `<database>/<machine>/<pulse>` (for example
`p_lh_metal/JET/57812`). Its metadata (machine, pulse, the `summary` quantities and the source
variables) is searchable in the [SimDB Dashboard](/dashboard/) and through the
[SimDB API](/scenarios/api/). Pulses with several time slices also carry their IMAS files, so every
time slice can be read back.

## 5. Parquet tables

Every night the SimDB entries are turned into one table per database, one row per time slice, for
fast analysis: see [Parquet tables](tables.md). The [Data Explorer](explore/index.md), the
[AI assistant server](mcp.md) and the [notebooks](notebooks.md) read these tables.

## Further reading

- [Migration Guide](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration.md): crosswalk format and migration script reference
- [Data logbook](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/main/docs/migration_data_logbook.md): known issues in the source tables
- [SimDB](https://github.com/iterorganization/SimDB) and the
  [SimDB dashboard](https://github.com/iterorganization/SimDB-Dashboard) source code
