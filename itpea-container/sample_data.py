"""Write a small synthetic data set into itpea-container/data/, to build and test the image without real data.

The numbers are random and mean nothing: this is for continuous integration (the image is never published
with it). Same file names and structure as prepare_data.py produces. Needs pyarrow.

    python3 itpea-container/sample_data.py [--out itpea-container/data]
"""

import argparse
import json
import pathlib
import random
import shutil
import sys

import pyarrow as pa
import pyarrow.parquet as pq

DATASETS = {"tau_e_hmode": ("unmapped.SELDB5", 1), "p_lh_metal": ("unmapped.SELEC2024", 1)}
MACHINES = ["MACHINE-A", "MACHINE-B", "MACHINE-C"]
# key -> (label, unit, lake column): the explorer columns used by its default views
COLUMNS = {
    "time": ("Time", "s", "time"),
    "ip": ("Plasma current |Ip|", "MA", "global_quantities.ip.value"),
    "b0": ("Toroidal field |B0|", "T", "global_quantities.b0.value"),
    "ne": ("Line-averaged density n_e", "1e19 m^-3", "line_average.n_e.value"),
    "p_loss": ("Loss power P_loss (P_LH in the L-H databases)", "MW", "global_quantities.power_loss.value"),
}
SYNCED = "2000-01-01T00:00:00"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path(__file__).parent / "data")
    parser.add_argument("--rows", type=int, default=40, help="time slices per dataset")
    args = parser.parse_args(argv)
    rng = random.Random(0)
    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)

    explorer = {key: [] for key in ("dataset", "machine", "alias", "uuid", "slice", "selected", *COLUMNS)}
    dictionary, manifest = {}, {}
    for ds, (flag, value) in DATASETS.items():
        rows = []
        for i in range(args.rows):
            machine = MACHINES[i % len(MACHINES)]
            pulse = 1000 + i // 2
            row = {
                "machine": machine,
                "pulse": pulse,
                "simdb_alias": f"{ds}/{machine}/{pulse}",
                "simdb_uuid": f"{rng.getrandbits(128):032x}",
                "slice": i % 2,
                "time": round(rng.uniform(1, 10), 3),
                "global_quantities.ip.value": rng.uniform(0.2e6, 3e6),
                "global_quantities.b0.value": rng.uniform(1, 6),
                "line_average.n_e.value": rng.uniform(1e19, 1e20),
                "global_quantities.power_loss.value": rng.uniform(0.5e6, 10e6),
                flag: rng.choice([value, 0]),
            }
            rows.append(row)
            explorer["dataset"].append(ds)
            explorer["machine"].append(machine)
            explorer["alias"].append(row["simdb_alias"])
            explorer["uuid"].append(row["simdb_uuid"])
            explorer["slice"].append(row["slice"])
            explorer["selected"].append(row[flag] == value)
            for key, (_, unit, col) in COLUMNS.items():
                scale = {"MA": 1e-6, "MW": 1e-6, "1e19 m^-3": 1e-19}.get(unit, 1.0)
                explorer[key].append(round(abs(row[col]) * scale, 5))
        pq.write_table(pa.Table.from_pylist(rows), args.out / f"{ds}.parquet")
        dictionary[ds] = {
            "rows": len(rows),
            "dd_version": "4.1.1",
            "synced": SYNCED,
            "columns": [{"column": c, "description": "synthetic sample data"} for c in rows[0]],
        }
        manifest[ds] = {"synced": SYNCED, "rows": len(rows), "pulses_in_lake": len({r["simdb_alias"] for r in rows})}

    doc = {
        "generated": SYNCED,
        "rows": len(explorer["dataset"]),
        "columns": [{"key": k, "label": label, "unit": unit, "paths": [col]} for k, (label, unit, col) in COLUMNS.items()],
        "datasets": {ds: {"selection": f"{flag.removeprefix('unmapped.')} = {value}", "synced": SYNCED}
                     for ds, (flag, value) in DATASETS.items()},
        "data": explorer,
    }
    (args.out / "explorer.json").write_text(json.dumps(doc, separators=(",", ":")))
    (args.out / "dictionary.json").write_text(json.dumps({"generated": SYNCED, "sample": True, "datasets": dictionary}))
    (args.out / "_manifest.json").write_text(json.dumps({"container": True, "sample": True, "datasets": manifest}))
    print(f"sample data written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
