# Parquet lake on the VM: commands

Run on the server VM from the repository checkout, on a branch that has `lake/`. Details: [README.md](README.md).

## 0. Check prerequisites

```bash
systemctl is-active simdb-server itpea-landing          # both "active"
ls -ld /opt/simdb-server/upload_folder                  # SimDB's upload folder (its owner is used below)
```

## 1. Get the code

```bash
cd ~/ITPA-IMAS-Migration && git pull
```

## 2. Install the exporter (builds the image, creates /srv/itpa-lake, enables the daily timer)

```bash
sudo make -C lake install
grep -E '^LAKE_(UID|GID)=' /etc/itpa-lake/itpa-lake.env   # filled in from the upload folder's owner
```

## 3. Update the landing page (adds /data/, the internal API port and the itpea-landing network)

```bash
sudo make -C landing update
sudo docker exec itpea-landing nginx -t
```

## 4. First sync and checks

```bash
sudo make -C lake sync                                   # runs now, prints the end of the log
ls -l /srv/itpa-lake                                     # <dataset>.parquet, _manifest.json, _pulses/
curl -s http://localhost:8081/data/_manifest.json | head -20
curl -sI http://localhost:8081/data/p_lh_metal.parquet | grep -iE 'HTTP|etag|length'
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8081/data/p_lh_metal.parquet   # 403
```

From SDCC or a laptop (through the F5): `sc.load_lake("p_lh_metal")` in a notebook.

## Later

| Task | Command |
|---|---|
| Sync now (e.g. after an upload) | `sudo make -C lake sync` |
| Re-type and re-describe the tables, rewrite `explorer.json` / `dictionary.json` (after changing the dictionary, crosswalks or column types; no SimDB access, seconds) | `git pull && sudo make -C lake update && sudo make -C lake rebuild` |
| Re-read every pulse (after changing `export_lake.py`) | `git pull && sudo make -C lake update && sudo make -C lake full` |
| Next run, last result | `sudo make -C lake status` |
| Log of the last runs | `sudo make -C lake logs` |
| Stop the daily runs | `sudo make -C lake uninstall` |

## If something fails

| Symptom | Likely cause and fix |
|---|---|
| `network itpea-landing ... not found` | Landing page not updated or not running: step 3 |
| `401` / `No username or password given` | The internal port is missing: `sudo make -C landing update`; check `docker exec itpea-landing nginx -T \| grep 8090` |
| `Permission denied` under `/data/simdb/simulations` | `LAKE_UID`/`LAKE_GID` differ from the upload folder's owner (`stat -c '%u:%g' /opt/simdb-server/upload_folder`). With the right owner, check SELinux (`getenforce`; `ausearch -m avc -ts recent`) |
| `expected one IMAS HDF5 entry (master.h5)` | That entry's files are not where SimDB normally copies them; listed under `failed` in `_manifest.json`, the others are written |
| `/data/` returns 404 | `LANDING_LAKE_DIR` / `LAKE_DIR` differ, or no sync has run yet |
