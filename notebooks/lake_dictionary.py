"""Data dictionary and explicit column types of the Parquet lake (written by export_lake.py).

One entry per column of a dataset table, from three sources:

* the IMAS Data Dictionary, for `summary` IDS columns: the exact `documentation` text, unit and data type of the
  node in the DD version the data was written with (ids_properties.version_put.data_dictionary, DD 4.1.1 today),
  read with IMAS-Python. A leaf whose own text is generic ("Value", 'Upper error for "value"', ...) is described
  by its parent node, e.g. global_quantities.ip.value -> "Total plasma current (toroidal component). ...";
* the dataset's crosswalk (resources/mappings/csv/<dataset>_crosswalk.csv): source column, unit and description,
  mapping status and notes. Columns unmapped.<NAME> are the crosswalk's `manifest` rows (temporary IDS);
* the table itself: the share of rows with a value.

The Arrow type of each column follows the DD type (FLT -> float64, INT -> int64, STR -> string; a 1-D time trace
is one value per time slice), or the crosswalk's csv_dtype for unmapped.* columns. apply_schema() casts a table to
those types and stores the description, unit, DD path and source column as Parquet field metadata, so the file is
self-describing: pq.read_schema(path).field(name).metadata.
"""

import ast
import json
import pathlib
import re
from typing import Any, Optional

import pyarrow as pa
import pyarrow.compute as pc

LAKE_COLUMNS = {
    "dataset": ("Dataset alias: the SimDB `dataset` value of the migrated database", "string"),
    "simdb_alias": ("SimDB alias of the pulse entry (<dataset>/<machine>/<pulse>)", "string"),
    "simdb_uuid": ("SimDB UUID of the pulse entry", "string"),
    "slice": ("Time-slice index within the pulse (0 = first)", "int64"),
}
SIMDB_COLUMNS = {
    "license": "Licence of the dataset (SimDB metadata, from the crosswalk sidecar)",
    "status": "SimDB validation status of the entry",
    "metadata_dd_version": "DD version of the SimDB metadata",
    "uploaded_by": "Who uploaded the entry to SimDB",
}
ARROW = {"FLT": pa.float64(), "INT": pa.int64(), "STR": pa.string(), "string": pa.string(), "int64": pa.int64(), "float64": pa.float64()}
GENERIC_LEAVES = {"value", "value_error_upper", "value_error_lower", "source", "index", "name", "description"}

_factories: dict[str, Any] = {}


def _summary_metadata(dd_version: str) -> Any:
    if dd_version not in _factories:
        import imas  # only needed when building the dictionary

        _factories[dd_version] = imas.IDSFactory(dd_version).new("summary").metadata
    return _factories[dd_version]


def _clean(text: str) -> str:
    return " ".join(str(text or "").split())


def dd_entry(column: str, dd_version: str) -> Optional[dict]:
    """DD facts of a summary IDS column (dotted lake name, AoS as name[i]); None if not a summary node."""
    md = _summary_metadata(dd_version)
    parts = column.split(".")
    bare = "/".join(re.sub(r"\[\d+\]$", "", p) for p in parts)
    try:
        leaf = md[bare]
    except Exception:
        return None
    if leaf.data_type.name in ("STRUCTURE", "STRUCT_ARRAY"):
        return None
    shown = "summary/" + "/".join(re.sub(r"\[(\d+)\]$", r"(\1)", p) for p in parts)
    leaf_doc = _clean(leaf.documentation)
    quantity = leaf_doc
    if parts[-1] in GENERIC_LEAVES and len(parts) > 1:
        parent = md["/".join(bare.split("/")[:-1])]
        quantity = _clean(parent.documentation)
    role = {
        "value": "",
        "value_error_upper": "Upper error of: ",
        "value_error_lower": "Lower error of: ",
        "source": "Source (origin of the data) of: ",
    }.get(parts[-1])
    description = (role + quantity) if role is not None else (quantity if quantity == leaf_doc else f"{quantity} — {leaf_doc}")
    return {
        "dd_path": shown,
        "dd_type": f"{leaf.data_type.name}_{leaf.ndim}D",
        "unit": leaf.units or "",
        "description": description,
        "dd_documentation": leaf_doc,
        "type": {"FLT": "float64", "INT": "int64", "STR": "string"}.get(leaf.data_type.name, "string"),
    }


def _targets(imas_path: Any) -> list[str]:
    """Lake column prefixes (dotted, AoS as name[i]) a crosswalk imas_path writes to."""
    text = str(imas_path or "").strip()
    if not text or text.lower() == "nan":
        return []
    paths: list[str] = []
    if text.startswith("{"):  # machine-keyed: {"JET": "summary/...", ...}
        try:
            for v in ast.literal_eval(text).values():
                paths += v if isinstance(v, (list, tuple)) else [v]
        except (ValueError, SyntaxError):
            return []
    else:
        paths = [p for p in text.split("&")]
    out = []
    for p in paths:
        p = str(p).strip()
        if not p.startswith("summary/"):
            continue
        p = re.sub(r"\(:\)", "", p[len("summary/"):])
        p = re.sub(r"\((\d+)\)", r"[\1]", p)
        out.append(p.replace("/", "."))
    return [re.sub(r"\[0\]$", "", t) if t == "time[0]" else t for t in out]


def _csv_type(csv_dtype: Any) -> Optional[str]:
    t = str(csv_dtype or "")
    if "float" in t:
        return "float64"
    if "integer" in t:
        return "int64"
    if "string" in t:
        return "string"
    return None


def load_crosswalk(mappings: pathlib.Path, dataset: str) -> list[dict]:
    """Crosswalk rows of the dataset (the CSV projection of the workbook), or [] if not found."""
    import pandas as pd

    path = mappings / f"{dataset}_crosswalk.csv"
    if not path.exists():
        return []
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    return [r for r in df.to_dict("records") if str(r.get("csv_column", "")).strip()]


def build_dictionary(dataset: str, table: pa.Table, crosswalk: list[dict], dd_version: str) -> list[dict]:
    """One entry per column of `table` (see the module docstring)."""
    by_prefix: dict[str, dict] = {}
    by_manifest: dict[str, dict] = {}
    for row in crosswalk:
        if row.get("status") == "manifest":
            by_manifest[row["csv_column"].strip()] = row
        for t in _targets(row.get("imas_path")):
            by_prefix.setdefault(t, row)

    def crosswalk_row(col: str) -> Optional[dict]:
        if col.startswith(("unmapped.", "standard_name.")):
            return by_manifest.get(col.split(".", 1)[1])
        best = None
        for prefix, row in by_prefix.items():  # longest prefix of the column path
            if (col == prefix or col.startswith(prefix + ".")) and (best is None or len(prefix) > len(best[0])):
                best = (prefix, row)
        return best[1] if best else None

    rows = table.num_rows
    entries = []
    for col in table.column_names:
        filled = (rows - table.column(col).null_count) / rows if rows else 0.0
        e: dict[str, Any] = {"column": col, "filled": round(filled, 4)}
        if col in LAKE_COLUMNS:
            e.update(group="lake", description=LAKE_COLUMNS[col][0], type=LAKE_COLUMNS[col][1], unit="")
        elif col in SIMDB_COLUMNS:
            e.update(group="simdb", description=SIMDB_COLUMNS[col], type="string", unit="")
        elif col.startswith(("unmapped.", "standard_name.")):
            row = crosswalk_row(col)
            e.update(
                group="temporary",
                description=_clean(row.get("csv_description")) if row else "",
                unit=(row.get("csv_unit") or "") if row else "",
                type=(_csv_type(row.get("csv_dtype")) if row else None) or _current_type(table.schema.field(col).type),
            )
        else:
            dd = dd_entry(col, dd_version)
            if dd is None:
                e.update(group="other", description="", unit="", type=_current_type(table.schema.field(col).type))
            else:
                e.update(group="summary", **dd)
        row = crosswalk_row(col) if e["group"] in ("summary", "temporary") else None
        if row:
            e["source_column"] = row["csv_column"].strip()
            e["source_unit"] = (row.get("csv_unit") or "").strip()
            e["source_description"] = _clean(row.get("csv_description"))
            e["status"] = (row.get("status") or "").strip()
            notes = _clean(row.get("notes"))
            if notes:
                e["notes"] = notes
        entries.append(e)
    return entries


def _current_type(t: pa.DataType) -> str:
    if pa.types.is_integer(t):
        return "int64"
    if pa.types.is_floating(t):
        return "float64"
    return "string"


def apply_schema(table: pa.Table, entries: list[dict], dataset: str, dd_version: str) -> pa.Table:
    """`table` cast to the dictionary types, with each column's description, unit, DD path and source column as
    field metadata. A column that cannot be cast keeps its type and gets a `type_note` in its entry."""
    by_col = {e["column"]: e for e in entries}
    arrays, fields = [], []
    for name in table.column_names:
        col = table.column(name)
        e = by_col.get(name, {})
        target = ARROW.get(e.get("type", ""), None)
        if target is not None and not col.type.equals(target):
            try:
                if pa.types.is_null(col.type):
                    col = pa.nulls(len(col), target)
                elif pa.types.is_string(target):
                    col = pc.cast(col, target)
                else:
                    col = pc.cast(col, target, safe=True)
            except (pa.ArrowInvalid, pa.ArrowNotImplementedError) as err:
                e["type_note"] = f"kept {col.type}: values do not all convert to {e['type']} ({str(err)[:120]})"
                e["type"] = _current_type(col.type)
        meta = {k: str(e[k]) for k in ("description", "unit", "dd_path", "dd_type", "source_column", "status") if e.get(k)}
        fields.append(pa.field(name, col.type, metadata={k.encode(): v.encode() for k, v in meta.items()}))
        arrays.append(col)
    schema = pa.schema(fields, metadata={
        b"dataset": dataset.encode(),
        b"dd_version": dd_version.encode(),
        b"dictionary": b"/data/dictionary.json (column descriptions, units, DD paths, crosswalk mapping)",
    })
    return pa.Table.from_arrays(arrays, schema=schema)


def dd_version_of(table: pa.Table, default: str = "4.1.1") -> str:
    """DD version the data was written with (ids_properties.version_put.data_dictionary), else `default`."""
    name = "ids_properties.version_put.data_dictionary"
    if name in table.column_names:
        values = [v for v in table.column(name).to_pylist() if v]
        if values:
            return str(values[0])
    return default


def write_json(path: pathlib.Path, doc: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    tmp.rename(path)
