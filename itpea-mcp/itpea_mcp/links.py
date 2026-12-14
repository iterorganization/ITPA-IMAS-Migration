"""Links into the landing site: explorer views (/explore/#...), SimDB dashboard and API.

explorer_hash() reproduces stateToHash() of landing/content/explore/explore.js, so a link opens exactly that view
(tests/test_itpea_mcp.py checks both give the same string).
"""

import urllib.parse
from typing import Optional

# Explorer quantities (keys of explorer.json) and the lake columns they come from; values in the explorer are shown
# in these units, so axis ranges are given in them too.
EXPLORER_QUANTITIES = {
    "time": ("time", "s"),
    "ip": ("global_quantities.ip.value", "MA, absolute value"),
    "b0": ("global_quantities.b0.value", "T, absolute value"),
    "ne": ("line_average.n_e.value", "1e19 m^-3"),
    "p_loss": ("global_quantities.power_loss.value", "MW"),
    "w_th": ("global_quantities.energy_thermal.value", "MJ"),
    "tau_e": ("global_quantities.tau_energy.value", "s"),
    "meff": ("volume_average.meff_hydrogenic.value", "u"),
    "zeff": ("line_average.zeff.value", "1"),
    "q95": ("global_quantities.q_95.value", "1, absolute value"),
    "kappa": ("boundary.elongation.value", "1"),
    "delta": ("boundary.triangularity_upper.value + boundary.triangularity_lower.value, mean", "1"),
    "r_geo": ("boundary.geometric_axis_r.value", "m"),
    "a_min": ("boundary.minor_radius.value", "m"),
}
COLUMN_TO_KEY = {col: key for key, (col, _) in EXPLORER_QUANTITIES.items() if "," not in col}
DEFAULTS = {"sel": "sel", "q": "", "x": "ip", "y": "b0", "color": "machine", "logx": True, "logy": True}
SUBSET_TO_SEL = {"paper": "sel", "other": "unsel", "all": "all"}


def explorer_key(name: str) -> str:
    """Explorer key for an explorer key or a lake column name."""
    if name in EXPLORER_QUANTITIES or name in ("machine", "dataset"):
        return name
    if name in COLUMN_TO_KEY:
        return COLUMN_TO_KEY[name]
    raise ValueError(f"{name!r} is not shown in the explorer; available: {', '.join(EXPLORER_QUANTITIES)}")


def _enc(value: str) -> str:
    # application/x-www-form-urlencoded as browsers' URLSearchParams: only *-._ and alphanumerics kept, space -> +
    return urllib.parse.quote_plus(value, safe="*").replace("~", "%7E")


def explorer_hash(
    x: str = "ip",
    y: str = "b0",
    color: str = "machine",
    datasets: Optional[list[str]] = None,
    machines: Optional[list[str]] = None,
    subset: str = "paper",
    search: str = "",
    logx: bool = True,
    logy: bool = True,
    xmin: Optional[float] = None,
    xmax: Optional[float] = None,
    ymin: Optional[float] = None,
    ymax: Optional[float] = None,
) -> str:
    """URL fragment of an explorer view; parameters in the explorer's order and encoding."""
    s = {
        "sel": SUBSET_TO_SEL[subset],
        "q": search,
        "x": explorer_key(x),
        "y": explorer_key(y),
        "color": explorer_key(color),
    }
    p: list[tuple[str, str]] = []
    if datasets is not None:
        p.append(("ds", ",".join(datasets)))
    if machines is not None:
        p.append(("m", ",".join(machines)))
    for k in ("sel", "q", "x", "y", "color"):
        if s[k] != DEFAULTS[k]:
            p.append((k, s[k]))
    if logx != DEFAULTS["logx"]:
        p.append(("logx", "1" if logx else "0"))
    if logy != DEFAULTS["logy"]:
        p.append(("logy", "1" if logy else "0"))
    for k, v in (("xmin", xmin), ("xmax", xmax), ("ymin", ymin), ("ymax", ymax)):
        if v is not None:
            p.append((k, _js_number(v)))
    return "&".join(f"{k}={_enc(v)}" for k, v in p)


def _js_number(v: float) -> str:
    """String(v) as in JavaScript for ordinary numbers (2.0 -> "2", 0.5 -> "0.5")."""
    v = float(v)
    return str(int(v)) if v.is_integer() and abs(v) < 1e21 else repr(v)


def dashboard_url(base: str, uuid: str) -> str:
    return f"{base}/dashboard/uuid/{urllib.parse.quote(uuid)}"


def api_url(base: str, uuid: str) -> str:
    return f"{base}/scenarios/api/v1.3/simulation/{urllib.parse.quote(uuid)}"
