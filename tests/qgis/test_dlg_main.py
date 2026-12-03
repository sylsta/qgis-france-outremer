#! python3  # noqa E265

"""Tests of the main dialog, offscreen.

.. code-block:: bash

    python -m pytest tests/qgis/test_dlg_main.py
"""

# PyQGIS
from qgis.core import QgsLayoutItemMap, QgsProject, QgsSettings, QgsVectorLayer
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.composition import Arrangement, ScaleMode
from carto_france_outremer.gui.dlg_main import SETTINGS_KEY, DlgMain

start_app()


class TestDlgMain(unittest.TestCase):
    """The dialog reads its widgets into options and builds the layout."""

    def setUp(self) -> None:
        QgsSettings().remove(SETTINGS_KEY)
        self.project = QgsProject.instance()
        self.project.clear()
        self.layer = QgsVectorLayer("Polygon?crs=EPSG:4326", "zones", "memory")
        self.project.addMapLayer(self.layer)

    def tearDown(self) -> None:
        QgsSettings().remove(SETTINGS_KEY)
        self.project.clear()

    def test_defaults(self):
        """By default: the 5 DROM at a common scale, in a column, A4 landscape."""
        dialog = DlgMain()
        options = dialog.options()
        self.assertEqual(
            options.territories,
            ["guadeloupe", "martinique", "guyane", "reunion", "mayotte"],
        )
        self.assertEqual(options.scale_mode, ScaleMode.COMMON)
        self.assertEqual(options.arrangement, Arrangement.LEFT_COLUMN)
        self.assertEqual(options.page_format, "A4")
        self.assertEqual(options.legend_layers, [self.layer.id()])
        self.assertIsNone(options.map_theme)
        self.assertIsNone(options.basemap)
        self.assertFalse(dialog.cbb_basemap_style.isEnabled())
        # Polynesia framing is only available when Polynesia is ticked
        self.assertFalse(dialog.cbb_polynesia_view.isEnabled())
        dialog.territory_checkboxes["polynesie_francaise"].setChecked(True)
        self.assertTrue(dialog.cbb_polynesia_view.isEnabled())

    def test_options_round_trip(self):
        """Options shown in the widgets are read back unchanged."""
        dialog = DlgMain()
        options = dialog.options()
        # in the order of territoires.json, as the dialog lists them
        options.territories = ["guyane", "polynesie_francaise", "nouvelle_caledonie"]
        options.views = {"polynesie_francaise": "tahiti"}
        options.corsica_inset = True
        options.scale_mode = ScaleMode.MIXED
        options.arrangement = Arrangement.BOTTOM_BAND
        options.page_format = "16:9"
        options.title = "Ma carte"
        options.basemap = "natural_earth"
        options.basemap_style = "blue"
        dialog.apply_options(options)
        self.assertTrue(dialog.cbb_basemap_style.isEnabled())
        self.assertEqual(dialog.options(), options)

    def test_create_layout_and_remember_choices(self):
        """Creating a layout adds it to the project and remembers the choices."""
        dialog = DlgMain()
        dialog.le_name.setText("Test dialog")
        dialog.chk_corsica_inset.setChecked(True)
        dialog.create_layout()

        layout = self.project.layoutManager().layoutByName("Test dialog")
        self.assertIsNotNone(layout)
        self.assertIs(dialog.last_result.layout, layout)
        map_ids = {
            item.id() for item in layout.items() if isinstance(item, QgsLayoutItemMap)
        }
        self.assertIn("Corse", map_ids)

        # a new dialog starts from the last choices
        new_dialog = DlgMain()
        self.assertTrue(new_dialog.chk_corsica_inset.isChecked())

    def test_template_path(self):
        path = DlgMain.template_path("Carte : DROM / COM")
        self.assertEqual(path.parent.name, "composer_templates")
        self.assertEqual(path.name, "Carte _ DROM _ COM.qpt")


if __name__ == "__main__":
    unittest.main()
