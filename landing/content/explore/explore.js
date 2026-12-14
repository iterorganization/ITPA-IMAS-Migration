/* Data Explorer: every time slice of the ITPEA databases in one workspace
 * (filters | scatter plot + data table | details), served at /explore/.
 *
 * Data: /data/explorer.json, written by the nightly lake sync (notebooks/export_lake.py, write_explorer):
 *   {generated, rows, columns: [{key, label, unit, paths}], datasets: {name: {selection, synced}},
 *    data: {dataset[], machine[], alias[], uuid[], slice[], selected[], <key>[] ...}}
 * "selected" is each database's paper subset (scientific selection criteria). Points picked interactively on the
 * plot or in the table are called "marked" everywhere, so the two are never confused.
 *
 * The first part (Core) has no DOM access and is also loaded by tests in Node.
 */
(function () {
  "use strict";

  const DATA_URL = "/data/explorer.json";
  const ID_COLUMNS = ["dataset", "machine", "alias", "slice"];
  const PALETTE = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
    "#393b79", "#ad494a", "#8ca252", "#bd9e39", "#843c39", "#7b4173", "#3182bd", "#e6550d", "#31a354", "#756bb1",
    "#636363", "#6baed6", "#fd8d3c", "#74c476", "#9e9ac8", "#969696", "#9c9ede", "#e7ba52", "#d6616b", "#ce6dbd",
  ];
  const DEFAULTS = {
    datasets: null, // null = all datasets in the file
    machines: null, // null = all machines; an array = exactly those (empty = none)
    sel: "sel", // sel = paper subset | unsel = other slices | all
    q: "",
    x: "ip",
    y: "b0",
    color: "machine",
    logx: true, // log-log: Ip spans three orders of magnitude and scaling laws are power laws
    logy: true,
    xmin: null,
    xmax: null,
    ymin: null,
    ymax: null,
    pt: null, // row shown in the details panel (stable row key)
  };

  /** One-click views (no derived quantities). Each sets the axes, scales, colour and dataset/subset filters;
   *  the machine and pulse filters are kept. */
  const PRESETS = {
    operating: {
      label: "Operating space: |Ip| vs |B0|",
      set: { x: "ip", y: "b0", logx: true, logy: true, color: "machine", datasets: null, sel: "sel" },
    },
    lh: {
      label: "L-H threshold: P_loss vs n_e",
      set: { x: "ne", y: "p_loss", logx: true, logy: true, color: "machine", datasets: ["p_lh", "p_lh_metal"], sel: "sel" },
    },
    confinement: {
      label: "Confinement: τ_E vs |Ip|",
      set: { x: "ip", y: "tau_e", logx: true, logy: true, color: "machine", datasets: ["tau_e_hmode", "tau_e_lmode"], sel: "sel" },
    },
    size: {
      label: "Machine size: R vs a",
      set: { x: "a_min", y: "r_geo", logx: false, logy: false, color: "machine", datasets: null, sel: "all" },
    },
  };

  /** The preset the state corresponds to (ranges unset), or "" for a custom view. */
  function matchPreset(s) {
    if (s.xmin !== null || s.xmax !== null || s.ymin !== null || s.ymax !== null) return "";
    const same = (a, b) => JSON.stringify(a || null) === JSON.stringify(b || null);
    for (const [name, p] of Object.entries(PRESETS)) {
      const ds = s.datasets ? s.datasets.slice().sort() : null;
      const pds = p.set.datasets ? p.set.datasets.slice().sort() : null;
      if (["x", "y", "logx", "logy", "color", "sel"].every((k) => s[k] === p.set[k]) && same(ds, pds)) return name;
    }
    return "";
  }

  // ------------------------------------------------------------------ Core (no DOM)

  /** Numeric columns as Float64Array (null -> NaN), the rest unchanged; plus the row-key index. */
  function prepare(doc) {
    const numeric = doc.columns.map((c) => c.key);
    const data = Object.assign({}, doc.data);
    for (const key of numeric) {
      const src = doc.data[key];
      const arr = new Float64Array(src.length);
      for (let i = 0; i < src.length; i++) arr[i] = src[i] === null ? NaN : src[i];
      data[key] = arr;
    }
    const db = Object.assign({}, doc, { data: data, n: doc.rows, numeric: numeric });
    db.keyIndex = new Map();
    for (let i = 0; i < db.n; i++) db.keyIndex.set(rowKey(db, i), i);
    return db;
  }

  /** Stable row identifier: dataset, pulse alias and time-slice index. */
  function rowKey(db, i) {
    return db.data.dataset[i] + "|" + db.data.alias[i] + "|" + db.data.slice[i];
  }

  function inRange(v, lo, hi) {
    return (lo === null || v >= lo) && (hi === null || v <= hi);
  }

  /** Classify every row: null if it fails the dataset/machine/search filters, else the first further reason it
   *  is not plotted ("subset", "xy", "range"), or "" if it is plotted. */
  function classifier(db, s, ignoreMachines) {
    const d = db.data;
    const datasets = s.datasets ? new Set(s.datasets) : null;
    const machines = !ignoreMachines && s.machines ? new Set(s.machines) : null;
    const q = (s.q || "").trim().toLowerCase();
    const x = d[s.x];
    const y = d[s.y];
    return function (i) {
      if (datasets && !datasets.has(d.dataset[i])) return null;
      if (machines && !machines.has(d.machine[i])) return null;
      if (q && d.alias[i].toLowerCase().indexOf(q) < 0) return null;
      if (s.sel === "sel" && !d.selected[i]) return "subset";
      if (s.sel === "unsel" && d.selected[i]) return "subset";
      const xv = x[i];
      const yv = y[i];
      if (!Number.isFinite(xv) || !Number.isFinite(yv)) return "xy";
      if ((s.logx && xv <= 0) || (s.logy && yv <= 0)) return "xy";
      if (!inRange(xv, s.xmin, s.xmax) || !inRange(yv, s.ymin, s.ymax)) return "range";
      return "";
    };
  }

  /** Indices of the rows passing the filters and plottable on the current axes (finite, > 0 on log axes). */
  function filterIndices(db, s) {
    const why = classifier(db, s, false);
    const out = [];
    for (let i = 0; i < db.n; i++) if (why(i) === "") out.push(i);
    return out;
  }

  /** Why rows matching the dataset/machine/search filters are not plotted. */
  function explainCounts(db, s) {
    const why = classifier(db, s, false);
    const c = { matching: 0, shown: 0, subset: 0, xy: 0, range: 0 };
    for (let i = 0; i < db.n; i++) {
      const r = why(i);
      if (r === null) continue;
      c.matching++;
      if (r === "") c.shown++;
      else c[r]++;
    }
    return c;
  }

  /** Per machine: [rows plotted with every filter except the machine filter, all rows of that machine]. */
  function machineCounts(db, s) {
    const why = classifier(db, s, true);
    const out = {};
    for (let i = 0; i < db.n; i++) {
      const m = db.data.machine[i];
      if (!out[m]) out[m] = [0, 0];
      out[m][1]++;
      if (why(i) === "") out[m][0]++;
    }
    return out;
  }

  function countPulses(db, idx) {
    const seen = new Set();
    for (const i of idx) seen.add(db.data.uuid[i]);
    return seen.size;
  }

  function dashboardUrl(uuid) {
    return "/dashboard/uuid/" + encodeURIComponent(uuid);
  }

  function apiUrl(uuid) {
    return "/scenarios/api/v1.3/simulation/" + encodeURIComponent(uuid);
  }

  function esc(v) {
    return String(v).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
  }

  /** Short display, e.g. for the plot hover (4 significant digits). */
  function fmt(v) {
    if (v === null || v === undefined || (typeof v === "number" && !Number.isFinite(v))) return "";
    if (typeof v !== "number") return String(v);
    if (v !== 0 && (Math.abs(v) >= 1e5 || Math.abs(v) < 1e-3)) return v.toExponential(3);
    return String(Number(v.toPrecision(4)));
  }

  /** Value exactly as stored in explorer.json (5 significant digits); "" if missing. */
  function fmtExact(v) {
    if (v === null || v === undefined || (typeof v === "number" && !Number.isFinite(v))) return "";
    if (typeof v !== "number") return String(v);
    if (v !== 0 && (Math.abs(v) >= 1e7 || Math.abs(v) < 1e-5)) return v.toExponential();
    return String(v);
  }

  function sortIndices(db, idx, key, dir) {
    if (!key || !db.data[key]) return idx.slice();
    const col = db.data[key];
    const sign = dir === "desc" ? -1 : 1;
    const numeric = col instanceof Float64Array || key === "slice";
    return idx.slice().sort((a, b) => {
      const va = col[a];
      const vb = col[b];
      if (numeric) {
        const na = Number.isFinite(va);
        const nb = Number.isFinite(vb);
        if (!na || !nb) return na === nb ? 0 : na ? -1 : 1; // missing values last
        return (va - vb) * sign;
      }
      return String(va).localeCompare(String(vb)) * sign;
    });
  }

  /** CSV of the given rows, every column, values as stored (missing = empty cell). */
  function csvFor(db, idx) {
    const q = (v) => {
      const s = fmtExact(v);
      return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    const keys = ID_COLUMNS.concat(["uuid", "selected"], db.numeric);
    const head = keys.map((k) => {
      if (k === "selected") return "paper_subset";
      const c = db.columns.find((col) => col.key === k);
      return c && c.unit ? k + " [" + c.unit + "]" : k;
    });
    const lines = [head.join(",")];
    for (const i of idx) lines.push(keys.map((k) => q(db.data[k][i])).join(","));
    return lines.join("\n") + "\n";
  }

  /** View state <-> URL hash, so a view can be shared as a link. */
  function stateToHash(s) {
    const p = new URLSearchParams();
    if (s.datasets) p.set("ds", s.datasets.join(","));
    if (s.machines) p.set("m", s.machines.join(",")); // "m=" = no machine
    for (const k of ["sel", "q", "x", "y", "color"]) if (s[k] !== DEFAULTS[k]) p.set(k, s[k]);
    if (s.logx !== DEFAULTS.logx) p.set("logx", s.logx ? "1" : "0");
    if (s.logy !== DEFAULTS.logy) p.set("logy", s.logy ? "1" : "0");
    for (const k of ["xmin", "xmax", "ymin", "ymax"]) if (s[k] !== null) p.set(k, String(s[k]));
    if (s.pt) p.set("pt", s.pt);
    return p.toString();
  }

  function hashToState(hash, db) {
    const p = new URLSearchParams((hash || "").replace(/^#/, ""));
    const s = Object.assign({}, DEFAULTS);
    const known = new Set(db ? db.numeric : []);
    if (p.has("ds")) s.datasets = p.get("ds").split(",").filter(Boolean);
    if (p.has("m")) s.machines = p.get("m").split(",").filter(Boolean);
    if (["all", "sel", "unsel"].indexOf(p.get("sel")) >= 0) s.sel = p.get("sel");
    if (p.has("q")) s.q = p.get("q");
    for (const k of ["x", "y"]) if (p.has(k) && (!db || known.has(p.get(k)))) s[k] = p.get(k);
    if (p.has("color") && (!db || known.has(p.get("color")) || ["machine", "dataset"].indexOf(p.get("color")) >= 0)) {
      s.color = p.get("color");
    }
    if (p.has("logx")) s.logx = p.get("logx") === "1";
    if (p.has("logy")) s.logy = p.get("logy") === "1";
    for (const k of ["xmin", "xmax", "ymin", "ymax"]) {
      const v = parseFloat(p.get(k));
      s[k] = Number.isFinite(v) ? v : null;
    }
    if (p.has("pt") && (!db || db.keyIndex.has(p.get("pt")))) s.pt = p.get("pt");
    return s;
  }

  const Core = {
    esc, prepare, rowKey, filterIndices, explainCounts, machineCounts, countPulses, dashboardUrl, apiUrl,
    fmt, fmtExact, sortIndices, csvFor, stateToHash, hashToState, DEFAULTS, PRESETS, matchPreset,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = Core;
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ Workspace UI

  const $ = (id) => document.getElementById(id);
  const ROW_H = 24; // px, must match --ex-row-h
  const HEAD_H = 34; // px, header row height
  const BUFFER = 12; // rows rendered above and below the viewport
  const LS_KEY = "itpea-explorer-layout-v1";
  const SHORT = {
    time: "time", ip: "|Ip|", b0: "|B0|", ne: "n_e", p_loss: "P_loss", w_th: "W_th", tau_e: "τ_E", meff: "m_eff",
    zeff: "Z_eff", q95: "|q95|", kappa: "κ", delta: "δ", r_geo: "R_geo", a_min: "a",
  };

  let db = null;
  let state = null;
  let filtered = []; // rows passing the filters (plotted)
  let tableRows = []; // rows in the table, in display order
  let rowsMode = "filtered"; // filtered | marked
  const marked = new Set(); // row keys marked interactively (box/lasso, row checkboxes)
  let current = null; // row index in the details panel
  let sortKey = null;
  let sortDir = "asc";
  let columns = []; // table column definitions
  let traceInfo = { marked: -1, current: -1 }; // trace indices of the overlay traces

  const layout = Object.assign(
    { mode: "split", left: true, right: true, leftW: null, rightW: null, split: 65, hidden: ["uuid"], widths: {} },
    (() => {
      try {
        return JSON.parse(localStorage.getItem(LS_KEY)) || {};
      } catch (e) {
        return {};
      }
    })()
  );
  function saveLayout() {
    try {
      localStorage.setItem(LS_KEY, JSON.stringify(layout));
    } catch (e) {
      /* storage unavailable: layout is simply not remembered */
    }
  }

  // ---------------------------------------------------------------- layout (modes, sidebars, splitters)

  function applyLayout() {
    const body = document.body.style;
    if (layout.leftW) body.setProperty("--ex-left-w", layout.leftW + "px");
    if (layout.rightW) body.setProperty("--ex-right-w", layout.rightW + "px");
    $("ex-center").style.setProperty("--ex-split", layout.split + "%");
    $("ex-left").hidden = !layout.left;
    $("ex-right").hidden = !layout.right;
    document.querySelector('.ex-resizer--v[data-side="left"]').hidden = !layout.left;
    document.querySelector('.ex-resizer--v[data-side="right"]').hidden = !layout.right;
    $("ex-toggle-left").setAttribute("aria-pressed", String(layout.left));
    $("ex-toggle-right").setAttribute("aria-pressed", String(layout.right));
    setMode(layout.mode, true);
  }

  function setMode(mode, quiet) {
    if (["plot", "split", "table"].indexOf(mode) < 0) mode = "split";
    layout.mode = mode;
    $("ex-center").dataset.mode = mode;
    document.querySelectorAll(".ex-modes [data-mode]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.mode === mode)));
    if (!quiet) saveLayout();
  }

  function dragResize(handle, onMove, onEnd) {
    handle.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      ev.preventDefault();
      handle.setPointerCapture(ev.pointerId);
      handle.classList.add("ex-dragging");
      document.body.classList.add("ex-resizing");
      const move = (e) => onMove(e);
      const up = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", up);
        handle.removeEventListener("pointercancel", up);
        handle.classList.remove("ex-dragging");
        document.body.classList.remove("ex-resizing");
        onEnd();
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", up);
      handle.addEventListener("pointercancel", up);
    });
  }

  function wireLayout() {
    document.querySelectorAll(".ex-modes [data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
    document.querySelectorAll(".ex-panel__ctl .ex-icon").forEach((b) =>
      b.addEventListener("click", () => {
        const max = b.dataset.act === "max";
        const min = b.dataset.act === "min";
        if (b.dataset.panel === "plot") setMode(max ? "plot" : min ? "table" : "split");
        else setMode(max ? "table" : min ? "plot" : "split");
      })
    );
    for (const side of ["left", "right"]) {
      $("ex-toggle-" + side).addEventListener("click", () => {
        layout[side] = !layout[side];
        applyLayout();
        saveLayout();
      });
    }

    const clampSide = (w) => Math.max(180, Math.min(560, Math.round(w)));
    document.querySelectorAll(".ex-resizer--v").forEach((h) => {
      const side = h.dataset.side;
      const panel = $("ex-" + side);
      const setW = (w) => {
        layout[side + "W"] = clampSide(w);
        document.body.style.setProperty("--ex-" + side + "-w", layout[side + "W"] + "px");
      };
      dragResize(
        h,
        (e) => {
          const r = panel.getBoundingClientRect();
          if (r.width > 0) setW(side === "left" ? e.clientX - r.left : r.right - e.clientX);
        },
        saveLayout
      );
      h.addEventListener("keydown", (e) => {
        const step = e.key === "ArrowRight" ? 16 : e.key === "ArrowLeft" ? -16 : 0;
        if (!step) return;
        setW(panel.getBoundingClientRect().width + (side === "left" ? step : -step));
        saveLayout();
      });
    });

    const center = $("ex-center");
    const divider = $("ex-hdivider");
    const setSplit = (pct) => {
      layout.split = Math.max(15, Math.min(85, Math.round(pct)));
      center.style.setProperty("--ex-split", layout.split + "%");
    };
    dragResize(
      divider,
      (e) => {
        const r = center.getBoundingClientRect();
        if (r.height > 0 && layout.mode === "split") setSplit(((e.clientY - r.top) / r.height) * 100);
      },
      saveLayout
    );
    divider.addEventListener("keydown", (e) => {
      const step = e.key === "ArrowDown" ? 3 : e.key === "ArrowUp" ? -3 : 0;
      if (!step || layout.mode !== "split") return;
      setSplit(layout.split + step);
      saveLayout();
    });
    divider.addEventListener("dblclick", () => {
      setSplit(65);
      saveLayout();
    });

    // keep the plot and the virtual table sized to their panels
    let pending = false;
    const onResize = () => {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        const plot = $("ex-plot");
        if (window.Plotly && Plotly.Plots && plot._fullLayout && plot.offsetParent !== null) Plotly.Plots.resize(plot);
        renderRows();
      });
    };
    if (window.ResizeObserver) {
      const ro = new ResizeObserver(onResize);
      ro.observe($("ex-plot"));
      ro.observe($("ex-grid"));
    } else {
      window.addEventListener("resize", onResize);
    }
  }

  // ---------------------------------------------------------------- filters

  function column(key) {
    return db.columns.find((c) => c.key === key);
  }

  /** Unit for display: "1e19 m^-3" -> "10¹⁹ m⁻³" (the data and CSV keep the plain form). */
  function prettyUnit(unit) {
    const sup = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
    const up = (t) => t.split("").map((ch) => sup[ch] || ch).join("");
    return String(unit || "")
      .replace(/\b1e(-?\d+)/g, (_, e) => "10" + up(e))
      .replace(/\^(-?\d+)/g, (_, e) => up(e));
  }

  function axisTitle(key) {
    const c = column(key);
    return c ? c.label + (c.unit ? " [" + prettyUnit(c.unit) + "]" : "") : key;
  }

  function buildControls() {
    const counts = {};
    db.data.dataset.forEach((ds) => (counts[ds] = (counts[ds] || 0) + 1));
    $("ex-datasets").innerHTML = Object.keys(db.datasets)
      .map(
        (ds) =>
          `<label title="${esc(db.datasets[ds].selection ? "paper subset: " + db.datasets[ds].selection : "")}">` +
          `<input type="checkbox" value="${esc(ds)}"> ${esc(ds)} <small>${counts[ds] || 0}</small></label>`
      )
      .join("");

    const machines = Array.from(new Set(db.data.machine)).sort();
    $("ex-machines").innerHTML = machines
      .map((m) => `<label data-machine="${esc(m)}"><input type="checkbox" value="${esc(m)}"> <span>${esc(m)}</span> <small></small></label>`)
      .join("");

    const numOptions = db.columns.map((c) => `<option value="${esc(c.key)}">${esc(axisTitle(c.key))}</option>`).join("");
    $("ex-x").innerHTML = numOptions;
    $("ex-y").innerHTML = numOptions;
    $("ex-color").innerHTML = '<option value="machine">Machine</option><option value="dataset">Dataset</option>' + numOptions;
    $("ex-preset").innerHTML =
      Object.entries(PRESETS)
        .filter(([, p]) => !p.set.datasets || p.set.datasets.every((ds) => ds in db.datasets))
        .map(([name, p]) => `<option value="${esc(name)}">${esc(p.label)}</option>`)
        .join("") + '<option value="" disabled>Custom view</option>';

    const hint =
      "Paper subset = the slices each database's reference paper used:\n" +
      Object.entries(db.datasets)
        .map(([ds, info]) => `${ds}: ${info.selection || "none"}`)
        .join("\n");
    $("ex-sel-hint").title = hint;
    $("ex-sel-hint").setAttribute("aria-label", hint);
    document.querySelectorAll('input[name="ex-sel"][value="sel"]').forEach((el) => (el.closest("label").title = hint));
  }

  function readControls() {
    const num = (id) => {
      const v = parseFloat($(id).value);
      return Number.isFinite(v) ? v : null;
    };
    const ds = Array.from($("ex-datasets").querySelectorAll("input:checked")).map((el) => el.value);
    const boxes = Array.from($("ex-machines").querySelectorAll("input"));
    const checked = boxes.filter((b) => b.checked).map((b) => b.value);
    return {
      datasets: ds.length === Object.keys(db.datasets).length ? null : ds,
      machines: checked.length === boxes.length ? null : checked,
      sel: document.querySelector('input[name="ex-sel"]:checked').value,
      q: $("ex-search").value,
      x: $("ex-x").value,
      y: $("ex-y").value,
      color: $("ex-color").value,
      logx: $("ex-logx").checked,
      logy: $("ex-logy").checked,
      xmin: num("ex-xmin"),
      xmax: num("ex-xmax"),
      ymin: num("ex-ymin"),
      ymax: num("ex-ymax"),
      pt: current === null ? null : rowKey(db, current),
    };
  }

  function writeControls(s) {
    $("ex-datasets").querySelectorAll("input").forEach((el) => (el.checked = !s.datasets || s.datasets.indexOf(el.value) >= 0));
    $("ex-machines").querySelectorAll("input").forEach((el) => (el.checked = !s.machines || s.machines.indexOf(el.value) >= 0));
    document.querySelectorAll('input[name="ex-sel"]').forEach((el) => (el.checked = el.value === s.sel));
    $("ex-search").value = s.q;
    $("ex-x").value = s.x;
    $("ex-y").value = s.y;
    $("ex-color").value = s.color;
    $("ex-logx").checked = s.logx;
    $("ex-logy").checked = s.logy;
    for (const k of ["xmin", "xmax", "ymin", "ymax"]) $("ex-" + k).value = s[k] === null ? "" : s[k];
    if (s.xmin !== null || s.xmax !== null || s.ymin !== null || s.ymax !== null) toggleRanges(true);
  }

  function updateMachineCounts() {
    const counts = machineCounts(db, state);
    const q = $("ex-machine-search").value.trim().toLowerCase();
    $("ex-machines").querySelectorAll("label").forEach((lab) => {
      const m = lab.dataset.machine;
      const [shown, total] = counts[m] || [0, 0];
      lab.querySelector("small").textContent = shown === total ? String(total) : `${shown} of ${total}`;
      lab.title = `${m}: ${shown} of ${total} time slices pass the other filters`;
      lab.classList.toggle("ex-dim", shown === 0);
      lab.hidden = !!q && m.toLowerCase().indexOf(q) < 0;
    });
  }

  function applyPreset(name) {
    const p = PRESETS[name];
    if (!p) return;
    const keep = readControls();
    writeControls(Object.assign({}, keep, p.set, { xmin: null, xmax: null, ymin: null, ymax: null }));
    update();
  }

  function toggleRanges(open) {
    const show = open === undefined ? $("ex-ranges").hidden : open;
    $("ex-ranges").hidden = !show;
    $("ex-ranges-toggle").setAttribute("aria-expanded", String(show));
  }

  // ---------------------------------------------------------------- plot

  function theme() {
    const css = getComputedStyle(document.body);
    return {
      fg: css.getPropertyValue("--md-default-fg-color").trim() || "#222",
      grid: css.getPropertyValue("--md-default-fg-color--lightest").trim() || "#eee",
      accent: css.getPropertyValue("--md-accent-fg-color").trim() || "#00c753",
    };
  }

  function overlay(name, idx, marker) {
    const x = db.data[state.x];
    const y = db.data[state.y];
    return {
      x: idx.map((i) => x[i]),
      y: idx.map((i) => y[i]),
      customdata: idx,
      type: "scattergl",
      mode: "markers",
      name: name,
      hoverinfo: "skip",
      showlegend: false,
      marker: marker,
    };
  }

  function markedVisible() {
    const out = [];
    for (const key of marked) {
      const i = db.keyIndex.get(key);
      if (i !== undefined) out.push(i);
    }
    const inPlot = new Set(filtered);
    return out.filter((i) => inPlot.has(i));
  }

  function traces() {
    const d = db.data;
    const x = d[state.x];
    const y = d[state.y];
    const point = (idx) => ({
      x: idx.map((i) => x[i]),
      y: idx.map((i) => y[i]),
      customdata: idx,
      text: idx.map((i) => d.alias[i] + " · slice " + d.slice[i]),
      hovertemplate: "%{text}<br>x %{x:.5g}<br>y %{y:.5g}<extra>%{fullData.name}</extra>",
      type: "scattergl",
      mode: "markers",
    });
    const out = [];
    if (state.color === "machine" || state.color === "dataset") {
      const groups = new Map();
      for (const i of filtered) {
        const key = d[state.color][i];
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(i);
      }
      Array.from(groups.keys())
        .sort()
        .forEach((key, k) => {
          const t = point(groups.get(key));
          t.name = key + " (" + groups.get(key).length + ")";
          t.marker = { size: 5, opacity: 0.75, color: PALETTE[k % PALETTE.length] };
          out.push(t);
        });
    } else {
      const c = d[state.color];
      const withValue = filtered.filter((i) => Number.isFinite(c[i]));
      const without = filtered.filter((i) => !Number.isFinite(c[i]));
      if (without.length) {
        const t = point(without);
        t.name = "no " + (SHORT[state.color] || state.color) + " (" + without.length + ")";
        t.marker = { size: 4, opacity: 0.35, color: "#9e9e9e" };
        out.push(t);
      }
      const t = point(withValue);
      t.name = SHORT[state.color] || state.color;
      t.showlegend = false;
      t.marker = {
        size: 5,
        opacity: 0.8,
        color: withValue.map((i) => c[i]),
        colorscale: "Viridis",
        colorbar: { title: { text: axisTitle(state.color), side: "right" }, thickness: 12 },
      };
      out.push(t);
    }
    const th = theme();
    traceInfo.marked = out.length;
    out.push(overlay("marked", markedVisible(), { size: 9, color: "rgba(0,0,0,0)", line: { width: 1.5, color: th.accent } }));
    traceInfo.current = out.length;
    out.push(overlay("current", current !== null && filtered.indexOf(current) >= 0 ? [current] : [], {
      size: 16, color: "rgba(0,0,0,0)", line: { width: 2.5, color: "#d62728" },
    }));
    return out;
  }

  function draw() {
    const t = theme();
    const axis = (key, log) => ({ title: { text: axisTitle(key) }, type: log ? "log" : "linear", gridcolor: t.grid, zeroline: false });
    return Plotly.react(
      $("ex-plot"),
      traces(),
      {
        uirevision: [state.x, state.y, state.logx, state.logy].join("|"),
        margin: { l: 60, r: 10, t: 8, b: 46 },
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { color: t.fg, size: 11 },
        xaxis: axis(state.x, state.logx),
        yaxis: axis(state.y, state.logy),
        legend: { itemsizing: "constant" },
        dragmode: "zoom",
        hovermode: "closest",
      },
      { responsive: false, displaylogo: false, scrollZoom: true }
    );
  }

  /** Update only the marked/current overlay traces (no full redraw). */
  function drawOverlays() {
    if (traceInfo.marked < 0) return;
    const x = db.data[state.x];
    const y = db.data[state.y];
    const m = markedVisible();
    const c = current !== null && filtered.indexOf(current) >= 0 ? [current] : [];
    Plotly.restyle(
      $("ex-plot"),
      { x: [m.map((i) => x[i]), c.map((i) => x[i])], y: [m.map((i) => y[i]), c.map((i) => y[i])], customdata: [m, c] },
      [traceInfo.marked, traceInfo.current]
    );
  }

  // ---------------------------------------------------------------- data table (virtual rows)

  function buildColumns() {
    columns = [
      { key: "_mark", label: "", title: "Mark this row", width: 30, frozen: true, fixed: true },
      { key: "dataset", label: "Dataset", width: 96, frozen: true },
      { key: "machine", label: "Machine", width: 84, frozen: true },
      { key: "alias", label: "Alias (pulse)", width: 210, frozen: true },
      { key: "slice", label: "Slice", width: 52, num: true, title: "Time-slice index within the pulse" },
    ];
    for (const c of db.columns) {
      columns.push({
        key: c.key,
        label: SHORT[c.key] || c.key,
        unit: c.unit,
        num: true,
        width: 96,
        title: c.label + (c.unit ? " [" + c.unit + "]" : "") + (c.paths ? "\nIMAS: summary/" + c.paths.map((p) => p.replace(/\./g, "/")).join(", summary/") : ""),
      });
    }
    columns.push({ key: "selected", label: "Paper subset", width: 96, title: "In the database's paper subset (scientific selection criteria)" });
    columns.push({ key: "uuid", label: "SimDB UUID", width: 270 });
  }

  function visibleColumns() {
    const hidden = new Set(layout.hidden || []);
    let left = 0;
    return columns
      .filter((c) => c.frozen || !hidden.has(c.key))
      .map((c) => {
        const w = c.fixed ? c.width : Math.max(40, layout.widths[c.key] || c.width);
        const col = Object.assign({}, c, { w: w, left: c.frozen ? left : null });
        if (c.frozen) left += w;
        return col;
      });
  }

  function cellHtml(col, i) {
    const d = db.data;
    const style = `width:${col.w}px` + (col.frozen ? `;left:${col.left}px` : "");
    const cls = "ex-cell" + (col.num ? " ex-cell--num" : "") + (col.frozen ? " ex-cell--frozen" : "") + (col.lastFrozen ? " ex-cell--frozen-last" : "");
    let content;
    if (col.key === "_mark") {
      content = `<input type="checkbox" data-mark aria-label="Mark row"${marked.has(rowKey(db, i)) ? " checked" : ""}>`;
    } else if (col.key === "selected") {
      content = d.selected[i] ? "yes" : "no";
    } else {
      const v = d[col.key][i];
      const s = fmtExact(v);
      content = s === "" ? '<span class="ex-missing" title="no value in the database">—</span>' : esc(s);
    }
    return `<div class="${cls}" style="${style}">${content}</div>`;
  }

  let gridCols = [];
  function renderHead() {
    gridCols = visibleColumns();
    const lastFrozen = gridCols.filter((c) => c.frozen).pop();
    if (lastFrozen) lastFrozen.lastFrozen = true;
    const total = gridCols.reduce((s, c) => s + c.w, 0);
    const head = gridCols
      .map((c) => {
        const style = `width:${c.w}px` + (c.frozen ? `;left:${c.left}px` : "");
        const cls = "ex-cell" + (c.num ? " ex-cell--num" : "") + (c.frozen ? " ex-cell--frozen" : "") + (c.lastFrozen ? " ex-cell--frozen-last" : "");
        const arrow = sortKey === c.key ? `<span class="ex-sort">${sortDir === "asc" ? " ▲" : " ▼"}</span>` : "";
        const unit = c.unit ? `<small>[${esc(prettyUnit(c.unit))}]</small>` : c.num || c.key === "_mark" ? "<small>&nbsp;</small>" : "";
        const resize = c.fixed ? "" : `<span class="ex-col-resize" data-resize="${esc(c.key)}" title="Drag to resize"></span>`;
        return `<div class="${cls}" style="${style}" data-key="${esc(c.key)}" title="${esc(c.title || c.label)}" role="columnheader">` +
          `<span>${esc(c.label)}${arrow}</span>${unit}${resize}</div>`;
      })
      .join("");
    const grid = $("ex-grid");
    if (!grid.firstChild) {
      grid.innerHTML =
        '<div class="ex-grid__inner" role="table"><div class="ex-grow ex-grow--head" role="row"></div>' +
        '<div class="ex-grid__pad-top"></div><div class="ex-grid__rows" role="rowgroup"></div><div class="ex-grid__pad-bottom"></div></div>';
    }
    grid.querySelector(".ex-grid__inner").style.width = total + "px";
    grid.querySelector(".ex-grow--head").innerHTML = head;
  }

  let rendered = ""; // visible range last rendered; scrolling within it changes nothing in the DOM
  /** Render the rows in (and around) the viewport. Scroll and resize call it without `force` and are no-ops
   *  while the range is unchanged; content changes (data, marks, current row, columns) pass force = true. */
  function renderRows(force) {
    if (!db) return;
    const grid = $("ex-grid");
    const rowsEl = grid.querySelector(".ex-grid__rows");
    if (!rowsEl) return;
    const viewport = grid.clientHeight || 600;
    const first = Math.max(0, Math.floor((grid.scrollTop - HEAD_H) / ROW_H) - BUFFER);
    const last = Math.min(tableRows.length, Math.ceil((grid.scrollTop + viewport) / ROW_H) + BUFFER);
    const range = first + ":" + last + ":" + tableRows.length;
    if (!force && range === rendered) return;
    rendered = range;
    grid.querySelector(".ex-grid__pad-top").style.height = first * ROW_H + "px";
    grid.querySelector(".ex-grid__pad-bottom").style.height = (tableRows.length - last) * ROW_H + "px";
    const html = [];
    for (let r = first; r < last; r++) {
      const i = tableRows[r];
      const cls = "ex-grow ex-grow--body" + (marked.has(rowKey(db, i)) ? " ex-grow--marked" : "") + (i === current ? " ex-grow--current" : "");
      html.push(`<div class="${cls}" data-i="${i}" role="row">${gridCols.map((c) => cellHtml(c, i)).join("")}</div>`);
    }
    rowsEl.innerHTML = tableRows.length
      ? html.join("")
      : `<div class="ex-empty">${rowsMode === "marked" ? "No marked rows yet. Tick rows in the first column, or drag around points on the plot." : "No time slices match the filters."}</div>`;
  }

  function scrollToRow(i) {
    const r = tableRows.indexOf(i);
    if (r < 0) return;
    const grid = $("ex-grid");
    const top = HEAD_H + r * ROW_H;
    if (top < grid.scrollTop + HEAD_H || top + ROW_H > grid.scrollTop + grid.clientHeight) {
      grid.scrollTop = Math.max(0, top - grid.clientHeight / 2);
    }
  }

  function refreshTable(keepScroll) {
    const base = rowsMode === "marked" ? filtered.filter((i) => marked.has(rowKey(db, i))) : filtered;
    tableRows = sortIndices(db, base, sortKey, sortDir);
    if (!keepScroll) $("ex-grid").scrollTop = 0;
    $("ex-table-count").textContent =
      tableRows.length.toLocaleString() + " time slices · " + countPulses(db, tableRows).toLocaleString() + " pulses";
    renderHead();
    renderRows(true);
    const n = markedVisible().length;
    $("ex-marked-n").textContent = String(n);
    $("ex-export-marked").disabled = n === 0;
    $("ex-export-marked").textContent = "⤓ Marked CSV" + (n ? ` (${n})` : "");
    $("ex-clear-marked").disabled = marked.size === 0;
    updateStatus();
  }

  function buildColumnsMenu() {
    const hidden = new Set(layout.hidden || []);
    $("ex-columns-menu").innerHTML =
      '<div class="ex-menu__actions"><button type="button" class="ex-link" data-cols="all">Show all</button>' +
      '<button type="button" class="ex-link" data-cols="default">Defaults</button>' +
      '<button type="button" class="ex-link" data-cols="widths">Reset widths</button></div>' +
      columns
        .filter((c) => !c.fixed)
        .map(
          (c) =>
            `<label title="${esc(c.title || c.label)}"><input type="checkbox" data-col="${esc(c.key)}"${c.frozen ? " disabled checked" : hidden.has(c.key) ? "" : " checked"}> ` +
            `${esc(c.label)}${c.unit ? ` <small>[${esc(prettyUnit(c.unit))}]</small>` : ""}${c.frozen ? " <small>(frozen)</small>" : ""}</label>`
        )
        .join("");
  }

  function wireTable() {
    const grid = $("ex-grid");
    let ticking = false;
    grid.addEventListener("scroll", () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        renderRows();
      });
    });

    let resized = false;
    grid.addEventListener("pointerdown", (ev) => {
      const handle = ev.target.closest("[data-resize]");
      if (!handle) return;
      ev.preventDefault();
      ev.stopPropagation();
      const key = handle.dataset.resize;
      const startX = ev.clientX;
      const startW = (gridCols.find((c) => c.key === key) || {}).w || 96;
      handle.setPointerCapture(ev.pointerId);
      resized = true;
      const move = (e) => {
        layout.widths[key] = Math.max(40, Math.round(startW + e.clientX - startX));
        renderHead();
        renderRows(true);
      };
      const up = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", up);
        saveLayout();
        setTimeout(() => (resized = false), 0);
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", up);
    });

    grid.addEventListener("click", (ev) => {
      if (resized || ev.target.closest("[data-resize]")) return;
      const head = ev.target.closest(".ex-grow--head .ex-cell");
      if (head) {
        const key = head.dataset.key;
        if (!key || key === "_mark") return;
        sortDir = sortKey === key && sortDir === "asc" ? "desc" : "asc";
        sortKey = key;
        refreshTable(true);
        return;
      }
      const row = ev.target.closest(".ex-grow--body");
      if (!row) return;
      const i = Number(row.dataset.i);
      if (ev.target.matches("input[data-mark]")) {
        toggleMark([i], ev.target.checked);
        return;
      }
      setCurrent(i, "table");
    });

    grid.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
      ev.preventDefault();
      const r = current === null ? -1 : tableRows.indexOf(current);
      const next = tableRows[Math.max(0, Math.min(tableRows.length - 1, r + (ev.key === "ArrowDown" ? 1 : -1)))];
      if (next !== undefined) setCurrent(next, "table", true);
    });

    document.querySelectorAll('input[name="ex-rows"]').forEach((el) =>
      el.addEventListener("change", () => {
        rowsMode = el.value;
        refreshTable(false);
      })
    );

    const menu = $("ex-columns-menu");
    const btn = $("ex-columns-btn");
    const closeMenu = () => {
      menu.hidden = true;
      btn.setAttribute("aria-expanded", "false");
    };
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (!menu.hidden) return closeMenu();
      buildColumnsMenu();
      const r = btn.getBoundingClientRect();
      menu.style.top = r.bottom + 4 + "px";
      menu.style.left = Math.max(8, Math.min(window.innerWidth - 260, r.left)) + "px";
      menu.hidden = false;
      btn.setAttribute("aria-expanded", "true");
    });
    menu.addEventListener("click", (ev) => ev.stopPropagation());
    menu.addEventListener("change", (ev) => {
      const key = ev.target.dataset.col;
      if (!key) return;
      const hidden = new Set(layout.hidden || []);
      if (ev.target.checked) hidden.delete(key);
      else hidden.add(key);
      layout.hidden = Array.from(hidden);
      saveLayout();
      refreshTable(true);
    });
    menu.addEventListener("click", (ev) => {
      const act = ev.target.dataset && ev.target.dataset.cols;
      if (!act) return;
      if (act === "all") layout.hidden = [];
      if (act === "default") layout.hidden = ["uuid"];
      if (act === "widths") layout.widths = {};
      saveLayout();
      buildColumnsMenu();
      refreshTable(true);
    });
    document.addEventListener("click", closeMenu);
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") closeMenu();
    });

    $("ex-csv").addEventListener("click", () => download(csvFor(db, tableRows), "itpea_time_slices.csv"));
    $("ex-export-marked").addEventListener("click", () =>
      download(csvFor(db, sortIndices(db, markedVisible(), sortKey, sortDir)), "itpea_marked_time_slices.csv")
    );
    $("ex-clear-marked").addEventListener("click", () => {
      marked.clear();
      drawOverlays();
      refreshTable(true);
    });
  }

  function download(text, name) {
    const blob = new Blob([text], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ---------------------------------------------------------------- selection sync (plot <-> table <-> details)

  function toggleMark(idx, on) {
    for (const i of idx) {
      const key = rowKey(db, i);
      if (on) marked.add(key);
      else marked.delete(key);
    }
    drawOverlays();
    refreshTable(true);
    if (current !== null) showDetails(current);
  }

  function setCurrent(i, from, keyboard) {
    current = i;
    showDetails(i);
    drawOverlays();
    if (from === "plot" || keyboard) scrollToRow(i);
    renderRows(true);
    history.replaceState(null, "", "#" + stateToHash(Object.assign({}, state, { pt: rowKey(db, i) })));
  }

  function showDetails(i) {
    const d = db.data;
    const info = db.datasets[d.dataset[i]] || {};
    const isMarked = marked.has(rowKey(db, i));
    const params = db.columns
      .filter((c) => c.key !== "time")
      .map((c) => {
        const v = fmtExact(d[c.key][i]);
        const full = c.label + (c.unit ? " [" + prettyUnit(c.unit) + "]" : "");
        return `<dt title="${esc(full)}">${esc(c.label.replace(/ \(.*\)$/, ""))}</dt>` +
          `<dd class="ex-num" title="${esc(full)}">${v === "" ? '<span class="ex-missing" title="no value in the database">—</span>' : esc(v) + (c.unit ? " " + esc(prettyUnit(c.unit)) : "")}</dd>`;
      })
      .join("");
    const inPlot = filtered.indexOf(i) >= 0;
    $("ex-details").innerHTML = `
      <p class="ex-details__alias">${esc(d.alias[i])}</p>
      <div class="ex-details__buttons">
        <a class="ex-primary" href="${dashboardUrl(d.uuid[i])}" target="_blank" rel="noopener">Open pulse in SimDB dashboard</a>
        <button type="button" id="ex-mark-current">${isMarked ? "Unmark" : "Mark"}</button>
        <a href="${apiUrl(d.uuid[i])}" target="_blank" rel="noopener" title="All metadata of the pulse (SimDB API, JSON)">Metadata JSON</a>
        <a href="/data/${encodeURIComponent(d.dataset[i])}.parquet" title="Download the whole ${esc(d.dataset[i])} dataset table (Parquet)" download>Download</a>
      </div>
      <dl>
        <dt>Dataset</dt><dd>${esc(d.dataset[i])}</dd>
        <dt>Machine</dt><dd>${esc(d.machine[i])}</dd>
        <dt>Time slice</dt><dd>${esc(d.slice[i])}</dd>
        <dt>Time</dt><dd class="ex-num">${Number.isFinite(d.time[i]) ? esc(fmtExact(d.time[i])) + " s" : '<span class="ex-missing">—</span>'}</dd>
        <dt>Paper subset</dt><dd>${d.selected[i] ? "yes" : "no"} <small>(${esc(info.selection || "-")})</small></dd>
        <dt>Marked</dt><dd>${isMarked ? "yes" : "no"}</dd>
      </dl>
      ${inPlot ? "" : '<p class="ex-hint">Not on the current plot (filtered out or missing an axis value).</p>'}
      <h4>Plasma parameters</h4>
      <dl>${params}</dl>
`;
    $("ex-mark-current").addEventListener("click", () => toggleMark([i], !isMarked));
    if (!layout.right) {
      layout.right = true;
      applyLayout();
      saveLayout();
    }
  }

  // ---------------------------------------------------------------- update cycle

  function updateStatus() {
    const e = explainCounts(db, state);
    const reasons = [];
    if (e.subset) reasons.push(`${e.subset.toLocaleString()} ${state.sel === "sel" ? "not in the paper subset" : "in the paper subset"}`);
    if (e.xy) reasons.push(`${e.xy.toLocaleString()} without a ${SHORT[state.x] || state.x} or ${SHORT[state.y] || state.y} value${state.logx || state.logy ? " (or ≤ 0 on a log axis)" : ""}`);
    if (e.range) reasons.push(`${e.range.toLocaleString()} outside the axis ranges`);
    $("ex-status-left").textContent =
      `${e.shown.toLocaleString()} of ${e.matching.toLocaleString()} matching time slices plotted` +
      (reasons.length ? " · hidden: " + reasons.join(", ") : "");
    const shownCols = visibleColumns().filter((c) => !c.fixed).length;
    const synced = Object.values(db.datasets).map((v) => v.synced).filter(Boolean).sort().pop();
    $("ex-status-right").textContent =
      `${markedVisible().length} marked · ${shownCols}/${columns.length - 1} columns` + (synced ? ` · data synced ${synced.replace("T", " ")}` : "");
  }

  function update() {
    state = readControls();
    history.replaceState(null, "", "#" + stateToHash(state));
    $("ex-preset").value = matchPreset(state);
    filtered = filterIndices(db, state);
    $("ex-count").innerHTML =
      `${filtered.length.toLocaleString()} time slices <small>in ${countPulses(db, filtered).toLocaleString()} pulses</small>`;
    updateMachineCounts();
    draw();
    refreshTable(false);
    if (current !== null) showDetails(current);
  }

  function wireFilters() {
    const onChange = () => update();
    $("ex-preset").addEventListener("change", () => applyPreset($("ex-preset").value));
    document.querySelectorAll(".ex-side--left input:not(#ex-machine-search), .ex-panel--plot select:not(#ex-preset), .ex-panel--plot input").forEach((el) => {
      el.addEventListener(el.type === "search" || el.type === "number" ? "input" : "change", onChange);
    });
    $("ex-machine-search").addEventListener("input", updateMachineCounts);
    // all/none apply to the machines currently listed (all of them unless the machine search is used)
    const setListed = (on) => {
      $("ex-machines").querySelectorAll("label").forEach((lab) => {
        if (!lab.hidden) lab.querySelector("input").checked = on;
      });
      onChange();
    };
    $("ex-machines-all").addEventListener("click", () => setListed(true));
    $("ex-machines-none").addEventListener("click", () => setListed(false));
    $("ex-ranges-toggle").addEventListener("click", () => toggleRanges());
    $("ex-reset").addEventListener("click", () => {
      current = null;
      sortKey = null;
      $("ex-details").innerHTML = '<p class="ex-hint">Click a point on the plot or a row in the table.</p>';
      writeControls(Object.assign({}, DEFAULTS));
      onChange();
    });
    $("ex-share").addEventListener("click", () => {
      const b = $("ex-share");
      const done = () => {
        b.textContent = "✓ Link copied";
        setTimeout(() => (b.textContent = "🔗 Share view"), 2000);
      };
      if (navigator.clipboard) navigator.clipboard.writeText(location.href).then(done, () => prompt("Copy this link:", location.href));
      else prompt("Copy this link:", location.href);
    });

    const plot = $("ex-plot");
    plot.on("plotly_click", (ev) => {
      const pt = ev && ev.points && ev.points[0];
      if (pt && typeof pt.customdata === "number") setCurrent(pt.customdata, "plot");
    });
    plot.on("plotly_selected", (ev) => {
      if (!ev || !ev.points || !ev.points.length) return;
      const idx = ev.points.map((p) => p.customdata).filter((v) => typeof v === "number");
      marked.clear();
      toggleMark(idx, true);
    });
  }

  // ---------------------------------------------------------------- start

  applyLayout();
  wireLayout();
  fetch(DATA_URL, { credentials: "same-origin" })
    .then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json().catch(() => {
        throw new Error("not JSON, probably a login page");
      });
    })
    .catch((err) => {
      $("ex-count").textContent = "Could not load " + DATA_URL + " (" + err.message + "). Reload the page to log in again.";
      throw err;
    })
    .then((doc) => {
      db = prepare(doc);
      buildControls();
      buildColumns();
      const s = hashToState(location.hash, db);
      writeControls(s);
      if (s.pt) current = db.keyIndex.get(s.pt);
      update(); // first draw: Plotly adds .on() to the plot element only once it has plotted
      wireFilters();
      wireTable();
      if (current !== null) {
        showDetails(current);
        scrollToRow(current);
        renderRows(true);
      }
    })
    .catch((err) => {
      if (db) {
        $("ex-count").textContent = "Error in the explorer page: " + err.message;
        console.error(err);
      }
    });
})();
