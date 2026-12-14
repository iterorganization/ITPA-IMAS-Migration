"""Export the migrated ITPA datasets from a SimDB server into a local Parquet "lake" (prototype).

One row per time slice; columns are the flattened values the notebooks get from `meta_dict()`
(e.g. `global_quantities.ip.value`, `unmapped.SELEC`), plus `dataset`, `simdb_alias`, `simdb_uuid`
and `slice`. Layout:

    <lake>/_pulses/<dataset>/<uuid>.parquet   one file per pulse, written once (a SimDB entry never changes)
    <lake>/<dataset>.parquet                  all current pulses of the dataset, rebuilt on every sync
    <lake>/_manifest.json                     when, from where, counts, skipped columns, failed pulses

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

DATASETS = (sc.P_LH_METAL, sc.P_LH, sc.TAU_E_HMODE, sc.TAU_E_LMODE)
RESERVED = ("dataset", "simdb_alias", "simdb_uuid", "slice")  # columns added by this script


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


def sync(db: Any, ds: str, lake: pathlib.Path, full: bool, previous: dict) -> dict:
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
    rows = 0
    if pulse_files and not (added or removed) and out.exists():
        rows = pq.ParquetFile(out).metadata.num_rows
    elif pulse_files:
        tmp = lake / f"{ds}.parquet.tmp"
        duckdb.sql(
            f"COPY (SELECT * FROM read_parquet('{pulse_dir.as_posix()}/*.parquet', union_by_name = true) "
            f"ORDER BY simdb_alias, slice) TO '{tmp.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"
        )
        tmp.rename(out)
        rows = pq.ParquetFile(out).metadata.num_rows
    elif out.exists():
        out.unlink()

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--lake", required=True, type=pathlib.Path, help="output directory (not in git)")
    parser.add_argument("--remote", default="itpa", help="SimDB remote from `simdb remote config list`")
    parser.add_argument("--dataset", action="append", choices=DATASETS, help="repeatable; default: all four")
    parser.add_argument("--full", action="store_true", help="re-read every pulse instead of only new ones")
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

    db = sc.get_db(args.remote, files_root=args.files_root)
    manifest["remote"] = db.remote
    manifest["hdf5_from"] = str(db.files_root) if db.files_root else "API download"
    manifest["server_version"] = str(getattr(db.api, "server_version", ""))
    for ds in args.dataset or DATASETS:
        manifest["datasets"][ds] = sync(db, ds, lake, args.full, manifest["datasets"].get(ds, {}))

    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=1) + "\n")
    tmp.rename(manifest_path)
    sc.report()
    return 1 if any(d["failed"] for d in manifest["datasets"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
