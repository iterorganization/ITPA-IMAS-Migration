# itpea-mcp: MCP server for AI agents over the ITPEA databases

An [MCP](https://modelcontextprotocol.io) server that gives AI agents (Claude Code, Claude Desktop, other MCP
clients) **read-only, analysis-level access** to the four ITPEA databases. It runs on the server next to the Parquet
lake (`../lake`) and works from its typed tables (one row per time slice) and `dictionary.json` (what every column
means).

**For users:** add `https://itpea-db.iter.org/mcp` to your MCP client and sign in with your ITER login. Nothing
needs to be installed.

## Tools

| Tool | What it returns |
|---|---|
| `list_datasets` | per database: title, paper and DOI, licence, time slices, pulses, machines, paper-subset flag and size, DD version, sync time |
| `describe_columns` | search the column dictionary: exact IMAS DD documentation, SI unit, type, DD path, ITPA source column, mapping status and notes, share filled |
| `summarize` | count, min, quartiles, median, max, mean of columns per group (default dataset × machine), paper subset by default, with filters; works for every dataset |
| `query` | one read-only SQL `SELECT` over the tables and the view `slices`; at most 200 rows |
| `get_pulse` | all time slices of a pulse (alias or UUID) with the main parameters and units, plus SimDB dashboard and API links |
| `explorer_link` | a link to the Data Explorer showing a given plot (axes, filters, ranges) |

Resources: `itpea://guide` (conventions and caveats: units, signs, `power_loss` = PLTH, paper subsets, licences),
`itpea://datasets`, `itpea://dictionary/{dataset}`. Prompt: `reproduce_paper_subset`.
The server's instructions (the same guide) are sent to the client when it connects.

## Data access

- Read-only: agents cannot change the data; queries are limited in time and in the number of rows returned.
- All four databases are open (CC BY): every tool works on all of them. Anything a tool returns is sent to the AI
  provider of the client.

## Install and use

Commands: [DEPLOY.md](DEPLOY.md). Tests: `pytest tests/test_itpea_mcp.py` (synthetic data; needs the `mcp` extra,
Node.js for the explorer-link check).

## Layout

```
itpea_mcp/server.py            MCP server: tools, resources, prompt, guide; HTTP entry point
itpea_mcp/lake.py              data layer over the lake: statistics, SQL, pulses
itpea_mcp/links.py             explorer / dashboard / API links (explorer fragment = explore.js stateToHash)
itpea_mcp/auth.py              access
Dockerfile, Dockerfile.dockerignore, docker-compose.yml, itpea-mcp.service, itpea-mcp.env.example, Makefile
```
