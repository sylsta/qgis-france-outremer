#! python3  # noqa: E265

"""Main plugin module."""

# standard
from functools import partial
from pathlib import Path

# PyQGIS
from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.gui import QgisInterface
from qgis.PyQt.QtCore import QCoreApplication, QLocale, QTranslator, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAction, QToolBar

# project
from carto_france_outremer.__about__ import (
    DIR_PLUGIN_ROOT,
    __icon_path__,
    __title__,
    __uri_homepage__,
)
from carto_france_outremer.gui.dlg_main import DlgMain
from carto_france_outremer.gui.dlg_settings import PlgOptionsFactory
from carto_france_outremer.processing import (
    CartoFranceOutremerProvider,
)
from carto_france_outremer.toolbelt import PlgLogger

# ############################################################################
# ########## Classes ###############
# ##################################


class CartoFranceOutremerPlugin:
    def __init__(self, iface: QgisInterface) -> None:
        """Constructor.

        :param iface: An interface instance that will be passed to this class which \
        provides the hook by which you can manipulate the QGIS application at run time.
        :type iface: QgsInterface
        """
        self.iface = iface
        self.log = PlgLogger().log
        self.provider: CartoFranceOutremerProvider | None = None
        self.dlg_main: DlgMain | None = None
        self.toolbar: QToolBar | None = None
        # the title contains '&', which Qt reads as a mnemonic marker in menus
        self.menu_name: str = __title__.replace("&", "&&")

        # translation
        # initialize the locale
        self.locale: str = QgsSettings().value("locale/userLocale", QLocale().name())[
            0:2
        ]
        locale_path: Path = (
            DIR_PLUGIN_ROOT
            / "resources"
            / "i18n"
            / f"{DIR_PLUGIN_ROOT.name}_{self.locale}.qm"
        )
        self.log(
            message=f"Translation: {self.locale}, {locale_path}",
            log_level=Qgis.MessageLevel.NoLevel,
        )
        if locale_path.exists():
            self.translator = QTranslator()
            self.translator.load(str(locale_path.resolve()))
            QCoreApplication.installTranslator(self.translator)

    def initGui(self) -> None:  # noqa: N802
        """Set up plugin UI elements."""

        # settings page within the QGIS preferences menu
        self.options_factory = PlgOptionsFactory()
        self.iface.registerOptionsWidgetFactory(self.options_factory)

        # -- Actions
        self.action_main = QAction(
            QIcon(str(__icon_path__)),
            self.tr("Create a layout..."),
            self.iface.mainWindow(),
        )
        self.action_main.setToolTip(
            self.tr("Create a layout of France with its overseas territories")
        )
        self.action_main.triggered.connect(self.open_main_dialog)

        self.action_help = QAction(
            QgsApplication.getThemeIcon("mActionHelpContents.svg"),
            self.tr("Help"),
            self.iface.mainWindow(),
        )
        self.action_help.triggered.connect(
            partial(QDesktopServices.openUrl, QUrl(__uri_homepage__))
        )

        self.action_settings = QAction(
            QgsApplication.getThemeIcon("console/iconSettingsConsole.svg"),
            self.tr("Settings"),
            self.iface.mainWindow(),
        )
        self.action_settings.triggered.connect(
            lambda: self.iface.showOptionsDialog(
                currentPage="mOptionsPage{}".format(__title__)
            )
        )

        # -- Menu
        self.iface.addPluginToMenu(self.menu_name, self.action_main)
        self.iface.addPluginToMenu(self.menu_name, self.action_settings)
        self.iface.addPluginToMenu(self.menu_name, self.action_help)

        # -- Toolbar
        self.toolbar = self.iface.addToolBar(self.menu_name)
        self.toolbar.setObjectName("CartoFranceOutremerToolbar")
        self.toolbar.addAction(self.action_main)
        # -- Processing
        self.initProcessing()
        # -- Help menu

        # documentation
        self.iface.pluginHelpMenu().addSeparator()
        self.action_help_plugin_menu_documentation = QAction(
            QIcon(str(__icon_path__)),
            f"{self.menu_name} - Documentation",
            self.iface.mainWindow(),
        )
        self.action_help_plugin_menu_documentation.triggered.connect(
            partial(QDesktopServices.openUrl, QUrl(__uri_homepage__))
        )

        self.iface.pluginHelpMenu().addAction(
            self.action_help_plugin_menu_documentation
        )

    def initProcessing(self) -> None:  # noqa: N802
        """Initialize the processing provider."""
        self.provider = CartoFranceOutremerProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def tr(self, message: str) -> str:
        """Get the translation for a string using Qt translation API.

        :param message: string to be translated.
        :type message: str

        :returns: Translated version of message.
        :rtype: str
        """
        return QCoreApplication.translate(self.__class__.__name__, message)

    def unload(self) -> None:
        """Cleans up when plugin is disabled/uninstalled."""
        # -- Clean up menu
        self.iface.removePluginMenu(self.menu_name, self.action_help)
        self.iface.removePluginMenu(self.menu_name, self.action_settings)
        self.iface.removePluginMenu(self.menu_name, self.action_main)

        # -- Clean up toolbar
        if self.toolbar:
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
            self.toolbar = None

        # -- Clean up main dialog
        if self.dlg_main:
            self.dlg_main.deleteLater()
            self.dlg_main = None

        # -- Clean up preferences panel in QGIS settings
        self.iface.unregisterOptionsWidgetFactory(self.options_factory)
        # -- Unregister processing
        QgsApplication.processingRegistry().removeProvider(self.provider)

        # remove from QGIS help/extensions menu
        if self.action_help_plugin_menu_documentation:
            self.iface.pluginHelpMenu().removeAction(
                self.action_help_plugin_menu_documentation
            )

        # remove actions
        del self.action_main
        del self.action_settings
        del self.action_help

    def open_main_dialog(self) -> None:
        """Open the main dialog of the plugin."""
        # a new dialog each time: the project layers and map themes may have changed
        self.dlg_main = DlgMain(iface=self.iface, parent=self.iface.mainWindow())
        self.dlg_main.exec()
        self.dlg_main.deleteLater()
        self.dlg_main = None

    def run(self):
        """Main process.

        :raises Exception: if there is no item in the feed
        """
        try:
            self.log(
                message=self.tr("Everything ran OK."),
                log_level=Qgis.MessageLevel.Success,
                push=False,
            )
        except Exception as err:
            self.log(
                message=self.tr("Houston, we've got a problem: {}").format(err),
                log_level=Qgis.MessageLevel.Critical,
                push=True,
            )
