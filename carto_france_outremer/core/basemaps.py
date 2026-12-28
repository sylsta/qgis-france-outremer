#! python3  # noqa: E265

"""Basemaps: catalogue, coverage, layer creation and attribution.

Three families:

- Natural Earth (public domain), countries at 1:10m, downloaded once into the
  profile cache and drawn with one of the built-in styles. The sea is the background
  colour of the map frames.
- IGN Géoplateforme (Licence Ouverte Etalab 2.0): Plan IGN as vector tiles or as
  raster tiles (WMTS), and orthophotos (WMTS). They do not cover every overseas
  territory.
- XYZ raster tiles of the whole world, listed in ``resources/data/fonds_xyz.json``:
  OpenStreetMap data (CARTO, OpenStreetMap, OpenTopoMap) and Esri, whose terms of
  use apply.

Attributions are written in English and translated in the language of the map.

Basemap layers are tagged with a custom property, so that the legend and the dialog
can leave them out. The project shows one basemap at a time, the last one chosen, with
the overlays (names, boundaries) above it: what the maps show and what the sources
mention stay the same.
"""

# standard
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

# PyQGIS
from qgis.core import (
    QgsApplication,
    QgsFillSymbol,
    QgsLayerTreeGroup,
    QgsMapLayer,
    QgsMapThemeCollection,
    QgsNetworkAccessManager,
    QgsProject,
    QgsRasterLayer,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
    QgsVectorTileLayer,
)
from qgis.PyQt.QtCore import QCoreApplication, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

# project
from carto_france_outremer.core.map_texts import ATTRIBUTIONS

# ############################################################################
# ########## Globals ###############
# ##################################

# Qt translation function: pylupdate extracts the strings of translate("Context", ...)
translate = QCoreApplication.translate

XYZ_FILE = Path(__file__).parent.parent / "resources" / "data" / "fonds_xyz.json"
XYZ_FAMILIES = ("open", "esri")

BASEMAP_PROPERTY = "carto_france_outremer/basemap"
# background colour the map frames need under a basemap (the sea of Natural Earth)
BACKGROUND_PROPERTY = "carto_france_outremer/background"
BASEMAP_GROUP_NAME = "Fonds de carte (Carto France)"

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
# tile matrix sets of the raster layers, first that works: the service links its layers
# to a set limited to their zoom levels, "PM" is its former name
GEOPF_TILE_MATRIX_SETS: tuple[str, ...] = ("PM_0_19", "PM")
PLAN_IGN_TILES = "https://data.geopf.fr/tms/1.0.0/PLAN.IGN/{z}/{x}/{y}.pbf"
PLAN_IGN_STYLE = (
    "https://data.geopf.fr/annexes/ressources/vectorTiles/styles/PLAN.IGN/standard.json"
)

# territories covered by the IGN services (Géoplateforme): hexagonal France, Corsica, the
# DROM and the COM of the Atlantic (to be confirmed for each service)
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
    attribution: str  # in English, translated in the language of the map
    # None: every territory
    coverage: frozenset[str] | None = None
    raster_tiles: bool = False
    # XYZ tiles: name, URL template, zoom levels, family (open, esri), overlay
    name: str = ""
    url: str = ""
    zmin: int = 0
    zmax: int = 19
    family: str = ""
    overlay: bool = False

    @property
    def is_xyz(self) -> bool:
        return bool(self.url)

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


def load_xyz_basemaps(path: Path = XYZ_FILE) -> dict[str, Basemap]:
    """XYZ basemaps of the catalogue file, by id, in file order.

    :raises BasemapError: if the file is invalid
    """
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        basemaps = {}
        for entry in raw["basemaps"]:
            basemap = Basemap(
                id=entry["id"],
                attribution=entry["attribution"],
                raster_tiles=True,
                name=entry["name"],
                url=entry["url"],
                zmin=int(entry.get("zmin", 0)),
                zmax=int(entry.get("zmax", 19)),
                family=entry["family"],
                overlay=bool(entry.get("overlay", False)),
            )
            if basemap.family not in XYZ_FAMILIES:
                raise ValueError(f"unknown family {basemap.family}")
            if not basemap.url.startswith("https://") or "{z}" not in basemap.url:
                raise ValueError(f"invalid URL {basemap.url}")
            basemaps[basemap.id] = basemap
    except (OSError, KeyError, TypeError, ValueError) as err:
        raise BasemapError(f"{path}: {err}") from err
    return basemaps


CATALOGUE: dict[str, Basemap] = {
    NATURAL_EARTH: Basemap(NATURAL_EARTH, ATTRIBUTIONS[NATURAL_EARTH]),
    PLAN_IGN_VECTOR: Basemap(
        PLAN_IGN_VECTOR, ATTRIBUTIONS[PLAN_IGN_VECTOR], IGN_COVERAGE
    ),
    PLAN_IGN_RASTER: Basemap(
        PLAN_IGN_RASTER,
        ATTRIBUTIONS[PLAN_IGN_RASTER],
        IGN_COVERAGE,
        raster_tiles=True,
    ),
    IGN_ORTHOPHOTOS: Basemap(
        IGN_ORTHOPHOTOS,
        ATTRIBUTIONS[IGN_ORTHOPHOTOS],
        IGN_COVERAGE,
        raster_tiles=True,
    ),
}
XYZ_BASEMAPS: dict[str, Basemap] = load_xyz_basemaps()
CATALOGUE.update(XYZ_BASEMAPS)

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


def wmts_uri(
    layer_name: str,
    image_format: str,
    tile_matrix_set: str = GEOPF_TILE_MATRIX_SETS[0],
) -> str:
    """Data source of a Géoplateforme WMTS layer, Web Mercator tile matrix set."""
    return (
        "contextualWMSLegend=0&crs=EPSG:3857&dpiMode=7&featureCount=10"
        f"&format={image_format}&layers={layer_name}&styles=normal"
        f"&tileMatrixSet={tile_matrix_set}"
        f"&url={quote(GEOPF_WMTS_CAPABILITIES, safe=':/?')}"
    )


def _wmts_layer(layer_name: str, image_format: str, title: str) -> QgsRasterLayer:
    """Géoplateforme WMTS layer, with the first tile matrix set the service accepts."""
    for tile_matrix_set in GEOPF_TILE_MATRIX_SETS:
        uri = wmts_uri(layer_name, image_format, tile_matrix_set)
        layer = QgsRasterLayer(uri, title, "wms")
        if layer.isValid():
            break
    return layer


def xyz_uri(basemap: Basemap) -> str:
    """Data source of an XYZ tile layer."""
    url = quote(basemap.url, safe=":/{}")
    return f"type=xyz&url={url}&zmin={basemap.zmin}&zmax={basemap.zmax}"


def vector_tiles_uri() -> str:
    """Data source of the Plan IGN vector tiles, with its style."""
    return f"type=xyz&url={PLAN_IGN_TILES}&zmin=0&zmax=18&styleUrl={PLAN_IGN_STYLE}"


def _is_natural_earth_archive(path: Path) -> bool:
    """Tell if a file is a complete archive holding the Natural Earth countries."""
    try:
        with zipfile.ZipFile(path) as archive:
            return (
                NATURAL_EARTH_LAYER in archive.namelist() and archive.testzip() is None
            )
    except (OSError, zipfile.BadZipFile):
        return False


def download_natural_earth(cache_dir: Path) -> Path:
    """Download the Natural Earth countries once, return the zip path.

    A damaged file in the cache (interrupted download, web page of a proxy) is
    downloaded again, and a damaged download is never kept.

    :raises BasemapError: if the download fails
    """
    target = cache_dir / NATURAL_EARTH_FILE
    if _is_natural_earth_archive(target):
        return target
    reply = QgsNetworkAccessManager.instance().blockingGet(
        QNetworkRequest(QUrl(NATURAL_EARTH_URL))
    )
    content = bytes(reply.content())
    if reply.error() != QNetworkReply.NetworkError.NoError or not content:
        message = translate("Basemaps", "Natural Earth could not be downloaded from {}: {}")  # fmt: skip
        raise BasemapError(message.format(NATURAL_EARTH_URL, reply.errorString()))
    partial = target.with_suffix(".part")
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(content)
        if not _is_natural_earth_archive(partial):
            partial.unlink()
            raise BasemapError(
                translate("Basemaps", "Invalid Natural Earth file: {}").format(
                    NATURAL_EARTH_URL
                )
            )
        partial.replace(target)
    except OSError as err:
        message = translate("Basemaps", "Natural Earth could not be saved in {}: {}")
        raise BasemapError(message.format(cache_dir, err.strerror)) from err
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


def _add(
    project: QgsProject, layer: QgsMapLayer, basemap: Basemap, shown: bool
) -> None:
    """Add a new basemap layer to the project, in the basemap group."""
    layer.setCustomProperty(BASEMAP_PROPERTY, basemap.id)
    project.addMapLayer(layer, False)
    _add_node(project, layer, basemap).setItemVisibilityChecked(shown)


def _add_node(project: QgsProject, layer: QgsMapLayer, basemap: Basemap):
    """Put a basemap in the basemap group: overlays first, over the others."""
    group = _basemap_group(project)
    return group.insertLayer(0, layer) if basemap.overlay else group.addLayer(layer)


def _basemap_of(layer: QgsMapLayer) -> Basemap | None:
    return CATALOGUE.get(layer.customProperty(BASEMAP_PROPERTY, ""))


def shown_basemaps(
    project: QgsProject, map_theme: str | None = None
) -> list[QgsMapLayer]:
    """Basemap layers of this plugin drawn by the maps, from bottom to top.

    :param map_theme: theme followed by the maps; None: visible layers of the project
    """
    root = project.layerTreeRoot()
    if map_theme:
        layers = project.mapThemeCollection().mapThemeVisibleLayers(map_theme)
    else:
        layers = []
        for layer in root.layerOrder():
            node = root.findLayer(layer.id())
            if node is not None and node.isVisible():
                layers.append(layer)
    return [layer for layer in reversed(layers) if is_basemap_layer(layer)]


def _replaced_by(layer: QgsMapLayer, basemap: Basemap | None) -> bool:
    """Tell if a basemap layer must give way to the chosen basemap.

    An overlay goes over the basemap already shown; any other choice (None included)
    replaces every basemap.
    """
    other = _basemap_of(layer)
    if basemap is not None and basemap.overlay:
        return other is None or other.overlay
    return True


def show_basemap(project: QgsProject, layer: QgsMapLayer | None) -> None:
    """Show a basemap layer in the project and hide those it replaces.

    :param layer: layer of the chosen basemap; None hides every basemap
    """
    root = project.layerTreeRoot()
    kept = {shown.id() for shown in shown_basemaps(project)}
    basemap = _basemap_of(layer) if layer is not None else None
    if layer is not None:
        node = root.findLayer(layer.id()) or _add_node(project, layer, basemap)
        node.setItemVisibilityCheckedParentRecursive(True)
    for node in root.findLayers():
        other = node.layer()
        if not is_basemap_layer(other):
            continue
        if layer is not None and other.id() == layer.id():
            continue
        if other.id() not in kept or _replaced_by(other, basemap):
            node.setItemVisibilityChecked(False)


def theme_with_basemap(project: QgsProject, theme: str, layer: QgsMapLayer) -> str:
    """Name of a map theme showing the layers of a theme and a basemap.

    The theme itself if it already shows that basemap; otherwise a copy of it, named
    after both, so that the theme of the user is left as it is.
    """
    collection = project.mapThemeCollection()
    basemap = _basemap_of(layer)
    shown = {other.id(): other for other in shown_basemaps(project, theme)}
    replaced = {
        other_id
        for other_id, other in shown.items()
        if other_id != layer.id() and _replaced_by(other, basemap)
    }
    if layer.id() in shown and not replaced:
        return theme

    source = collection.mapThemeState(theme)
    left_out = {*replaced, layer.id()}
    records = [
        record
        for record in source.layerRecords()
        if record.layer() is not None and record.layer().id() not in left_out
    ]
    record = QgsMapThemeCollection.MapThemeLayerRecord(layer)
    record.isVisible = True
    source.setLayerRecords([*records, record])
    name = f"{theme} + {layer.name()}"
    if collection.hasMapTheme(name):
        collection.update(name, source)
    else:
        collection.insert(name, source)
    return name


def load_basemap(
    project: QgsProject,
    basemap_id: str,
    style_id: str = "grey",
    cache_dir: Path | None = None,
    show: bool = True,
) -> BasemapResult:
    """Add a basemap to the project, or reuse it if it is already there.

    It replaces the basemap shown until then, which is hidden, not removed; an overlay
    goes over it.

    :param project: target project
    :param basemap_id: id of the catalogue
    :param style_id: Natural Earth style (grey, blue or dark)
    :param cache_dir: download folder, defaults to the profile cache
    :param show: show it in the project; False leaves the visible layers as they are,
        for maps that follow a map theme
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
            _add(project, layer, basemap, show)
        layer.setRenderer(_natural_earth_renderer(style))
        layer.setCustomProperty(BACKGROUND_PROPERTY, style.sea)
        layer.triggerRepaint()
        if show:
            show_basemap(project, layer)
        result.layers.append(layer)
        result.background_color = style.sea
        return result

    layer = _existing(project, basemap_id)
    if layer is None and basemap.is_xyz:
        layer = QgsRasterLayer(xyz_uri(basemap), basemap.name, "wms")
        if not layer.isValid():
            message = translate("Basemaps", "The tile service could not be reached: {}")  # fmt: skip
            raise BasemapError(message.format(basemap.name))
        _add(project, layer, basemap, show)
    if layer is None:
        if basemap_id == PLAN_IGN_VECTOR:
            layer = QgsVectorTileLayer(vector_tiles_uri(), "Plan IGN")
            try:
                layer.loadDefaultStyle()
            except (AttributeError, TypeError):  # signature differs across versions
                pass
        elif basemap_id == PLAN_IGN_RASTER:
            layer = _wmts_layer(
                "GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", "image/png", "Plan IGN v2"
            )
        else:
            layer = _wmts_layer(
                "ORTHOIMAGERY.ORTHOPHOTOS",
                "image/jpeg",
                translate("Basemaps", "IGN orthophotos"),
            )
        if not layer.isValid():
            message = translate("Basemaps", "The IGN service could not be reached: check the network connection.")  # fmt: skip
            raise BasemapError(message)
        _add(project, layer, basemap, show)
    if show:
        show_basemap(project, layer)
    result.layers.append(layer)
    return result
