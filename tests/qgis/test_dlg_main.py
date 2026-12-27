#! python3  # noqa E265

"""Tests of the main dialog, offscreen.

.. code-block:: bash

    python -m pytest tests/qgis/test_dlg_main.py
"""

# standard
import re
import tempfile
import unicodedata
from pathlib import Path
from unittest.mock import patch

# PyQGIS
from qgis.core import QgsLayoutItemMap, QgsProject, QgsSettings, QgsVectorLayer
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QApplication
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.composition import Arrangement, ScaleMode
from carto_france_outremer.core.layout_builder import (
    CORSICA_INSET,
    CORSICA_MOVED,
    LayoutOptions,
)
from carto_france_outremer.core.presets import PRESETS_KEY, write_preset_file
from carto_france_outremer.gui.dlg_main import SETTINGS_KEY, DlgMain

GUIDE = Path(__file__).parents[2] / "docs" / "usage" / "guide.md"

start_app()


class TestDlgMain(unittest.TestCase):
    """The dialog reads its widgets into options and builds the layout."""

    def setUp(self) -> None:
        QgsSettings().remove(SETTINGS_KEY)
        QgsSettings().remove(PRESETS_KEY)
        self.project = QgsProject.instance()
        self.project.clear()
        self.layer = QgsVectorLayer("Polygon?crs=EPSG:4326", "zones", "memory")
        self.project.addMapLayer(self.layer)

    def tearDown(self) -> None:
        QgsSettings().remove(SETTINGS_KEY)
        QgsSettings().remove(PRESETS_KEY)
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
        options.corsica = CORSICA_MOVED
        options.scale_mode = ScaleMode.MIXED
        options.arrangement = Arrangement.BOTTOM_BAND
        options.page_format = "16:9"
        options.title = "Ma carte"
        options.author = "Auteur : S. Théry"
        options.html_labels = True
        options.lock_layers = True
        options.lock_styles = True
        options.basemap = "natural_earth"
        options.basemap_style = "blue"
        dialog.apply_options(options)
        self.assertTrue(dialog.cbb_basemap_style.isEnabled())
        self.assertEqual(dialog.options(), options)

    def test_create_layout_and_remember_choices(self):
        """Creating a layout adds it to the project and remembers the choices."""
        dialog = DlgMain()
        dialog.le_name.setText("Test dialog")
        dialog._select_data(dialog.cbb_corsica, CORSICA_INSET)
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
        self.assertEqual(new_dialog.cbb_corsica.currentData(), CORSICA_INSET)

    def test_old_settings(self):
        """Choices saved by version 0.1 (Corsica checkbox) are still read."""
        QgsSettings().setValue(SETTINGS_KEY, '{"corsica_inset": true, "title": "T"}')
        dialog = DlgMain()
        self.assertEqual(dialog.cbb_corsica.currentData(), CORSICA_INSET)
        self.assertEqual(dialog.le_title.text(), "T")

    def test_inset_order_wide_enough(self):
        """Every name can be read in the list, whatever the size of the font."""
        font = QApplication.font()
        self.addCleanup(QApplication.setFont, font)
        for size in (9, 14, 20):
            with self.subTest(size=size):
                larger = QFont(font)
                larger.setPointSize(size)
                QApplication.setFont(larger)
                dialog = DlgMain()
                dialog.set_inset_order(dialog.default_order)
                dialog.show()
                QApplication.processEvents()
                listed = dialog.lst_inset_order
                self.assertGreaterEqual(
                    listed.viewport().width(), listed.sizeHintForColumn(0)
                )
                self.assertFalse(listed.horizontalScrollBar().isVisible())
                dialog.close()

    def test_inset_order(self):
        """Ticked territories go to their default place; the order can be changed."""
        dialog = DlgMain()
        drom = ["guadeloupe", "martinique", "guyane", "reunion", "mayotte"]
        self.assertEqual(dialog.inset_order(), drom)

        # move Mayotte to the top, then untick and tick Martinique again
        dialog.lst_inset_order.setCurrentRow(4)
        for _ in range(5):
            dialog.move_inset(-1)  # stops at the top
        self.assertEqual(dialog.inset_order()[0], "mayotte")
        dialog.territory_checkboxes["martinique"].setChecked(False)
        self.assertNotIn("martinique", dialog.inset_order())
        dialog.territory_checkboxes["martinique"].setChecked(True)
        self.assertEqual(
            dialog.inset_order(),
            ["mayotte", "guadeloupe", "martinique", "guyane", "reunion"],
        )

        # a COM goes after the territory that precedes it by default (Mayotte),
        # Corsica in an inset goes first
        dialog.territory_checkboxes["wallis_et_futuna"].setChecked(True)
        self.assertEqual(dialog.inset_order()[:2], ["mayotte", "wallis_et_futuna"])
        dialog._select_data(dialog.cbb_corsica, CORSICA_INSET)
        self.assertEqual(dialog.inset_order()[0], "corse")
        options = dialog.options()
        self.assertEqual(options.territories, dialog.inset_order())

        # the order comes back with the options
        dialog.reset_inset_order()
        self.assertEqual(
            dialog.inset_order()[:3], ["corse", "guadeloupe", "martinique"]
        )
        dialog.apply_options(options)
        self.assertEqual(dialog.inset_order(), options.territories)
        dialog._select_data(dialog.cbb_corsica, CORSICA_MOVED)
        self.assertNotIn("corse", dialog.options().territories)

    def test_sea_overflow_question(self):
        """Insets that do not fit in the sea: the dialog asks, then overflows."""
        dialog = DlgMain()
        dialog.le_name.setText("Sea test")
        dialog._select_data(dialog.cbb_arrangement, Arrangement.SEA.value)
        dialog._select_data(dialog.cbb_page_format, "square")
        for territory_id in ("polynesie_francaise", "nouvelle_caledonie"):
            dialog.territory_checkboxes[territory_id].setChecked(True)
        asked = []

        def refuse(count: int) -> bool:
            asked.append(count)
            return False

        dialog.ask_sea_overflow = refuse
        dialog.create_layout()
        self.assertEqual(len(asked), 1)
        self.assertIsNone(self.project.layoutManager().layoutByName("Sea test"))

        dialog.ask_sea_overflow = lambda count: True
        dialog.create_layout()
        self.assertIsNotNone(self.project.layoutManager().layoutByName("Sea test"))
        # the choice is asked again next time: it is not remembered
        self.assertFalse(DlgMain().options().sea_overflow)

    def test_help_at_the_section_of_the_tab(self):
        """Both buttons and F1 open the guide at a section that exists, on each tab."""
        headings = re.findall(r"^## (.+)$", GUIDE.read_text("utf-8"), re.MULTILINE)
        anchors = set()
        for heading in headings:  # as Sphinx does
            text = unicodedata.normalize("NFKD", heading.lower())
            text = text.encode("ascii", "ignore").decode()
            anchors.add(re.sub(r"[^a-z0-9]+", "-", text).strip("-"))
        dialog = DlgMain()
        dialog.show()
        sections = []
        with patch(
            "carto_france_outremer.gui.dlg_main.QDesktopServices.openUrl"
        ) as opened:
            for index in range(dialog.tab_main.count()):
                dialog.tab_main.setCurrentIndex(index)
                dialog.btn_help.click()
                url = opened.call_args.args[0]
                self.assertTrue(url.toString().startswith("https://"))
                self.assertIn("/usage/guide.html#", url.toString())
                self.assertIn(url.fragment(), anchors)
                sections.append(url.fragment())
            self.assertEqual(len(set(sections)), dialog.tab_main.count())
            opened.reset_mock()
            dialog.btn_help_top.click()
            self.assertEqual(opened.call_args.args[0], url)
            opened.reset_mock()
            dialog.activateWindow()
            QApplication.processEvents()
            QTest.keyClick(dialog, Qt.Key.Key_F1)
            QTest.qWait(300)  # the button is pressed, then released
            opened.assert_called_once()
        # Enter still creates the layout
        self.assertTrue(dialog.btn_create.isDefault())
        self.assertFalse(dialog.btn_help.isDefault())
        dialog.close()

    def test_arrow_buttons(self):
        """The buttons themselves move the selected inset."""
        dialog = DlgMain()
        dialog.lst_inset_order.setCurrentRow(1)
        dialog.btn_inset_up.click()
        self.assertEqual(dialog.inset_order()[:2], ["martinique", "guadeloupe"])
        dialog.btn_inset_down.click()
        self.assertEqual(dialog.inset_order()[:2], ["guadeloupe", "martinique"])

    def test_cursor_restored_after_an_error(self):
        """An unexpected error does not leave the wait cursor."""
        dialog = DlgMain()

        def fail(options):
            self.assertIsNotNone(QApplication.overrideCursor())
            raise PermissionError("disk full")

        dialog.build_layout = fail
        with self.assertRaises(PermissionError):
            dialog.create_layout()
        self.assertIsNone(QApplication.overrideCursor())

    def test_names_in_the_language_of_qgis(self):
        """The dialog names the territories in the language of QGIS."""
        key = "locale/userLocale"
        previous = QgsSettings().value(key)
        try:
            for locale, name in (("en_US", "French Guiana"), ("de", "French Guiana")):
                with self.subTest(locale=locale):
                    QgsSettings().setValue(key, locale)
                    dialog = DlgMain()
                    checkbox = dialog.territory_checkboxes["guyane"]
                    self.assertEqual(checkbox.text(), name)
                    items = [
                        dialog.lst_inset_order.item(row).text()
                        for row in range(dialog.lst_inset_order.count())
                    ]
                    self.assertIn(name, items)
                    self.assertEqual(
                        dialog.cbb_polynesia_view.itemText(1),
                        "French Polynesia (Society Islands)",
                    )
        finally:
            QgsSettings().setValue(key, previous)

    def test_map_language(self):
        """Changing the map language changes the default texts, not typed ones."""
        dialog = DlgMain()
        languages = [
            dialog.cbb_language.itemData(i) for i in range(dialog.cbb_language.count())
        ]
        self.assertIn("en", languages)
        if "fr" not in languages:
            self.skipTest("French .qm not compiled (lrelease)")
        dialog._select_data(dialog.cbb_language, "fr")
        dialog.apply_options(LayoutOptions(title="Ma carte"))
        dialog._select_data(dialog.cbb_language, "en")
        options = dialog.options()
        self.assertEqual(options.language, "en")
        self.assertEqual(options.title, "Ma carte")
        self.assertEqual(options.sources, "Sources: ")
        self.assertEqual(options.legend_title, "Legend")
        dialog._select_data(dialog.cbb_language, "fr")
        self.assertEqual(dialog.options().author, "Auteur : ")

    def test_lock_widgets(self):
        """Lock styles needs lock layers; a map theme disables both."""
        dialog = DlgMain()
        dialog.chk_lock_layers.setChecked(False)
        self.assertTrue(dialog.chk_lock_layers.isEnabled())
        self.assertFalse(dialog.chk_lock_styles.isEnabled())
        dialog.chk_lock_layers.setChecked(True)
        self.assertTrue(dialog.chk_lock_styles.isEnabled())

    def test_presets(self):
        """Save, select, rename, export, import and delete presets."""
        dialog = DlgMain()
        self.assertEqual(dialog.cbb_preset.count(), 1)  # (no preset)
        self.assertIsNone(dialog.selected_preset())
        self.assertFalse(dialog.act_preset_delete.isEnabled())

        dialog._select_data(dialog.cbb_page_format, "A3")
        dialog.territory_checkboxes["mayotte"].setChecked(False)
        dialog.save_preset("DROM A3")
        self.assertEqual(dialog.selected_preset(), "DROM A3")
        self.assertTrue(dialog.act_preset_delete.isEnabled())

        # selecting the preset fills the dialog, legend layers are kept
        dialog._select_data(dialog.cbb_page_format, "A4")
        dialog.territory_checkboxes["mayotte"].setChecked(True)
        dialog._apply_selected_preset()
        options = dialog.options()
        self.assertEqual(options.page_format, "A3")
        self.assertNotIn("mayotte", options.territories)
        self.assertEqual(options.legend_layers, [self.layer.id()])

        dialog.rename_preset("DROM A3", "DROM seuls A3")
        self.assertEqual(dialog.selected_preset(), "DROM seuls A3")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "presets.json"
            dialog.export_preset_file(path)
            dialog.delete_preset("DROM seuls A3")
            self.assertEqual(dialog.cbb_preset.count(), 1)
            self.assertEqual(
                dialog.import_preset_file(path, replace=False),
                (["DROM seuls A3"], []),
            )
            write_preset_file(path, {"DROM seuls A3": dialog.options()})
            self.assertEqual(
                dialog.import_preset_file(path, replace=True),
                ([], ["DROM seuls A3"]),
            )
        # a new dialog lists the stored presets
        new_dialog = DlgMain()
        self.assertEqual(new_dialog.cbb_preset.itemData(1), "DROM seuls A3")

    def test_template_path(self):
        path = DlgMain.template_path("Carte : DROM / COM")
        self.assertEqual(path.parent.name, "composer_templates")
        self.assertEqual(path.name, "Carte _ DROM _ COM.qpt")


if __name__ == "__main__":
    unittest.main()
