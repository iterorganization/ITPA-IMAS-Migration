# itpea-container image (landing site, Data Explorer, Parquet tables; no login).
#
#   make data LAKE=<lake dir>   copy the lake's tables into data/: all four, or DATASETS=open for the CC BY ones
#   make data-archive           pack data/ as itpea-container-data.tar.gz (to attach to a GitHub release, for CI)
#   make sample                 synthetic data in data/ instead (testing only; needs pyarrow)
#   make image                  build the image
#   make run                    start it on http://localhost:$(PORT)/
#   make check                  test the main URLs of the running container (fails on any unexpected status)
#   make stop                   stop it

SHELL := /bin/sh

LAKE ?= /srv/itpa-lake
DATASETS ?= all          # all four; `open` for only the CC BY ones (to publish)
IMAGE ?= itpea-container:local
NAME ?= itpea-container
PORT ?= 8080
URL := http://127.0.0.1:$(PORT)

.PHONY: help data data-archive sample image run check stop

help:
	@sed -n '3,10p' Makefile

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
