"""Data layer of itpea-mcp: the Parquet lake written by the nightly sync (notebooks/export_lake.py), read-only.

<lake>/<dataset>.parquet   one row per time slice; columns named after IMAS summary paths (dots), typed and described
<lake>/dictionary.json     every column: IMAS DD documentation, unit, type, crosswalk source and status, share filled
<lake>/_manifest.json      sync time and counts per dataset

The tables are loaded into an in-memory DuckDB database; after that, external access (files, network, extensions) is
switched off and the configuration locked, so SQL from an agent can only read these tables. The lake is reloaded when
the nightly sync has changed it.
"""

import json
import pathlib
import threading
from typing import Any, Optional

import duckdb

# Each database's reference paper and paper-subset flag (crosswalk sidecars, resources/mappings/*_crosswalk.yaml).
DATASETS = {
    "p_lh": {
        "title": "International Global Threshold Database (IGDBTH) v4.7",
        "paper": "Y. R. Martin et al., J. Phys.: Conf. Ser. 123 012033 (2008)",
        "doi": "10.1088/1742-6596/123/1/012033",
        "subset": ("unmapped.SELEC2007", 1),
    },
    "p_lh_metal": {
        "title": "Metal-Wall L-H Threshold Database (ITPA TC-26)",
        "paper": "E. Delabie et al., Nucl. Fusion 66 036016 (2026)",
        "doi": "10.1088/1741-4326/ae39f2",
        "subset": ("unmapped.SELEC2024", 1),
    },
    "tau_e_hmode": {
        "title": "ITPA Global H-Mode Confinement Database DB5.2.3",
        "paper": "G. Verdoolaege et al., Nucl. Fusion 61 076006 (2021)",
        "doi": "10.1088/1741-4326/abdb91",
        "subset": ("unmapped.SELDB5", 1),
    },
    "tau_e_lmode": {
        "title": "ITER L-mode Confinement Database LDB3.2",
        "paper": "S. M. Kaye et al., Nucl. Fusion 37 1303 (1997)",
        "doi": "10.1088/0029-5515/37/9/I10",
        "subset": ("unmapped.SELDB1", 11),
    },
}
ID_COLUMNS = ["dataset", "machine", "simdb_alias", "slice"]
MAX_ROWS = 200
QUERY_TIMEOUT_S = 15.0


class LakeError(ValueError):
    """A request the lake cannot answer (unknown dataset/column, refused SQL)."""


def qident(name: str) -> str:
    """SQL identifier (column names contain dots and brackets)."""
    return '"' + name.replace('"', '""') + '"'


class Lake:
    def __init__(self, root: pathlib.Path) -> None:
        self.root = pathlib.Path(root)
        self._lock = threading.RLock()
        self._stamp: Optional[tuple] = None
        self.con: Any = None  # every dataset table and the view `slices`
        self.info: dict[str, dict] = {}
        self.dictionary: dict[str, list[dict]] = {}
        self.manifest: dict = {}

    # ------------------------------------------------------------------ loading

    def _files(self) -> list[pathlib.Path]:
        return [self.root / f"{ds}.parquet" for ds in DATASETS] + [self.root / "dictionary.json", self.root / "_manifest.json"]

    def refresh(self) -> None:
        """(Re)load when the files changed since the last load (cheap stat check on every request)."""
        stamp = tuple((p.name, p.stat().st_mtime_ns) for p in self._files() if p.exists())
        with self._lock:
            if stamp == self._stamp:
                return
            present = [ds for ds in DATASETS if (self.root / f"{ds}.parquet").exists()]
            if not present:
                raise LakeError(f"no dataset tables in {self.root}")
            con = self._database(present)
            info: dict[str, dict] = {}
            for ds in present:
                cols = [r[0] for r in con.execute(f"DESCRIBE {ds}").fetchall()]
                lic = con.execute(f"SELECT any_value(license) FROM {ds}").fetchone()[0] if "license" in cols else None
                rows, pulses = con.execute(f"SELECT count(*), count(DISTINCT simdb_uuid) FROM {ds}").fetchone()
                info[ds] = {"columns": cols, "license": lic or "unknown", "rows": rows, "pulses": pulses}
            dict_path = self.root / "dictionary.json"
            dictionary = json.loads(dict_path.read_text())["datasets"] if dict_path.exists() else {}
            man_path = self.root / "_manifest.json"
            manifest = json.loads(man_path.read_text()) if man_path.exists() else {}
            old = self.con
            self.con = con
            self.info, self.manifest, self._stamp = info, manifest, stamp
            self.dictionary = {ds: v.get("columns", []) for ds, v in dictionary.items()}
            self._dd_version = {ds: v.get("dd_version") for ds, v in dictionary.items()}
            if old is not None:
                old.close()

    def _database(self, datasets: list[str]) -> Any:
        """In-memory DuckDB with the dataset tables; then no external access (files, network, extensions) and a
        locked configuration, so SQL run on it can only read these tables."""
        con = duckdb.connect(":memory:")
        con.execute("SET threads = 2")
        con.execute("SET memory_limit = '2GB'")
        for ds in datasets:
            con.execute(f"CREATE TABLE {ds} AS SELECT * FROM read_parquet(?)", [str(self.root / f"{ds}.parquet")])
        if datasets:  # all time slices of these datasets, columns aligned by name
            con.execute("CREATE VIEW slices AS " + " UNION ALL BY NAME ".join(f"SELECT * FROM {ds}" for ds in datasets))
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        return con

    # ------------------------------------------------------------------ helpers

    def _check_dataset(self, ds: str) -> None:
        if ds not in self.info:
            raise LakeError(f"unknown dataset {ds!r}; available: {', '.join(self.info)}")

    def _check_columns(self, datasets: list[str], columns: list[str]) -> None:
        known = set().union(*(self.info[ds]["columns"] for ds in datasets))
        bad = [c for c in columns if c not in known]
        if bad:
            raise LakeError(f"unknown column(s) {bad} in {datasets}; use describe_columns to find column names")

    def provenance(self, datasets: list[str], **extra: Any) -> dict:
        return {
            "datasets": datasets,
            "synced": {ds: self.manifest.get("datasets", {}).get(ds, {}).get("synced") for ds in datasets},
            "dd_version": {ds: self._dd_version.get(ds) for ds in datasets},
            **extra,
        }

    def subset_sql(self, ds: str, subset: str) -> str:
        if subset == "all":
            return "TRUE"
        col, value = DATASETS[ds]["subset"]
        if col not in self.info[ds]["columns"]:
            return "TRUE" if subset == "all" else "FALSE"
        cond = f"{qident(col)} = {int(value)}"
        return cond if subset == "paper" else f"({qident(col)} IS DISTINCT FROM {int(value)})"

    def filters_sql(self, ds: str, filters: dict) -> tuple[str, list]:
        """{"machine": "JET"} equality, {"machine": ["JET", "AUG"]} membership, {"col": {"min": a, "max": b}} range."""
        parts, params = [], []
        for col, cond in (filters or {}).items():
            if col not in self.info[ds]["columns"]:
                parts.append("FALSE")  # column absent in this dataset: no row matches
                continue
            c = qident(col)
            if isinstance(cond, dict):
                if cond.get("min") is not None:
                    parts.append(f"{c} >= ?")
                    params.append(cond["min"])
                if cond.get("max") is not None:
                    parts.append(f"{c} <= ?")
                    params.append(cond["max"])
            elif isinstance(cond, list):
                parts.append(f"{c} IN ({', '.join('?' for _ in cond)})" if cond else "FALSE")
                params += cond
            else:
                parts.append(f"{c} = ?")
                params.append(cond)
        return " AND ".join(parts) or "TRUE", params

    def _run(self, sql: str, params: Optional[list] = None) -> tuple[list[str], list[tuple]]:
        """Execute with a time limit (the query is interrupted after QUERY_TIMEOUT_S)."""
        with self._lock:
            con = self.con
            timer = threading.Timer(QUERY_TIMEOUT_S, con.interrupt)
            timer.start()
            try:
                cur = con.execute(sql, params or [])
                cols = [d[0] for d in cur.description] if cur.description else []
                return cols, cur.fetchall()
            except duckdb.InterruptException:
                raise LakeError(f"query stopped after {QUERY_TIMEOUT_S:.0f} s; narrow it down") from None
            finally:
                timer.cancel()

    # ------------------------------------------------------------------ operations

    def datasets(self) -> list[dict]:
        out = []
        for ds, inf in self.info.items():
            meta = DATASETS[ds]
            _, machines = self._run(f"SELECT machine, count(*) FROM {ds} GROUP BY machine ORDER BY 2 DESC")
            col, value = meta["subset"]
            n_subset = self._run(f"SELECT count(*) FROM {ds} WHERE {qident(col)} = {int(value)}")[1][0][0] if col in inf["columns"] else 0
            out.append({
                "dataset": ds,
                "title": meta["title"],
                "paper": meta["paper"],
                "doi": "https://doi.org/" + meta["doi"],
                "license": inf["license"],
                "time_slices": inf["rows"],
                "pulses": inf["pulses"],
                "paper_subset": {"flag": f"{col.removeprefix('unmapped.')} = {value}", "time_slices": n_subset},
                "machines": dict(machines),
                "columns": len(inf["columns"]),
                **{k: v for k, v in self.provenance([ds]).items() if k != "datasets"},
                "table_url": f"/data/{ds}.parquet",
            })
        return out

    def describe(self, dataset: Optional[str], search: Optional[str], group: Optional[str], limit: int) -> dict:
        datasets = [dataset] if dataset else list(self.dictionary)
        for ds in datasets:
            self._check_dataset(ds)
        q = (search or "").lower()
        hits = []
        for ds in datasets:
            for e in self.dictionary.get(ds, []):
                if group and e.get("group") != group:
                    continue
                text = " ".join(str(e.get(k, "")) for k in ("column", "description", "dd_path", "source_column", "source_description", "notes"))
                if q and q not in text.lower():
                    continue
                hit = {"dataset": ds, "column": e["column"], "unit": e.get("unit", ""), "type": e.get("type", "")}
                hit.update({k: e[k] for k in (
                    "description", "dd_path", "source_column", "source_unit", "status", "notes", "filled", "group"
                ) if e.get(k) not in ("", None)})
                hits.append(hit)
        limit = max(1, min(int(limit), 200))
        return {"matches": len(hits), "returned": min(limit, len(hits)), "columns": hits[:limit]}

    def summarize(self, datasets: list[str], columns: list[str], group_by: list[str], filters: dict, subset: str) -> dict:
        if subset not in ("paper", "other", "all"):
            raise LakeError("subset must be 'paper', 'other' or 'all'")
        for ds in datasets:
            self._check_dataset(ds)
        self._check_columns(datasets, columns + group_by)
        parts, params = [], []
        for ds in datasets:
            where, p = self.filters_sql(ds, filters)
            have = self.info[ds]["columns"]
            sel = ", ".join(
                [f"'{ds}' AS dataset"]
                + [f"{qident(c)} AS {qident(c)}" if c in have else f"NULL AS {qident(c)}" for c in dict.fromkeys(group_by + columns) if c != "dataset"]
            )
            parts.append(f"SELECT {sel} FROM {ds} WHERE {self.subset_sql(ds, subset)} AND {where}")
            params += p
        base = " UNION ALL BY NAME ".join(parts)
        groups = [qident(g) for g in group_by]
        stats = []
        for c in columns:
            q = qident(c)
            stats += [
                f"count({q}) AS {qident(c + '|n')}",
                f"min({q}) AS {qident(c + '|min')}",
                f"quantile_cont({q}, 0.25) AS {qident(c + '|p25')}",
                f"median({q}) AS {qident(c + '|median')}",
                f"quantile_cont({q}, 0.75) AS {qident(c + '|p75')}",
                f"max({q}) AS {qident(c + '|max')}",
                f"avg({q}) AS {qident(c + '|mean')}",
            ]
        sql = f"SELECT {', '.join(groups + ['count(*) AS rows'] + stats)} FROM ({base}) t"
        if groups:
            sql += f" GROUP BY {', '.join(groups)} ORDER BY {', '.join(groups)}"
        names, rows = self._run(sql, params)
        units = self.units(datasets, columns)
        out = []
        for r in rows:
            rec = dict(zip(names, r))
            item = {g: rec[g] for g in group_by}
            item["time_slices"] = rec["rows"]
            for c in columns:
                item[c] = {s: _num(rec[f"{c}|{s}"]) for s in ("n", "min", "p25", "median", "p75", "max", "mean")}
            out.append(item)
        return {"groups": out, "units": units, "provenance": self.provenance(datasets, subset=subset, filters=filters)}

    def units(self, datasets: list[str], columns: list[str]) -> dict:
        out = {}
        for c in columns:
            for ds in datasets:
                e = next((x for x in self.dictionary.get(ds, []) if x["column"] == c), None)
                if e:
                    out[c] = e.get("unit", "")
                    break
        return out

    def query(self, sql: str, max_rows: int) -> dict:
        """Read-only SQL: exactly one SELECT (or WITH ... SELECT) statement over the dataset tables and `slices`."""
        try:
            statements = self.con.extract_statements(sql)
        except duckdb.Error as err:
            raise LakeError(f"SQL error: {err}") from None
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise LakeError("only a single SELECT statement is allowed")
        limit = max(1, min(int(max_rows), MAX_ROWS))
        try:
            names, rows = self._run(f"SELECT * FROM ({sql.rstrip().rstrip(';')}) q LIMIT {limit + 1}")
        except duckdb.Error as err:
            raise LakeError(f"SQL error: {err}") from None
        truncated = len(rows) > limit
        return {
            "columns": names,
            "rows": [[_num(v) for v in r] for r in rows[:limit]],
            "returned": min(len(rows), limit),
            "truncated": truncated,
            "note": f"only the first {limit} rows are returned; aggregate or filter in SQL" if truncated else "",
        }

    def pulse(self, ref: str, columns: Optional[list[str]]) -> dict:
        ref = ref.strip()
        for ds in self.info:
            hit = self._run(f"SELECT count(*) FROM {ds} WHERE simdb_alias = ? OR replace(simdb_uuid, '-', '') = ?", [ref, ref.replace("-", "")])
            if not hit[1][0][0]:
                continue
            uuid = self._run(f"SELECT any_value(simdb_uuid), any_value(simdb_alias) FROM {ds} WHERE simdb_alias = ? OR replace(simdb_uuid, '-', '') = ?",
                             [ref, ref.replace("-", "")])[1][0]
            result: dict[str, Any] = {
                "dataset": ds,
                "simdb_alias": uuid[1],
                "simdb_uuid": uuid[0],
                "dashboard": f"/dashboard/uuid/{uuid[0]}",
                "simdb_api": f"/scenarios/api/v1.3/simulation/{uuid[0]}",
            }
            cols = columns or [c for c in DEFAULT_PULSE_COLUMNS if c in self.info[ds]["columns"]]
            self._check_columns([ds], cols)
            names, rows = self._run(
                f"SELECT slice, {', '.join(qident(c) for c in cols)} FROM {ds} WHERE simdb_uuid = ? ORDER BY slice", [uuid[0]]
            )
            result["slices"] = [dict(zip(names, (_num(v) for v in r))) for r in rows]
            result["units"] = self.units([ds], cols)
            return result
        raise LakeError(f"no pulse with alias or UUID {ref!r}")


DEFAULT_PULSE_COLUMNS = [
    "machine", "pulse", "time", "global_quantities.ip.value", "global_quantities.b0.value", "line_average.n_e.value",
    "global_quantities.power_loss.value", "global_quantities.energy_thermal.value", "global_quantities.tau_energy.value",
    "volume_average.meff_hydrogenic.value", "line_average.zeff.value", "global_quantities.q_95.value",
    "boundary.elongation.value", "boundary.geometric_axis_r.value", "boundary.minor_radius.value",
]


def _num(v: Any) -> Any:
    """JSON-friendly value: floats rounded to 6 significant digits, NaN -> None."""
    if isinstance(v, float):
        if v != v:
            return None
        return float(f"{v:.6g}")
    return v
