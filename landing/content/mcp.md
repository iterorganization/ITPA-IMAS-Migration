# AI assistants (MCP)

**itpea-mcp** lets an AI assistant answer questions about the four ITPEA databases from the data
itself: list the databases, look up what a column means, compute statistics per machine, run
read-only queries, fetch a pulse and open a plot in the [Data Explorer](/explore/). It uses the
[Model Context Protocol](https://modelcontextprotocol.io) (MCP), which Claude Code, Claude Desktop,
VS Code and other assistants support, and works from the same [Parquet tables](tables.md) as the rest
of this site.

## Connect

Add this server to your assistant as a **remote (HTTP) MCP server** and sign in with your ITER login:

```
https://itpea-db.iter.org/mcp
```

Nothing needs to be installed. Contact the ITPEA team if your assistant needs help connecting.

**On SDCC**, the ITER-hosted model can be used instead of an external AI provider, so the data stays
at ITER:

```sh
module load Clive
clive            # Claude Code with the ITER-hosted model; add the server as above
```

## What it can do

| Tool | What it returns |
|---|---|
| `list_datasets` | per database: title, paper and DOI, licence, number of time slices, pulses and machines, paper subset, sync time |
| `describe_columns` | what a column means: Data Dictionary documentation, unit, type, IMAS path, source column, mapping notes, share filled |
| `summarize` | count, quartiles, median, mean, min and max of columns per machine (or other groups), on the paper subset by default, with filters |
| `query` | one read-only SQL `SELECT` over the tables, at most 200 rows |
| `get_pulse` | all time slices of a pulse, with links to its SimDB entry |
| `explorer_link` | a link that opens the Data Explorer with a given plot (axes, machines, ranges) |

The assistant also receives a short guide with the conventions of the data (units, signs, loss power,
paper subsets), the column dictionary of each database, and a prompt to reproduce a paper's subset.

## Data access

- **Read-only.** The assistant cannot change the data; queries are limited in time and in the number
  of rows they return.
- **Licences.** Individual rows (`query`, `get_pulse`) are returned only for the CC BY 4.0 databases
  (`tau_e_hmode`, `p_lh_metal`). `p_lh` and `tau_e_lmode` have no open licence yet and are available
  through statistics (`summarize`) only.
- **Where answers go.** Everything a tool returns is sent to the AI model your assistant uses. With an
  external provider that means outside ITER; with Clive on SDCC it stays at ITER.
- **Freshness.** Answers come from the nightly tables; the sync time is part of every result.

## Example questions

- "Which ITPEA datasets are there, and which can return individual rows?"
- "Median |I<sub>p</sub>| and |B<sub>0</sub>| per machine in the TC-26 paper subset."
- "In p_lh_metal, how many time slices per machine have Z<sub>eff</sub> above 2, and what is the median
  Z<sub>eff</sub> per machine?"
- "What exactly is `power_loss`, and in which units?"
- "Show AUG and JET in the explorer, n<sub>e</sub> vs power_loss, log-log."

## Check the answers

An assistant can choose the wrong column or subset, or describe a result too confidently. Good
answers name the dataset, the subset, the filters, the number of time slices and the sync time; ask
for them when they are missing. Check important numbers in the [Data Explorer](/explore/) or with the
[Parquet tables](tables.md) before you use them, and treat fits as statistics on this data, not as
validated scaling laws.
