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
from unittest import mock

# PyQGIS
from qgis.core import (
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsGeometry,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsMapThemeCollection,
    QgsProject,
    QgsRasterLayer,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core import basemaps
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
    download_natural_earth,
    is_basemap_layer,
    load_basemap,
    load_xyz_basemaps,
    show_basemap,
    shown_basemaps,
    vector_tiles_uri,
    wmts_uri,
    xyz_uri,
)
from carto_france_outremer.core.composition import Arrangement
from carto_france_outremer.core.layout_builder import (
    LayoutBuilder,
    LayoutBuildError,
    LayoutOptions,
    SeaOverflowError,
)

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
        self.assertIn("tileMatrixSet=PM_0_19&", uri)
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

    def test_damaged_cache_is_downloaded_again(self):
        """A damaged file is replaced; a damaged download is not kept."""
        target = self.cache / NATURAL_EARTH_FILE
        good = target.read_bytes()

        class Reply:
            def __init__(self, content):
                self._content = content

            def content(self):
                return self._content

            def error(self):
                return basemaps.QNetworkReply.NetworkError.NoError

        with mock.patch.object(basemaps, "QgsNetworkAccessManager") as manager:
            get = manager.instance.return_value.blockingGet
            get.return_value = Reply(good)
            for damaged in (b"<html>proxy</html>", good[: len(good) // 2], b""):
                with self.subTest(size=len(damaged)):
                    target.write_bytes(damaged)
                    get.reset_mock()
                    self.assertEqual(download_natural_earth(self.cache), target)
                    get.assert_called_once()
                    self.assertEqual(target.read_bytes(), good)

            target.unlink()
            get.return_value = Reply(b"<html>proxy</html>")
            with self.assertRaises(BasemapError):
                download_natural_earth(self.cache)
            self.assertEqual([p.name for p in self.cache.glob("*.*")], [])

            # a cache folder that cannot be written: a clear error too
            blocked = self.cache / "file"
            blocked.touch()
            get.return_value = Reply(good)
            with self.assertRaises(BasemapError):
                download_natural_earth(blocked)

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


class TestShownBasemap(unittest.TestCase):
    """What the maps show is what was chosen, and what the sources mention."""

    def setUp(self) -> None:
        self.project = QgsProject()
        self.data = QgsVectorLayer("Point?crs=EPSG:4326", "data", "memory")
        self.project.addMapLayer(self.data)
        self.builder = LayoutBuilder(self.project)

    def shown(self, theme=None) -> list[str]:
        return [layer.name() for layer in shown_basemaps(self.project, theme)]

    def build(self, add=False, **options):
        options.setdefault("language", "en")
        options.setdefault("territories", ["guyane"])
        return self.builder.build(LayoutOptions(**options), add_to_project=add)

    @staticmethod
    def sources(result) -> str:
        texts = [
            item.text()
            for item in result.layout.items()
            if isinstance(item, QgsLayoutItemLabel) and item.text().startswith("Source")
        ]
        return texts[0]

    def test_one_basemap_at_a_time(self):
        """A new basemap replaces the one shown; None hides them all."""
        self.assertIn(
            "OpenStreetMap", self.sources(self.build(basemap="openstreetmap"))
        )
        self.assertEqual(self.shown(), ["OpenStreetMap"])

        sources = self.sources(self.build(basemap="carto_positron"))
        self.assertEqual(self.shown(), ["CARTO Positron"])
        self.assertIn("CARTO Positron", sources)

        self.assertNotIn("Basemap", self.sources(self.build(basemap=None)))
        self.assertEqual(self.shown(), [])
        # hidden, not removed; the layers of the user are left alone
        self.assertEqual(len(self.project.mapLayers()), 3)
        self.assertTrue(
            self.project.layerTreeRoot().findLayer(self.data.id()).isVisible()
        )

    def test_hidden_basemap_is_shown_again(self):
        """Unticked, alone or with its group, or absent from the layer tree."""
        root = self.project.layerTreeRoot()
        load_basemap(self.project, "openstreetmap")
        load_basemap(self.project, "carto_positron")
        self.assertEqual(self.shown(), ["CARTO Positron"])
        root.findGroup(BASEMAP_GROUP_NAME).setItemVisibilityChecked(False)
        self.assertEqual(self.shown(), [])
        load_basemap(self.project, "openstreetmap")
        self.assertEqual(self.shown(), ["OpenStreetMap"])

        basemap = XYZ_BASEMAPS["opentopomap"]
        layer = QgsRasterLayer(xyz_uri(basemap), basemap.name, "wms")
        layer.setCustomProperty(basemaps.BASEMAP_PROPERTY, basemap.id)
        self.project.addMapLayer(layer, False)
        show_basemap(self.project, layer)
        self.assertEqual(self.shown(), ["OpenTopoMap"])

    def test_overlay(self):
        """An overlay goes over the basemap already shown, and both are mentioned."""
        self.build(basemap="openstreetmap")
        result = self.build(basemap="esri_boundaries_places")
        self.assertEqual(self.shown(), ["OpenStreetMap", "Esri Boundaries Places"])
        sources = self.sources(result)
        self.assertIn(XYZ_BASEMAPS["openstreetmap"].attribution, sources)
        self.assertIn(XYZ_BASEMAPS["esri_boundaries_places"].attribution, sources)
        # another overlay replaces the first one, another basemap replaces both
        self.build(basemap="esri_transportation")
        self.assertEqual(self.shown(), ["OpenStreetMap", "Esri Transportation"])
        self.build(basemap="carto_positron")
        self.assertEqual(self.shown(), ["CARTO Positron"])

    def test_map_theme(self):
        """The maps follow a copy of the theme with the basemap in it."""
        themes = self.project.mapThemeCollection()
        record = QgsMapThemeCollection.MapThemeRecord()
        record.addLayerRecord(QgsMapThemeCollection.MapThemeLayerRecord(self.data))
        themes.insert("data only", record)

        result = self.build(basemap="openstreetmap", map_theme="data only")
        name = "data only + OpenStreetMap"
        for item in result.layout.items():
            if isinstance(item, QgsLayoutItemMap):
                self.assertEqual(item.followVisibilityPresetName(), name)
        self.assertEqual(self.shown(name), ["OpenStreetMap"])
        self.assertIn(self.data, themes.mapThemeVisibleLayers(name))
        self.assertTrue(any(name in message for message in result.messages))
        # the theme of the user and the visible layers of the project are left alone
        self.assertEqual(self.shown("data only"), [])
        self.assertEqual(self.shown(), [])

        # that copy already shows the basemap: used as it is
        again = self.build(basemap="openstreetmap", map_theme=name)
        self.assertEqual(again.messages, [])
        self.assertEqual(len(themes.mapThemes()), 2)
        # no basemap chosen: the theme decides, its basemap is mentioned
        self.assertIn("OpenStreetMap", self.sources(self.build(map_theme=name)))

        with self.assertRaises(LayoutBuildError):
            self.build(map_theme="missing")

    def test_other_layouts_are_reported(self):
        """Layouts that follow the project change too: the user is told."""
        self.assertEqual(
            self.build(add=True, name="A", basemap="openstreetmap").messages, []
        )
        messages = self.build(add=True, name="B", basemap="carto_positron").messages
        self.assertTrue(any("A" in m and "lock" in m for m in messages), messages)

        self.project.layoutManager().clear()
        self.build(add=True, name="C", basemap="carto_positron", lock_layers=True)
        self.assertEqual(self.build(basemap="openstreetmap").messages, [])

    def test_failure_leaves_the_project_untouched(self):
        """Insets that do not fit in the sea: no basemap added for nothing."""
        with self.assertRaises(SeaOverflowError):
            self.build(
                territories=["guyane", "polynesie_francaise", "nouvelle_caledonie"],
                arrangement=Arrangement.SEA,
                page_format="square",
                basemap="openstreetmap",
            )
        self.assertEqual(len(self.project.mapLayers()), 1)

    def test_ign_tile_matrix_set(self):
        """The first tile matrix set known by the service is used."""
        for known in ("PM_0_19", "PM"):

            class Layer:
                def __init__(self, uri, *_, known=known):
                    self.uri, self.known = uri, known

                def isValid(self):  # noqa: N802
                    return f"tileMatrixSet={self.known}&" in self.uri

            with (
                self.subTest(known=known),
                mock.patch.object(basemaps, "QgsRasterLayer", Layer),
            ):
                layer = basemaps._wmts_layer("LAYER", "image/png", "title")
                self.assertTrue(layer.isValid())


if __name__ == "__main__":
    unittest.main()
