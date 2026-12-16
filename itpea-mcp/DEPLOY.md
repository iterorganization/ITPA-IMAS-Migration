# itpea-mcp on the server: commands

Prerequisite: the lake is installed and synced (`ls /srv/itpa-lake` shows the four `.parquet` files and
`dictionary.json`; otherwise `sudo make -C lake rebuild`).

## Install

```bash
cd ~/ITPA-IMAS-Migration && git pull
sudo make -C landing update                    # landing routes for itpea-mcp
sudo make -C itpea-mcp install
sudo make -C itpea-mcp check
```

Settings: `/etc/itpea-mcp/itpea-mcp.env`, then `sudo make -C itpea-mcp update`.
All administration commands: `sudo make -C itpea-mcp help`.

## Users

Users add `https://itpea-db.iter.org/mcp` to their MCP client and sign in with their ITER login.
Example questions once connected: "Which ITPEA datasets are there?", "Median |Ip| per machine in the TC-26 paper
subset", "Show the operating space of JET in the explorer".

## Later

| Task | Command |
|---|---|
| After `git pull` | `sudo make -C itpea-mcp update` |
| After the nightly lake sync | nothing: the server reloads changed lake files on the next request |
| Status / log | `sudo make -C itpea-mcp status` / `sudo make -C itpea-mcp logs` |
| Remove | `sudo make -C itpea-mcp uninstall` |

## If something fails

| Symptom | Fix |
|---|---|
| `make check` prints nothing or an error | `sudo make -C itpea-mcp status`, `sudo make -C itpea-mcp logs`; after an upgrade `sudo make -C itpea-mcp update` |
| Log: `no dataset tables in /lake` | Lake empty: `ls /srv/itpa-lake`, `sudo make -C lake sync` |
| A client is refused (401) | The user checks their ITER login in the client settings |
| `/mcp` through the landing page gives 502 | `sudo make -C itpea-mcp status`; then `sudo make -C landing update` and `sudo make -C itpea-mcp update` |
