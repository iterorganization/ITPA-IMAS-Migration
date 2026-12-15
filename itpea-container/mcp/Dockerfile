# syntax=docker/dockerfile:1
# itpea-mcp of the itpea-container stack: the itpea-mcp image with the container's Parquet tables (data/) inside.
ARG MCP_IMAGE=itpea-mcp:local
FROM ${MCP_IMAGE}
COPY itpea-container/data /lake
ENV ITPEA_LAKE=/lake \
    ITPEA_MCP_AUTH=none
