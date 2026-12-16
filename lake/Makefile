# Build and schedule the ITPA Parquet lake exporter (reads SimDB, writes the lake served at /data/).
#
#   sudo make install     build the image, copy to /opt/itpa-lake, create the lake dir, enable the daily timer
#   sudo make update      after `git pull`: rebuild the image, reinstall compose file and units
#   sudo make sync        run an incremental sync now (also what the timer runs)
#   sudo make full        re-read every pulse (after changing how pulses are read in export_lake.py)
#   sudo make rebuild     re-type and re-describe the tables, rewrite explorer.json and dictionary.json (no SimDB)
#   sudo make status/logs timer, last run, log of the last runs (journal needs root)
#   sudo make uninstall   disable the timer and remove the units (keeps the lake, env file and image)

SHELL := /bin/sh

NAME ?= itpa-lake
optdir ?= /opt/$(NAME)
etcdir ?= /etc/$(NAME)
unitdir ?= /etc/systemd/system
envfile := $(etcdir)/$(NAME).env
IMAGE ?= itpa-lake:local
SIMDB_REF ?= develop
# Same arguments as `command` in docker-compose.yml.
EXPORT_ARGS := --lake /lake --remote itpa-internal --files-root /data/simdb/simulations

.PHONY: help image copy-files env install update sync full rebuild status logs uninstall

help:
	@sed -n '3,10p' Makefile

# Build context: the repository root (only the files listed in Dockerfile.dockerignore are sent).
image:
	docker build -f Dockerfile --build-arg SIMDB_REF=$(SIMDB_REF) -t $(IMAGE) ..

copy-files:
	install -d -m 0755 $(optdir)
	install -m 0644 docker-compose.yml $(optdir)/
	install -m 0644 $(NAME)-sync.service $(NAME)-sync.timer $(unitdir)/

# Env file (kept if present); LAKE_UID/LAKE_GID default to the owner of SimDB's upload folder.
env:
	install -d -m 0755 $(etcdir)
	@if [ ! -f $(envfile) ]; then install -m 0644 $(NAME).env.example $(envfile); fi
	@. $(envfile); upload=$${SIMDB_UPLOAD_DIR:-/opt/simdb-server/upload_folder}; \
	if [ -z "$$LAKE_UID" ]; then sed -i "s/^LAKE_UID=.*/LAKE_UID=$$(stat -c %u $$upload)/" $(envfile); fi; \
	if [ -z "$$LAKE_GID" ]; then sed -i "s/^LAKE_GID=.*/LAKE_GID=$$(stat -c %g $$upload)/" $(envfile); fi
	@. $(envfile); lake=$${LAKE_DIR:-/srv/itpa-lake}; \
	install -d -m 0755 -o $$LAKE_UID -g $$LAKE_GID $$lake && echo "lake directory: $$lake (owner $$LAKE_UID:$$LAKE_GID)"

install: image copy-files env
	systemctl daemon-reload
	systemctl enable --now $(NAME)-sync.timer
	@echo "Installed. Run a first sync now: sudo make sync"

update: image copy-files
	systemctl daemon-reload

sync:
	systemctl start $(NAME)-sync.service
	journalctl -u $(NAME)-sync.service -n 15 --no-pager

full:
	cd $(optdir) && set -a && . $(envfile) && set +a && docker compose run --rm -T exporter $(EXPORT_ARGS) --full

rebuild:
	cd $(optdir) && set -a && . $(envfile) && set +a && docker compose run --rm -T exporter $(EXPORT_ARGS) --rebuild

status:
	-systemctl list-timers $(NAME)-sync.timer --no-pager
	-systemctl status --no-pager $(NAME)-sync.service

logs:
	journalctl -u $(NAME)-sync.service --no-pager -n 50

uninstall:
	-systemctl disable --now $(NAME)-sync.timer
	rm -f $(unitdir)/$(NAME)-sync.service $(unitdir)/$(NAME)-sync.timer
	systemctl daemon-reload
	@echo "Left in place: $(optdir), $(etcdir), the lake directory and the $(IMAGE) image."
