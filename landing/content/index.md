# ITPEA Databases in IMAS

Multi-machine ITPA databases, migrated from their original CSV tables into the
IMAS `summary` IDS, one SimDB entry per pulse.

<nav class="tools" aria-label="Tools">
  <a class="tool tool--primary" href="/explore/">
    <strong>Data Explorer</strong>
    <span>Plot, filter and compare every time slice of the four databases</span>
  </a>
  <a class="tool" href="/dashboard/">
    <strong>SimDB Dashboard</strong>
    <span>Search for a pulse and open its full SimDB entry</span>
  </a>
  <a class="tool" href="/scenarios/api/">
    <strong>SimDB API</strong>
    <span>The same entries for programs (REST API)</span>
  </a>
</nav>

## Databases

<div class="grid cards" markdown>

- **ITPA Global H-mode Confinement Database**

    `tau_e_hmode` · DB5.2.3 (HDB5V2.3). The updated ITPA global H-mode confinement database.

    Licence: CC BY 4.0
    { .card-meta }

    G. Verdoolaege *et al.*, Nucl. Fusion 61 076006 (2021).
    { .card-meta }

    [Paper](https://doi.org/10.1088/1741-4326/abdb91) |
    [Data and definitions (OSTI)](https://doi.org/10.11578/1814950) |
    [Parquet table](/data/tau_e_hmode.parquet)

- **ITER L-mode Confinement Database**

    `tau_e_lmode` · LDB3.2. The ITER L-mode confinement database.

    Licence: none yet (publication pending)
    { .card-meta }

    S. M. Kaye *et al.*, Nucl. Fusion 37 (1997) 1303.
    { .card-meta }

    [Paper](https://doi.org/10.1088/0029-5515/37/9/I10) |
    [Parquet table](/data/tau_e_lmode.parquet)

- **International Global L-H Threshold Database**

    `p_lh` · IGDBTH v4.7 (June 2021). The ITPA international L-H power threshold database.

    Licence: none yet (publication pending)
    { .card-meta }

    Y. R. Martin *et al.*, J. Phys.: Conf. Ser. 123 012033 (2008).
    { .card-meta }

    [Paper](https://doi.org/10.1088/1742-6596/123/1/012033) |
    [Parquet table](/data/p_lh.parquet)

- **Metal-Wall L-H Threshold Database (ITPA TC-26)**

    `p_lh_metal` · 2026 publication dataset. Multi-device database for the L-H threshold power
    scaling in metal-wall tokamaks.

    Licence: CC BY 4.0
    { .card-meta }

    E. Delabie *et al.*, Nucl. Fusion 66 036016 (2026).
    { .card-meta }

    [Paper and data](https://doi.org/10.1088/1741-4326/ae39f2) |
    [Parquet table](/data/p_lh_metal.parquet)

</div>
