# Documentation

Project uses Sphinx to generate documentation from docstrings (documentation in-code) and custom pages written in Markdown (through the [MyST parser](https://myst-parser.readthedocs.io/en/latest/)).

## Build documentation website

To build it:

```bash
# install aditionnal dependencies
python -m pip install -U -r requirements/documentation.txt
# build it
sphinx-build -b html -d docs/_build/cache -j auto -q docs docs/_build/html
```

Open `docs/_build/html/index.html` in a web browser.

## Read the Docs

The site is built by [Read the Docs](https://readthedocs.org/) from `.readthedocs.yaml`, at each push on `main` (version `latest`) and at each tag (version `stable`). It builds from the `docs/` folder. To check the same build before pushing:

```bash
cd docs
python -m sphinx -T -b html -d _build/doctrees -D language=fr . _build/html
```

## Write documentation using live render

```bash
sphinx-autobuild -b html docs/ docs/_build
```

Open <http://localhost:8000> in a web browser to see the HTML render updated when a file is saved.

## Take the screenshots

`scripts/screenshots.py` starts QGIS on a throw-away profile, with this working tree and an invented survey, and takes the pictures in every language of the plugin. Your own profiles are neither read nor shown.

```bash
# the translations are not versioned: compile them first
lrelease carto_france_outremer/resources/i18n/*.ts
# take every picture in screenshots/<language>/
python3 scripts/screenshots.py
# look at them, then copy those shown by the pages to docs/static/screenshots/
python3 scripts/screenshots.py --docs
```

Useful options:

- `--lang fr --only tab layout`: one language, and the pictures whose name contains one of these words;
- `--hidden --font-size 11`: in a virtual screen (Linux, needs `xvfb-run`), so that the computer can be used meanwhile;
- `--qgis /path/to/qgis`: another QGIS;
- `--natural-earth ne_10m_admin_0_countries.zip`: no network needed.

`--docs` copies the pictures that `README.md` and the pages of `docs/` link to (`static/screenshots/<language>/<name>.png`), and only if all of them were taken at the default size. Install `pngquant` to make them about three times lighter.

To add a picture, write a method with `@shot("name")` in `scripts/screenshots_qgis.py`, which runs inside QGIS.
