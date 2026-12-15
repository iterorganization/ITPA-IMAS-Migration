# Notebooks

The analysis notebooks of the
[ITPA-IMAS-Migration repository](https://github.com/iterorganization/ITPA-IMAS-Migration) reproduce
published scalings from the migrated data. You can read them as they are, or run and change them in a
ready-made environment in your browser.

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/iterorganization/ITPA-IMAS-Migration?quickstart=1)

## Run them in your browser (GitHub Codespaces)

1. **Open the codespace** with the button above and sign in to GitHub. If you already have one for
   this repository, the button offers to resume it.
2. **Enter your ITER login** when GitHub asks for `ITER_USERNAME` (only the login name). Saving it as a
   Codespaces secret keeps it for your next codespaces.
3. **Wait for the setup** (a few minutes the first time): it installs Python, IMAS-Python, SimDB and
   the notebook packages, and connects the notebooks to this server.
4. **Open a notebook** from the `notebooks/` folder and run it (*Run All*). Your ITER password is asked
   the first time a notebook reads data.

The first run of a notebook downloads the data it needs and can take a few minutes; later runs read it
from the codespace.

**Costs and data.** A codespace runs on GitHub's cloud and uses the free monthly allowance of your own
GitHub account (120 hours of compute for a free account), unless your organisation pays for it. Stop
the codespace when you are done (it also stops by itself after a while). The data you load is copied
into it: keep the licences of the databases in mind (see
[Parquet tables](tables.md#licences-and-citation)).

## Run them on your own computer (VS Code)

With [VS Code](https://code.visualstudio.com/), the
[Dev Containers](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
extension and Docker: clone the repository, open it in VS Code and choose **Reopen in Container**.
It builds the same environment as the codespace (set `ITER_USERNAME` in your environment first).

Without containers: install the repository with its notebook extras
(`pip install -e '.[notebooks]'`, Python 3.11 or later) and follow the repository's README.

## Access from Python or the command line

Register this server as a SimDB remote once, then list or query entries:

```sh
simdb remote config new itpa https://itpea-db.iter.org/scenarios/api \
    --firewall F5 --username <your ITER login>
simdb remote itpa list
```

The notebooks use this remote: `SIMDB_REMOTE = "itpa"` in their setup cell.

## The notebooks

| Notebook | What it does | |
|---|---|---|
| p_lh_metal_analysis | TC-26 L-H threshold scaling for metal-wall machines (`p_lh_metal`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/p_lh_metal_analysis.ipynb) |
| p_lh_analysis | International Global Threshold Database (IGDBTH) analysis (`p_lh`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/p_lh_analysis.ipynb) |
| p_lh_bpol_scaling | B<sub>pol</sub> threshold scalings (`p_lh`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/p_lh_bpol_scaling.ipynb) |
| p_lh_selec2007_per_machine_scaling | SELEC2007 per-machine L-H threshold scaling (`p_lh`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/p_lh_selec2007_per_machine_scaling.ipynb) |
| p_lh_variance_attribution | which variables explain the L-H threshold (Shapley R² decomposition, `p_lh`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/p_lh_variance_attribution.ipynb) |
| selec_bt_ip_comparison | B<sub>t</sub> / I<sub>p</sub> comparison of SELEC2007 (`p_lh`) and SELEC2024 (`p_lh_metal`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/selec_bt_ip_comparison.ipynb) |
| tau_e_hmode_analysis | H-mode global confinement τ<sub>E</sub> scaling (`tau_e_hmode`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/tau_e_hmode_analysis.ipynb) |
| tau_e_hmode_variance_attribution | which variables explain H-mode confinement (`tau_e_hmode`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/tau_e_hmode_variance_attribution.ipynb) |
| tau_e_lmode_analysis | L-mode thermal confinement τ<sub>E,th</sub> scaling (`tau_e_lmode`) | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/tau_e_lmode_analysis.ipynb) |
| original_data | the single-machine JET-ILW and AUG fits from the original data tables, for comparison | [View](https://github.com/iterorganization/ITPA-IMAS-Migration/blob/develop/notebooks/original_data.ipynb) |

*View* shows a notebook with its last saved results on GitHub, without running it.
