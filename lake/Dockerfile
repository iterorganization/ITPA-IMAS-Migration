# Image of the ITPA Parquet lake exporter (see README.md). Built from the repository root by `make image`:
#   docker build -f lake/Dockerfile -t itpa-lake:local .
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# SimDB from GitHub, like the server (the PyPI release lags behind); imas-python pulls in imas-core (HDF5 backend).
ARG SIMDB_REF=develop
RUN pip install --no-cache-dir \
    "imas-simdb @ git+https://github.com/iterorganization/SimDB.git@${SIMDB_REF}" \
    imas-python pandas pyarrow duckdb

WORKDIR /app
COPY notebooks/_simdb_common.py notebooks/export_lake.py /app/
COPY lake/simdb-client.cfg /app/home/.config/simdb/simdb.cfg
RUN chmod -R a+rX /app && chmod 1777 /app/home

# The container runs as the owner of SimDB's upload folder (LAKE_UID:LAKE_GID), so HOME must not depend on it.
ENV HOME=/app/home \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2

ENTRYPOINT ["python", "/app/export_lake.py"]
