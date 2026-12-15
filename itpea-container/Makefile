# itpea-container image (landing site, Data Explorer, Parquet tables of the CC BY databases; no login).
#
#   make data LAKE=<lake dir>   copy the CC BY tables of a lake into data/ (filtered explorer/dictionary/manifest)
#   make image                  build the image
#   make run                    start it on http://localhost:$(PORT)/
#   make check                  test the main URLs of the running container
#   make stop                   stop it

SHELL := /bin/sh

LAKE ?= /srv/itpa-lake
DATASETS ?= tau_e_hmode p_lh_metal
IMAGE ?= itpea-container:local
NAME ?= itpea-container
PORT ?= 8080
URL := http://127.0.0.1:$(PORT)

.PHONY: help data image run check stop

help:
	@sed -n '3,8p' Makefile

data:
	python3 prepare_data.py --lake $(LAKE) --out data --datasets $(DATASETS)

image:
	@test -f data/explorer.json || { echo "data/ is empty: run make data LAKE=<lake dir> first"; exit 1; }
	docker build -f Dockerfile -t $(IMAGE) ..

run:
	docker run -d --rm --name $(NAME) -p 127.0.0.1:$(PORT):80 $(IMAGE)
	@echo "Open $(URL)/"

check:
	@for path in / /explore/ /pipeline/ /tables/ /notebooks/ /mcp/ \
	             /data/_manifest.json /data/explorer.json /data/dictionary.json \
	             /data/p_lh_metal.parquet /data/tau_e_hmode.parquet; do \
		printf '%s  %s\n' "$$(curl -s -o /dev/null -w '%{http_code}' $(URL)$$path)" "$$path"; \
	done
	@echo "expected 404 (not in this container):"
	@for path in /data/p_lh.parquet /data/tau_e_lmode.parquet /dashboard/ /scenarios/api/; do \
		printf '%s  %s\n' "$$(curl -s -o /dev/null -w '%{http_code}' $(URL)$$path)" "$$path"; \
	done
	@printf 'POST (expected 403): %s\n' "$$(curl -s -o /dev/null -w '%{http_code}' -X POST $(URL)/data/x)"

stop:
	-docker stop $(NAME)
