#! python3  # noqa E265

"""Tests of the Processing algorithm "Create a layout".

.. code-block:: bash

    python -m pytest tests/qgis/test_create_layout_algorithm.py
"""

# standard
import tempfile
from pathlib import Path

# PyQGIS
from qgis.core import (
    QgsApplication,
    QgsLayoutItemMap,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProject,
    QgsSettings,
    QgsVectorLayer,
)
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.composition import Arrangement, ScaleMode
from carto_france_outremer.core.layout_builder import CORSICA_MOVED, LayoutOptions
from carto_france_outremer.core.presets import PRESETS_KEY, PresetStore
from carto_france_outremer.processing.create_layout import CreateLayoutAlgorithm
from carto_france_outremer.processing.provider import CartoFranceOutremerProvider

start_app()


class TestCreateLayoutAlgorithm(unittest.TestCase):
    """Run the algorithm in a fresh project."""

    def setUp(self) -> None:
        self.project = QgsProject()
        self.layer = QgsVectorLayer("Polygon?crs=EPSG:4326", "zones", "memory")
        self.project.addMapLayer(self.layer)
        self.context = QgsProcessingContext()
        self.context.setProject(self.project)
        self.feedback = QgsProcessingFeedback()
        self.algorithm = CreateLayoutAlgorithm().create()
        self.algorithm.initAlgorithm()

    def run_algorithm(self, parameters: dict) -> dict:
        results, ok = self.algorithm.run(parameters, self.context, self.feedback)
        self.assertTrue(ok)
        return results

    def test_registered_in_provider(self):
        provider = CartoFranceOutremerProvider()
        QgsApplication.processingRegistry().addProvider(provider)
        try:
            algorithm = QgsApplication.processingRegistry().algorithmById(
                "carto_france_outremer:create_layout"
            )
            self.assertIsNotNone(algorithm)
        finally:
            QgsApplication.processingRegistry().removeProvider(provider)

    def test_defaults(self):
        """Default parameters: hexagonal France and the 5 DROM, at a common scale."""
        results = self.run_algorithm({})
        layout = self.project.layoutManager().layoutByName(
            results[CreateLayoutAlgorithm.LAYOUT_NAME]
        )
        self.assertIsNotNone(layout)
        maps = {i.id() for i in layout.items() if isinstance(i, QgsLayoutItemMap)}
        self.assertEqual(
            maps,
            {
                "France hexagonale",
                "Guadeloupe",
                "Martinique",
                "Guyane",
                "La Réunion",
                "Mayotte",
            },
        )

    def test_options_from_parameters(self):
        """Every parameter reaches the layout options."""
        ids = [t.id for t in self.algorithm.inset_territories]
        parameters = {
            "NAME": "Carte test",
            "TERRITORIES": [
                ids.index("guyane"),
                ids.index("polynesie_francaise"),
            ],
            "CORSICA": 1,
            "POLYNESIA_VIEW": self.algorithm.polynesia_views.index("tahiti"),
            "SCALE_MODE": 2,
            "ARRANGEMENT": 1,
            "PAGE_FORMAT": list(("A4", "A3", "square", "16:9")).index("16:9"),
            "ORIENTATION": 1,
            "FIT_PAGE": True,
            "TITLE": "Titre",
            "SOURCES": "Sources : test",
            "AUTHOR": "Auteur : test",
            "HTML_LABELS": True,
            "LOCK_LAYERS": True,
            "LOCK_STYLES": True,
            "LEGEND": True,
            "LEGEND_TITLE": "",
            "LEGEND_LAYERS": [self.layer.id()],
            "LANGUAGE": "en",
            "BASEMAP": "opentopomap",
        }
        options = self.algorithm.options_from_parameters(parameters, self.context)
        self.assertEqual(options.name, "Carte test")
        self.assertEqual(options.language, "en")
        self.assertEqual(options.basemap, "opentopomap")
        self.assertEqual(options.territories, ["guyane", "polynesie_francaise"])
        self.assertEqual(options.corsica, CORSICA_MOVED)
        self.assertEqual(options.views, {"polynesie_francaise": "tahiti"})
        self.assertEqual(options.scale_mode, ScaleMode.MIXED)
        self.assertEqual(options.arrangement, Arrangement.BOTTOM_BAND)
        self.assertEqual(options.page_format, "16:9")
        self.assertEqual(options.orientation.value, "portrait")
        self.assertTrue(options.fit_page_to_content)
        self.assertEqual(options.author, "Auteur : test")
        self.assertTrue(options.html_labels)
        self.assertTrue(options.lock_layers)
        self.assertTrue(options.lock_styles)
        self.assertEqual(options.legend_layers, [self.layer.id()])
        # the whole algorithm runs with these parameters
        results = self.run_algorithm(parameters)
        self.assertEqual(results[CreateLayoutAlgorithm.LAYOUT_NAME], "Carte test")

    def test_identifiers(self):
        """Languages and basemaps are stored by identifier, not by position."""
        for name, value, default in (
            ("LANGUAGE", "en", None),
            ("BASEMAP", "esri_ocean", "none"),
        ):
            with self.subTest(name=name):
                definition = self.algorithm.parameterDefinition(name)
                self.assertTrue(definition.usesStaticStrings())
                self.assertIn(value, definition.options())
                self.assertFalse(definition.checkValueIsAcceptable("google"))
                if default:
                    self.assertEqual(definition.defaultValue(), default)
        options = self.algorithm.options_from_parameters({}, self.context)
        self.assertIsNone(options.basemap)

    def test_template_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "carte.qpt"
            results = self.run_algorithm({"OUTPUT_TEMPLATE": str(path)})
            self.assertTrue(path.is_file())
            self.assertEqual(results[CreateLayoutAlgorithm.OUTPUT_TEMPLATE], str(path))

    def test_error_becomes_processing_exception(self):
        """A layout that cannot be built fails the algorithm with a clear error."""
        original = self.algorithm.options_from_parameters

        def broken(parameters, context):
            options = original(parameters, context)
            options.corsica = "atlantis"  # invalid option
            return options

        self.algorithm.options_from_parameters = broken
        with self.assertRaises(QgsProcessingException):
            self.algorithm.processAlgorithm({}, self.context, self.feedback)

    def test_inset_order(self):
        """The order parameter sorts the insets; unnamed ones keep their order."""
        options = self.algorithm.options_from_parameters(
            {
                CreateLayoutAlgorithm.TERRITORIES: [0, 2, 4],
                CreateLayoutAlgorithm.INSET_ORDER: "mayotte, corse",
                CreateLayoutAlgorithm.CORSICA: 2,
            },
            self.context,
        )
        self.assertEqual(
            options.territories, ["mayotte", "corse", "guadeloupe", "guyane"]
        )
        with self.assertRaises(QgsProcessingException):
            self.algorithm.options_from_parameters(
                {CreateLayoutAlgorithm.INSET_ORDER: "atlantide"}, self.context
            )

    def test_preset(self):
        """A preset gives the layout options; legend layers come from parameters."""
        QgsSettings().remove(PRESETS_KEY)
        try:
            PresetStore().save(
                "COM",
                LayoutOptions(
                    name="Preset layout",
                    territories=["nouvelle_caledonie", "guyane"],
                    scale_mode=ScaleMode.INDEPENDENT,
                ),
            )
            results = self.run_algorithm(
                {
                    CreateLayoutAlgorithm.PRESET: "COM",
                    CreateLayoutAlgorithm.NAME: "ignored",
                    CreateLayoutAlgorithm.LEGEND_LAYERS: [self.layer.id()],
                }
            )
            self.assertEqual(
                results[CreateLayoutAlgorithm.LAYOUT_NAME], "Preset layout"
            )
            options = self.algorithm.options_from_parameters(
                {
                    CreateLayoutAlgorithm.PRESET: "COM",
                    CreateLayoutAlgorithm.LEGEND_LAYERS: [self.layer.id()],
                },
                self.context,
            )
            self.assertEqual(options.territories, ["nouvelle_caledonie", "guyane"])
            self.assertEqual(options.legend_layers, [self.layer.id()])
            with self.assertRaises(QgsProcessingException):
                self.algorithm.options_from_parameters(
                    {CreateLayoutAlgorithm.PRESET: "missing"}, self.context
                )
        finally:
            QgsSettings().remove(PRESETS_KEY)


if __name__ == "__main__":
    unittest.main()
