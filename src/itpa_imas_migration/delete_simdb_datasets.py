"""Delete every entry of one or more datasets from a SimDB server.

Used to remove datasets uploaded under a name that is no longer used, e.g. after the dataset aliases
were renamed (tc26 -> p_lh_metal, 2008 -> p_lh, hmode -> tau_e_hmode, lmode -> tau_e_lmode):

    python -m itpa_imas_migration.delete_simdb_datasets --remote itpa tc26 2008 hmode lmode        # dry run
    python -m itpa_imas_migration.delete_simdb_datasets --remote itpa tc26 2008 hmode lmode --yes  # delete

Without --yes nothing is deleted: the entries that would be are only counted and listed. Only entries
whose alias starts with `<dataset>/` or `<dataset>-` (the aliases idsmigration writes) are deleted, so
another dataset matched by the server's `dataset` filter (e.g. `tau_e_hmode` for `hmode`) is never
touched. SimDB only lets the 'admin' role delete entries. Authentication works as for the `simdb` CLI.
Deleted entries cannot be recovered: upload their replacements first.
"""

import argparse
import sys

from simdb.cli.remote_api import RemoteAPI
from simdb.config.config import Config

PAGE_SIZE = 1000


def dataset_aliases(api: RemoteAPI, dataset: str) -> list[str]:
    """Aliases of the entries the server returns for `dataset=<dataset>`."""
    aliases, page = [], 1
    while True:
        headers = {"simdb-result-limit": str(PAGE_SIZE), "simdb-page": str(page)}
        data = api.get("simulations", {"dataset": dataset}, headers=headers).json()
        aliases += [row["alias"] for row in data["results"]]
        if page * PAGE_SIZE >= data["count"]:
            return aliases
        page += 1


def own_aliases(dataset: str, aliases: list[str]) -> list[str]:
    """The aliases that belong to `dataset`: `<dataset>/<machine>/<pulse>` or `<dataset>-<machine>-<n>`."""
    return [alias for alias in aliases if alias.startswith((f"{dataset}/", f"{dataset}-"))]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("datasets", nargs="+", metavar="DATASET", help="dataset name(s) to delete, e.g. tc26")
    parser.add_argument("--remote", required=True, help="SimDB server name from `simdb remote config list`")
    parser.add_argument("--yes", action="store_true", help="really delete (default: dry run, list only)")
    args = parser.parse_args(argv)

    config = Config()
    config.load()
    api = RemoteAPI(args.remote, None, None, config)
    print(f"Remote {args.remote} (API v{api.version})" + ("" if args.yes else ": dry run, nothing is deleted"))

    failed = []
    for dataset in args.datasets:
        matched = dataset_aliases(api, dataset)
        aliases = own_aliases(dataset, matched)
        print(f"{dataset}: {len(aliases)} entries (of {len(matched)} matched), e.g. {aliases[:3]}")
        if not args.yes:
            continue
        deleted = 0
        for alias in aliases:
            try:
                api.delete_simulation(alias)
                deleted += 1
            except Exception as exc:  # e.g. not the admin role: report and continue
                failed.append(alias)
                print(f"  FAILED {alias}: {exc}")
        print(f"  deleted {deleted}")
    if not args.yes:
        print("Re-run with --yes to delete these entries.")
    if failed:
        print(f"{len(failed)} entries not deleted (SimDB only lets the 'admin' role delete entries)")
        sys.exit(1)


if __name__ == "__main__":
    main()
