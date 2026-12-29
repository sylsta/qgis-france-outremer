#! python3  # noqa E265

"""Tests of the layout builder, inside QGIS.

.. code-block:: bash

    python -m pytest tests/qgis/test_layout_builder.py
"""

# standard
import math
import tempfile
from pathlib import Path

# PyQGIS
from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsLayoutExporter,
    QgsLayoutItem,
    QgsLayoutItemGroup,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPage,
    QgsLayoutItemPolygon,
    QgsLayoutItemPolyline,
    QgsLayoutItemScaleBar,
    QgsLegendStyle,
    QgsMapThemeCollection,
    QgsPointXY,
    QgsPrintLayout,
    QgsProject,
    QgsReadWriteContext,
    QgsRectangle,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsSymbol,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QRectF, QSize
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtXml import QDomDocument
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.composition import (
    Arrangement,
    Orientation,
    ScaleMode,
    page_size,
)
from carto_france_outremer.core.layout_builder import (
    CORSICA_IN_PLACE,
    CORSICA_INSET,
    CORSICA_MOVED,
    DROM_IDS,
    LayoutBuilder,
    LayoutBuildError,
    LayoutOptions,
    SeaOverflowError,
)
from carto_france_outremer.core.territories import load_territories

start_app()

EXPECTED_CRS = {
    "France hexagonale": "EPSG:2154",
    "Guadeloupe": "EPSG:5490",
    "Martinique": "EPSG:5490",
    "Guyane": "EPSG:2972",
    "La Réunion": "EPSG:2975",
    "Mayotte": "EPSG:4471",
}


def render(layout: QgsPrintLayout) -> None:
    """Draw the first page, as when the layout is shown or exported."""
    QgsLayoutExporter(layout).renderPageToImage(0, QSize(600, 425))


def items_of(layout: QgsPrintLayout, item_class) -> list:
    return [item for item in layout.items() if isinstance(item, item_class)]


class TestLayoutBuilder(unittest.TestCase):
    """Build layouts in a fresh project."""

    def setUp(self) -> None:
        self.project = QgsProject()
        self.points = QgsVectorLayer("Point?crs=EPSG:4326", "points", "memory")
        self.lines = QgsVectorLayer("LineString?crs=EPSG:4326", "lines", "memory")
        self.project.addMapLayers([self.points, self.lines])
        self.builder = LayoutBuilder(self.project)

    def maps(self, layout) -> dict[str, QgsLayoutItemMap]:
        return {m.id(): m for m in items_of(layout, QgsLayoutItemMap)}

    def test_default_layout(self):
        """Hexagonal France + 5 DROM, each in its local CRS, at a common scale."""
        result = self.builder.build(LayoutOptions())
        layout = result.layout
        maps = self.maps(layout)
        self.assertEqual(
            {name: m.crs().authid() for name, m in maps.items()}, EXPECTED_CRS
        )
        # common scale shared by every map, as a layout variable
        scale = result.composition.common_scale
        self.assertIsNotNone(scale)
        for layout_map in maps.values():
            self.assertAlmostEqual(layout_map.scale(), scale, delta=scale * 1e-6)
        # a single scale bar, in km, without the x1000 label multiplier
        scalebars = items_of(layout, QgsLayoutItemScaleBar)
        self.assertEqual(len(scalebars), 1)
        self.assertEqual(scalebars[0].linkedMap().id(), "France hexagonale")
        self.assertEqual(scalebars[0].mapUnitsPerScaleBarUnit(), 1)
        # every map has a border, the main one included
        for name, layout_map in maps.items():
            self.assertTrue(layout_map.frameEnabled(), name)
        # registered in the project
        self.assertIs(self.project.layoutManager().layoutByName(layout.name()), layout)
        # tiny islands are reported to the user
        self.assertTrue(any("Mayotte" in message for message in result.messages))

    def test_extents_contain_territories(self):
        """Each map shows its territory: the frame extent contains its centre."""
        result = self.builder.build(
            LayoutOptions(scale_mode=ScaleMode.INDEPENDENT), add_to_project=False
        )
        maps = self.maps(result.layout)
        # Pointe-à-Pitre (Guadeloupe) in EPSG:5490 is about (657 000, 1 796 000)
        guadeloupe = maps["Guadeloupe"].extent()
        self.assertTrue(guadeloupe.contains(QgsPointXY(657000, 1796000)))
        # Paris in Lambert-93
        metropole = maps["France hexagonale"].extent()
        self.assertTrue(metropole.contains(QgsPointXY(652469, 6862035)))

    def test_independent_mode(self):
        """One scale bar per map, no common scale."""
        result = self.builder.build(
            LayoutOptions(scale_mode=ScaleMode.INDEPENDENT), add_to_project=False
        )
        self.assertIsNone(result.composition.common_scale)
        scalebars = items_of(result.layout, QgsLayoutItemScaleBar)
        self.assertEqual(len(scalebars), 6)
        # round lengths only (1, 2 or 5 x 10^n), inside their map frame
        maps = {m.id(): m for m in items_of(result.layout, QgsLayoutItemMap)}
        for scalebar in scalebars:
            value = scalebar.unitsPerSegment()
            mantissa = value / 10 ** math.floor(math.log10(value))
            self.assertEqual(scalebar.boxContentSpace(), 0.5)
            # the box is as small as its content (it used to keep a default height)
            self.assertLess(scalebar.sizeWithUnits().height(), 10)
            self.assertEqual(scalebar.labelBarSpace(), 1.0)
            self.assertIn(round(mantissa, 6), (1.0, 2.0, 5.0), scalebar.id())
            frame = scalebar.linkedMap().sceneBoundingRect()
            self.assertTrue(frame.contains(scalebar.sceneBoundingRect()), scalebar.id())
        self.assertEqual(len(maps), 6)

    def test_mixed_mode_with_com_and_views(self):
        """Mixed mode: COM framed on their own, Polynesia framed on Tahiti."""
        options = LayoutOptions(
            territories=[
                "guadeloupe",
                "martinique",
                "guyane",
                "reunion",
                "mayotte",
                "nouvelle_caledonie",
                "polynesie_francaise",
            ],
            views={"polynesie_francaise": "tahiti"},
            scale_mode=ScaleMode.MIXED,
            arrangement=Arrangement.BOTTOM_BAND,
            corsica=CORSICA_INSET,
        )
        result = self.builder.build(options, add_to_project=False)
        maps = self.maps(result.layout)
        self.assertEqual(maps["Nouvelle-Calédonie"].crs().authid(), "EPSG:3163")
        self.assertIn("Polynésie française (Tahiti, Moorea)", maps)
        self.assertIn("Corse", maps)
        # main map + 2 COM have their own scale bar
        self.assertEqual(len(items_of(result.layout, QgsLayoutItemScaleBar)), 3)

    def test_corsica_moved(self):
        """Corsica moved west, no frame, same scale, the real one out of the map."""
        for scale_mode in (ScaleMode.COMMON, ScaleMode.INDEPENDENT):
            with self.subTest(scale_mode):
                result = self.builder.build(
                    LayoutOptions(corsica=CORSICA_MOVED, scale_mode=scale_mode),
                    add_to_project=False,
                )
                layout = result.layout
                maps = self.maps(layout)
                main, corsica = maps["France hexagonale"], maps["Corse"]
                self.assertEqual(corsica.crs().authid(), "EPSG:2154")
                self.assertAlmostEqual(
                    corsica.scale(), main.scale(), delta=main.scale() * 1e-6
                )
                self.assertFalse(corsica.frameEnabled())
                self.assertFalse(corsica.hasBackground())
                # the main map stops before the real Corsica (Calvi ~ 1 172 000)
                self.assertLess(main.extent().xMaximum(), 1_140_000)
                # Corsica is drawn inside the main frame
                self.assertTrue(
                    main.sceneBoundingRect().contains(corsica.sceneBoundingRect())
                )
                # with a separation line, and no scale bar of its own
                lines = items_of(layout, QgsLayoutItemPolyline)
                self.assertEqual(len(lines), 1)
                scalebars = items_of(layout, QgsLayoutItemScaleBar)
                self.assertNotIn("Corse", [s.linkedMap().id() for s in scalebars])
                # the main scale bar does not overlap Corsica
                for scalebar in scalebars:
                    self.assertFalse(
                        scalebar.sceneBoundingRect().intersects(
                            corsica.sceneBoundingRect()
                        )
                    )

    def _page_rect(self, layout):
        return layout.pageCollection().page(0).sceneBoundingRect()

    def test_legend_inside_page(self):
        """Regression: the legend was measured too small and overflowed the page."""
        for options in (
            LayoutOptions(),
            LayoutOptions(corsica=CORSICA_MOVED, scale_mode=ScaleMode.INDEPENDENT),
        ):
            layout = self.builder.build(options, add_to_project=False).layout
            legend = items_of(layout, QgsLayoutItemLegend)[0]
            render(layout)  # QGIS sizes the legend when it draws it
            self.assertTrue(
                self._page_rect(layout).contains(legend.sceneBoundingRect()),
                (self._page_rect(layout), legend.sceneBoundingRect()),
            )

    def test_main_frame_fitted_to_metropole(self):
        """The main frame hugs hexagonal France: no empty band beside it."""
        result = self.builder.build(LayoutOptions(), add_to_project=False)
        main = self.maps(result.layout)["France hexagonale"]
        area = result.composition.main
        # size of the item itself, without its border stroke
        frame = main.sizeWithUnits()
        self.assertLessEqual(frame.width(), area.width + 1e-3)
        self.assertLessEqual(frame.height(), area.height + 1e-3)
        # at the common scale, the frame is the main extent
        self.assertAlmostEqual(
            main.extent().width() / frame.width(),
            result.composition.common_scale / 1000,
            delta=1,
        )

    def test_main_frame_border_is_drawn(self):
        """The border of the main map shows on the rendered page."""
        for corsica in (CORSICA_IN_PLACE, CORSICA_MOVED):
            with self.subTest(corsica):
                layout = self.builder.build(
                    LayoutOptions(corsica=corsica), add_to_project=False
                ).layout
                main = self.maps(layout)["France hexagonale"]
                dpi = 254  # 10 pixels per mm
                image = QgsLayoutExporter(layout).renderPageToImage(0, QSize(), dpi)
                position = main.positionWithUnits()
                size = main.sizeWithUnits()
                middle_y = int((position.y() + size.height() / 2) * 10)
                for x_mm in (position.x(), position.x() + size.width()):
                    darkest = min(
                        QColor(image.pixel(int(x_mm * 10) + dx, middle_y)).lightness()
                        for dx in range(-2, 3)
                    )
                    self.assertLess(darkest, 200, (corsica, x_mm))

    def test_gap_between_main_map_and_insets(self):
        """Same gap between the main map and the insets as between two insets,
        and the whole group centred on the page."""
        for scale_mode in (ScaleMode.COMMON, ScaleMode.INDEPENDENT):
            with self.subTest(scale_mode):
                result = self.builder.build(
                    LayoutOptions(scale_mode=scale_mode), add_to_project=False
                )
                composition = result.composition
                insets = list(composition.insets.values())
                main = composition.main
                self.assertAlmostEqual(
                    main.x - max(r.right for r in insets), 3.0, places=3
                )
                left = min(r.x for r in insets)
                # centred between the 8 mm page margins
                self.assertAlmostEqual(left - 8.0, 297 - 8.0 - main.right, places=3)
                # title and sources aligned on the left edge of the maps
                self.assertAlmostEqual(composition.title.x, left, places=3)
                self.assertAlmostEqual(composition.footer.x, left, places=3)
                labels = {
                    item.id(): item.positionWithUnits().x()
                    for item in items_of(result.layout, QgsLayoutItemLabel)
                }
                self.assertAlmostEqual(labels["Title"], left, places=3)
                self.assertAlmostEqual(labels["Sources"], left, places=3)
                frame = self.maps(result.layout)["France hexagonale"]
                self.assertAlmostEqual(frame.positionWithUnits().x(), main.x, 3)

    def test_author(self):
        """The author goes bottom right, beside the sources; empty: no label."""
        for page_format, fit in (("A4", False), ("A3", True)):
            with self.subTest(page_format=page_format, fit=fit):
                result = self.builder.build(
                    LayoutOptions(
                        author="Auteur : S. Théry, UMR ART-Dev",
                        page_format=page_format,
                        fit_page_to_content=fit,
                    ),
                    add_to_project=False,
                )
                render(result.layout)
                labels = {
                    item.id(): item
                    for item in items_of(result.layout, QgsLayoutItemLabel)
                }
                author, sources = labels["Author"], labels["Sources"]
                self.assertEqual(author.text(), "Auteur : S. Théry, UMR ART-Dev")
                author_box = author.sceneBoundingRect()
                sources_box = sources.sceneBoundingRect()
                self.assertFalse(author_box.intersects(sources_box))
                self.assertGreater(author_box.left(), sources_box.left())
                self.assertAlmostEqual(author_box.top(), sources_box.top(), delta=0.5)
                if not fit:
                    footer = result.composition.footer
                    self.assertAlmostEqual(author_box.right(), footer.right, delta=0.5)
                page = result.layout.pageCollection().page(0).sceneBoundingRect()
                self.assertTrue(page.contains(author_box))

        result = self.builder.build(LayoutOptions(author="  "), add_to_project=False)
        ids = [item.id() for item in items_of(result.layout, QgsLayoutItemLabel)]
        self.assertNotIn("Author", ids)

    def test_html_labels(self):
        """Title, sources and author read as HTML; map names stay plain text."""
        for html in (False, True):
            with self.subTest(html=html):
                result = self.builder.build(
                    LayoutOptions(
                        title="<b>Ma</b> <i>carte</i>",
                        author="<span style='color:#a00'>S. Théry</span>",
                        html_labels=html,
                        basemap="esri_ocean",
                        fit_page_to_content=html,
                    ),
                    add_to_project=False,
                )
                render(result.layout)
                labels = {
                    item.id(): item
                    for item in items_of(result.layout, QgsLayoutItemLabel)
                }
                for label_id in ("Title", "Sources", "Author"):
                    allowed = labels[label_id].textFormat().allowHtmlFormatting()
                    self.assertEqual(allowed, html, label_id)
                self.assertFalse(
                    labels["Title France hexagonale"].textFormat().allowHtmlFormatting()
                )
                sources = labels["Sources"].text()
                self.assertIn("<br>" if html else "\n", sources)
                self.assertIn("Esri", sources)
                page = result.layout.pageCollection().page(0).sceneBoundingRect()
                for label in labels.values():
                    self.assertTrue(page.contains(label.sceneBoundingRect()))

    def test_lock_layers_and_styles(self):
        """Maps keep the visible layers (and styles); a map theme wins."""
        visible = QgsVectorLayer("Point?crs=EPSG:4326", "visible", "memory")
        hidden = QgsVectorLayer("Point?crs=EPSG:4326", "hidden", "memory")
        self.project.addMapLayers([visible, hidden])
        self.project.layerTreeRoot().findLayer(hidden.id()).setItemVisibilityChecked(
            False
        )
        for lock_layers, lock_styles in ((False, True), (True, False), (True, True)):
            with self.subTest(lock_layers=lock_layers, lock_styles=lock_styles):
                layout = self.builder.build(
                    LayoutOptions(
                        corsica=CORSICA_MOVED,
                        lock_layers=lock_layers,
                        lock_styles=lock_styles,
                    ),
                    add_to_project=False,
                ).layout
                for layout_map in items_of(layout, QgsLayoutItemMap):
                    self.assertEqual(layout_map.keepLayerSet(), lock_layers)
                    styles = lock_layers and lock_styles
                    self.assertEqual(layout_map.keepLayerStyles(), styles)
                    if lock_layers:
                        # every visible layer of the project, in drawing order
                        expected = [
                            layer
                            for layer in self.project.layerTreeRoot().layerOrder()
                            if layer is not hidden
                        ]
                        self.assertIn(visible, expected)
                        self.assertEqual(layout_map.layers(), expected)
                    if styles:
                        self.assertIn(visible.id(), layout_map.layerStyleOverrides())

        self.project.mapThemeCollection().insert(
            "theme", QgsMapThemeCollection.MapThemeRecord()
        )
        layout = self.builder.build(
            LayoutOptions(map_theme="theme", lock_layers=True, lock_styles=True),
            add_to_project=False,
        ).layout
        for layout_map in items_of(layout, QgsLayoutItemMap):
            self.assertFalse(layout_map.keepLayerSet())
            self.assertTrue(layout_map.followVisibilityPreset())

    def test_metropole_framing(self):
        """The main map frames France tightly: its exact extent plus the margin."""
        for corsica, extent in (
            (CORSICA_IN_PLACE, (99000, 6046000, 1243000, 7111000)),
            (CORSICA_INSET, (99000, 6137000, 1083000, 7111000)),
        ):
            with self.subTest(corsica=corsica):
                result = self.builder.build(
                    LayoutOptions(
                        corsica=corsica,
                        scale_mode=ScaleMode.INDEPENDENT,
                        extent_margin=0.05,
                    ),
                    add_to_project=False,
                )
                main = self.maps(result.layout)["France hexagonale"].extent()
                width = extent[2] - extent[0]
                height = extent[3] - extent[1]
                # the frame hugs the extent: no more than the 5 % margin each side
                self.assertLessEqual(main.xMinimum(), extent[0])
                self.assertGreaterEqual(main.xMaximum(), extent[2])
                self.assertLessEqual(main.yMinimum(), extent[1])
                self.assertGreaterEqual(main.yMaximum(), extent[3])
                self.assertLessEqual(main.width(), width * 1.1 + 1000)
                self.assertLessEqual(main.height(), height * 1.1 + 1000)

    def test_moved_corsica_east_margin(self):
        """Corsica moved: an east margin like the others, the real Corsica out."""
        layout = self.builder.build(
            LayoutOptions(corsica=CORSICA_MOVED, scale_mode=ScaleMode.INDEPENDENT),
            add_to_project=False,
        ).layout
        maps = self.maps(layout)
        main, corsica = maps["France hexagonale"], maps["Corse"]
        width = 1083000 - 99000
        east_margin = main.extent().xMaximum() - 1083000
        self.assertGreaterEqual(east_margin, 0.04 * width)
        self.assertLess(main.extent().xMaximum(), 1_146_000)  # Corsica: 1 156 000
        # the moved Corsica stays west of the margin
        margin_mm = east_margin / main.scale() * 1000
        frame = main.sceneBoundingRect()
        self.assertLessEqual(
            corsica.sceneBoundingRect().right(), frame.right() - 0.8 * margin_mm
        )

    def test_corsica_shown_once(self):
        """Corsica in an inset or moved: the real one stays out of the main map."""
        for corsica in (CORSICA_INSET, CORSICA_MOVED):
            for arrangement in Arrangement:
                for page_format in ("A4", "16:9", "square"):
                    with self.subTest(
                        corsica=corsica, arrangement=arrangement, page=page_format
                    ):
                        result = self.builder.build(
                            LayoutOptions(
                                corsica=corsica,
                                arrangement=arrangement,
                                page_format=page_format,
                                sea_overflow=True,
                            ),
                            add_to_project=False,
                        )
                        main = self.maps(result.layout)["France hexagonale"]
                        # west coast of Corsica: 1 156 000
                        self.assertLess(main.extent().xMaximum(), 1_150_000)
                        self.assertGreater(main.extent().xMaximum(), 1_083_000)

    def test_legend_clear_of_the_insets(self):
        """The legend is measured before it is placed: it covers no inset map."""
        layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=c:string", "PAT", "memory")
        self.project.addMapLayer(layer)
        for count in (3, 10):
            layer.setRenderer(
                QgsCategorizedSymbolRenderer(
                    "c",
                    [
                        QgsRendererCategory(
                            str(index),
                            QgsSymbol.defaultSymbol(layer.geometryType()),
                            f"Classe {index} de la carte",
                        )
                        for index in range(count)
                    ],
                )
            )
            for arrangement in Arrangement:
                for scale_mode in (ScaleMode.COMMON, ScaleMode.INDEPENDENT):
                    with self.subTest(
                        count=count, arrangement=arrangement, scale_mode=scale_mode
                    ):
                        result = self.builder.build(
                            LayoutOptions(
                                arrangement=arrangement, scale_mode=scale_mode
                            ),
                            add_to_project=False,
                        )
                        legend = items_of(result.layout, QgsLayoutItemLegend)[0]
                        width, height = self.builder._legend_size(legend)
                        render(result.layout)
                        size = legend.sizeWithUnits()
                        self.assertAlmostEqual(size.width(), width, delta=3)
                        self.assertAlmostEqual(size.height(), height, delta=1)
                        box = legend.sceneBoundingRect()
                        page = result.layout.pageCollection().page(0)
                        self.assertTrue(page.sceneBoundingRect().contains(box))
                        for rect in result.composition.cells.values():
                            common = box.intersected(
                                QRectF(rect.x, rect.y, rect.width, rect.height)
                            )
                            self.assertLess(min(common.width(), common.height()), 1)

    def test_names_of_small_insets(self):
        """The name of a small inset is above its frame: it hides no island."""
        territories = [*DROM_IDS, "saint_pierre_et_miquelon", "nouvelle_caledonie"]
        for arrangement in Arrangement:
            for scale_mode in ScaleMode:
                with self.subTest(arrangement=arrangement, scale_mode=scale_mode):
                    layout = self.builder.build(
                        LayoutOptions(
                            territories=territories,
                            arrangement=arrangement,
                            scale_mode=scale_mode,
                            sea_overflow=True,
                        ),
                        add_to_project=False,
                    ).layout
                    maps = {
                        name: item.sceneBoundingRect()
                        for name, item in self.maps(layout).items()
                    }
                    main = maps.pop("France hexagonale")
                    names = {
                        label.id().removeprefix("Title "): label.sceneBoundingRect()
                        for label in items_of(layout, QgsLayoutItemLabel)
                        if label.id().removeprefix("Title ") in maps
                    }
                    self.assertEqual(names.keys(), maps.keys())
                    for name, box in names.items():
                        for other, frame in maps.items():
                            common = box.intersected(frame)
                            hidden = common.width() * common.height()
                            share = hidden / (frame.width() * frame.height())
                            self.assertLess(share, 0.18 if other == name else 0.001)
                        if arrangement != Arrangement.SEA:
                            self.assertFalse(box.intersects(main), name)
                    if scale_mode == ScaleMode.COMMON:
                        mayotte = maps["Mayotte"]
                        self.assertLessEqual(names["Mayotte"].bottom(), mayotte.top())
                        # a small gap: the background of the name spares the border
                        gap = mayotte.top() - names["Mayotte"].bottom()
                        self.assertGreater(gap, 0.1)
                        self.assertLess(gap, 1)

    def test_white_around_names(self):
        """Same white left and right of a name, about as much under it as above."""
        scale = 20  # pixels per millimetre
        for text in (
            "Guadeloupe",
            "France hexagonale",
            "Saint-Pierre-\net-Miquelon",
        ):
            with self.subTest(text=text):
                blank = QgsPrintLayout(self.project)
                blank.initializeDefaults()
                label = self.builder._add_name(blank, text, 10, 10)
                box = label.sceneBoundingRect()
                image = QgsLayoutExporter(blank).renderPageToImage(0, dpi=scale * 25.4)
                dark = [
                    (x / scale, y / scale)
                    for y in range(int(9 * scale), int((box.bottom() + 2) * scale))
                    for x in range(int(9 * scale), int((box.right() + 2) * scale))
                    if image.pixelColor(x, y).lightness() < 128
                ]
                columns, rows = zip(*dark)
                above, below = min(rows) - box.top(), box.bottom() - max(rows)
                left, right = min(columns) - box.left(), box.right() - max(columns)
                self.assertGreater(above, 0.2)
                self.assertGreater(below, 0.2)
                self.assertLess(above, 1.0)
                self.assertLess(below, 0.8)
                self.assertAlmostEqual(left, right, delta=0.25)
                self.assertAlmostEqual(left, 1.1, delta=0.25)

    def test_space_under_the_title(self):
        """The same space between the title and the maps as between two maps."""
        scale = 10  # pixels per millimetre
        long_title = "Projets Alimentaires Territoriaux, " * 4
        for arrangement in Arrangement:
            for title in ("Projets (PAT)", "Titre", long_title):
                for fit in (False, True):
                    with self.subTest(arrangement=arrangement, title=title, fit=fit):
                        layout = self.builder.build(
                            LayoutOptions(
                                title=title,
                                arrangement=arrangement,
                                scale_mode=ScaleMode.COMMON,
                                fit_page_to_content=fit,
                                show_legend=False,
                            ),
                            add_to_project=False,
                        ).layout
                        labels = {
                            item.id(): item.sceneBoundingRect()
                            for item in items_of(layout, QgsLayoutItemLabel)
                        }
                        frames = [
                            item.sceneBoundingRect()
                            for item in self.maps(layout).values()
                        ]
                        # a name above its frame counts as a part of the map
                        boxes = [
                            box
                            for name, box in labels.items()
                            if name.startswith("Title ")
                        ]
                        top = min(box.top() for box in frames + boxes)
                        image = QgsLayoutExporter(layout).renderPageToImage(
                            0, dpi=scale * 25.4
                        )
                        left = int(labels["Title"].left() * scale)
                        rows = [
                            y / scale
                            for y in range(int((top - 0.5) * scale))
                            if any(
                                image.pixelColor(x, y).lightness() < 128
                                for x in range(left, image.width(), 2)
                            )
                        ]
                        self.assertAlmostEqual(top - max(rows), 3.0, delta=0.35)
                        if fit:
                            # and nothing between the maps and the sources
                            bottom = max(frame.bottom() for frame in frames)
                            self.assertAlmostEqual(
                                labels["Sources"].top(), bottom, delta=0.2
                            )

    def test_no_title(self):
        """Without a title, the maps start at the top margin."""
        composition = self.builder.build(
            LayoutOptions(title=""), add_to_project=False
        ).composition
        self.assertAlmostEqual(composition.main.y, 8.0, places=3)

    def test_long_sources_on_a_fitted_page(self):
        """Long sources stay wrapped: clear of the author, page not widened."""
        author = "Auteur : S. Théry, UMR ART-Dev"
        short = self.builder.build(
            LayoutOptions(author=author, fit_page_to_content=True), add_to_project=False
        )
        for html in (False, True):
            with self.subTest(html=html):
                result = self.builder.build(
                    LayoutOptions(
                        sources="Sources : " + "Insee, IGN, data.gouv.fr, " * 12,
                        author=author,
                        html_labels=html,
                        fit_page_to_content=True,
                    ),
                    add_to_project=False,
                )
                render(result.layout)
                labels = {
                    item.id(): item.sceneBoundingRect()
                    for item in items_of(result.layout, QgsLayoutItemLabel)
                }
                self.assertFalse(labels["Sources"].intersects(labels["Author"]))
                widths = [
                    r.layout.pageCollection().page(0).pageSize().width()
                    for r in (short, result)
                ]
                self.assertAlmostEqual(*widths, delta=1)
                page = result.layout.pageCollection().page(0).sceneBoundingRect()
                self.assertTrue(page.contains(labels["Sources"]))

    def test_separation_line_black(self):
        layout = self.builder.build(
            LayoutOptions(corsica=CORSICA_MOVED), add_to_project=False
        ).layout
        lines = items_of(layout, QgsLayoutItemPolyline)
        self.assertEqual(len(lines), 1)
        color = lines[0].symbol().color()
        self.assertEqual((color.red(), color.green(), color.blue()), (0, 0, 0))

    def test_empty_legend_title(self):
        """Legend ticked without a title: the title font is as small as possible."""
        layout = self.builder.build(
            LayoutOptions(legend_title=""), add_to_project=False
        ).layout
        legend = items_of(layout, QgsLayoutItemLegend)[0]
        components = getattr(Qgis, "LegendComponent", QgsLegendStyle.Style)
        title_format = legend.rstyle(components.Title).textFormat()
        self.assertEqual(title_format.size(), 1.0)

    def test_fit_page_to_content(self):
        """The page shrinks around its items, with an 8 mm margin."""
        for corsica in (CORSICA_IN_PLACE, CORSICA_MOVED):
            with self.subTest(corsica):
                layout = self.builder.build(
                    LayoutOptions(corsica=corsica, fit_page_to_content=True),
                    add_to_project=False,
                ).layout
                render(layout)  # QGIS sizes the legend when it draws it
                page = self._page_rect(layout)
                self.assertLess(page.width(), 297)
                for item in layout.items():
                    if not isinstance(item, QgsLayoutItem) or isinstance(
                        item, (QgsLayoutItemPage, QgsLayoutItemGroup)
                    ):
                        continue
                    rect = item.sceneBoundingRect()
                    self.assertTrue(
                        page.adjusted(7, 7, -7, -7).contains(rect),
                        (item.id(), page, rect),
                    )

    def test_inset_order(self):
        """Insets follow the chosen order, Corsica included."""
        for arrangement in (Arrangement.LEFT_COLUMN, Arrangement.BOTTOM_BAND):
            for corsica, territories, expected in (
                (
                    CORSICA_INSET,
                    ["mayotte", "corse", "guadeloupe"],
                    ["mayotte", "corse", "guadeloupe"],
                ),
                (
                    CORSICA_INSET,
                    ["mayotte", "guadeloupe"],
                    ["corse", "mayotte", "guadeloupe"],
                ),
                (
                    CORSICA_MOVED,
                    ["mayotte", "corse", "guadeloupe"],
                    ["mayotte", "guadeloupe"],
                ),
            ):
                with self.subTest(arrangement=arrangement, corsica=corsica):
                    result = self.builder.build(
                        LayoutOptions(
                            territories=territories,
                            corsica=corsica,
                            arrangement=arrangement,
                            scale_mode=ScaleMode.INDEPENDENT,
                        ),
                        add_to_project=False,
                    )
                    insets = result.composition.insets
                    self.assertEqual(list(insets), expected)
                    # reading order: each inset is below the previous one, or at the top
                    # of another sub-column (in a band: right of it, or in the next row)
                    column = arrangement == Arrangement.LEFT_COLUMN
                    top = min(rect.y for rect in insets.values())
                    for first, second in zip(expected, expected[1:]):
                        a, b = insets[first], insets[second]
                        if column:
                            later = b.y > a.y or abs(b.y - top) < 0.1
                        else:
                            later = b.x > a.x or b.y + b.height / 2 > a.y + a.height / 2
                        self.assertTrue(later, (first, second))

    def test_insets_in_the_sea(self):
        """Insets over the main map, in sea areas, clear of each other."""
        cases = (
            (CORSICA_IN_PLACE, ScaleMode.COMMON, "A4", Orientation.LANDSCAPE),
            (CORSICA_MOVED, ScaleMode.MIXED, "A4", Orientation.PORTRAIT),
            (CORSICA_INSET, ScaleMode.INDEPENDENT, "A3", Orientation.LANDSCAPE),
        )
        for corsica, scale_mode, page_format, orientation in cases:
            with self.subTest(corsica=corsica, scale_mode=scale_mode):
                result = self.builder.build(
                    LayoutOptions(
                        territories=[*DROM_IDS, "saint_pierre_et_miquelon"],
                        corsica=corsica,
                        scale_mode=scale_mode,
                        arrangement=Arrangement.SEA,
                        page_format=page_format,
                        orientation=orientation,
                    ),
                    add_to_project=False,
                )
                layout, composition = result.layout, result.composition
                maps = self.maps(layout)
                main = maps["France hexagonale"]
                frame = composition.main
                # the main map fills its frame, with the extent of the composition
                size = main.sizeWithUnits()
                self.assertAlmostEqual(size.width(), frame.width, places=3)
                self.assertAlmostEqual(size.height(), frame.height, places=3)
                extent = main.extent()
                x_min, y_min, x_max, y_max = composition.main_extent
                self.assertAlmostEqual(extent.xMinimum(), x_min, delta=10)
                self.assertAlmostEqual(extent.yMaximum(), y_max, delta=10)
                # insets inside the main frame, not overlapping, drawn above it
                rects = [composition.insets[i] for i in composition.insets]
                for rect in rects:
                    self.assertTrue(frame.contains(rect, 1e-3))
                for index, rect in enumerate(rects):
                    for other in rects[index + 1 :]:
                        self.assertFalse(rect.intersects(other))
                for map_id, inset in maps.items():
                    if map_id not in ("France hexagonale", "Corse"):
                        self.assertGreater(inset.zValue(), main.zValue(), map_id)
                # legend inside the page, above the maps
                render(layout)
                legend = items_of(layout, QgsLayoutItemLegend)[0]
                page = QRectF(0, 0, *page_size(page_format, orientation))
                self.assertTrue(page.contains(legend.sceneBoundingRect()))
                self.assertGreater(legend.zValue(), main.zValue())

    def test_main_name_and_scale_bar_top_right(self):
        """The name of the main map and its scale bar are in its top-right corner, one
        under the other, clear of France and of the insets."""
        rings = load_territories()["metropole"].outline
        france = [
            QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in ring]])
            for ring in rings
        ]
        for arrangement in Arrangement:
            for corsica in (CORSICA_IN_PLACE, CORSICA_MOVED, CORSICA_INSET):
                for page_format in ("A4", "square"):
                    with self.subTest(
                        arrangement=arrangement, corsica=corsica, page=page_format
                    ):
                        layout = self.builder.build(
                            LayoutOptions(
                                arrangement=arrangement,
                                corsica=corsica,
                                scale_mode=ScaleMode.INDEPENDENT,
                                page_format=page_format,
                            ),
                            add_to_project=False,
                        ).layout
                        self._check_main_corner(layout, france)

    def _check_main_corner(self, layout, france) -> None:
        maps = self.maps(layout)
        main_map = maps.pop("France hexagonale")
        main = main_map.sceneBoundingRect()
        name = next(
            label.sceneBoundingRect()
            for label in items_of(layout, QgsLayoutItemLabel)
            if label.text() == "France hexagonale"
        )
        scalebar = next(
            bar.sceneBoundingRect()
            for bar in items_of(layout, QgsLayoutItemScaleBar)
            if bar.linkedMap() == main_map
        )
        self.assertLess(name.bottom(), scalebar.top())
        extent = main_map.extent()
        scale = extent.width() / main.width()
        for box in (name, scalebar):
            self.assertTrue(main.contains(box))
            self.assertAlmostEqual(box.right(), main.right() - 0.5, delta=0.3)
            self.assertLess(box.bottom() - main.top(), 14)
            for inset_name, inset in maps.items():
                if inset_name != "Corse":  # the moved Corsica has no frame
                    self.assertFalse(
                        inset.sceneBoundingRect().intersects(box), inset_name
                    )
            ground = QgsGeometry.fromRect(
                QgsRectangle(
                    extent.xMinimum() + (box.left() - main.left()) * scale,
                    extent.yMaximum() - (box.bottom() - main.top()) * scale,
                    extent.xMinimum() + (box.right() - main.left()) * scale,
                    extent.yMaximum() - (box.top() - main.top()) * scale,
                )
            )
            self.assertFalse(any(ground.intersects(ring) for ring in france))

    def test_first_inset_in_the_corner_of_the_sea(self):
        """In the sea, the first row of insets starts in the top-left corner."""
        for page_format in ("A4", "square"):
            with self.subTest(page_format):
                layout = self.builder.build(
                    LayoutOptions(
                        arrangement=Arrangement.SEA,
                        scale_mode=ScaleMode.INDEPENDENT,
                        page_format=page_format,
                    ),
                    add_to_project=False,
                ).layout
                maps = {k: m.sceneBoundingRect() for k, m in self.maps(layout).items()}
                main = maps.pop("France hexagonale")
                corner = min(maps.values(), key=lambda r: r.left() + r.top())
                self.assertAlmostEqual(corner.left() - main.left(), 2, delta=0.3)
                self.assertAlmostEqual(corner.top() - main.top(), 2, delta=0.3)

    def test_moved_corsica_cut_along_the_coast(self):
        """The map of the moved Corsica shows the island only: its sea would not match
        that of the main map around it."""
        sea = QgsVectorLayer("Polygon?crs=EPSG:2154", "sea", "memory")
        feature = QgsFeature()
        feature.setGeometry(
            QgsGeometry.fromRect(QgsRectangle(1100000, 5900000, 1400000, 6400000))
        )
        sea.dataProvider().addFeature(feature)
        sea.setRenderer(
            QgsSingleSymbolRenderer(
                QgsFillSymbol.createSimple({"color": "#ff0000", "outline_style": "no"})
            )
        )
        self.project.addMapLayer(sea)
        for arrangement in (Arrangement.LEFT_COLUMN, Arrangement.SEA):
            with self.subTest(arrangement):
                layout = self.builder.build(
                    LayoutOptions(corsica=CORSICA_MOVED, arrangement=arrangement),
                    add_to_project=False,
                ).layout
                corsica = self.maps(layout)["Corse"]
                coast = corsica.itemClippingSettings().sourceItem()
                self.assertIsInstance(coast, QgsLayoutItemPolygon)
                self.assertIs(coast.parentGroup(), corsica.parentGroup())
                image = QgsLayoutExporter(layout).renderPageToImage(0, dpi=127)
                box, pixels = corsica.sceneBoundingRect(), 5  # per millimetre

                def is_red(across: float, down: float) -> bool:
                    color = QColor(
                        image.pixel(
                            int((box.left() + across * box.width()) * pixels),
                            int((box.top() + down * box.height()) * pixels),
                        )
                    )
                    return color.red() > 200 and color.green() < 80

                self.assertTrue(is_red(0.6, 0.6))  # the island
                # the sea, in the corners of the frame
                for across, down in ((0.05, 0.05), (0.05, 0.95), (0.95, 0.95)):
                    self.assertFalse(is_red(across, down), (across, down))

    def test_no_empty_legend(self):
        """Neither title nor layer: no legend, instead of a small white box."""
        for title, layers, count in (("", [], 0), ("Légende", [], 1), ("", None, 1)):
            with self.subTest(title=title, layers=layers):
                layout = self.builder.build(
                    LayoutOptions(legend_title=title, legend_layers=layers),
                    add_to_project=False,
                ).layout
                self.assertEqual(len(items_of(layout, QgsLayoutItemLegend)), count)

    def test_sea_overflow(self):
        """Too many insets for the sea: error, or a column when allowed."""
        options = LayoutOptions(
            territories=[*DROM_IDS, "polynesie_francaise", "nouvelle_caledonie"],
            arrangement=Arrangement.SEA,
            page_format="square",
        )
        with self.assertRaises(SeaOverflowError) as context:
            self.builder.build(options, add_to_project=False)
        self.assertGreaterEqual(context.exception.count, 1)

        options.sea_overflow = True
        result = self.builder.build(options, add_to_project=False)
        main = result.composition.main
        in_column = [
            map_id
            for map_id, rect in result.composition.insets.items()
            if rect.right <= main.x
        ]
        # at least those: the column takes room from the sea
        self.assertGreaterEqual(len(in_column), context.exception.count)
        self.assertTrue(any("column" in message for message in result.messages))

    def test_unknown_corsica_option(self):
        with self.assertRaises(LayoutBuildError):
            self.builder.build(LayoutOptions(corsica="atlantis"))

    def test_legend_without_basemaps(self):
        """The legend lists the chosen vector layers only."""
        result = self.builder.build(
            LayoutOptions(legend_layers=[self.points.id()]), add_to_project=False
        )
        legend = items_of(result.layout, QgsLayoutItemLegend)[0]
        layers = [n.layer() for n in legend.model().rootGroup().findLayers()]
        self.assertEqual(layers, [self.points])

    def test_unique_names(self):
        first = self.builder.build(LayoutOptions(name="Carte")).layout
        second = self.builder.build(LayoutOptions(name="Carte")).layout
        self.assertEqual(first.name(), "Carte")
        self.assertEqual(second.name(), "Carte (2)")

    def test_errors(self):
        with self.assertRaises(LayoutBuildError):
            self.builder.build(LayoutOptions(territories=["atlantide"]))
        with self.assertRaises(LayoutBuildError):
            self.builder.build(
                LayoutOptions(
                    territories=["polynesie_francaise"],
                    views={"polynesie_francaise": "atlantide"},
                )
            )

    def test_template_keeps_crs(self):
        """A layout saved as .qpt and reloaded keeps the CRS of every map."""
        result = self.builder.build(LayoutOptions(), add_to_project=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "france.qpt"
            self.assertTrue(LayoutBuilder.export_template(result.layout, path))
            document = QDomDocument()
            document.setContent(path.read_text(encoding="utf-8"))
        reloaded = QgsPrintLayout(self.project)
        reloaded.loadFromTemplate(document, QgsReadWriteContext())
        self.assertEqual(
            {name: m.crs().authid() for name, m in self.maps(reloaded).items()},
            EXPECTED_CRS,
        )


if __name__ == "__main__":
    unittest.main()
