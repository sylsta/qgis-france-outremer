#! python3  # noqa: E265

"""Escape the plugin name in the plugins.xml file made by qgis-plugin-ci.

qgis-plugin-ci writes the name as it is in an XML attribute: the "&" of "DROM & COM"
makes the file invalid, and QGIS cannot read the plugin repository. The escaped name is
written in the template of the installed package, before packaging (see
.github/workflows/package_and_release.yml).
"""

# standard
import configparser
from importlib.resources import files
from pathlib import Path
from xml.sax.saxutils import escape

METADATA = Path(__file__).parents[1] / "carto_france_outremer" / "metadata.txt"
PLACEHOLDER = "__PLUGIN_NAME__"


def main() -> None:
    """Write the escaped name in the template."""
    metadata = configparser.ConfigParser(interpolation=None)
    metadata.read(METADATA, encoding="utf-8")
    name = escape(metadata["general"]["name"], {'"': "&quot;"})

    template = Path(str(files("qgispluginci.repository") / "plugins.xml.template"))
    text = template.read_text(encoding="utf-8")
    if PLACEHOLDER not in text and name not in text:
        raise SystemExit(f"{PLACEHOLDER} not found in {template}")
    template.write_text(text.replace(PLACEHOLDER, name), encoding="utf-8")
    print(f"Name in plugins.xml: {name}")


if __name__ == "__main__":
    main()
