#! python3  # noqa: E265

"""
Texts written on the maps by the plugin, in English: the source language.

Their translations live in the Qt translation files (context "MapText") and are
applied in the language chosen for the map, not in the language of QGIS (see
:mod:`carto_france_outremer.core.map_language`). Plain Python, without QGIS.
"""

# ############################################################################
# ########## Globals ###############
# ##################################

MAP_CONTEXT = "MapText"


def translate(context: str, text: str) -> str:
    """Mark a text for translation; pylupdate5 extracts it, the text is unchanged."""
    return text


# one call per line: pylupdate5 does not read calls split by the formatters
# fmt: off
# names of the territories, by id of territoires.json
TERRITORY_NAMES: dict[str, str] = {
    "metropole": translate("MapText", "Metropolitan France"),
    "corse": translate("MapText", "Corsica"),
    "guadeloupe": translate("MapText", "Guadeloupe"),
    "martinique": translate("MapText", "Martinique"),
    "guyane": translate("MapText", "French Guiana"),
    "reunion": translate("MapText", "Reunion"),
    "mayotte": translate("MapText", "Mayotte"),
    "saint_pierre_et_miquelon": translate("MapText", "Saint Pierre and Miquelon"),
    "saint_martin_saint_barthelemy": translate("MapText", "Saint Martin, Saint Barthelemy"),
    "wallis_et_futuna": translate("MapText", "Wallis and Futuna"),
    "polynesie_francaise": translate("MapText", "French Polynesia"),
    "nouvelle_caledonie": translate("MapText", "New Caledonia"),
}

# names of the other framings, by (territory id, view id)
VIEW_NAMES: dict[tuple[str, str], str] = {
    ("metropole", "sans_corse"): translate("MapText", "Metropolitan France (without Corsica)"),
    ("metropole", "corse_rapprochee"): translate("MapText", "Metropolitan France (Corsica moved closer)"),
    ("polynesie_francaise", "societe"): translate("MapText", "French Polynesia (Society Islands)"),
    ("polynesie_francaise", "tahiti"): translate("MapText", "French Polynesia (Tahiti, Moorea)"),
}

# fmt: on

# default texts of the layout, by option name
DEFAULT_TEXTS: dict[str, str] = {
    "title": translate("MapText", "Map title"),
    "sources": translate("MapText", "Sources: "),
    "author": translate("MapText", "Author: "),
    "legend_title": translate("MapText", "Legend"),
}

# units of the scale bars
UNITS: dict[str, str] = {
    "km": translate("MapText", "km"),
    "m": translate("MapText", "m"),
}

# label put before the attribution of the basemap, under the sources
BASEMAP_PREFIX = translate("MapText", "Basemap: ")

# attributions of the built-in basemaps, by basemap id (those of the XYZ tiles are
# in resources/data/fonds_xyz.json and stay as written there)
# fmt: off
ATTRIBUTIONS: dict[str, str] = {
    "natural_earth": translate("MapText", "Natural Earth (public domain)"),
    "plan_ign_vector": translate("MapText", "Plan IGN, IGN - Geoplateforme (Licence Ouverte 2.0)"),
    "plan_ign_raster": translate("MapText", "Plan IGN v2, IGN - Geoplateforme (Licence Ouverte 2.0)"),
    "ign_orthophotos": translate("MapText", "orthophotos, IGN - Geoplateforme (Licence Ouverte 2.0)"),
}
# fmt: on
