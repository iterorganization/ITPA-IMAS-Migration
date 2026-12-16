# Build, install and run itpea-mcp (MCP server over the ITPEA Parquet lake) as a systemd service.
#
#   sudo make install              build the image, copy to /opt/itpea-mcp, configure and start the unit
#   sudo make update               after `git pull`: rebuild the image and restart
#   sudo make check                call the server on this machine (initialize + list_datasets)
#   sudo make status/logs          service status, container log
#   sudo make uninstall            stop, disable and remove the unit (keeps /etc/itpea-mcp and the image)

SHELL := /bin/sh

NAME ?= itpea-mcp
optdir ?= /opt/$(NAME)
etcdir ?= /etc/$(NAME)
envfile := $(etcdir)/$(NAME).env
unitdir ?= /etc/systemd/system
IMAGE ?= itpea-mcp:local
PORT ?= 8095
INIT := {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"make-check","version":"0"}}}
LIST := {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"list_datasets","arguments":{}}}

.PHONY: help image copy-files config install update check status logs uninstall

help:
	@sed -n '3,9p' Makefile

# Build context: the repository root (only itpea-mcp/itpea_mcp is sent, see Dockerfile.dockerignore).
image:
	docker build -f Dockerfile -t $(IMAGE) ..

copy-files:
	install -d -m 0755 $(optdir)
	install -m 0644 docker-compose.yml $(optdir)/
	install -m 0644 $(NAME).service $(unitdir)/

# Configuration (kept if present).
config:
	install -d -m 0755 $(etcdir)
	@if [ ! -f $(envfile) ]; then install -m 0600 $(NAME).env.example $(envfile); fi

install: image copy-files config
	systemctl daemon-reload
	systemctl enable --now $(NAME)
	@echo "Installed. Check with: sudo make check"

# restart (not reload): the container must start with the current env file
update: image copy-files config
	systemctl daemon-reload
	systemctl restart $(NAME)

check:
	printf '%s' '$(INIT)' | curl -s -m 10 -X POST http://127.0.0.1:$(PORT)/mcp -H 'Remote-User-Test: make-check' \
		-H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' --data-binary @- | head -c 200; echo
	printf '%s' '$(LIST)' | curl -s -m 30 -X POST http://127.0.0.1:$(PORT)/mcp -H 'Remote-User-Test: make-check' \
		-H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -H 'MCP-Protocol-Version: 2025-06-18' \
		--data-binary @- | head -c 400; echo

status:
	-systemctl status --no-pager $(NAME)
	-docker ps --filter name=$(NAME)

logs:
	docker logs --tail 50 $(NAME)

uninstall:
	-systemctl disable --now $(NAME)
	rm -f $(unitdir)/$(NAME).service
	systemctl daemon-reload
	@echo "Left in place: $(optdir), $(etcdir) and the $(IMAGE) image."
