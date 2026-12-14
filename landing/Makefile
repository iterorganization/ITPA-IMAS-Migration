# Install and run the ITPEA landing page as a systemd service.
#
#   make site                   build the page from content/ (Markdown) into dist/itpea-landing
#   make up / make down         build, then run locally with docker compose (no root)
#   sudo make install           build, copy to /opt/itpea-landing and install the unit
#   sudo make update            build, copy the page and nginx files, reload
#   sudo make tls-selfsigned    create a self-signed cert in /etc/itpea-landing/tls (HTTPS listener)
#   sudo make uninstall         stop, disable and remove the unit (keeps the env file)

SHELL := /bin/sh

NAME ?= itpea-landing
optdir ?= /opt/$(NAME)
etcdir ?= /etc/$(NAME)
unitdir ?= /etc/systemd/system
tlsdir ?= $(etcdir)/tls
TLS_CN ?= itpea-db.iter.org
# Add the VM's address if needed: sudo make tls-selfsigned TLS_SAN=DNS:itpea-db.iter.org,IP:<vm-ip>
TLS_SAN ?= DNS:itpea-db.iter.org

# The page is built with Zensical from content/ (locally if `zensical` is installed, otherwise in a
# throwaway Python container, so the server needs no Python packages); the static files in site/
# (explorer, its stylesheet and fonts) are then added, giving the complete site in dist/itpea-landing.
sitedir := dist/itpea-landing
BUILD_IMAGE ?= python:3.13-slim
ZENSICAL_BUILD := zensical build --clean --strict --config-file zensical.toml

.PHONY: help site up down logs copy-files install update uninstall status tls-selfsigned

help:
	@sed -n '3,9p' Makefile

site:
	@if command -v zensical >/dev/null 2>&1; then \
		$(ZENSICAL_BUILD); \
	else \
		docker run --rm --user "$$(id -u):$$(id -g)" -e HOME=/tmp -v "$(CURDIR)":/src -w /src $(BUILD_IMAGE) \
			sh -c 'pip install -q --user --disable-pip-version-check -r requirements.txt && /tmp/.local/bin/$(ZENSICAL_BUILD)'; \
	fi
	cp -R site/. $(sitedir)/
	@test -f $(sitedir)/index.html && test -f $(sitedir)/explore/index.html

up: site
	LANDING_SITE_DIR=./$(sitedir) docker compose up --detach

down:
	docker compose down

logs:
	docker compose logs -f landing

$(optdir):
	install -d -m 0755 $(optdir) $(optdir)/site $(optdir)/nginx/templates \
		$(optdir)/nginx/snippets $(optdir)/nginx/https

# The page directory is replaced as a whole, so files dropped from the page do not linger.
copy-files: $(optdir) site
	install -d -m 0755 $(optdir)/nginx/snippets $(optdir)/nginx/https $(optdir)/site
	install -m 0644 docker-compose.yml docker-compose.https.yml $(optdir)/
	find $(optdir)/site -mindepth 1 -delete
	cp -R $(sitedir)/. $(optdir)/site/
	chmod -R u=rwX,go=rX $(optdir)/site
	install -m 0644 nginx/templates/*.template $(optdir)/nginx/templates/
	install -m 0644 nginx/snippets/*.conf $(optdir)/nginx/snippets/
	install -m 0644 nginx/https/*.conf $(optdir)/nginx/https/
	install -d -m 0750 $(etcdir)/acl

install: copy-files
	install -d -m 0755 $(etcdir)
	@if [ ! -f $(etcdir)/$(NAME).env ]; then \
		install -m 0644 $(NAME).env.example $(etcdir)/$(NAME).env; \
	fi
	install -m 0644 $(NAME).service $(unitdir)/$(NAME).service
	systemctl daemon-reload
	systemctl enable $(NAME)
	@echo "Installed. Start with: sudo systemctl start $(NAME)"

update: copy-files
	systemctl reload $(NAME)

# Self-signed certificate for the HTTPS listener (the F5 terminates the public
# TLS; it normally does not verify the backend certificate). Kept if present.
tls-selfsigned:
	install -d -m 0755 $(tlsdir)
	@if [ -f $(tlsdir)/server.crt ]; then \
		echo "$(tlsdir)/server.crt exists, not overwriting"; \
	else \
		openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
			-subj "/CN=$(TLS_CN)" -addext "subjectAltName=$(TLS_SAN)" \
			-keyout $(tlsdir)/server.key -out $(tlsdir)/server.crt && \
		chmod 0600 $(tlsdir)/server.key && chmod 0644 $(tlsdir)/server.crt; \
	fi

status:
	-systemctl status --no-pager $(NAME)

uninstall:
	-systemctl disable --now $(NAME)
	rm -f $(unitdir)/$(NAME).service
	systemctl daemon-reload
	@echo "Left in place: $(optdir) and $(etcdir). Remove them by hand if no longer needed."
