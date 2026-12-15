"""Copy the tables of a Parquet lake into itpea-container/data/ for the itpea-container image.

The dataset tables passed with --datasets are copied (default `all`: the four databases; `open`: only the
CC BY 4.0 ones); explorer.json, dictionary.json and _manifest.json are filtered to them, so nothing of the
other databases ends up in the image. _manifest.json lists the included databases without an open licence
under "restricted": such data must not be published. Uses only the Python standard library.

    python3 itpea-container/prepare_data.py --lake <lake directory> [--out itpea-container/data] [--datasets all|open|<names>]
"""

import argparse
import json
import pathlib
import shutil
import sys

OPEN_DATASETS = ["tau_e_hmode", "p_lh_metal"]  # CC BY 4.0
RESTRICTED_DATASETS = ["p_lh", "tau_e_lmode"]  # no open licence yet: not for public images
ALL_DATASETS = OPEN_DATASETS + RESTRICTED_DATASETS


def _load(path: pathlib.Path):
    return json.loads(path.read_text()) if path.exists() else None


def _write(path: pathlib.Path, doc) -> None:
    path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))


def filter_explorer(doc: dict, keep: set) -> dict:
    """Keep the rows (column-oriented `data`) and `datasets` entries of the kept datasets."""
    data = doc["data"]
    rows = [i for i, ds in enumerate(data["dataset"]) if ds in keep]
    doc["data"] = {key: [values[i] for i in rows] for key, values in data.items()}
    doc["rows"] = len(rows)
    doc["datasets"] = {ds: v for ds, v in doc.get("datasets", {}).items() if ds in keep}
    return doc


def filter_dictionary(doc: dict, keep: set) -> dict:
    doc["datasets"] = {ds: v for ds, v in doc.get("datasets", {}).items() if ds in keep}
    return doc


def filter_manifest(doc: dict, keep: set) -> dict:
    """Only what the pages and notebooks read (sync time, sizes); no details of the server it came from."""
    fields = ("synced", "rows", "pulses_in_lake")
    return {
        "container": True,
        "restricted": sorted(ds for ds in keep if ds in RESTRICTED_DATASETS),
        "datasets": {
            ds: {k: v[k] for k in fields if k in v} for ds, v in doc.get("datasets", {}).items() if ds in keep
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--lake", required=True, type=pathlib.Path, help="lake directory (e.g. the server's)")
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path(__file__).parent / "data")
    parser.add_argument("--datasets", nargs="+", default=["all"], help="all (default), open, or dataset names")
    args = parser.parse_args(argv)
    names = {"all": ALL_DATASETS, "open": OPEN_DATASETS}
    keep = {ds for name in args.datasets for ds in names.get(name, [name])}
    unknown = keep - set(ALL_DATASETS)
    if unknown:
        parser.error(f"unknown datasets: {sorted(unknown)}")
    restricted = sorted(keep & set(RESTRICTED_DATASETS))
    if restricted:
        print(f"note: {', '.join(restricted)} have no open licence: this data and an image built from it must not "
              "be published (public release, public registry)", file=sys.stderr)

    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)

    for ds in sorted(keep):
        src = args.lake / f"{ds}.parquet"
        if src.exists():
            shutil.copyfile(src, args.out / src.name)
            print(f"{src.name}: {src.stat().st_size / 1e6:.1f} MB")
        else:
            print(f"warning: {src} not found, {ds} will be missing from the image", file=sys.stderr)

    for name, fn in (("explorer.json", filter_explorer), ("dictionary.json", filter_dictionary),
                     ("_manifest.json", filter_manifest)):
        doc = _load(args.lake / name)
        if doc is None:
            print(f"warning: {args.lake / name} not found, skipped", file=sys.stderr)
            continue
        _write(args.out / name, fn(doc, keep))
        print(f"{name}: filtered to {', '.join(sorted(keep))}")

    # Nothing of the other databases may remain in the files the image serves.
    for path in args.out.glob("*.json"):
        text = path.read_text()
        leaked = [ds for ds in ALL_DATASETS if ds not in keep and f'"{ds}"' in text]
        if leaked:
            print(f"error: {path.name} still mentions {leaked}", file=sys.stderr)
            return 1
    print(f"done: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
