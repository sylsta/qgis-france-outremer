#! python3  # noqa: E265

"""Basemaps: catalogue, coverage, layer creation and attribution.

Two families:

- Natural Earth (public domain), countries at 1:10m, downloaded once into the
  profile cache and drawn with one of the built-in styles. The sea is the background
  colour of the map frames.
- IGN Géoplateforme (Licence Ouverte Etalab 2.0): Plan IGN as vector tiles or as
  raster tiles (WMTS), and orthophotos (WMTS). They do not cover every overseas
  territory.

Basemap layers are tagged with a custom property, so that the legend and the dialog
can leave them out.
"""

# standard
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

# PyQGIS
from qgis.core import (
    QgsApplication,
    QgsFillSymbol,
    QgsLayerTreeGroup,
    QgsMapLayer,
    QgsNetworkAccessManager,
    QgsProject,
    QgsRasterLayer,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
    QgsVectorTileLayer,
)
from qgis.PyQt.QtCore import QCoreApplication, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

# ############################################################################
# ########## Globals ###############
# ##################################

# Qt translation function: pylupdate extracts the strings of translate("Context", ...)
translate = QCoreApplication.translate

BASEMAP_PROPERTY = "carto_france_outremer/basemap"
BASEMAP_GROUP_NAME = "Fonds de carte (Carto France Outre-mer)"

NATURAL_EARTH = "natural_earth"
PLAN_IGN_VECTOR = "plan_ign_vector"
PLAN_IGN_RASTER = "plan_ign_raster"
IGN_ORTHOPHOTOS = "ign_orthophotos"

NATURAL_EARTH_URL = (
    "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip"
)
NATURAL_EARTH_FILE = "ne_10m_admin_0_countries.zip"
NATURAL_EARTH_LAYER = "ne_10m_admin_0_countries.shp"

GEOPF_WMTS_CAPABILITIES = (
    "https://data.geopf.fr/wmts?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetCapabilities"
)
PLAN_IGN_TILES = "https://data.geopf.fr/tms/1.0.0/PLAN.IGN/{z}/{x}/{y}.pbf"
PLAN_IGN_STYLE = (
    "https://data.geopf.fr/annexes/ressources/vectorTiles/styles/PLAN.IGN/standard.json"
)

# territories covered by the IGN services (Géoplateforme): metropole, DROM and the
# COM of the Atlantic (to be confirmed for each service)
IGN_COVERAGE: frozenset[str] = frozenset(
    {
        "metropole",
        "corse",
        "guadeloupe",
        "martinique",
        "guyane",
        "reunion",
        "mayotte",
        "saint_pierre_et_miquelon",
        "saint_martin_saint_barthelemy",
    }
)

# ############################################################################
# ########## Classes ###############
# ##################################


class BasemapError(Exception):
    """Raised when a basemap cannot be loaded."""


@dataclass(frozen=True)
class NaturalEarthStyle:
    """Colours of a Natural Earth style."""

    id: str
    sea: str
    france: str
    other_countries: str
    outline: str


NATURAL_EARTH_STYLES: dict[str, NaturalEarthStyle] = {
    "grey": NaturalEarthStyle("grey", "#ffffff", "#d4d4d4", "#ececec", "#ffffff"),
    "blue": NaturalEarthStyle("blue", "#d8e9f3", "#f3efe4", "#e4e0d6", "#ffffff"),
    "dark": NaturalEarthStyle("dark", "#262a31", "#4b525c", "#383d45", "#262a31"),
}


@dataclass(frozen=True)
class Basemap:
    """A basemap of the catalogue."""

    id: str
    attribution: str
    # None: every territory
    coverage: frozenset[str] | None = None
    raster_tiles: bool = False

    def covers(self, territory_id: str) -> bool:
        """Tell if the basemap covers a territory."""
        return self.coverage is None or territory_id in self.coverage


@dataclass
class BasemapResult:
    """Layers added to the project for a basemap."""

    basemap: Basemap
    layers: list[QgsMapLayer] = field(default_factory=list)
    # background colour of the map frames (the sea), None to keep white
    background_color: str | None = None


CATALOGUE: dict[str, Basemap] = {
    NATURAL_EARTH: Basemap(
        NATURAL_EARTH, "Fond de carte : Natural Earth (domaine public)"
    ),
    PLAN_IGN_VECTOR: Basemap(
        PLAN_IGN_VECTOR,
        "Fond de carte : Plan IGN, © IGN - Géoplateforme (Licence Ouverte 2.0)",
        IGN_COVERAGE,
    ),
    PLAN_IGN_RASTER: Basemap(
        PLAN_IGN_RASTER,
        "Fond de carte : Plan IGN v2, © IGN - Géoplateforme (Licence Ouverte 2.0)",
        IGN_COVERAGE,
        raster_tiles=True,
    ),
    IGN_ORTHOPHOTOS: Basemap(
        IGN_ORTHOPHOTOS,
        "Fond de carte : orthophotographies, © IGN - Géoplateforme "
        "(Licence Ouverte 2.0)",
        IGN_COVERAGE,
        raster_tiles=True,
    ),
}

# ############################################################################
# ########## Functions #############
# ##################################


def default_cache_dir() -> Path:
    """Folder where downloaded basemap data is kept, in the active profile."""
    return (
        Path(QgsApplication.qgisSettingsDirPath()) / "cache" / "carto_france_outremer"
    )


def is_basemap_layer(layer: QgsMapLayer | None) -> bool:
    """Tell if a layer was added by this plugin as a basemap."""
    return layer is not None and bool(layer.customProperty(BASEMAP_PROPERTY, ""))


def wmts_uri(layer_name: str, image_format: str) -> str:
    """Data source of a Géoplateforme WMTS layer, Web Mercator tile matrix set."""
    return (
        "contextualWMSLegend=0&crs=EPSG:3857&dpiMode=7&featureCount=10"
        f"&format={image_format}&layers={layer_name}&styles=normal&tileMatrixSet=PM"
        f"&url={quote(GEOPF_WMTS_CAPABILITIES, safe=':/?')}"
    )


def vector_tiles_uri() -> str:
    """Data source of the Plan IGN vector tiles, with its style."""
    return f"type=xyz&url={PLAN_IGN_TILES}&zmin=0&zmax=18&styleUrl={PLAN_IGN_STYLE}"


def download_natural_earth(cache_dir: Path) -> Path:
    """Download the Natural Earth countries once, return the zip path.

    :raises BasemapError: if the download fails
    """
    target = cache_dir / NATURAL_EARTH_FILE
    if target.is_file() and target.stat().st_size > 0:
        return target
    reply = QgsNetworkAccessManager.instance().blockingGet(
        QNetworkRequest(QUrl(NATURAL_EARTH_URL))
    )
    content = bytes(reply.content())
    if reply.error() != QNetworkReply.NetworkError.NoError or not content:
        raise BasemapError(
            translate(
                "Basemaps", "Natural Earth could not be downloaded from {}: {}"
            ).format(NATURAL_EARTH_URL, reply.errorString())
        )
    cache_dir.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def _natural_earth_renderer(style: NaturalEarthStyle) -> QgsRuleBasedRenderer:
    """France (with its overseas territories) and the other countries."""

    def symbol(fill: str) -> QgsFillSymbol:
        return QgsFillSymbol.createSimple(
            {
                "color": fill,
                "outline_color": style.outline,
                "outline_width": "0.15",
                "outline_width_unit": "MM",
            }
        )

    root = QgsRuleBasedRenderer.Rule(None)
    for label, expression, fill in (
        ("France", "\"SOVEREIGNT\" = 'France'", style.france),
        (translate("Basemaps", "Other countries"), "ELSE", style.other_countries),
    ):
        rule = QgsRuleBasedRenderer.Rule(symbol(fill), 0, 0, expression, label)
        root.appendChild(rule)
    return QgsRuleBasedRenderer(root)


def _basemap_group(project: QgsProject) -> QgsLayerTreeGroup:
    """Group at the bottom of the layer tree, created if needed."""
    root = project.layerTreeRoot()
    group = root.findGroup(BASEMAP_GROUP_NAME)
    if group is None:
        group = root.addGroup(BASEMAP_GROUP_NAME)
    return group


def _existing(project: QgsProject, key: str) -> QgsMapLayer | None:
    for layer in project.mapLayers().values():
        if layer.customProperty(BASEMAP_PROPERTY, "") == key:
            return layer
    return None


def _add(project: QgsProject, layer: QgsMapLayer, key: str) -> QgsMapLayer:
    layer.setCustomProperty(BASEMAP_PROPERTY, key)
    project.addMapLayer(layer, False)
    _basemap_group(project).addLayer(layer)
    return layer


def load_basemap(
    project: QgsProject,
    basemap_id: str,
    style_id: str = "grey",
    cache_dir: Path | None = None,
) -> BasemapResult:
    """Add a basemap to the project, or reuse it if it is already there.

    :param project: target project
    :param basemap_id: id of the catalogue
    :param style_id: Natural Earth style (grey, blue or dark)
    :param cache_dir: download folder, defaults to the profile cache
    :raises BasemapError: if the basemap is unknown or cannot be loaded
    """
    if basemap_id not in CATALOGUE:
        raise BasemapError(
            translate("Basemaps", "Unknown basemap: {}").format(basemap_id)
        )
    basemap = CATALOGUE[basemap_id]
    result = BasemapResult(basemap)

    if basemap_id == NATURAL_EARTH:
        if style_id not in NATURAL_EARTH_STYLES:
            raise BasemapError(
                translate("Basemaps", "Unknown style: {}").format(style_id)
            )
        style = NATURAL_EARTH_STYLES[style_id]
        layer = _existing(project, NATURAL_EARTH)
        if layer is None:
            archive = download_natural_earth(cache_dir or default_cache_dir())
            layer = QgsVectorLayer(
                f"/vsizip/{archive.as_posix()}/{NATURAL_EARTH_LAYER}",
                translate("Basemaps", "Natural Earth - countries"),
                "ogr",
            )
            if not layer.isValid():
                raise BasemapError(
                    translate("Basemaps", "Invalid Natural Earth file: {}").format(
                        archive
                    )
                )
            _add(project, layer, NATURAL_EARTH)
        layer.setRenderer(_natural_earth_renderer(style))
        layer.triggerRepaint()
        result.layers.append(layer)
        result.background_color = style.sea
        return result

    layer = _existing(project, basemap_id)
    if layer is None:
        if basemap_id == PLAN_IGN_VECTOR:
            layer = QgsVectorTileLayer(vector_tiles_uri(), "Plan IGN")
            try:
                layer.loadDefaultStyle()
            except (AttributeError, TypeError):  # signature differs across versions
                pass
        elif basemap_id == PLAN_IGN_RASTER:
            layer = QgsRasterLayer(
                wmts_uri("GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", "image/png"),
                "Plan IGN v2",
                "wms",
            )
        else:
            layer = QgsRasterLayer(
                wmts_uri("ORTHOIMAGERY.ORTHOPHOTOS", "image/jpeg"),
                translate("Basemaps", "IGN orthophotos"),
                "wms",
            )
        if not layer.isValid():
            raise BasemapError(
                translate(
                    "Basemaps",
                    "The IGN service could not be reached: check the network "
                    "connection.",
                )
            )
        _add(project, layer, basemap_id)
    result.layers.append(layer)
    return result
