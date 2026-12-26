#! python3  # noqa E265

"""Tests of the plugin life cycle: loading, settings page, unloading.

.. code-block:: bash

    python -m pytest tests/qgis/test_plugin_main.py
"""

# standard
from unittest import mock

# PyQGIS
from qgis.core import QgsApplication
from qgis.PyQt.QtWidgets import QMainWindow, QMenu, QToolBar
from qgis.testing import start_app, unittest

# project
from carto_france_outremer import classFactory
from carto_france_outremer.__about__ import __title__, __version__
from carto_france_outremer.gui.dlg_settings import ConfigOptionsPage
from carto_france_outremer.toolbelt import PlgOptionsManager

start_app()

PROVIDER_ID = "carto_france_outremer"


class TestPlugin(unittest.TestCase):
    """The plugin adds its menu, toolbar and algorithm, then removes them."""

    def setUp(self) -> None:
        self.window = QMainWindow()
        self.help_menu = QMenu()
        self.iface = mock.MagicMock()
        self.iface.mainWindow.return_value = self.window
        self.iface.addToolBar.side_effect = self.window.addToolBar
        self.iface.pluginHelpMenu.return_value = self.help_menu

    def test_load_and_unload(self):
        registry = QgsApplication.processingRegistry()
        plugin = classFactory(self.iface)
        plugin.initGui()
        try:
            provider = registry.providerById(PROVIDER_ID)
            self.assertEqual(
                [a.name() for a in provider.algorithms()], ["create_layout"]
            )
            self.assertEqual(self.iface.addPluginToMenu.call_count, 3)
            # '&' is a mnemonic marker in menus: it must be doubled
            menu = self.iface.addPluginToMenu.call_args.args[0]
            self.assertEqual(menu, __title__.replace("&", "&&"))
            toolbars = self.window.findChildren(QToolBar)
            self.assertEqual(len(toolbars), 1)
            self.assertEqual(len(toolbars[0].actions()), 1)
        finally:
            plugin.unload()
        self.assertIsNone(registry.providerById(PROVIDER_ID))
        self.assertEqual(self.iface.removePluginMenu.call_count, 3)
        self.iface.unregisterOptionsWidgetFactory.assert_called_once()
        self.assertIsNone(plugin.toolbar)

    def test_settings_page(self):
        page = ConfigOptionsPage(None)
        self.assertIn(__version__, page.lbl_title.text())
        try:
            page.opt_debug.setChecked(True)
            page.apply()
            self.assertTrue(PlgOptionsManager.get_plg_settings().debug_mode)
        finally:
            page.on_reset_settings()
        self.assertFalse(page.opt_debug.isChecked())
        self.assertFalse(PlgOptionsManager.get_plg_settings().debug_mode)


if __name__ == "__main__":
    unittest.main()
