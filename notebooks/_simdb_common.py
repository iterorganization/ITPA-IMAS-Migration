"""Shared SimDB data-access helpers for the notebooks."""

import hashlib
import json
import logging
import os
import pathlib
import re
import urllib.parse
import uuid as uuid_module
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Optional

import imas
import numpy as np
import numpy.typing as npt
from imas.ids_defs import EMPTY_FLOAT, EMPTY_INT
from imas.ids_struct_array import IDSStructArray
from imas.ids_structure import IDSStructure

from simdb.cli.remote_api import RemoteAPI
from simdb.config.config import Config
from simdb.database.models.utils import unflatten_dict

# Keys per GET request: every key is sent as a query parameter, so this bounds the URL length.
KEYS_PER_REQUEST = 40
# Entries per page (simdb-result-limit header).
PAGE_SIZE = 2000
# Parallel downloads in prefetch(). With 6 threads a first run averaged ~2.3 cores (TLS handshakes, one
# per request, and checksums), so keep it low on a shared login node.
DOWNLOAD_WORKERS = 3

# Resolution of the figures the notebooks save (dpi). 300 is print quality and fits the memory of a laptop or a
# codespace; much higher values (900+) of wide multi-panel figures can exhaust it. Override with FIG_DPI=900.
FIG_DPI = int(os.environ.get("FIG_DPI", "300"))

# HDF5 files of a pulse to download (RemoteDB(files=...)): None = all of them.
SUMMARY_ONLY = ("master.h5", "summary.h5")  # enough when no temporary-IDS quantity is needed

# Dataset aliases: the SimDB `dataset` value of each migrated database (database.alias in its sidecar).
P_LH = "p_lh"  # International Global Threshold Database (IGDBTH), Martin et al. 2008
P_LH_METAL = "p_lh_metal"  # Metal-Wall L-H Threshold Database (ITPA TC-26), Delabie et al. 2026
TAU_E_HMODE = "tau_e_hmode"  # ITPA Global H-mode Confinement Database (DB5.2.3), Verdoolaege et al. 2021
TAU_E_LMODE = "tau_e_lmode"  # ITER L-mode Confinement Database (LDB3.2), Kaye et al. 1997

_from_hdf5: set[str] = set()  # aliases of pulses read from their HDF5 files
_downloaded: set[str] = set()  # ... of which downloaded in this session (not cached)


def cache_root() -> pathlib.Path:
    """Where downloaded HDF5 files are kept: ~/.cache/itpa_simdb (also on Windows, under the user profile)."""
    return pathlib.Path.home() / ".cache" / "itpa_simdb"


class RemoteSimulation:
    """One SimDB entry as returned by the server: `alias`, `uuid` and its metadata."""

    def __init__(self, alias: str, uuid: str, metadata: dict[str, Any], db: "RemoteDB") -> None:
        self.alias = alias
        self.uuid = uuid
        self._metadata = metadata
        self._db = db
        self._md: Optional[dict] = None

    @property
    def has_files(self) -> bool:
        """Whether the entry has IMAS output files (SimDB records their IDSs as `ids` metadata)."""
        return bool(self._metadata.get("ids"))

    def meta_dict(self) -> dict:
        """Nested dict of the pulse's values (e.g. md["global_quantities"]["ip"]["value"]): from its
        HDF5 files if it has any, else from its metadata (see module docstring). Built once per entry."""
        if self._md is None:
            self._md = self._read_hdf5() if self.has_files else self._read_metadata()
        return self._md

    def _read_metadata(self) -> dict:
        return unflatten_dict(
            {key: _convert(self.alias, key, value) for key, value in self._metadata.items() if key != "ids"}
        )

    def _read_hdf5(self) -> dict:
        directory = self._db.fetch_files(self)
        imas_log = logging.getLogger("imas")
        level = imas_log.level
        imas_log.setLevel(logging.WARNING)  # keep IMAS-Python's info messages out of the notebook output
        try:
            with imas.DBEntry(
                f"imas:hdf5?path={directory.as_posix()}", "r"
            ) as entry:  # forward slashes, also on Windows
                md = _to_dict(entry.get("summary", autoconvert=False))
                variables = {}
                if (directory / "temporary.h5").exists() and len(entry.list_all_occurrences("temporary")):
                    variables = _temporary_variables(entry.get("temporary", autoconvert=False))
        finally:
            imas_log.setLevel(level)
        for name, value in variables.items():  # same split as the SimDB metadata
            bucket = "standard_name" if f"standard_name.{name}" in self._metadata else "unmapped"
            md.setdefault(bucket, {})[name] = value
        # Add the SimDB metadata the files do not provide (dataset, description, status, ...). Numeric
        # quantities are stored there only as {min, max} (or null): their values come from the files.
        labels = {k: v for k, v in self._metadata.items() if k != "ids" and v is not None and not _is_range(v)}
        _merge_missing(md, unflatten_dict(labels))
        _from_hdf5.add(self.alias)
        return md

    def __repr__(self) -> str:
        return f"RemoteSimulation({self.alias!r})"


class RemoteDB:
    """Connection to a SimDB server."""

    def __init__(
        self, remote: Optional[str] = None, files: Optional[Sequence[str]] = None, files_root: Optional[str] = None
    ) -> None:
        """`files`: names of the HDF5 files to download per pulse (e.g. SUMMARY_ONLY), None for all.
        `files_root`: the server's upload folder, mounted read-only (default: $ITPA_SIMDB_FILES).
        When set, HDF5 files are read there instead of being downloaded (the lake exporter on the VM)."""
        config = Config()
        config.load()
        self.remote = remote or config.default_remote
        self.api = RemoteAPI(self.remote, None, None, config)
        self.files = tuple(files) if files is not None else None
        self._keys: Optional[list[str]] = None
        self.cache = cache_root() / "".join(c if c.isalnum() or c in "-_." else "_" for c in self.remote)
        files_root = files_root or os.environ.get("ITPA_SIMDB_FILES")
        self.files_root = pathlib.Path(files_root) if files_root else None

    def metadata_keys(self) -> list[str]:
        """Every metadata key stored on the server (GET /metadata)."""
        if self._keys is None:
            self._keys = sorted(item["name"] for item in self.api.get("metadata").json())
        return self._keys

    def query(self, keys: Optional[Iterable[str]] = None, **filters: str) -> list[RemoteSimulation]:
        """Entries matching every `key=value` filter (equality), with their metadata.

        `keys` restricts the metadata returned to those keys (plus `ids`, needed to tell which
        entries have HDF5 files, and the filtered keys); None returns every key on the server.
        Asking only for the keys a notebook uses is much faster: one request per page instead of
        one per KEYS_PER_REQUEST keys. Pulses read from HDF5 still get every summary/temporary
        quantity, but with `keys` their temporary variables all go under `unmapped` (temp() looks
        in both buckets).

        Filters are sent as query parameters. The metadata keys to return are sent as bare
        parameters (`?key=`), which the server treats as columns to include, not as filters; they
        are split over several requests to keep URLs short, and merged per entry.
        """
        merged: dict[str, dict] = {}
        aliases: dict[str, str] = {}
        wanted = self.metadata_keys() if keys is None else sorted({*keys, "ids"})
        # A bare `?dataset=` would replace the `dataset=p_lh_metal` filter; filtered keys are returned anyway.
        columns = [key for key in wanted if key not in filters]
        for start in range(0, len(columns), KEYS_PER_REQUEST):
            params = {**filters, **{key: "" for key in columns[start : start + KEYS_PER_REQUEST]}}
            for row in self._pages(params):
                uuid = row["uuid"]["hex"] if isinstance(row["uuid"], dict) else str(row["uuid"])
                aliases[uuid] = row["alias"]
                merged.setdefault(uuid, {}).update({m["element"]: m["value"] for m in row.get("metadata", [])})
        return sorted(
            (RemoteSimulation(aliases[u], u, meta, self) for u, meta in merged.items()), key=lambda s: s.alias or ""
        )

    def _is_cached(self, sim: RemoteSimulation) -> bool:
        """Whether the files this DB reads (`self.files`, else all) of `sim` are already in the cache."""
        directory = self.cache / sim.uuid
        if (directory / ".complete").exists():  # every file of the entry
            return True
        return self.files is not None and all((directory / name).exists() for name in self.files)

    def fetch_files(self, sim: RemoteSimulation) -> pathlib.Path:
        """The entry's IMAS output files in the local cache, downloaded through the API if missing.

        Only the files named in `self.files` are downloaded (all if None). Each file is written under a
        temporary name and renamed once its checksum matches, so a cached name is always a complete
        file; `.complete` marks a directory holding every file of the entry.

        Same steps as SimDB's `RemoteAPI.pull_simulation` (file list from GET /file/<uuid>, bytes
        from GET /file/download/<uuid>/<index>, checksum check), without its per-file progress bars.
        With `files_root` set, the files are read in place from the server's upload folder instead.
        """
        if self.files_root is not None:
            return self._local_files(sim)
        directory = self.cache / sim.uuid
        if self._is_cached(sim):
            return directory
        directory.mkdir(parents=True, exist_ok=True)
        complete = True
        record = self.api.get(f"simulation/{sim.uuid}").json()
        for output in record.get("outputs", []):
            if output.get("type") != "IMAS":
                continue
            file_uuid = output["uuid"]["hex"] if isinstance(output["uuid"], dict) else str(output["uuid"])
            for index, info in enumerate(self.api.get(f"file/{file_uuid}").json()["files"]):
                target = directory / info["path"].replace("\\", "/").rsplit("/", 1)[-1]  # server path, any OS
                if self.files is not None and target.name not in self.files:
                    complete = False
                    continue
                if target.exists():
                    continue
                # Recent SimDB servers store "<algorithm>:<hex>" (e.g. "sha1:..."), older ones the bare SHA-1 hex.
                algorithm, _, expected = info["checksum"].rpartition(":")
                digest = hashlib.new(algorithm or "sha1")
                response = self.api.get(f"file/download/{file_uuid}/{index}", stream=True)
                part = target.with_name(target.name + ".part")
                with part.open("wb") as f:
                    for chunk in response.iter_content(chunk_size=1 << 20):
                        digest.update(chunk)
                        f.write(chunk)
                if digest.hexdigest() != expected:
                    part.unlink()
                    raise IOError(f"{sim.alias}: checksum mismatch for {target.name}")
                part.rename(target)
        if complete:
            (directory / ".complete").touch()
        _downloaded.add(sim.alias)
        return directory

    def _local_files(self, sim: RemoteSimulation) -> pathlib.Path:
        """The entry's IMAS HDF5 directory in the mounted upload folder.

        SimDB copies an entry's files to <upload_folder>/<simulation uuid hex>/, keeping their layout
        below the common root of the uploaded paths (workers/tasks.py, copy_files_task); the IMAS HDF5
        entry is the directory holding master.h5.
        """
        base = self.files_root / uuid_module.UUID(sim.uuid).hex
        found = sorted({p.parent for p in base.rglob("master.h5")}) if base.is_dir() else []
        if len(found) != 1:
            raise FileNotFoundError(
                f"{sim.alias}: expected one IMAS HDF5 entry (master.h5) under {base}, found {len(found)}"
            )
        return found[0]

    def _pages(self, params: dict) -> Any:
        page = 1
        while True:
            headers = {"simdb-result-limit": str(PAGE_SIZE), "simdb-page": str(page)}
            data = self.api.get("simulations", params, headers=headers).json()
            yield from data["results"]
            if page * PAGE_SIZE >= data["count"]:
                return
            page += 1


def _convert(alias: str, key: str, value: Any) -> Any:
    """A stored metadata value of a single time-slice pulse as the notebooks use it: [value]."""
    if value is None:  # SimDB stores an array with no valid value as null
        return np.array([np.nan])
    if isinstance(value, dict) and set(value) == {"min", "max"}:
        if value["min"] != value["max"]:
            raise ValueError(
                f"{alias}: {key} is a range {value} but the entry has no HDF5 files, so its per-slice "
                "values are not available. Re-ingest this dataset with the current idsmigration (--remote)."
            )
        return np.array([value["min"]], dtype=float)
    if isinstance(value, list) and value and all(v == value[0] for v in value):
        return [value[0]]
    return value


def report() -> None:
    """Print how many multi-slice pulses were read from HDF5, and how many of them were downloaded now."""
    print(
        f"{len(_from_hdf5)} multi-slice pulses read from their HDF5 files "
        f"({len(_downloaded)} downloaded now, the rest from the local cache or the mounted upload folder)"
    )


def _is_range(value: Any) -> bool:
    """A numeric metadata value as SimDB stores it: {"min": ..., "max": ...}."""
    return isinstance(value, dict) and set(value) == {"min", "max"}


def _merge_missing(target: dict, source: dict) -> None:
    """Copy into `target` every entry of `source` it does not already have (recursing into dicts)."""
    for key, value in source.items():
        if key not in target:
            target[key] = value
        elif isinstance(target[key], dict) and isinstance(value, dict):
            _merge_missing(target[key], value)


def _to_dict(node: IDSStructure) -> dict:
    """Filled leaves of an IDS (sub)tree as a nested dict: arrays as np.ndarray, 0D as scalars."""
    out: dict[str, Any] = {}
    for child in node.iter_nonempty_():
        name = child.metadata.name
        if isinstance(child, IDSStructArray):
            out[name] = [_to_dict(el) for el in child]
        elif isinstance(child, IDSStructure):
            out[name] = _to_dict(child)
        elif child.metadata.ndim:
            out[name] = np.asarray(child.value)
        else:
            out[name] = child.value
    return out


def _temporary_variables(temp_ids: IDSStructure) -> dict:
    """{identifier/name: value} for every filled entry of the temporary IDS buckets.

    constant_* entries hold `value` directly, dynamic_* entries in `value/data`; per-slice string
    series (constant_string1d) are returned as lists, like SimDB returns string arrays.
    """
    result: dict[str, Any] = {}
    for bucket in temp_ids.iter_nonempty_():
        if not isinstance(bucket, IDSStructArray):
            continue
        dynamic = bucket.metadata.name.startswith("dynamic_")
        for el in bucket:
            name = str(el.identifier.name)
            leaf = el.value.data if dynamic else el.value
            if not name or not leaf.has_value:
                continue
            if bucket.metadata.name == "constant_string1d":
                result[name] = [str(v) for v in leaf.value]
            else:
                result[name] = np.asarray(leaf.value) if leaf.metadata.ndim else leaf.value
    return result


def get_db(
    remote: Optional[str] = None, files: Optional[Sequence[str]] = None, files_root: Optional[str] = None
) -> RemoteDB:
    """Connect to the SimDB server named `remote` in your simdb configuration (else its default remote).

    `files`: HDF5 files to download per multi-slice pulse, e.g. SUMMARY_ONLY when the notebook reads no
    temporary-IDS quantity (one request less per pulse); None (default) downloads all of them.
    `files_root`: read the HDF5 files from the server's mounted upload folder instead (see RemoteDB).
    """
    return RemoteDB(remote, files, files_root)


def prefetch(db: RemoteDB, sims: Iterable[RemoteSimulation], workers: int = DOWNLOAD_WORKERS) -> None:
    """Download, in parallel, the HDF5 files of every pulse in `sims` that has some and is not cached yet.

    Call it before looping over meta_dict(): downloading one pulse at a time is bound by request
    round trips, so a few threads make a first run several times faster. Later runs hit the cache.
    """
    todo = [sim for sim in sims if sim.has_files and not db._is_cached(sim)]
    if not todo:
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(db.fetch_files, sim) for sim in todo]
        for i, future in enumerate(as_completed(futures), start=1):
            future.result()  # re-raise download errors
            if i % 50 == 0 or i == len(todo):
                print(f"\r  downloaded {i}/{len(todo)} pulses".ljust(80), end="", flush=True)
    print()


def load_lake(dataset: str, remote: str = "itpa", lake: Optional[str] = None) -> Any:
    """The dataset's Parquet table (one row per time slice) as a pandas DataFrame.

    Read from the local lake directory `lake` (default: $ITPA_LAKE) if it holds the table, else
    downloaded from the server's /data/ route (written by export_lake.py on the VM), logged in like
    the `remote` SimDB remote (F5 cookie), and kept in ~/.cache/itpa_simdb/lake/<remote>/. The download
    is repeated only when the server's copy changed (ETag). df.attrs holds the source and sync time.
    """
    import pandas as pd
    import requests

    lake = lake or os.environ.get("ITPA_LAKE")
    if lake and (pathlib.Path(lake) / f"{dataset}.parquet").exists():
        df = pd.read_parquet(pathlib.Path(lake) / f"{dataset}.parquet")
        manifest = pathlib.Path(lake) / "_manifest.json"
        synced = json.loads(manifest.read_text())["datasets"][dataset]["synced"] if manifest.exists() else None
        df.attrs.update(source=str(pathlib.Path(lake) / f"{dataset}.parquet"), synced=synced)
        return df

    db = get_db(remote)
    parsed = urllib.parse.urlparse(db.api._url)
    base = f"{parsed.scheme}://{parsed.netloc}/data/"
    cache = cache_root() / "lake" / db.cache.name
    cache.mkdir(parents=True, exist_ok=True)
    target, etag_file = cache / f"{dataset}.parquet", cache / f"{dataset}.etag"

    def fetch(name: str, headers: dict) -> requests.Response:
        headers = {"User-Agent": "it_script_basic", **headers}
        r = requests.get(base + name, headers=headers, cookies=db.api._cookies, timeout=60)
        if r.status_code not in (200, 304):
            raise IOError(f"GET {base + name}: HTTP {r.status_code}")
        return r

    headers = {"If-None-Match": etag_file.read_text()} if target.exists() and etag_file.exists() else {}
    r = fetch(f"{dataset}.parquet", headers)
    if r.status_code == 200:
        if not r.content.startswith(b"PAR1"):  # e.g. an F5 login page instead of the file
            raise IOError(
                f"GET {base}{dataset}.parquet did not return a Parquet file; log in again with "
                f"`simdb remote {remote} version`"
            )
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(r.content)
        tmp.rename(target)
        etag_file.write_text(r.headers.get("ETag", ""))
    synced = fetch("_manifest.json", {}).json()["datasets"][dataset]["synced"]
    df = pd.read_parquet(target)
    df.attrs.update(source=base + f"{dataset}.parquet", synced=synced)
    return df


_LAKE_ID_COLUMNS = ("simdb_alias", "simdb_uuid", "slice")
_AOS_PART = re.compile(r"(.+)\[(\d+)\]")


class _LakeColumns:
    """A lake table's rows sorted by (simdb_alias, slice), each column converted once to a NumPy array,
    so a pulse's meta_dict() is built from array slices instead of per-pulse pandas operations."""

    def __init__(self, df: Any) -> None:
        from pandas.api.types import is_bool_dtype, is_numeric_dtype

        df = df.sort_values(["simdb_alias", "slice"], kind="stable")
        self.alias = df["simdb_alias"].to_numpy(dtype=object)
        self.uuid = df["simdb_uuid"].to_numpy(dtype=object)
        # (name, parsed key path, numeric?, string label candidate?, numeric 0-D?, values, null mask)
        self.columns = []
        for col in df.columns:
            if col in _LAKE_ID_COLUMNS:
                continue
            series = df[col]
            null = series.isna().to_numpy()
            if is_numeric_dtype(series.dtype) or is_bool_dtype(series.dtype):
                values, numeric = series.to_numpy(dtype=float, na_value=np.nan), True
            else:
                values, numeric = series.to_numpy(dtype=object), False
            path = _parse_lake_key(col)
            label = not numeric and "." not in col and "[" not in col
            scalar = numeric and _is_scalar_key(path)
            self.columns.append((col, path, numeric, label, scalar, values, null))

    def pulses(self) -> list[tuple[str, str, int, int]]:
        """(alias, uuid, start, end) of every pulse, by alias."""
        if not len(self.alias):
            return []
        starts = np.flatnonzero(np.r_[True, self.alias[1:] != self.alias[:-1]])
        ends = np.r_[starts[1:], len(self.alias)]
        return [(self.alias[s], self.uuid[s], int(s), int(e)) for s, e in zip(starts, ends)]

    def meta_dict(self, start: int, end: int) -> dict:
        root: dict = {}
        for _, path, numeric, label, scalar, values, null in self.columns:
            if null[start:end].all():
                continue  # no value for this pulse: left out, as a quantity missing from a SimDB entry
            v = values[start:end]
            if scalar:
                x = v[~null[start:end]][0]  # a 0-D quantity is one value per pulse, as in SimDB
                value: Any = int(x) if float(x).is_integer() else float(x)
            elif numeric:
                value = v.copy()
            elif label and isinstance(v[0], str) and (v == v[0]).all():
                value = v[0]  # constant top-level string (machine, dataset, ...): a plain label, as in SimDB
            else:
                value = [None if x is None or x != x else x for x in v]
            _set_lake_path(root, path, value)
        return root


class LakeSimulation:
    """One pulse of a lake table, with RemoteSimulation's interface (`alias`, `uuid`, `meta_dict()`)."""

    has_files = False

    def __init__(self, alias: str, uuid: str, table: _LakeColumns, start: int, end: int) -> None:
        self.alias = alias
        self.uuid = uuid
        self._table, self._start, self._end = table, start, end
        self._md: Optional[dict] = None

    def meta_dict(self) -> dict:
        """The nested dict meta_dict() gives for a SimDB entry, rebuilt from the pulse's rows: one value
        per slice for every column, except constant top-level strings (machine, dataset, ...), which
        are plain values like SimDB's labels. Columns with no value for this pulse are left out."""
        if self._md is None:
            self._md = self._table.meta_dict(self._start, self._end)
        return self._md

    def __repr__(self) -> str:
        return f"LakeSimulation({self.alias!r})"


_SCALAR_KEYS: dict[str, bool] = {}


def _is_scalar_key(path: list[tuple[str, Optional[int]]]) -> bool:
    """Whether a numeric lake column is a single value per pulse in SimDB: a 0-D summary IDS node
    (per the Data Dictionary), or a top-level label such as `pulse`. Temporary-IDS variables
    (unmapped.*, standard_name.*) and per-slice summary nodes stay arrays."""
    if path[0][0] in ("unmapped", "standard_name"):
        return False
    dd_path = "/".join(name for name, _ in path)
    if dd_path not in _SCALAR_KEYS:
        try:
            _SCALAR_KEYS[dd_path] = imas.IDSFactory().new("summary").metadata[dd_path].ndim == 0
        except Exception:  # not a summary path: a SimDB label (pulse, ...) if top-level
            _SCALAR_KEYS[dd_path] = len(path) == 1
    return _SCALAR_KEYS[dd_path]


def _parse_lake_key(key: str) -> list[tuple[str, Optional[int]]]:
    """"a.b[0].c" -> [("a", None), ("b", 0), ("c", None)]."""
    parts = []
    for part in key.split("."):
        m = _AOS_PART.fullmatch(part)
        parts.append((m.group(1), int(m.group(2))) if m else (part, None))
    return parts


def _set_lake_path(root: dict, path: list[tuple[str, Optional[int]]], value: Any) -> None:
    """Put `value` at `path` in the nested dict, creating dicts and AoS lists on the way."""
    node: Any = root
    for i, (name, index) in enumerate(path):
        last = i == len(path) - 1
        if not isinstance(node, dict):
            return  # a value already sits where a structure is needed: keep the first
        if index is None:
            if last:
                node[name] = value
            else:
                node = node.setdefault(name, {})
        else:
            items = node.setdefault(name, [])
            if not isinstance(items, list):
                return
            items.extend({} for _ in range(index + 1 - len(items)))
            if last:
                items[index] = value
            else:
                node = items[index]


class LakeDB:
    """Drop-in for RemoteDB in the notebooks (sc.query_dataset / sc.query_selected), reading the
    Parquet lake (load_lake) instead of querying SimDB pulse by pulse. Tables are loaded once."""

    def __init__(self, remote: str = "itpa", lake: Optional[str] = None) -> None:
        self.remote = remote
        self.lake = lake
        self._tables: dict[str, Any] = {}

    def table(self, dataset: str) -> Any:
        if dataset not in self._tables:
            self._tables[dataset] = load_lake(dataset, self.remote, self.lake)
            df = self._tables[dataset]
            print(f"{dataset}: {df.attrs['source']} (synced {df.attrs['synced']})")
        return self._tables[dataset]

    def query(self, keys: Optional[Iterable[str]] = None, **filters: str) -> list[LakeSimulation]:
        """Pulses whose columns equal every `key=value` filter (`dataset` selects the table), by alias.
        `keys` (RemoteDB.query's metadata selection) is accepted and ignored: a table has every column."""
        df = self.table(filters.pop("dataset"))
        for key, value in filters.items():
            df = df[df[key].astype(str) == str(value)] if key in df else df.iloc[0:0]
        table = _LakeColumns(df)
        return [LakeSimulation(alias, uuid, table, start, end) for alias, uuid, start, end in table.pulses()]


def get_lake(remote: str = "itpa", lake: Optional[str] = None) -> LakeDB:
    """Like get_db(), but the notebooks' queries read the Parquet lake (see load_lake)."""
    return LakeDB(remote, lake)


def guard(x: npt.ArrayLike) -> np.ndarray:
    """Replace the IMAS empty-float/empty-int sentinels with NaN."""
    a = np.asarray(x, dtype=float)
    is_empty = (np.abs(a) >= abs(EMPTY_FLOAT)) | (a == EMPTY_INT)
    return np.where(is_empty, np.nan, a)


def path(md: dict, *keys: str, n: int) -> np.ndarray:
    """Walk a nested meta_dict path"""
    node = md
    for k in keys:
        if not isinstance(node, dict) or k not in node:
            return np.full(n, np.nan)
        node = node[k]
    return guard(node)


def temp(md: dict, *names: str, n: int) -> np.ndarray:
    """First matching temporary-IDS quantity: unmapped.<name> or standard_name.<name>."""
    for bucket in ("unmapped", "standard_name"):
        for name in names:
            v = md.get(bucket, {}).get(name)
            if v is not None:
                return guard(v)
    return np.full(n, np.nan)


def temp_str(md: dict, *names: str, n: int) -> np.ndarray:
    """Like temp(), but for string-valued temporary-IDS quantities."""
    for bucket in ("unmapped", "standard_name"):
        for name in names:
            v = md.get(bucket, {}).get(name)
            if v is not None:
                return np.asarray(v, dtype=object)
    return np.full(n, "", dtype=object)


def path_str(md: dict, *keys: str, n: int) -> np.ndarray:
    """Like path(), but for string-valued quantities. Broadcasts a shot-scalar to length n."""
    node = md
    for k in keys:
        if not isinstance(node, dict) or k not in node:
            return np.full(n, "", dtype=object)
        node = node[k]
    arr = np.asarray(node, dtype=object)
    if arr.ndim == 0:
        return np.full(n, arr.item(), dtype=object)
    return arr


def query_selected(
    db: RemoteDB,
    dataset: str,
    selec_key: str,
    machine: Optional[str] = None,
    value: str = "1",
    keys: Optional[Iterable[str]] = None,
    parallel: bool = False,
) -> list[Any]:
    """Simulations for `dataset` (optionally restricted to `machine`) where unmapped.<selec_key>
    equals `value` in at least one time-slice.

    `keys`: metadata keys to fetch (see RemoteDB.query; unmapped.<selec_key> is added), None for all.
    `parallel`: download the HDF5 files of the dataset's multi-slice pulses with prefetch() before
    reading the flag, instead of one pulse at a time.
    """
    if keys is not None:
        keys = [*keys, f"unmapped.{selec_key}"]
    sims = query_dataset(db, dataset, machine, keys=keys)
    if parallel:
        prefetch(db, sims)
    target = float(value)
    return [sim for sim in sims if np.any(temp(sim.meta_dict(), selec_key, n=0) == target)]


def query_dataset(
    db: RemoteDB, dataset: str, machine: Optional[str] = None, keys: Optional[Iterable[str]] = None
) -> list[Any]:
    """All simulations for `dataset` (optionally restricted to `machine`), unfiltered by any
    selection flag. `keys`: metadata keys to fetch (see RemoteDB.query), None for all."""
    filters = {"dataset": dataset}
    if machine is not None:
        filters["machine"] = machine
    return db.query(keys=keys, **filters)
