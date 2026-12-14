"""Tests of itpea-mcp (itpea-mcp/itpea_mcp) on a small synthetic lake (no real data in the repository).

Run: pytest tests/test_itpea_mcp.py   (needs duckdb, pyarrow, pandas; the MCP round trip needs the `mcp` package,
the explorer-link comparison needs Node.js; those tests are skipped otherwise)
"""

import asyncio
import json
import pathlib
import shutil
import subprocess
import sys

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "itpea-mcp"))

from itpea_mcp import links  # noqa: E402
from itpea_mcp.lake import Lake, LakeError  # noqa: E402

IP = "global_quantities.ip.value"
B0 = "global_quantities.b0.value"


def _table(dataset: str, licence: str, flag: str, rows: list[tuple]) -> pa.Table:
    # rows: (machine, pulse, slice, ip [A], b0 [T], flag)
    return pa.table(
        {
            "dataset": [dataset] * len(rows),
            "simdb_alias": [f"{dataset}/{m}/{p}" for m, p, *_ in rows],
            "simdb_uuid": [f"{abs(hash((dataset, m, p))):032x}"[:32] for m, p, *_ in rows],
            "slice": pa.array([s for _, _, s, *_ in rows], pa.int64()),
            "machine": [m for m, *_ in rows],
            "pulse": pa.array([p for _, p, *_ in rows], pa.int64()),
            "time": [1.0 + s for _, _, s, *_ in rows],
            IP: [ip for *_, ip, _, _ in rows],
            B0: [b0 for *_, b0, _ in rows],
            flag: pa.array([f for *_, f in rows], pa.int64()),
            "license": [licence] * len(rows),
        }
    )


@pytest.fixture(scope="module")
def lake_dir(tmp_path_factory) -> pathlib.Path:
    d = tmp_path_factory.mktemp("lake")
    pq.write_table(
        _table(
            "p_lh_metal",
            "CC BY 4.0",
            "unmapped.SELEC2024",
            [
                ("JET", 1, 0, 2.5e6, 2.7, 1),
                ("JET", 1, 1, 2.6e6, 2.7, 1),
                ("JET", 2, 0, -1.0e6, 1.8, 0),
                ("AUG", 3, 0, 0.8e6, 2.5, 1),
                ("AUG", 4, 0, 1.0e6, -2.4, 1),
            ],
        ),
        d / "p_lh_metal.parquet",
    )
    pq.write_table(
        _table(
            "p_lh",
            "none (publication form pending)",
            "unmapped.SELEC2007",
            [
                ("JET", 10, 0, 3.0e6, 3.0, 1),
                ("ASDEX", 11, 0, 0.3e6, 2.2, 0),
            ],
        ),
        d / "p_lh.parquet",
    )
    col = lambda c, u, desc, **kw: {
        "column": c,
        "unit": u,
        "type": "float64",
        "description": desc,
        "group": "summary",
        **kw,
    }
    (d / "dictionary.json").write_text(
        json.dumps(
            {
                "datasets": {
                    ds: {
                        "dd_version": "4.1.1",
                        "columns": [
                            col(
                                IP,
                                "A",
                                "Total plasma current (toroidal component).",
                                dd_path="summary/global_quantities/ip/value",
                                source_column="IP",
                                status="mapped_caveat",
                                notes="sign convention not established",
                                filled=1.0,
                            ),
                            col(
                                B0,
                                "T",
                                "Vacuum toroidal field at R0.",
                                dd_path="summary/global_quantities/b0/value",
                                source_column="BT",
                                status="mapped",
                                filled=1.0,
                            ),
                        ],
                    }
                    for ds in ("p_lh_metal", "p_lh")
                }
            }
        )
    )
    (d / "_manifest.json").write_text(json.dumps({"datasets": {"p_lh_metal": {"synced": "2026-12-11T03:00:00"}}}))
    return d


@pytest.fixture
def lake(lake_dir) -> Lake:
    lk = Lake(lake_dir, "cc-by")
    lk.refresh()
    return lk


def test_datasets(lake):
    d = {x["dataset"]: x for x in lake.datasets()}
    assert d["p_lh_metal"]["time_slices"] == 5 and d["p_lh_metal"]["pulses"] == 4
    assert d["p_lh_metal"]["paper_subset"] == {"flag": "SELEC2024 = 1", "time_slices": 4}
    assert d["p_lh_metal"]["machines"] == {"JET": 3, "AUG": 2}
    assert d["p_lh_metal"]["raw_rows_available"] and not d["p_lh"]["raw_rows_available"]
    assert d["p_lh_metal"]["synced"] == {"p_lh_metal": "2026-12-11T03:00:00"}


def test_describe(lake):
    r = lake.describe(None, "plasma current", None, 10)
    assert r["matches"] == 2 and {c["dataset"] for c in r["columns"]} == {"p_lh", "p_lh_metal"}
    assert r["columns"][0]["unit"] == "A" and r["columns"][0]["status"] == "mapped_caveat"
    with pytest.raises(LakeError):
        lake.describe("nope", None, None, 10)


def test_summarize_matches_pandas(lake, lake_dir):
    r = lake.summarize(["p_lh_metal", "p_lh"], [IP], ["dataset", "machine"], {}, "paper")
    got = {(g["dataset"], g["machine"]): g for g in r["groups"]}
    for ds in ("p_lh_metal", "p_lh"):
        df = pd.read_parquet(lake_dir / f"{ds}.parquet")
        flag = [c for c in df.columns if c.startswith("unmapped.")][0]
        for m, g in df[df[flag] == 1].groupby("machine"):
            s = got[(ds, m)]
            assert s["time_slices"] == len(g)
            assert s[IP]["median"] == pytest.approx(g[IP].median()) and s[IP]["min"] == pytest.approx(g[IP].min())
    assert ("p_lh", "ASDEX") not in got  # not in the paper subset
    assert r["units"] == {IP: "A"} and r["provenance"]["subset"] == "paper"
    flt = lake.summarize(["p_lh_metal"], [IP], ["machine"], {"machine": "JET", IP: {"min": 2e6}}, "all")
    assert [(g["machine"], g["time_slices"]) for g in flt["groups"]] == [("JET", 2)]
    other = lake.summarize(["p_lh_metal"], [IP], [], {}, "other")
    assert other["groups"][0]["time_slices"] == 1
    with pytest.raises(LakeError):
        lake.summarize(["p_lh_metal"], ["no.such.column"], [], {}, "paper")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_parquet('/tmp/x.parquet')",
        "DROP TABLE p_lh_metal",
        "SELECT 1; SELECT 2",
        "COPY p_lh_metal TO '/tmp/x.csv'",
        "INSTALL httpfs",
        "ATTACH '/tmp/x.db'",
        "SET enable_external_access = true",
        "SELECT count(*) FROM p_lh",  # no open licence: not in the query database
    ],
)
def test_query_sandbox_refuses(lake, sql):
    with pytest.raises(LakeError):
        lake.query(sql, 10)


def test_query(lake):
    r = lake.query(
        f'SELECT machine, count(*) AS n FROM p_lh_metal WHERE "{IP}" > 0 GROUP BY machine ORDER BY machine', 10
    )
    assert r["columns"] == ["machine", "n"] and r["rows"] == [["AUG", 2], ["JET", 2]] and not r["truncated"]
    r = lake.query("SELECT dataset, count(*) FROM slices GROUP BY dataset", 10)
    assert r["rows"] == [["p_lh_metal", 5]]  # the restricted dataset is not in `slices`
    r = lake.query("SELECT * FROM p_lh_metal", 2)
    assert r["returned"] == 2 and r["truncated"]


def test_raw_rows_all(lake_dir):
    lk = Lake(lake_dir, "all")
    lk.refresh()
    assert lk.query("SELECT count(*) FROM p_lh", 1)["rows"] == [[2]]
    assert "slices" in lk.pulse("p_lh/JET/10", None)


def test_pulse(lake):
    r = lake.pulse("p_lh_metal/JET/1", [IP])
    assert [s["slice"] for s in r["slices"]] == [0, 1] and r["dashboard"].startswith("/dashboard/uuid/")
    assert r["units"] == {IP: "A"}
    restricted = lake.pulse("p_lh/JET/10", None)
    assert "slices" not in restricted and "not enabled" in restricted["note"]
    with pytest.raises(LakeError):
        lake.pulse("p_lh_metal/JET/999", None)


EXPLORER_CASES = [
    {},
    {"x": "ne", "y": "p_loss", "datasets": ["p_lh", "p_lh_metal"], "machines": ["JET"], "xmin": 2},
    {"machines": [], "subset": "all", "logx": False, "color": "dataset"},
    {"x": "a_min", "y": "r_geo", "logx": False, "logy": False, "subset": "other", "search": "JET/57812", "ymax": 0.5},
    {"x": IP, "y": B0, "datasets": ["tau_e_hmode"], "xmin": 1.5, "xmax": 3},
]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not available")
def test_explorer_link_matches_explorer_js():
    """links.explorer_hash() gives the same fragment as stateToHash() in landing/content/explore/explore.js."""
    sel = {"paper": "sel", "other": "unsel", "all": "all"}
    states = []
    for case in EXPLORER_CASES:
        s = {
            "datasets": case.get("datasets"),
            "machines": case.get("machines"),
            "sel": sel[case.get("subset", "paper")],
            "q": case.get("search", ""),
            "x": links.explorer_key(case.get("x", "ip")),
            "y": links.explorer_key(case.get("y", "b0")),
            "color": links.explorer_key(case.get("color", "machine")),
            "logx": case.get("logx", True),
            "logy": case.get("logy", True),
            "xmin": case.get("xmin"),
            "xmax": case.get("xmax"),
            "ymin": case.get("ymin"),
            "ymax": case.get("ymax"),
            "pt": None,
        }
        states.append(s)
    script = (
        f"const C = require({json.dumps(str(REPO / 'landing/content/explore/explore.js'))});"
        "const states = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "console.log(JSON.stringify(states.map((s) => C.stateToHash(Object.assign({}, C.DEFAULTS, s)))));"
    )
    js = json.loads(
        subprocess.run(
            ["node", "-e", script], input=json.dumps(states), capture_output=True, text=True, check=True
        ).stdout
    )
    py = [links.explorer_hash(**case) for case in EXPLORER_CASES]
    assert py == js


def test_mcp_round_trip(lake_dir, monkeypatch):
    pytest.importorskip("mcp")
    from mcp.client.client import Client

    from itpea_mcp import server as srv

    lk = Lake(lake_dir, "cc-by")
    monkeypatch.setattr(srv, "LAKE", lk)

    async def run():
        async with Client(srv.server) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert names == {"list_datasets", "describe_columns", "summarize", "query", "get_pulse", "explorer_link"}
            r = await c.call_tool("summarize", {"columns": [IP], "datasets": ["p_lh_metal"], "group_by": ["machine"]})
            assert not r.is_error and [g["time_slices"] for g in r.structured_content["groups"]] == [2, 2]
            r = await c.call_tool("query", {"sql": "SELECT * FROM read_csv('/etc/passwd')"})
            assert r.is_error and "Permission" in r.content[0].text  # the reason reaches the agent
            r = await c.call_tool("explorer_link", {"x": "ne", "y": "p_loss", "machines": ["JET"]})
            assert r.structured_content["url"] == "https://itpea-db.iter.org/explore/#m=JET&x=ne&y=p_loss"
            text = (await c.read_resource("itpea://dictionary/p_lh_metal")).contents[0].text
            assert json.loads(text)[0]["column"] == IP

    asyncio.run(run())


# ---------------------------------------------------------------- HTTP server: access check, host check

import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import requests  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def http_url(lake_dir):
    """itpea-mcp served over HTTP on a local port as in the container, with the default access check."""
    pytest.importorskip("mcp")
    uvicorn = pytest.importorskip("uvicorn")
    from itpea_mcp import server as srv
    from itpea_mcp.auth import Auth

    srv.LAKE = Lake(lake_dir, "cc-by")
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(srv.http_app(Auth({})), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
}
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


def _user(name: str = "alice") -> dict:
    from itpea_mcp.auth import Auth

    return {**HEADERS, Auth({}).user_header: name}


def test_auth_modes():
    from itpea_mcp.auth import Auth

    assert Auth({}).mode == "login" and Auth({"ITPEA_MCP_AUTH": "none"}).mode == "none"
    with pytest.raises(ValueError):
        Auth({"ITPEA_MCP_AUTH": "other"})


def test_http_login_required(http_url):
    r = requests.post(http_url + "/mcp", json=INIT, headers=HEADERS, timeout=10)
    assert r.status_code == 401 and "ITER login" in r.json()["error_description"]
    r = requests.post(http_url + "/mcp", json=INIT, headers=_user(""), timeout=10)
    assert r.status_code == 401  # blank user
    r = requests.post(http_url + "/mcp", json=INIT, headers=_user(), timeout=10)
    assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "itpea-mcp"
    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "summarize",
            "arguments": {"columns": [IP], "datasets": ["p_lh_metal"], "group_by": ["machine"]},
        },
    }
    r = requests.post(
        http_url + "/mcp", json=call, headers={**_user(), "MCP-Protocol-Version": "2025-06-18"}, timeout=10
    )
    assert r.status_code == 200 and "time_slices" in r.text


def test_http_host_check(http_url):
    public = requests.post(http_url + "/mcp", json=INIT, headers={**_user(), "Host": "itpea-db.iter.org"}, timeout=10)
    assert public.status_code == 200  # as forwarded by the landing nginx
    foreign = requests.post(http_url + "/mcp", json=INIT, headers={**_user(), "Host": "attacker.example"}, timeout=10)
    assert foreign.status_code in (400, 403, 421)  # DNS-rebinding protection
