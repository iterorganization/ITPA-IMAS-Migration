# Image of itpea-mcp (see README.md). Built from the repository root by `make image`:
#   docker build -f itpea-mcp/Dockerfile -t itpea-mcp:local .
FROM python:3.12-slim

# MCP Python SDK 2.x (MCPServer, streamable HTTP); the lake is read with DuckDB/pyarrow. No IMAS or SimDB needed:
# the typed Parquet tables and dictionary.json carry the data and its description.
RUN pip install --no-cache-dir "mcp>=2.3,<3" duckdb pyarrow uvicorn

WORKDIR /app
COPY itpea-mcp/itpea_mcp /app/itpea_mcp
RUN chmod -R a+rX /app

ENV PYTHONUNBUFFERED=1 \
    ITPEA_LAKE=/lake \
    ITPEA_MCP_HOST=0.0.0.0 \
    ITPEA_MCP_PORT=8095

EXPOSE 8095
CMD ["python", "-m", "itpea_mcp.server"]
