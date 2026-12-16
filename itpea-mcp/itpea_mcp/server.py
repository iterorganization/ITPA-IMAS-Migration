"""itpea-mcp: MCP server giving AI agents read-only, analysis-level access to the ITPEA databases.

Runs on the server VM next to the lake (lake/): reads /srv/itpa-lake (mounted at /lake) and serves MCP over
streamable HTTP at /mcp. Configuration (environment):

    ITPEA_LAKE          lake directory                       (default /lake)
    ITPEA_PUBLIC_URL    base of links in results             (default https://itpea-db.iter.org)
    ITPEA_MCP_HOST/PORT listen address                       (default 0.0.0.0:8095)
    ITPEA_MCP_ALLOWED_HOSTS  accepted host names, comma-separated

Users connect through https://itpea-db.iter.org/mcp with their ITER login.
"""

import json
import os
import pathlib
from typing import Any, Literal, Optional

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from . import __version__, links
from .auth import Auth, AuthApp
from .lake import DATASETS, Lake, LakeError

GUIDE = """\
ITPEA databases: four ITPA multi-machine databases migrated to the IMAS `summary` IDS (one row per time slice):
p_lh (L-H threshold, Martin 2008), p_lh_metal (metal-wall L-H threshold, TC-26, Delabie 2026),
tau_e_hmode (H-mode confinement DB5.2.3, Verdoolaege 2021), tau_e_lmode (L-mode confinement LDB3.2, Kaye 1997).

How to work with it:
1. list_datasets, then describe_columns before using a column: names are IMAS summary paths with dots
   (global_quantities.ip.value = summary/global_quantities/ip/value); unmapped.<NAME> are source variables
   without an IMAS path. Read `notes` and `status`: mapped_caveat means the mapping has a known caveat.
2. Values are in the IMAS Data Dictionary SI units (A, T, m^-3, W, J, s), as in the DD version of the data (4.1.1).
3. Signs follow the source data: Ip, B0 and q95 can be negative (e.g. JET, AUG); use abs() for magnitudes.
4. global_quantities.power_loss is "Power through separatrix" in the DD but holds the databases' loss power PLTH
   (with database-specific conventions, see its notes); do not present it as a measured separatrix power.
5. Each database marks the time slices its reference paper used ("paper subset"); summarize uses it by default.
   Say which subset you used.
6. Report provenance: datasets, subset, filters, number of time slices and the sync time from the results.
7. Fits or statistics you compute are statistical results on this data, not validated scaling laws.
Licence: all four databases are open (CC BY); cite the reference paper of each database used.
"""

LAKE = Lake(pathlib.Path(os.environ.get("ITPEA_LAKE", "/lake")))
PUBLIC_URL = os.environ.get("ITPEA_PUBLIC_URL", "https://itpea-db.iter.org").rstrip("/")

server = MCPServer(
    name="itpea-mcp",
    title="ITPEA databases (ITPA, IMAS)",
    description="Read-only access to the ITPEA Parquet lake: dataset overview, column dictionary, statistics, SQL, pulses, explorer links.",
    instructions=GUIDE,
    website_url=PUBLIC_URL,
    version=__version__,
)

Subset = Literal["paper", "other", "all"]


def _lake() -> Lake:
    LAKE.refresh()
    return LAKE


def _absolute(result: dict) -> dict:
    for key in ("dashboard", "simdb_api"):
        if key in result and result[key].startswith("/"):
            result[key] = PUBLIC_URL + result[key]
    return result


@server.tool(title="List the datasets")
def list_datasets() -> list[dict[str, Any]]:
    """The four ITPEA databases: title, reference paper (DOI), licence, number of time slices and pulses, machines
    (time slices per machine), the paper-subset flag and its size, whether individual rows can be returned, the
    IMAS DD version and the last sync time. Start here."""
    out = _lake().datasets()
    for d in out:
        d["table_url"] = PUBLIC_URL + d["table_url"]
    return out


@server.tool(title="Describe columns")
def describe_columns(
    search: Optional[str] = None,
    dataset: Optional[str] = None,
    group: Optional[Literal["summary", "temporary", "lake", "simdb", "other"]] = None,
    limit: int = 40,
) -> dict[str, Any]:
    """Find columns and what they mean. Searches column names, descriptions (exact IMAS DD documentation for
    IMAS columns), DD paths, source (ITPA) column names and crosswalk notes, e.g. search="plasma current",
    "SELEC", "triangularity". group: summary = IMAS summary IDS columns, temporary = source variables without an
    IMAS path (unmapped.*), lake/simdb = bookkeeping. Returns unit (SI, as in the DD), type, DD path, source column,
    mapping status (mapped / mapped_caveat / manifest), notes and the share of rows with a value (filled)."""
    try:
        return _lake().describe(dataset, search, group, limit)
    except LakeError as err:
        raise ToolError(str(err)) from None


@server.tool(title="Summary statistics")
def summarize(
    columns: list[str],
    datasets: Optional[list[str]] = None,
    group_by: Optional[list[str]] = None,
    filters: Optional[dict[str, Any]] = None,
    subset: Subset = "paper",
) -> dict[str, Any]:
    """Count, min, quartiles, median, max and mean of numeric columns, per group (default: per machine and
    dataset). Works for every dataset. subset: "paper" = the time slices each database's reference
    paper used (default), "other" = the rest, "all". filters: {"machine": "JET"}, {"machine": ["JET", "AUG"]},
    {"global_quantities.ip.value": {"min": 2e6}} (SI units, signed values). Column names from describe_columns."""
    lake = _lake()
    try:
        return lake.summarize(
            datasets or list(lake.info),
            columns,
            group_by if group_by is not None else ["dataset", "machine"],
            filters or {},
            subset,
        )
    except LakeError as err:
        raise ToolError(str(err)) from None


@server.tool(title="Read-only SQL")
def query(sql: str, max_rows: int = 100) -> dict[str, Any]:
    """One read-only DuckDB SELECT over the dataset tables p_lh_metal, tau_e_hmode (and p_lh, tau_e_lmode if the
    server allows their rows) and the view `slices` (all of them, columns aligned by name, with a `dataset` column).
    Quote column names: SELECT machine, count(*) FROM tau_e_hmode WHERE "unmapped.SELDB5" = 1 GROUP BY machine.
    Aggregate in SQL: at most 200 rows are returned. No file, network or write access."""
    try:
        return _lake().query(sql, max_rows)
    except LakeError as err:
        raise ToolError(str(err)) from None


@server.tool(title="Get a pulse")
def get_pulse(pulse: str, columns: Optional[list[str]] = None) -> dict[str, Any]:
    """All time slices of one pulse, by SimDB alias (e.g. "tau_e_hmode/JET/57812") or UUID, with the main plasma
    parameters (or the given columns), units and links to the SimDB dashboard and API."""
    try:
        return _absolute(_lake().pulse(pulse, columns))
    except LakeError as err:
        raise ToolError(str(err)) from None


@server.tool(title="Explorer link")
def explorer_link(
    x: str = "ip",
    y: str = "b0",
    color: str = "machine",
    datasets: Optional[list[str]] = None,
    machines: Optional[list[str]] = None,
    subset: Subset = "paper",
    search: str = "",
    logx: bool = True,
    logy: bool = True,
    xmin: Optional[float] = None,
    xmax: Optional[float] = None,
    ymin: Optional[float] = None,
    ymax: Optional[float] = None,
) -> dict[str, Any]:
    """A link to the interactive explorer (scatter plot + table) showing this view, to give the user a plot.
    x, y, color: explorer quantities ip, b0, ne, p_loss, w_th, tau_e, meff, zeff, q95, kappa, delta, r_geo, a_min,
    time (or their lake column names); color can also be machine or dataset. The explorer shows |Ip| in MA,
    n_e in 1e19 m^-3, powers in MW and energies in MJ: give axis ranges in those units."""
    try:
        frag = links.explorer_hash(x, y, color, datasets, machines, subset, search, logx, logy, xmin, xmax, ymin, ymax)
    except (ValueError, KeyError) as err:
        raise ToolError(str(err)) from None
    return {
        "url": f"{PUBLIC_URL}/explore/" + (f"#{frag}" if frag else ""),
        "units": {k: u for k, (_, u) in links.EXPLORER_QUANTITIES.items()},
    }


@server.resource("itpea://guide", name="guide", title="How to use the ITPEA data", mime_type="text/plain")
def guide() -> str:
    """Conventions, caveats and licences to follow when analysing the ITPEA data."""
    return GUIDE


@server.resource("itpea://datasets", name="datasets", title="Datasets", mime_type="application/json")
def datasets_resource() -> str:
    """The list_datasets result as JSON."""
    return json.dumps(list_datasets(), indent=1)


@server.resource(
    "itpea://dictionary/{dataset}",
    name="dictionary",
    title="Column dictionary of a dataset",
    mime_type="application/json",
)
def dictionary_resource(dataset: str) -> str:
    """Every column of the dataset: IMAS DD documentation, unit, type, crosswalk source, status, notes, filled."""
    lake = _lake()
    if dataset not in lake.dictionary:
        raise ValueError(f"unknown dataset {dataset!r}; available: {', '.join(lake.dictionary)}")
    return json.dumps(lake.dictionary[dataset], indent=1, ensure_ascii=False)


@server.prompt(title="Reproduce a paper's data selection")
def reproduce_paper_subset(dataset: str) -> str:
    """Check that the dataset's paper subset matches its reference paper."""
    meta = DATASETS.get(dataset, {})
    return (
        f"For the ITPEA dataset {dataset} ({meta.get('paper', 'see list_datasets')}): use list_datasets and "
        "describe_columns to find its paper-subset flag, then summarize with subset='paper' grouped by machine. "
        "Report the number of time slices and pulses per machine and the ranges of Ip, B0 and n_e, with units, "
        "and compare them with the paper's description of its data set. State the sync time you used."
    )


def transport_security() -> TransportSecuritySettings:
    """Accepted host names."""
    public = PUBLIC_URL.split("://", 1)[-1].split("/", 1)[0]
    default = f"{public},{public}:*,localhost:*,127.0.0.1:*,itpea-mcp:*"
    hosts = [h.strip() for h in os.environ.get("ITPEA_MCP_ALLOWED_HOSTS", default).split(",") if h.strip()]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts, allowed_origins=[f"https://{public}"]
    )


def http_app(auth: "Auth | None" = None) -> AuthApp:
    """The HTTP application: MCP at /mcp (stateless, JSON answers) behind the access check."""
    app = server.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True, transport_security=transport_security()
    )
    return AuthApp(app, auth or Auth())


def main() -> None:
    import logging

    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    LAKE.refresh()  # fail early if the lake is missing
    uvicorn.run(
        http_app(), host=os.environ.get("ITPEA_MCP_HOST", "0.0.0.0"), port=int(os.environ.get("ITPEA_MCP_PORT", "8095"))
    )


if __name__ == "__main__":
    main()
