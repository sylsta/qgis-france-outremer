#! python3  # noqa: E265

"""
Main dialog of the plugin: choose the territories, the scale, the page and the
decorations, then build the layout and open it in the layout designer.
"""

# standard
import json
import re
from dataclasses import asdict
from pathlib import Path

# PyQGIS
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsProject,
    QgsSettings,
    QgsVectorLayer,
)
from qgis.PyQt import uic
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtGui import QCursor, QIcon
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QListWidgetItem,
    QMessageBox,
    QWidget,
)

# project
from carto_france_outremer.__about__ import __icon_path__, __title__
from carto_france_outremer.core.basemaps import (
    IGN_ORTHOPHOTOS,
    NATURAL_EARTH,
    PLAN_IGN_RASTER,
    PLAN_IGN_VECTOR,
    is_basemap_layer,
)
from carto_france_outremer.core.composition import (
    PAGE_FORMATS,
    Arrangement,
    Orientation,
    ScaleMode,
)
from carto_france_outremer.core.layout_builder import (
    CORSICA_IN_PLACE,
    CORSICA_INSET,
    CORSICA_MOVED,
    LayoutBuilder,
    LayoutBuildError,
    LayoutBuildResult,
    LayoutOptions,
)
from carto_france_outremer.core.territories import (
    GROUP_COM,
    GROUP_DROM,
    load_territories,
    territories_by_group,
)
from carto_france_outremer.toolbelt import PlgLogger

# ############################################################################
# ########## Globals ###############
# ##################################

# Qt translation function: pylupdate extracts the strings of translate("Context", ...)
translate = QCoreApplication.translate

SETTINGS_KEY = "plugins/carto_france_outremer/last_options"
POLYNESIA_ID = "polynesie_francaise"

# ############################################################################
# ########## Classes ###############
# ##################################


class DlgMain(QDialog):
    """Main dialog of the plugin."""

    def __init__(self, iface=None, parent: QWidget | None = None) -> None:
        """Load the UI file and fill the widgets.

        :param iface: QGIS interface, used to open the layout designer and to show
            messages; None in tests
        :param parent: parent widget, defaults to None
        """
        super().__init__(parent)
        uic.loadUi(Path(__file__).parent / f"{Path(__file__).stem}.ui", self)
        self.iface = iface
        self.log = PlgLogger().log
        self.project = QgsProject.instance()
        self.territories = load_territories()
        self.territory_checkboxes: dict[str, QCheckBox] = {}
        self.last_result: LayoutBuildResult | None = None

        self.setWindowTitle(f"{__title__} - {self.windowTitle()}")
        self.setWindowIcon(QIcon(str(__icon_path__)))

        self._fill_territories()
        self._fill_scale_and_layout()
        self._fill_decorations()
        self._fill_basemaps()

        self.btn_create = self.btn_box.addButton(
            translate("DlgMain", "Create layout"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.btn_create.setDefault(True)
        self.btn_box.accepted.connect(self.create_layout)
        self.btn_box.rejected.connect(self.reject)
        self.chk_legend.toggled.connect(self._update_enabled_widgets)

        self.apply_options(self._load_last_options())

    # -- Filling the widgets -----------------------------------------------------

    def _fill_territories(self) -> None:
        """Corsica options, one checkbox per DROM and COM, from territoires.json."""
        for label, mode in (
            (translate("DlgMain", "At its place"), CORSICA_IN_PLACE),
            (
                translate("DlgMain", "Moved closer to the mainland (same scale)"),
                CORSICA_MOVED,
            ),
            (translate("DlgMain", "In a separate inset map"), CORSICA_INSET),
        ):
            self.cbb_corsica.addItem(label, mode)

        for group, grid in ((GROUP_DROM, self.lyt_drom), (GROUP_COM, self.lyt_com)):
            for index, territory in enumerate(
                territories_by_group(self.territories, group)
            ):
                checkbox = QCheckBox(territory.name, self)
                checkbox.setObjectName(f"chk_{territory.id}")
                grid.addWidget(checkbox, index // 2, index % 2)
                self.territory_checkboxes[territory.id] = checkbox

        polynesia = self.territories.get(POLYNESIA_ID)
        self.cbb_polynesia_view.addItem(translate("DlgMain", "Whole territory"), None)
        if polynesia:
            for view in polynesia.views.values():
                self.cbb_polynesia_view.addItem(view.name, view.id)
            self.territory_checkboxes[POLYNESIA_ID].toggled.connect(
                self._update_enabled_widgets
            )

    def _fill_scale_and_layout(self) -> None:
        """Scale modes, arrangements, page formats and orientations."""
        for label, mode in (
            (translate("DlgMain", "Common scale"), ScaleMode.COMMON),
            (translate("DlgMain", "Independent scales"), ScaleMode.INDEPENDENT),
            (
                translate("DlgMain", "Mixed: common for DROM, independent for COM"),
                ScaleMode.MIXED,
            ),
        ):
            self.cbb_scale_mode.addItem(label, mode.value)
        self.cbb_scale_mode.currentIndexChanged.connect(self._update_scale_help)

        for label, arrangement in (
            (translate("DlgMain", "In a column on the left"), Arrangement.LEFT_COLUMN),
            (translate("DlgMain", "In a band at the bottom"), Arrangement.BOTTOM_BAND),
        ):
            self.cbb_arrangement.addItem(label, arrangement.value)

        format_labels = {
            "square": translate("DlgMain", "Square"),
            "16:9": translate("DlgMain", "16:9 (slide)"),
        }
        for page_format in PAGE_FORMATS:
            self.cbb_page_format.addItem(
                format_labels.get(page_format, page_format), page_format
            )

        for label, orientation in (
            (translate("DlgMain", "Landscape"), Orientation.LANDSCAPE),
            (translate("DlgMain", "Portrait"), Orientation.PORTRAIT),
        ):
            self.cbb_orientation.addItem(label, orientation.value)

    def _fill_decorations(self) -> None:
        """Vector layers for the legend and map themes of the project."""
        self.lst_legend_layers.clear()
        for layer in self.project.mapLayers().values():
            if not isinstance(layer, QgsVectorLayer) or is_basemap_layer(layer):
                continue
            item = QListWidgetItem(layer.name())
            item.setData(Qt.ItemDataRole.UserRole, layer.id())
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.lst_legend_layers.addItem(item)

        self.cbb_map_theme.addItem(translate("DlgMain", "(current layers)"), None)
        for theme in self.project.mapThemeCollection().mapThemes():
            self.cbb_map_theme.addItem(theme, theme)

    def _fill_basemaps(self) -> None:
        """Basemaps of the catalogue and Natural Earth styles."""
        for label, basemap_id in (
            (translate("DlgMain", "None (project layers only)"), None),
            (translate("DlgMain", "Natural Earth - countries"), NATURAL_EARTH),
            (translate("DlgMain", "IGN - Plan IGN (vector tiles)"), PLAN_IGN_VECTOR),
            (translate("DlgMain", "IGN - Plan IGN v2 (raster tiles)"), PLAN_IGN_RASTER),
            (translate("DlgMain", "IGN - orthophotos"), IGN_ORTHOPHOTOS),
        ):
            self.cbb_basemap.addItem(label, basemap_id)
        for label, style_id in (
            (translate("DlgMain", "Neutral grey"), "grey"),
            (translate("DlgMain", "Blue sea"), "blue"),
            (translate("DlgMain", "Dark"), "dark"),
        ):
            self.cbb_basemap_style.addItem(label, style_id)
        self.cbb_basemap.currentIndexChanged.connect(self._update_basemap_info)

    # -- Widgets state -------------------------------------------------------------

    def _update_basemap_info(self) -> None:
        basemap_id = self.cbb_basemap.currentData()
        ign = translate(
            "DlgMain",
            "IGN Geoplateforme, Licence Ouverte 2.0. Covers metropolitan France, the DROM, Saint-Pierre-et-Miquelon, Saint-Martin and Saint-Barthelemy, not the COM of the Pacific. Needs a network connection.",
        )
        raster = translate(
            "DlgMain",
            "Raster tiles can look blurry when printed: prefer the vector tiles.",
        )
        infos = {
            None: translate("DlgMain", "The maps show the layers of the project only."),
            NATURAL_EARTH: translate(
                "DlgMain",
                "Natural Earth countries at 1:10m, public domain. Downloaded once (about 5 MB) and kept in the profile cache. The sea is the background colour of the maps.",
            ),
            PLAN_IGN_VECTOR: ign,
            PLAN_IGN_RASTER: f"{ign} {raster}",
            IGN_ORTHOPHOTOS: ign,
        }
        self.lbl_basemap_info.setText(infos.get(basemap_id, ""))
        self.cbb_basemap_style.setEnabled(basemap_id == NATURAL_EARTH)

    def _update_scale_help(self) -> None:
        helps = {
            ScaleMode.COMMON.value: translate(
                "DlgMain",
                "Every map at the same scale, with a single scale bar: sizes can be compared, but small islands become tiny.",
            ),
            ScaleMode.INDEPENDENT.value: translate(
                "DlgMain",
                "Every inset map framed on its own, with its own scale bar.",
            ),
            ScaleMode.MIXED.value: translate(
                "DlgMain",
                "Metropolitan France and the DROM at a common scale, the COM framed on their own with their own scale bar.",
            ),
        }
        self.lbl_scale_help.setText(helps.get(self.cbb_scale_mode.currentData(), ""))

    def _update_enabled_widgets(self) -> None:
        polynesia = self.territory_checkboxes.get(POLYNESIA_ID)
        self.cbb_polynesia_view.setEnabled(bool(polynesia and polynesia.isChecked()))
        legend = self.chk_legend.isChecked()
        self.le_legend_title.setEnabled(legend)
        self.lst_legend_layers.setEnabled(legend)

    # -- Options <-> widgets -------------------------------------------------------

    @staticmethod
    def _select_data(combo, value) -> None:
        """Select the item holding a value (None included)."""
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return

    def options(self) -> LayoutOptions:
        """Read the user choices from the widgets."""
        territories = [
            territory_id
            for territory_id, checkbox in self.territory_checkboxes.items()
            if checkbox.isChecked()
        ]
        views = {}
        if self.cbb_polynesia_view.currentData():
            views[POLYNESIA_ID] = self.cbb_polynesia_view.currentData()

        legend_layers = [
            self.lst_legend_layers.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.lst_legend_layers.count())
            if self.lst_legend_layers.item(row).checkState() == Qt.CheckState.Checked
        ]
        defaults = LayoutOptions()
        return LayoutOptions(
            name=self.le_name.text().strip() or defaults.name,
            territories=territories,
            corsica=self.cbb_corsica.currentData(),
            views=views,
            scale_mode=ScaleMode(self.cbb_scale_mode.currentData()),
            arrangement=Arrangement(self.cbb_arrangement.currentData()),
            page_format=self.cbb_page_format.currentData(),
            orientation=Orientation(self.cbb_orientation.currentData()),
            title=self.le_title.text(),
            sources=self.le_sources.text(),
            show_legend=self.chk_legend.isChecked(),
            legend_title=self.le_legend_title.text(),
            legend_layers=legend_layers,
            map_theme=self.cbb_map_theme.currentData(),
            basemap=self.cbb_basemap.currentData(),
            basemap_style=self.cbb_basemap_style.currentData(),
            fit_page_to_content=self.chk_fit_page.isChecked(),
        )

    def apply_options(self, options: LayoutOptions) -> None:
        """Show options in the widgets (layers and themes are not restored)."""
        for territory_id, checkbox in self.territory_checkboxes.items():
            checkbox.setChecked(territory_id in options.territories)
        self._select_data(self.cbb_corsica, options.corsica)
        self._select_data(self.cbb_polynesia_view, options.views.get(POLYNESIA_ID))
        self._select_data(self.cbb_scale_mode, ScaleMode(options.scale_mode).value)
        self._select_data(self.cbb_arrangement, Arrangement(options.arrangement).value)
        self._select_data(self.cbb_page_format, options.page_format)
        self._select_data(self.cbb_orientation, Orientation(options.orientation).value)
        self.le_name.setText(options.name)
        self.le_title.setText(options.title)
        self.le_sources.setText(options.sources)
        self.chk_legend.setChecked(options.show_legend)
        self.le_legend_title.setText(options.legend_title)
        self._select_data(self.cbb_basemap, options.basemap)
        self._select_data(self.cbb_basemap_style, options.basemap_style)
        self.chk_fit_page.setChecked(options.fit_page_to_content)
        self._update_basemap_info()
        self._update_scale_help()
        self._update_enabled_widgets()

    # -- Settings ------------------------------------------------------------------

    @staticmethod
    def _load_last_options() -> LayoutOptions:
        """Options used last time, or the defaults."""
        raw = QgsSettings().value(SETTINGS_KEY, "", type=str)
        if not raw:
            return LayoutOptions()
        try:
            data = json.loads(raw)
            data.pop("legend_layers", None)  # layer ids belong to one project
            # before version 0.2, Corsica was a checkbox
            if data.pop("corsica_inset", False):
                data["corsica"] = CORSICA_INSET
            data.pop("map_theme", None)
            return LayoutOptions(**data)
        except (TypeError, ValueError):
            return LayoutOptions()

    @staticmethod
    def _save_last_options(options: LayoutOptions) -> None:
        data = asdict(options)
        for key in ("scale_mode", "arrangement", "orientation"):
            data[key] = getattr(options, key).value
        QgsSettings().setValue(SETTINGS_KEY, json.dumps(data))

    # -- Actions -------------------------------------------------------------------

    @staticmethod
    def template_path(name: str) -> Path:
        """Where a template is saved: composer_templates of the active profile."""
        safe_name = re.sub(r"[^\w\- ]", "_", name).strip() or "layout"
        return (
            Path(QgsApplication.qgisSettingsDirPath())
            / "composer_templates"
            / f"{safe_name}.qpt"
        )

    def build_layout(self, options: LayoutOptions) -> LayoutBuildResult:
        """Build the layout and, if asked, save it as a template."""
        result = LayoutBuilder(self.project).build(options)
        if self.chk_save_template.isChecked():
            path = self.template_path(result.layout.name())
            if LayoutBuilder.export_template(result.layout, path):
                self.log(
                    message=translate("DlgMain", "Template saved: {}").format(path),
                    log_level=Qgis.MessageLevel.Success,
                    push=True,
                )
            else:
                message = translate("DlgMain", "Could not save the template: {}")
                self.log(
                    message=message.format(path),
                    log_level=Qgis.MessageLevel.Warning,
                    push=True,
                )
        return result

    def create_layout(self) -> None:
        """Build the layout from the widgets and open it in the layout designer."""
        options = self.options()
        # the first use of Natural Earth downloads it: show that QGIS is busy
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            result = self.build_layout(options)
        except (LayoutBuildError, ValueError) as err:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(
                self, translate("DlgMain", "Layout not created"), str(err)
            )
            return
        QApplication.restoreOverrideCursor()

        self.last_result = result
        self._save_last_options(options)
        for message in result.messages:
            self.log(message=message, log_level=Qgis.MessageLevel.Warning, push=True)
        if self.iface is not None:
            self.iface.openLayoutDesigner(result.layout)
        self.accept()
