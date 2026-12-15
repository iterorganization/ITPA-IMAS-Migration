"""Copy the openly licensed part of a Parquet lake into itpea-container/data/ for the itpea-container image.

Only the dataset tables passed with --datasets (default: the CC BY 4.0 databases) are copied;
explorer.json, dictionary.json and _manifest.json are filtered to them, so nothing of the other
databases ends up in the image. Uses only the Python standard library.

    python3 itpea-container/prepare_data.py --lake <lake directory> [--out itpea-container/data] [--datasets tau_e_hmode p_lh_metal]
"""

import argparse
import json
import pathlib
import shutil
import sys

OPEN_DATASETS = ["tau_e_hmode", "p_lh_metal"]  # CC BY 4.0; p_lh and tau_e_lmode have no open licence yet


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
        "datasets": {
            ds: {k: v[k] for k in fields if k in v} for ds, v in doc.get("datasets", {}).items() if ds in keep
        },
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--lake", required=True, type=pathlib.Path, help="lake directory (e.g. the server's)")
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path(__file__).parent / "data")
    parser.add_argument("--datasets", nargs="+", default=OPEN_DATASETS)
    args = parser.parse_args(argv)
    keep = set(args.datasets)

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
        leaked = [ds for ds in ("p_lh", "tau_e_lmode", "tau_e_hmode", "p_lh_metal")
                  if ds not in keep and f'"{ds}"' in text]
        if leaked:
            print(f"error: {path.name} still mentions {leaked}", file=sys.stderr)
            return 1
    print(f"done: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
