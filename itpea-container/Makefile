# itpea-container image (landing site, Data Explorer, Parquet tables; no login).
#
#   make data LAKE=<lake dir>   copy the lake's tables into data/: all four, or DATASETS=open for the CC BY ones
#   make data-archive           pack data/ as itpea-container-data.tar.gz (to attach to a GitHub release, for CI)
#   make sample                 synthetic data in data/ instead (testing only; needs pyarrow)
#   make image                  build the image
#   make run                    start it on http://localhost:$(PORT)/
#   make check                  test the main URLs of the running container (fails on any unexpected status)
#   make stop                   stop it
#
# Full stack (compose.yml: + SimDB dashboard, SimDB API with a snapshot of the production SimDB, MCP server):
#   sudo make snapshot          dump the production SimDB database into snapshot/ (SNAPSHOT_FILES=yes: also copy
#                               its HDF5 files, for a portable stack; otherwise the VM's upload folder is mounted)
#   sudo make stack-build       build the stack's images (needs data/ and snapshot/)
#   sudo make stack-up          start it on http://localhost:$(PORT)/ (first start restores the database: minutes)
#   make stack-check            test it (site, data, dashboard, API, MCP; writes refused)
#   sudo make stack-down        stop and remove its containers
#   sudo make stack-save        all its images in one file, itpea-container-stack.tar.gz (+ compose.yml to run it)

SHELL := /bin/sh

LAKE ?= /srv/itpa-lake
DATASETS ?= all          # all four; `open` for only the CC BY ones (to publish)
IMAGE ?= itpea-container:local
NAME ?= itpea-container
PORT ?= 8080
URL := http://127.0.0.1:$(PORT)

# Production SimDB (for make snapshot): its PostgreSQL container and its upload folder on this host.
SIMDB_PG ?= simdb-systemd-postgres
SIMDB_UPLOAD_DIR ?= /opt/simdb-server/upload_folder
SNAPSHOT_FILES ?= no
# Owner of the upload folder: the SimDB container runs as this user, so it can read the mounted files.
export SIMDB_APP_UID ?= $(shell stat -c %u $(SIMDB_UPLOAD_DIR) 2>/dev/null || echo 1000)
export SIMDB_APP_GID ?= $(shell stat -c %g $(SIMDB_UPLOAD_DIR) 2>/dev/null || echo 1000)
# Without copied files, the SimDB container mounts the upload folder read-only (compose.vm.yml).
COMPOSE = docker compose -f compose.yml $(if $(wildcard snapshot/files/*),,-f compose.vm.yml)
STACK_IMAGES := itpea-container-web:local itpea-container-simdb-db:local itpea-container-simdb:local \
	itpea-container-mcp:local redis:8.10.3-alpine3.23 $${DASHBOARD_IMAGE:-simdb-dashboard:service}

.PHONY: help data data-archive sample image run check stop snapshot stack-build stack-up stack-check stack-down stack-save

help:
	@sed -n '3,19p' Makefile

data:
	python3 prepare_data.py --lake $(LAKE) --out data --datasets $(DATASETS)

data-archive:
	@test -f data/explorer.json || { echo "data/ is empty: run make data LAKE=<lake dir> first"; exit 1; }
	tar -czf itpea-container-data.tar.gz -C data .
	@echo "itpea-container-data.tar.gz: attach it to a GitHub release (see README.md)"

sample:
	python3 sample_data.py --out data

image:
	@test -f data/explorer.json || { echo "data/ is empty: run make data LAKE=<lake dir> first"; exit 1; }
	docker build -f Dockerfile -t $(IMAGE) ..

run:
	docker run -d --rm --name $(NAME) -p 127.0.0.1:$(PORT):80 $(IMAGE)
	@echo "Open $(URL)/"

check:
	sh check.sh $(URL)

stop:
	-docker stop $(NAME)

snapshot:
	install -d -m 0700 snapshot snapshot/files
	docker exec -i $(SIMDB_PG) pg_dump --username=simdb --dbname=simdb --no-owner --no-privileges \
		| gzip --best > snapshot/simdb.sql.gz.tmp && mv snapshot/simdb.sql.gz.tmp snapshot/simdb.sql.gz
	@du -sh snapshot/simdb.sql.gz
	@du -sh $(SIMDB_UPLOAD_DIR) | sed 's/^/upload folder (HDF5 files): /'
	@if [ "$(SNAPSHOT_FILES)" = yes ]; then \
		echo "copying the files (needs that much free space, three times over during the build)"; \
		cp -a $(SIMDB_UPLOAD_DIR)/. snapshot/files/; \
	else \
		echo "files not copied: on this VM the stack mounts the upload folder read-only (compose.vm.yml)"; \
	fi

stack-build:
	@test -f data/explorer.json || { echo "data/ is empty: make data LAKE=<lake dir>"; exit 1; }
	@test -f snapshot/simdb.sql.gz || { echo "snapshot/ is empty: sudo make snapshot"; exit 1; }
	$(COMPOSE) build

stack-up:
	ITPEA_CONTAINER_PORT=$(PORT) $(COMPOSE) up -d
	@echo "Starting; the first start restores the SimDB database. Then open $(URL)/ (make stack-check)"

stack-check:
	sh check.sh --stack $(URL)

stack-down:
	$(COMPOSE) down

stack-save:
	docker save $(STACK_IMAGES) | gzip > itpea-container-stack.tar.gz
	@ls -lh itpea-container-stack.tar.gz
	@echo "To run elsewhere: docker load -i itpea-container-stack.tar.gz, then docker compose -f compose.yml up -d (compose.yml from this folder)"
