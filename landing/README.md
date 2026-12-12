# ITPEA landing page

The landing page is written in Markdown in `content/`. Zensical builds it into
static files that can be served by any web server. The migration documentation
in `docs/` remains separate.

From the repository root, install the documentation dependency in a Python
environment:

```sh
python -m pip install -r landing/requirements.txt
```

Preview locally with Zensical's development server:

```sh
zensical serve --config-file landing/zensical.toml
```

Open http://127.0.0.1:8000/. The preview reloads when the source changes.

To build static files without running a server:

```sh
zensical build --clean --strict --config-file landing/zensical.toml
```

The output is written to `landing/dist/itpea-landing/`. Deploy its contents using the
web server of your choice. Links to the dashboard and API point to the public
ITPEA service, including when previewing locally.

## GitHub Pages

The landing workflow publishes the site on GitHub Pages when a push to `develop`
changes the landing page or its workflow. Pull requests and manual runs build the
site without deploying it.

In the repository's **Settings > Pages**, select **GitHub Actions** as the
publishing source. GitHub Pages sites are public by default.