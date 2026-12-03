#! python3  # noqa: E265

"""
Main dialog of the plugin: options to build a France + overseas layout.

For now, it only holds the empty tabs described in the design document
(docs/development/conception.md).
"""

# standard
from pathlib import Path

# PyQGIS
from qgis.PyQt import uic
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QDialog, QWidget

# project
from carto_france_outremer.__about__ import __icon_path__, __title__

# ############################################################################
# ########## Classes ###############
# ##################################


class DlgMain(QDialog):
    """Main dialog of the plugin."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Load the UI file and set up the dialog.

        :param parent: parent widget, defaults to None
        :type parent: QWidget | None
        """
        super().__init__(parent)
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)
        self.setWindowTitle(f"{__title__} - {self.windowTitle()}")
        self.setWindowIcon(QIcon(str(__icon_path__)))
        self.btn_box.rejected.connect(self.reject)
