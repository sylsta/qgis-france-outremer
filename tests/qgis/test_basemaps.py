#! python3  # noqa E265

"""Tests of the basemaps, without network: Natural Earth comes from a local zip.

.. code-block:: bash

    python -m pytest tests/qgis/test_basemaps.py
"""

# standard
import json
import tempfile
import zipfile
from pathlib import Path

# PyQGIS
from qgis.core import (
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsGeometry,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.basemaps import (
    BASEMAP_GROUP_NAME,
    CATALOGUE,
    NATURAL_EARTH,
    NATURAL_EARTH_FILE,
    NATURAL_EARTH_STYLES,
    PLAN_IGN_VECTOR,
    XYZ_BASEMAPS,
    XYZ_FILE,
    BasemapError,
    is_basemap_layer,
    load_basemap,
    load_xyz_basemaps,
    vector_tiles_uri,
    wmts_uri,
    xyz_uri,
)
from carto_france_outremer.core.layout_builder import LayoutBuilder, LayoutOptions

start_app()


def make_natural_earth_zip(folder: Path) -> Path:
    """A tiny stand-in for ne_10m_admin_0_countries.zip: France and a neighbour."""
    layer = QgsVectorLayer(
        "Polygon?crs=EPSG:4326&field=SOVEREIGNT:string", "countries", "memory"
    )
    features = []
    for name, wkt in (
        ("France", "POLYGON((-5 42, 8 42, 8 51, -5 51, -5 42))"),
        ("Spain", "POLYGON((-9 36, 3 36, 3 43, -9 43, -9 36))"),
    ):
        feature = QgsFeature(layer.fields())
        feature.setAttribute("SOVEREIGNT", name)
        feature.setGeometry(QgsGeometry.fromWkt(wkt))
        features.append(feature)
    layer.dataProvider().addFeatures(features)

    shp_dir = folder / "shp"
    shp_dir.mkdir()
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "ESRI Shapefile"
    QgsVectorFileWriter.writeAsVectorFormatV3(
        layer,
        str(shp_dir / "ne_10m_admin_0_countries.shp"),
        QgsCoordinateTransformContext(),
        options,
    )
    archive = folder / NATURAL_EARTH_FILE
    with zipfile.ZipFile(archive, "w") as zipped:
        for part in shp_dir.iterdir():
            zipped.write(part, part.name)
    return archive


class TestCatalogue(unittest.TestCase):
    def test_attributions_and_coverage(self):
        for basemap in CATALOGUE.values():
            # the prefix (Basemap: / Fond de carte :) is added in the layout
            self.assertTrue(basemap.attribution)
            self.assertFalse(basemap.attribution.startswith("Fond de carte"))
        self.assertTrue(CATALOGUE[NATURAL_EARTH].covers("polynesie_francaise"))
        ign = CATALOGUE[PLAN_IGN_VECTOR]
        self.assertTrue(ign.covers("guyane"))
        for territory in (
            "nouvelle_caledonie",
            "polynesie_francaise",
            "wallis_et_futuna",
        ):
            self.assertFalse(ign.covers(territory))

    def test_uris(self):
        uri = wmts_uri("GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", "image/png")
        self.assertIn("layers=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", uri)
        self.assertIn("tileMatrixSet=PM", uri)
        self.assertIn("url=https://data.geopf.fr/wmts?SERVICE%3DWMTS", uri)
        self.assertIn("styleUrl=https://data.geopf.fr/", vector_tiles_uri())


class TestNaturalEarth(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name)
        make_natural_earth_zip(self.cache)
        self.project = QgsProject()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_load_and_reuse(self):
        """The layer is added once, tagged, in its group, with the style's sea."""
        result = load_basemap(self.project, NATURAL_EARTH, "blue", self.cache)
        layer = result.layers[0]
        self.assertTrue(layer.isValid())
        self.assertEqual(layer.featureCount(), 2)
        self.assertTrue(is_basemap_layer(layer))
        self.assertEqual(result.background_color, NATURAL_EARTH_STYLES["blue"].sea)
        group = self.project.layerTreeRoot().findGroup(BASEMAP_GROUP_NAME)
        self.assertIsNotNone(group.findLayer(layer.id()))

        again = load_basemap(self.project, NATURAL_EARTH, "dark", self.cache)
        self.assertIs(again.layers[0], layer)
        self.assertEqual(len(self.project.mapLayers()), 1)

    def test_errors(self):
        with self.assertRaises(BasemapError):
            load_basemap(self.project, "atlantide", cache_dir=self.cache)
        with self.assertRaises(BasemapError):
            load_basemap(self.project, NATURAL_EARTH, "pink", self.cache)

    def test_layout_with_basemap(self):
        """Sea colour on every map, attribution in the sources, not in the legend."""
        data = QgsVectorLayer("Point?crs=EPSG:4326", "data", "memory")
        self.project.addMapLayer(data)
        builder = LayoutBuilder(self.project, basemap_cache_dir=self.cache)
        result = builder.build(
            LayoutOptions(basemap=NATURAL_EARTH, basemap_style="dark"),
            add_to_project=False,
        )
        layout = result.layout
        sea = NATURAL_EARTH_STYLES["dark"].sea.lower()
        maps = [i for i in layout.items() if isinstance(i, QgsLayoutItemMap)]
        self.assertEqual(len(maps), 6)
        for layout_map in maps:
            self.assertTrue(layout_map.hasBackground())
            self.assertEqual(layout_map.backgroundColor().name(), sea)

        sources = [
            item
            for item in layout.items()
            if isinstance(item, QgsLayoutItemLabel) and "Natural Earth" in item.text()
        ]
        self.assertEqual(len(sources), 1)

        legend = [i for i in layout.items() if isinstance(i, QgsLayoutItemLegend)][0]
        layers = [n.layer() for n in legend.model().rootGroup().findLayers()]
        self.assertEqual(layers, [data])


class TestXyzBasemaps(unittest.TestCase):
    """XYZ tiles of resources/data/fonds_xyz.json."""

    def setUp(self) -> None:
        self.project = QgsProject()

    def test_catalogue(self):
        self.assertIn("openstreetmap", XYZ_BASEMAPS)
        self.assertIn("esri_satellite", XYZ_BASEMAPS)
        for basemap in XYZ_BASEMAPS.values():
            with self.subTest(basemap.id):
                self.assertIs(CATALOGUE[basemap.id], basemap)
                self.assertTrue(basemap.url.startswith("https://"))
                self.assertTrue(basemap.covers("wallis_et_futuna"))
                self.assertTrue(basemap.raster_tiles)
                self.assertTrue(basemap.attribution)
                uri = xyz_uri(basemap)
                self.assertTrue(uri.startswith("type=xyz&url=https://"))
                self.assertIn("{z}", uri)
        # nothing from Google, Bing or the retired services
        urls = " ".join(b.url for b in XYZ_BASEMAPS.values())
        for name in ("google", "virtualearth", "stamen", "wmflabs", "APPID"):
            self.assertNotIn(name, urls)

    def test_invalid_file(self):
        data = json.loads(XYZ_FILE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "xyz.json"
            for change in (
                {"url": "http://example.org/{z}/{x}/{y}.png"},
                {"family": "google"},
            ):
                with self.subTest(change=change):
                    broken = dict(data)
                    broken["basemaps"] = [{**data["basemaps"][0], **change}]
                    path.write_text(json.dumps(broken), encoding="utf-8")
                    with self.assertRaises(BasemapError):
                        load_xyz_basemaps(path)

    def test_load(self):
        """An XYZ basemap is a raster layer of the basemap group, reused."""
        result = load_basemap(self.project, "opentopomap")
        layer = result.layers[0]
        self.assertTrue(layer.isValid())
        self.assertEqual(layer.providerType(), "wms")
        self.assertIn("type=xyz", layer.source())
        self.assertTrue(is_basemap_layer(layer))
        again = load_basemap(self.project, "opentopomap")
        self.assertIs(again.layers[0], layer)

    def test_attribution_in_map_language(self):
        """The attribution goes under the sources, in the language of the map."""
        builder = LayoutBuilder(self.project)
        for language, prefix in (("en", "Basemap: "), ("fr", "Fond de carte : ")):
            with self.subTest(language=language):
                result = builder.build(
                    LayoutOptions(basemap="esri_ocean", language=language),
                    add_to_project=False,
                )
                texts = [
                    item.text()
                    for item in result.layout.items()
                    if isinstance(item, QgsLayoutItemLabel)
                ]
                expected = prefix + XYZ_BASEMAPS["esri_ocean"].attribution
                if language == "fr" and "Fond" not in " ".join(texts):
                    self.skipTest("French .qm not compiled (lrelease)")
                self.assertTrue(any(expected in text for text in texts), texts)


if __name__ == "__main__":
    unittest.main()
