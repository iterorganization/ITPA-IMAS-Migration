"""Export the migrated ITPA datasets from a SimDB server into a local Parquet "lake" (prototype).

One row per time slice; columns are the flattened values the notebooks get from `meta_dict()`
(e.g. `global_quantities.ip.value`, `unmapped.SELEC`), plus `dataset`, `simdb_alias`, `simdb_uuid`
and `slice`. Layout:

    <lake>/_pulses/<dataset>/<uuid>.parquet   one file per pulse, written once (a SimDB entry never changes)
    <lake>/<dataset>.parquet                  all current pulses of the dataset, rebuilt on every sync
    <lake>/_manifest.json                     when, from where, counts, skipped columns, failed pulses
    <lake>/explorer.json                      data of the /explore/ page
    <lake>/dictionary.json                    every column described (for Python users and AI agents)

Syncing is incremental: only pulses whose UUID is new on the server are read (re-pushed pulses get a
new UUID); pulses deleted from the server or marked `replaced_by` are dropped. `--full` re-reads all.

    python export_lake.py --lake /scratch/users/$USER/itpa-lake --dataset p_lh_metal
    python export_lake.py --lake /scratch/users/$USER/itpa-lake            # all four datasets

On the server VM it runs in a container (lake/) with --files-root pointing at the read-only mount of
SimDB's upload folder, so HDF5 files are read in place instead of downloaded.

Then, in a notebook: sc.load_lake("p_lh_metal") (local lake, else the server's /data/), or
pd.read_parquet("<lake>/p_lh_metal.parquet").
"""

import argparse
import datetime
import json
import os
import pathlib
import shutil
import sys
from typing import Any, Iterator

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from imas.ids_defs import EMPTY_FLOAT, EMPTY_INT

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _simdb_common as sc  # noqa: E402
import lake_dictionary as ldict  # noqa: E402

DATASETS = (sc.P_LH_METAL, sc.P_LH, sc.TAU_E_HMODE, sc.TAU_E_LMODE)
RESERVED = ("dataset", "simdb_alias", "simdb_uuid", "slice")  # columns added by this script
DICTIONARY_FILE = "dictionary.json"
# Crosswalk CSVs (column descriptions, mapping status); in the exporter image: /app/mappings ($ITPA_MAPPINGS).
DEFAULT_MAPPINGS = pathlib.Path(__file__).resolve().parent.parent / "resources" / "mappings" / "csv"


def flatten(d: dict, prefix: str = "") -> Iterator[tuple[str, Any]]:
    """(dotted key, value) for every leaf; arrays of structures become key[i].child."""
    for key, value in d.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            yield from flatten(value, name + ".")
        elif isinstance(value, list) and value and all(isinstance(el, dict) for el in value):
            for i, el in enumerate(value):
                yield from flatten(el, f"{name}[{i}].")
        else:
            yield name, value


def clean(v: Any) -> Any:
    """A plain Python value for Arrow: IMAS empty sentinels -> None, other objects -> str."""
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and abs(v) >= abs(EMPTY_FLOAT):
        return None
    if isinstance(v, int) and not isinstance(v, bool) and v == EMPTY_INT:
        return None
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


def pulse_table(ds: str, sim: Any, skipped: set[str]) -> pa.Table:
    """One row per time slice of the pulse. Values whose length is neither 1 nor the number of
    slices (other coordinates) are left out and their keys added to `skipped`."""
    md = sim.meta_dict()
    time = md.get("time")
    n = len(np.atleast_1d(time)) if time is not None else 1
    columns: dict[str, list] = {
        "dataset": [ds] * n,
        "simdb_alias": [sim.alias] * n,
        "simdb_uuid": [sim.uuid] * n,
        "slice": list(range(n)),
    }
    for key, value in flatten(md):
        if key in RESERVED:
            continue
        a = np.atleast_1d(np.asarray(value, dtype=object))
        if a.ndim != 1:
            skipped.add(key)
        elif len(a) == n:
            columns[key] = [clean(v) for v in a]
        elif len(a) == 1:
            columns[key] = [clean(a[0])] * n
        else:
            skipped.add(key)
    arrays = {}
    for key, values in columns.items():
        try:
            arrays[key] = pa.array(values)
        except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError):  # mixed types within the pulse
            arrays[key] = pa.array([None if v is None else str(v) for v in values], type=pa.string())
    return pa.table(arrays)


def build_table(ds: str, lake: pathlib.Path, mappings: pathlib.Path) -> int:
    """<lake>/<ds>.parquet from the pulse files: rows sorted by alias and slice, columns cast to the types of the
    data dictionary and described in the Parquet field metadata (lake_dictionary). Returns the number of rows."""
    pulse_dir = lake / "_pulses" / ds
    out = lake / f"{ds}.parquet"
    if not any(pulse_dir.glob("*.parquet")):
        if out.exists():
            out.unlink()
        return 0
    rel = duckdb.sql(
        f"SELECT * FROM read_parquet('{pulse_dir.as_posix()}/*.parquet', union_by_name = true) ORDER BY simdb_alias, slice"
    )
    table = rel.to_arrow_table() if hasattr(rel, "to_arrow_table") else rel.fetch_arrow_table()
    version = ldict.dd_version_of(table)
    entries = ldict.build_dictionary(ds, table, ldict.load_crosswalk(mappings, ds), version)
    table = ldict.apply_schema(table, entries, ds, version)
    for e in entries:
        if "type_note" in e:
            print(f"  {ds}: {e['column']}: {e['type_note']}")
    tmp = lake / f"{ds}.parquet.tmp"
    pq.write_table(table, tmp, compression="zstd")
    tmp.rename(out)  # atomic: /data/ never serves a partial table
    return table.num_rows


def write_dictionary(lake: pathlib.Path, mappings: pathlib.Path, manifest: dict) -> None:
    """<lake>/dictionary.json: for every dataset table, one entry per column (DD path, exact DD documentation, unit,
    type, crosswalk source column, status and notes, share of rows with a value), for Python users and AI agents."""
    doc: dict[str, Any] = {"generated": datetime.datetime.now().isoformat(timespec="seconds"), "datasets": {}}
    for ds in DATASETS:
        path = lake / f"{ds}.parquet"
        if not path.exists():
            continue
        table = pq.read_table(path)
        version = ldict.dd_version_of(table)
        doc["datasets"][ds] = {
            "rows": table.num_rows,
            "dd_version": version,
            "synced": manifest["datasets"].get(ds, {}).get("synced"),
            "columns": ldict.build_dictionary(ds, table, ldict.load_crosswalk(mappings, ds), version),
        }
    ldict.write_json(lake / DICTIONARY_FILE, doc)
    n = sum(len(d["columns"]) for d in doc["datasets"].values())
    print(f"{DICTIONARY_FILE}: {n} columns of {len(doc['datasets'])} datasets")


def sync(db: Any, ds: str, lake: pathlib.Path, full: bool, previous: dict, mappings: pathlib.Path) -> dict:
    """Bring <lake>/<ds>.parquet up to date with the server; returns the dataset's manifest entry
    (`previous` is the entry from the last sync, whose skipped keys are kept unless `full`)."""
    pulse_dir = lake / "_pulses" / ds
    if full:
        shutil.rmtree(pulse_dir, ignore_errors=True)
    pulse_dir.mkdir(parents=True, exist_ok=True)

    entries = sc.query_dataset(db, ds)
    current = {s.uuid: s for s in entries if not s._metadata.get("replaced_by")}
    have = {p.stem for p in pulse_dir.glob("*.parquet")}

    removed = sorted(have - current.keys())
    for uuid in removed:  # deleted on the server, or replaced by a newer version
        (pulse_dir / f"{uuid}.parquet").unlink()

    added, failed = [], {}
    skipped = set() if full else set(previous.get("skipped_keys", []))
    new = sorted(current.keys() - have, key=lambda u: current[u].alias or "")
    for i, uuid in enumerate(new, 1):
        sim = current[uuid]
        try:
            table = pulse_table(ds, sim, skipped)
        except Exception as err:  # keep going; the pulse is retried at the next sync
            failed[sim.alias] = f"{type(err).__name__}: {err}"
            continue
        tmp = pulse_dir / f"{uuid}.parquet.tmp"
        pq.write_table(table, tmp, compression="zstd")
        tmp.rename(pulse_dir / f"{uuid}.parquet")  # atomic: never a half-written pulse file
        added.append(sim.alias)
        if i % 100 == 0:
            print(f"  {ds}: {i}/{len(new)} new pulses read")

    out = lake / f"{ds}.parquet"
    pulse_files = list(pulse_dir.glob("*.parquet"))
    if pulse_files and not (added or removed) and out.exists():
        rows = pq.ParquetFile(out).metadata.num_rows  # unchanged: keep the file (and its ETag on /data/)
    else:
        rows = build_table(ds, lake, mappings)

    print(
        f"{ds}: {len(current)} current entries on the server ({len(entries) - len(current)} replaced), "
        f"{len(added)} added, {len(removed)} removed, {len(failed)} failed -> {rows} rows in {out.name}"
    )
    for alias, error in failed.items():
        print(f"  failed {alias}: {error}")
    return {
        "synced": datetime.datetime.now().isoformat(timespec="seconds"),
        "server_entries": len(entries),
        "current_entries": len(current),
        "pulses_in_lake": len(pulse_files),
        "rows": rows,
        "added": len(added),
        "removed": len(removed),
        "failed": failed,
        "skipped_keys": sorted(skipped),
    }


EXPLORER_FILE = "explorer.json"

# Columns of the explorer page (landing/content/explore/): key -> (label, unit, scale applied to the lake value,
# lake column(s) or None for the derived ones below, absolute value?). The same IMAS summary paths in every dataset.
EXPLORER_COLUMNS = {
    "time": ("Time", "s", 1.0, ["time"], False),
    "ip": ("Plasma current |Ip|", "MA", 1e-6, ["global_quantities.ip.value"], True),
    "b0": ("Toroidal field |B0|", "T", 1.0, ["global_quantities.b0.value"], True),
    "ne": ("Line-averaged density n_e", "1e19 m^-3", 1e-19, ["line_average.n_e.value"], False),
    "p_loss": ("Loss power P_loss (P_LH in the L-H databases)", "MW", 1e-6, ["global_quantities.power_loss.value"], False),
    "w_th": ("Thermal energy W_th", "MJ", 1e-6, ["global_quantities.energy_thermal.value"], False),
    "tau_e": ("Energy confinement time tau_E", "s", 1.0, ["global_quantities.tau_energy.value"], False),
    "meff": ("Effective hydrogenic mass m_eff", "u", 1.0, ["volume_average.meff_hydrogenic.value"], False),
    "zeff": ("Line-averaged Z_eff", "", 1.0, ["line_average.zeff.value"], False),
    "q95": ("Safety factor |q95|", "", 1.0, ["global_quantities.q_95.value"], True),
    "kappa": ("Elongation kappa", "", 1.0, ["boundary.elongation.value"], False),
    "delta": (
        "Triangularity delta (mean of upper and lower)",
        "",
        1.0,
        ["boundary.triangularity_upper.value", "boundary.triangularity_lower.value"],
        False,
    ),
    "r_geo": ("Major radius R_geo", "m", 1.0, ["boundary.geometric_axis_r.value"], False),
    "a_min": ("Minor radius a", "m", 1.0, ["boundary.minor_radius.value"], False),
}
# Each dataset's own selection flag and the value marking its standard analysis subset (as in the notebooks).
SELECTION_FLAGS = {
    sc.P_LH: ("unmapped.SELEC2007", 1),
    sc.P_LH_METAL: ("unmapped.SELEC2024", 1),
    sc.TAU_E_HMODE: ("unmapped.SELDB5", 1),
    sc.TAU_E_LMODE: ("unmapped.SELDB1", 11),  # Kaye et al. 1997 standard subset (tau_e_lmode_analysis)
}


def _round_sig(values: np.ndarray, digits: int = 5) -> list:
    """Floats rounded to `digits` significant digits (smaller JSON), NaN -> None."""
    out = []
    for v in values:
        if v is None or not np.isfinite(v):
            out.append(None)
        else:
            out.append(float(f"{v:.{digits}g}"))
    return out


def write_explorer(lake: pathlib.Path, manifest: dict) -> None:
    """<lake>/explorer.json: one row per time slice of every dataset, with the columns of EXPLORER_COLUMNS,
    for the explorer page. Column-oriented ({"data": {key: [...]}}) and rounded to 5 significant digits."""
    import pandas as pd

    frames = []
    for ds in DATASETS:
        path = lake / f"{ds}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        out = pd.DataFrame(
            {
                "dataset": ds,
                "machine": df["machine"].astype(str) if "machine" in df else "",
                "alias": df["simdb_alias"],
                "uuid": df["simdb_uuid"],
                "slice": df["slice"],
            }
        )
        for key, (_, _, scale, cols, absolute) in EXPLORER_COLUMNS.items():
            present = [pd.to_numeric(df[c], errors="coerce") for c in cols if c in df]
            v = pd.concat(present, axis=1).mean(axis=1) if present else pd.Series(np.nan, index=df.index)
            v = v * scale
            out[key] = v.abs() if absolute else v
        flag, value = SELECTION_FLAGS.get(ds, (None, None))
        out["selected"] = (pd.to_numeric(df[flag], errors="coerce") == value) if flag in df else False
        frames.append(out)
    if not frames:
        return
    table = pd.concat(frames, ignore_index=True)

    data = {k: table[k].tolist() for k in ("dataset", "machine", "alias", "uuid")}
    data["slice"] = table["slice"].astype(int).tolist()
    data["selected"] = table["selected"].astype(bool).tolist()
    for key in EXPLORER_COLUMNS:
        data[key] = _round_sig(table[key].to_numpy(dtype=float))
    doc = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "rows": len(table),
        "columns": [
            {"key": k, "label": label, "unit": unit, "paths": cols}
            for k, (label, unit, _, cols, _) in EXPLORER_COLUMNS.items()
        ],
        "datasets": {
            ds: {
                "selection": "{} = {}".format(SELECTION_FLAGS[ds][0].removeprefix("unmapped."), SELECTION_FLAGS[ds][1])
                if ds in SELECTION_FLAGS
                else "",
                "synced": manifest["datasets"].get(ds, {}).get("synced"),
            }
            for ds in table["dataset"].unique()
        },
        "data": data,
    }
    tmp = lake / f"{EXPLORER_FILE}.tmp"
    tmp.write_text(json.dumps(doc, separators=(",", ":"), allow_nan=False))
    tmp.rename(lake / EXPLORER_FILE)
    print(f"{EXPLORER_FILE}: {len(table)} slices of {table['dataset'].nunique()} datasets")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--lake", required=True, type=pathlib.Path, help="output directory (not in git)")
    parser.add_argument("--remote", default="itpa", help="SimDB remote from `simdb remote config list`")
    parser.add_argument("--dataset", action="append", choices=DATASETS, help="repeatable; default: all four")
    parser.add_argument("--full", action="store_true", help="re-read every pulse instead of only new ones")
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="rebuild the dataset tables (types, column descriptions), explorer.json and dictionary.json from the "
        "pulse files already in the lake, without reading SimDB",
    )
    parser.add_argument(
        "--mappings",
        type=pathlib.Path,
        default=pathlib.Path(os.environ.get("ITPA_MAPPINGS", DEFAULT_MAPPINGS)),
        help="directory of the crosswalk CSVs <dataset>_crosswalk.csv (default: $ITPA_MAPPINGS or resources/mappings/csv)",
    )
    parser.add_argument(
        "--files-root",
        help="SimDB upload folder mounted locally: read HDF5 files there instead of downloading them "
        "(default: $ITPA_SIMDB_FILES)",
    )
    args = parser.parse_args(argv)

    lake = args.lake.expanduser()
    lake.mkdir(parents=True, exist_ok=True)
    manifest_path = lake / "_manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"datasets": {}}

    if args.rebuild:  # no SimDB access: re-derive tables, explorer data and dictionary from the pulse files
        for ds in args.dataset or DATASETS:
            rows = build_table(ds, lake, args.mappings)
            print(f"{ds}: rebuilt {rows} rows")
        write_explorer(lake, manifest)
        write_dictionary(lake, args.mappings, manifest)
        return 0

    db = sc.get_db(args.remote, files_root=args.files_root)
    manifest["remote"] = db.remote
    manifest["hdf5_from"] = str(db.files_root) if db.files_root else "API download"
    manifest["server_version"] = str(getattr(db.api, "server_version", ""))
    changed = False
    for ds in args.dataset or DATASETS:
        manifest["datasets"][ds] = sync(db, ds, lake, args.full, manifest["datasets"].get(ds, {}), args.mappings)
        changed |= bool(manifest["datasets"][ds]["added"] or manifest["datasets"][ds]["removed"])

    if changed or not (lake / EXPLORER_FILE).exists():
        write_explorer(lake, manifest)
    if changed or not (lake / DICTIONARY_FILE).exists():
        write_dictionary(lake, args.mappings, manifest)

    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=1) + "\n")
    tmp.rename(manifest_path)
    sc.report()
    return 1 if any(d["failed"] for d in manifest["datasets"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
