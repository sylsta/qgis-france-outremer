#! python3  # noqa: E265

"""
Main dialog of the plugin: choose the territories, the scale, the page and the
decorations, then build the layout and open it in the layout designer.
"""

# standard
import json
import re
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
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
from qgis.PyQt.QtCore import QCoreApplication, Qt, QUrl
from qgis.PyQt.QtGui import QCursor, QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QToolButton,
    QWidget,
)

# project
from carto_france_outremer.__about__ import (
    __icon_path__,
    __title__,
    __uri_homepage__,
)
from carto_france_outremer.core.basemaps import (
    IGN_ORTHOPHOTOS,
    NATURAL_EARTH,
    PLAN_IGN_RASTER,
    PLAN_IGN_VECTOR,
    XYZ_BASEMAPS,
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
    SeaOverflowError,
)
from carto_france_outremer.core.map_language import (
    MapLanguage,
    available_languages,
    language_name,
    relocalize_defaults,
    ui_language,
)
from carto_france_outremer.core.presets import (
    FILE_SUFFIX,
    PresetError,
    PresetStore,
    options_from_dict,
    options_to_dict,
    read_preset_file,
    write_preset_file,
)
from carto_france_outremer.core.territories import (
    GROUP_COM,
    GROUP_DROM,
    default_inset_order,
    insert_at_default_place,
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

# user guide: Read the Docs sends /page/ to the default version of the documentation
GUIDE_PAGE = "page/usage/guide.html"
# section of the guide on each tab (anchors made from the headings of the page)
GUIDE_SECTIONS = {
    "tab_territories": "onglet-territoires",
    "tab_scale_layout": "onglet-echelle-et-disposition",
    "tab_decorations": "onglet-habillage",
    "tab_basemap": "onglet-fond-de-carte",
}

# ############################################################################
# ########## Functions #############
# ##################################


@contextmanager
def _wait_cursor():
    """Show the wait cursor, and restore the cursor whatever happens."""
    QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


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
        # names of the territories in the language of QGIS, not of the map
        self.names = MapLanguage(ui_language(), strict=False)
        self.territory_checkboxes: dict[str, QCheckBox] = {}
        self.default_order = default_inset_order(self.territories)
        self.last_result: LayoutBuildResult | None = None
        self.preset_store = PresetStore()

        self.setWindowTitle(f"{__title__} - {self.windowTitle()}")
        self.setWindowIcon(QIcon(str(__icon_path__)))

        self._fill_territories()
        self._fill_scale_and_layout()
        self._fill_decorations()
        self._fill_basemaps()
        self._fill_presets()
        self._fill_languages()

        self.btn_create = self.btn_box.addButton(
            translate("DlgMain", "Create layout"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.btn_create.setDefault(True)
        for button in (self.btn_help, self.btn_help_top):
            button.setIcon(QgsApplication.getThemeIcon("mActionHelpContents.svg"))
            button.clicked.connect(self.open_help)
        self.btn_box.accepted.connect(self.create_layout)
        self.btn_box.rejected.connect(self.reject)
        self.chk_legend.toggled.connect(self._update_enabled_widgets)
        self.chk_lock_layers.toggled.connect(self._update_enabled_widgets)
        self.cbb_map_theme.currentIndexChanged.connect(self._update_enabled_widgets)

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
        self.cbb_corsica.currentIndexChanged.connect(self._corsica_changed)

        for group, grid in ((GROUP_DROM, self.lyt_drom), (GROUP_COM, self.lyt_com)):
            for index, territory in enumerate(
                territories_by_group(self.territories, group)
            ):
                checkbox = QCheckBox(self.names.territory_name(territory.id), self)
                checkbox.setObjectName(f"chk_{territory.id}")
                grid.addWidget(checkbox, index // 2, index % 2)
                self.territory_checkboxes[territory.id] = checkbox
                checkbox.toggled.connect(partial(self._territory_toggled, territory.id))

        self.btn_inset_up.setIcon(QgsApplication.getThemeIcon("mActionArrowUp.svg"))
        self.btn_inset_down.setIcon(QgsApplication.getThemeIcon("mActionArrowDown.svg"))
        self.btn_inset_up.clicked.connect(partial(self.move_inset, -1))
        self.btn_inset_down.clicked.connect(partial(self.move_inset, 1))
        self.btn_inset_default_order.clicked.connect(self.reset_inset_order)
        # as wide as the longest name, whatever the font
        self.lst_inset_order.ensurePolished()
        self.set_inset_order(self.default_order)
        self.lst_inset_order.setMinimumWidth(
            self.lst_inset_order.sizeHintForColumn(0)
            + 2 * self.lst_inset_order.frameWidth()
            + 4
        )
        self.lst_inset_order.clear()

        polynesia = self.territories.get(POLYNESIA_ID)
        self.cbb_polynesia_view.addItem(translate("DlgMain", "Whole territory"), None)
        if polynesia:
            for view_id in polynesia.views:
                name = self.names.territory_name(POLYNESIA_ID, view_id)
                self.cbb_polynesia_view.addItem(name, view_id)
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
            (translate("DlgMain", "Over the main map, in the sea"), Arrangement.SEA),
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
        for basemap in XYZ_BASEMAPS.values():
            self.cbb_basemap.addItem(basemap.name, basemap.id)
        for label, style_id in (
            (translate("DlgMain", "Neutral grey"), "grey"),
            (translate("DlgMain", "Blue sea"), "blue"),
            (translate("DlgMain", "Dark"), "dark"),
        ):
            self.cbb_basemap_style.addItem(label, style_id)
        self.cbb_basemap.currentIndexChanged.connect(self._update_basemap_info)

    def _fill_languages(self) -> None:
        """Map languages: English and those of the translation files."""
        for code in available_languages():
            self.cbb_language.addItem(f"{language_name(code)} ({code})", code)
        self._language = self.cbb_language.currentData()
        self.cbb_language.currentIndexChanged.connect(self._language_changed)

    def _language_changed(self) -> None:
        """Texts still holding the defaults of the old language take the new ones."""
        new = self.cbb_language.currentData()
        if new is None or new == self._language:
            return
        options = relocalize_defaults(self.options(), self._language)
        self.le_title.setText(options.title)
        self.le_sources.setText(options.sources)
        self.le_author.setText(options.author)
        self.le_legend_title.setText(options.legend_title)
        self._language = new

    def _fill_presets(self) -> None:
        """Preset list, save button and preset menu."""
        self.btn_preset_save.setIcon(QgsApplication.getThemeIcon("mActionFileSave.svg"))
        self.btn_preset_save.clicked.connect(self._ask_save_preset)
        menu = QMenu(self)
        self.act_preset_update = menu.addAction(
            translate("DlgMain", "Update the selected preset")
        )
        self.act_preset_update.triggered.connect(self._update_selected_preset)
        self.act_preset_rename = menu.addAction(translate("DlgMain", "Rename..."))
        self.act_preset_rename.triggered.connect(self._ask_rename_preset)
        self.act_preset_delete = menu.addAction(translate("DlgMain", "Delete"))
        self.act_preset_delete.triggered.connect(self._ask_delete_preset)
        menu.addSeparator()
        menu.addAction(translate("DlgMain", "Import presets...")).triggered.connect(
            self._ask_import_presets
        )
        self.act_preset_export = menu.addAction(
            translate("DlgMain", "Export presets...")
        )
        self.act_preset_export.triggered.connect(self._ask_export_presets)
        self.btn_preset_menu.setMenu(menu)
        self.btn_preset_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.cbb_preset.activated.connect(self._apply_selected_preset)
        self.refresh_presets()

    # -- Order of the inset maps ---------------------------------------------------

    def inset_order(self) -> list[str]:
        """Territory ids of the inset maps, in the order of the list."""
        return [
            self.lst_inset_order.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.lst_inset_order.count())
        ]

    def set_inset_order(self, territory_ids: list[str]) -> None:
        current = self.lst_inset_order.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current else None
        self.lst_inset_order.clear()
        for territory_id in territory_ids:
            item = QListWidgetItem(self.names.territory_name(territory_id))
            item.setData(Qt.ItemDataRole.UserRole, territory_id)
            self.lst_inset_order.addItem(item)
            if territory_id == selected:
                self.lst_inset_order.setCurrentItem(item)

    def _show_inset(self, territory_id: str, shown: bool) -> None:
        """Add a territory to the order at its default place, or remove it."""
        order = self.inset_order()
        if shown:
            order = insert_at_default_place(order, territory_id, self.default_order)
        else:
            order = [i for i in order if i != territory_id]
        self.set_inset_order(order)

    def _territory_toggled(self, territory_id: str, checked: bool) -> None:
        self._show_inset(territory_id, checked)

    def _corsica_changed(self) -> None:
        self._show_inset("corse", self.cbb_corsica.currentData() == CORSICA_INSET)

    def move_inset(self, step: int) -> None:
        """Move the selected inset up (-1) or down (+1)."""
        row = self.lst_inset_order.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.lst_inset_order.count():
            return
        item = self.lst_inset_order.takeItem(row)
        self.lst_inset_order.insertItem(target, item)
        self.lst_inset_order.setCurrentRow(target)

    def reset_inset_order(self) -> None:
        """Put the insets back in the default order."""
        rank = {tid: index for index, tid in enumerate(self.default_order)}
        self.set_inset_order(
            sorted(self.inset_order(), key=lambda tid: rank.get(tid, len(rank)))
        )

    # -- Presets -------------------------------------------------------------------

    def refresh_presets(self, selected: str | None = None) -> None:
        """List the stored presets and select one of them (or none)."""
        self.cbb_preset.blockSignals(True)
        self.cbb_preset.clear()
        self.cbb_preset.addItem(translate("DlgMain", "(no preset)"), None)
        names = self.preset_store.names()
        for name in names:
            self.cbb_preset.addItem(name, name)
        self._select_data(self.cbb_preset, selected if selected in names else None)
        self.cbb_preset.blockSignals(False)
        self._update_preset_actions()

    def selected_preset(self) -> str | None:
        return self.cbb_preset.currentData()

    def _update_preset_actions(self) -> None:
        selected = self.selected_preset() is not None
        self.act_preset_update.setEnabled(selected)
        self.act_preset_rename.setEnabled(selected)
        self.act_preset_delete.setEnabled(selected)
        self.act_preset_export.setEnabled(self.cbb_preset.count() > 1)

    def _apply_selected_preset(self) -> None:
        name = self.selected_preset()
        self._update_preset_actions()
        if name is None:
            return
        try:
            self.apply_options(self.preset_store.get(name))
        except PresetError as err:
            self._warn(str(err))

    def save_preset(self, name: str) -> None:
        """Store the current options under a name and select that preset."""
        name = name.strip()
        self.preset_store.save(name, self.options())
        self.refresh_presets(name)

    def delete_preset(self, name: str) -> None:
        self.preset_store.delete(name)
        self.refresh_presets()

    def rename_preset(self, old_name: str, new_name: str) -> None:
        self.preset_store.rename(old_name, new_name)
        self.refresh_presets(new_name.strip())

    def import_preset_file(self, path: Path, replace: bool) -> tuple[list, list]:
        """Add the presets of a file.

        :param replace: replace the presets of the same name; otherwise keep them
        :return: names added, names replaced
        """
        result = self.preset_store.import_presets(read_preset_file(path), replace)
        self.refresh_presets(self.selected_preset())
        return result

    def export_preset_file(self, path: Path) -> None:
        """Write every stored preset to a file."""
        write_preset_file(path, self.preset_store.load())

    def _warn(self, message: str) -> None:
        QMessageBox.warning(self, translate("DlgMain", "Presets"), message)

    def _ask_name(self, title: str, name: str) -> str | None:
        """Ask a preset name; None if cancelled or empty."""
        name, accepted = QInputDialog.getText(
            self, title, translate("DlgMain", "Preset name:"), text=name
        )
        name = name.strip()
        return name if accepted and name else None

    def _confirm_replace(self, name: str) -> bool:
        message = translate("DlgMain", "A preset named {} already exists. Replace it?")
        answer = QMessageBox.question(
            self, translate("DlgMain", "Presets"), message.format(name)
        )
        return answer == QMessageBox.StandardButton.Yes

    def _ask_save_preset(self) -> None:
        current = self.selected_preset()
        name = self._ask_name(
            translate("DlgMain", "Save as a preset"), current or self.le_name.text()
        )
        if not name:
            return
        exists = name != current and name in self.preset_store.load()
        if exists and not self._confirm_replace(name):
            return
        self.save_preset(name)

    def _update_selected_preset(self) -> None:
        name = self.selected_preset()
        if name is not None:
            self.save_preset(name)

    def _ask_rename_preset(self) -> None:
        old_name = self.selected_preset()
        if old_name is None:
            return
        new_name = self._ask_name(translate("DlgMain", "Rename the preset"), old_name)
        if not new_name or new_name == old_name:
            return
        exists = new_name in self.preset_store.load()
        if exists and not self._confirm_replace(new_name):
            return
        try:
            self.rename_preset(old_name, new_name)
        except PresetError as err:
            self._warn(str(err))

    def _ask_delete_preset(self) -> None:
        name = self.selected_preset()
        if name is None:
            return
        message = translate("DlgMain", "Delete the preset {}?")
        answer = QMessageBox.question(
            self, translate("DlgMain", "Presets"), message.format(name)
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.delete_preset(name)

    def _preset_file_filter(self) -> str:
        return translate("DlgMain", "Presets (*{})").format(FILE_SUFFIX)

    def _ask_import_presets(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            translate("DlgMain", "Import presets"),
            "",
            self._preset_file_filter(),
        )
        if not path:
            return
        try:
            imported = read_preset_file(Path(path))
        except PresetError as err:
            self._warn(str(err))
            return
        existing = sorted(set(imported) & set(self.preset_store.load()))
        replace = False
        if existing:
            message = translate("DlgMain", "These presets already exist: {}. Replace them? (No: keep the existing presets and import the others)")  # fmt: skip
            answer = QMessageBox.question(
                self,
                translate("DlgMain", "Import presets"),
                message.format(", ".join(existing)),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                return
            replace = answer == QMessageBox.StandardButton.Yes
        added, replaced = self.import_preset_file(Path(path), replace)
        message = translate("DlgMain", "Presets imported: {} added, {} replaced.")
        self.log(
            message=message.format(len(added), len(replaced)),
            log_level=Qgis.MessageLevel.Success,
            push=True,
        )

    def _ask_export_presets(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            translate("DlgMain", "Export presets"),
            f"presets{FILE_SUFFIX}",
            self._preset_file_filter(),
        )
        if not path:
            return
        if not path.endswith(FILE_SUFFIX):
            path += FILE_SUFFIX
        try:
            self.export_preset_file(Path(path))
        except PresetError as err:
            self._warn(str(err))

    # -- Widgets state -------------------------------------------------------------

    def _update_basemap_info(self) -> None:
        basemap_id = self.cbb_basemap.currentData()
        ign = translate("DlgMain", "IGN Geoplateforme, Licence Ouverte 2.0. Covers hexagonal France, Corsica, the DROM, Saint-Pierre-et-Miquelon, Saint-Martin and Saint-Barthelemy, not the COM of the Pacific. Needs a network connection.")  # fmt: skip
        raster = translate("DlgMain", "Raster tiles can look blurry when printed: prefer the vector tiles.")  # fmt: skip
        natural_earth = translate("DlgMain", "Natural Earth countries at 1:10m, public domain. Downloaded once (about 5 MB) and kept in the profile cache. The sea is the background colour of the maps.")  # fmt: skip
        infos = {
            None: translate("DlgMain", "The maps show the layers of the project only."),
            NATURAL_EARTH: natural_earth,
            PLAN_IGN_VECTOR: ign,
            PLAN_IGN_RASTER: f"{ign} {raster}",
            IGN_ORTHOPHOTOS: ign,
        }
        xyz = XYZ_BASEMAPS.get(basemap_id)
        if xyz is not None:
            open_data = translate("DlgMain", "Raster tiles of the whole world, from OpenStreetMap data (ODbL). Needs a network connection; raster tiles can look blurry when printed.")  # fmt: skip
            esri = translate("DlgMain", "Raster tiles of the whole world by Esri. The terms of use of Esri apply: an ArcGIS account may be required, in particular for commercial use. Check that your use is allowed. Needs a network connection.")  # fmt: skip
            overlay = translate("DlgMain", "Transparent layer (names, boundaries) meant to go over another layer of the project.")  # fmt: skip
            info = esri if xyz.family == "esri" else open_data
            infos[basemap_id] = f"{info} {overlay}" if xyz.overlay else info
        self.lbl_basemap_info.setText(infos.get(basemap_id, ""))
        self.cbb_basemap_style.setEnabled(basemap_id == NATURAL_EARTH)

    def _update_scale_help(self) -> None:
        common = translate("DlgMain", "Every map at the same scale, with a single scale bar: sizes can be compared, but small islands become tiny.")  # fmt: skip
        independent = translate("DlgMain", "Every inset map framed on its own, with its own scale bar.")  # fmt: skip
        mixed = translate("DlgMain", "Hexagonal France, Corsica and the DROM at a common scale, the COM framed on their own with their own scale bar.")  # fmt: skip
        helps = {
            ScaleMode.COMMON.value: common,
            ScaleMode.INDEPENDENT.value: independent,
            ScaleMode.MIXED.value: mixed,
        }
        self.lbl_scale_help.setText(helps.get(self.cbb_scale_mode.currentData(), ""))

    def _update_enabled_widgets(self) -> None:
        polynesia = self.territory_checkboxes.get(POLYNESIA_ID)
        self.cbb_polynesia_view.setEnabled(bool(polynesia and polynesia.isChecked()))
        legend = self.chk_legend.isChecked()
        self.le_legend_title.setEnabled(legend)
        self.lst_legend_layers.setEnabled(legend)
        # a map theme already decides the layers and their styles
        lock = self.cbb_map_theme.currentData() is None
        self.chk_lock_layers.setEnabled(lock)
        self.chk_lock_styles.setEnabled(lock and self.chk_lock_layers.isChecked())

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
        # in the chosen order; Corsica is listed only when it is in an inset
        territories = self.inset_order()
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
            language=self.cbb_language.currentData() or LayoutOptions.language,
            sources=self.le_sources.text(),
            author=self.le_author.text(),
            html_labels=self.chk_html_labels.isChecked(),
            show_legend=self.chk_legend.isChecked(),
            legend_title=self.le_legend_title.text(),
            legend_layers=legend_layers,
            map_theme=self.cbb_map_theme.currentData(),
            lock_layers=self.chk_lock_layers.isChecked(),
            lock_styles=self.chk_lock_styles.isChecked(),
            basemap=self.cbb_basemap.currentData(),
            basemap_style=self.cbb_basemap_style.currentData(),
            fit_page_to_content=self.chk_fit_page.isChecked(),
        )

    def apply_options(self, options: LayoutOptions) -> None:
        """Show options in the widgets (layers and themes are not restored)."""
        for territory_id, checkbox in self.territory_checkboxes.items():
            checkbox.setChecked(territory_id in options.territories)
        self._select_data(self.cbb_corsica, options.corsica)
        # the order of the options, then any inset missing from it at its place
        shown = [
            territory_id
            for territory_id, checkbox in self.territory_checkboxes.items()
            if checkbox.isChecked()
        ]
        if options.corsica == CORSICA_INSET:
            shown.append("corse")
        order = [i for i in dict.fromkeys(options.territories) if i in shown]
        for territory_id in shown:
            order = insert_at_default_place(order, territory_id, self.default_order)
        self.set_inset_order(order)
        self._select_data(self.cbb_polynesia_view, options.views.get(POLYNESIA_ID))
        self._select_data(self.cbb_scale_mode, ScaleMode(options.scale_mode).value)
        self._select_data(self.cbb_arrangement, Arrangement(options.arrangement).value)
        self._select_data(self.cbb_page_format, options.page_format)
        self._select_data(self.cbb_orientation, Orientation(options.orientation).value)
        self._select_data(self.cbb_language, options.language)
        self._language = self.cbb_language.currentData()
        self.le_name.setText(options.name)
        self.le_title.setText(options.title)
        self.le_sources.setText(options.sources)
        self.le_author.setText(options.author)
        self.chk_html_labels.setChecked(options.html_labels)
        self.chk_lock_layers.setChecked(options.lock_layers)
        self.chk_lock_styles.setChecked(options.lock_styles)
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
            # first use: the maps in the language of QGIS if the plugin has it
            locale = QgsSettings().value("locale/userLocale", "", type=str)[:2]
            languages = available_languages()
            language = locale if locale in languages else LayoutOptions.language
            return relocalize_defaults(
                replace(LayoutOptions(), language=language), LayoutOptions.language
            )
        try:
            # layer ids and map themes belong to one project: not restored
            return options_from_dict(json.loads(raw))
        except (PresetError, ValueError):
            return LayoutOptions()

    @staticmethod
    def _save_last_options(options: LayoutOptions) -> None:
        QgsSettings().setValue(SETTINGS_KEY, json.dumps(options_to_dict(options)))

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

    def ask_sea_overflow(self, count: int) -> bool:
        """Ask whether the insets that do not fit in the sea may go in a column."""
        message = translate("DlgMain", "{} inset map(s) do not fit in the sea, even with the main map zoomed out. Put them in a column on the left of the main map?")  # fmt: skip
        answer = QMessageBox.question(
            self,
            translate("DlgMain", "Insets in the sea"),
            message.format(count),
        )
        return answer == QMessageBox.StandardButton.Yes

    def help_url(self) -> QUrl:
        """Address of the user guide, at the section of the current tab."""
        section = GUIDE_SECTIONS[self.tab_main.currentWidget().objectName()]
        return QUrl(f"{__uri_homepage__.rstrip('/')}/{GUIDE_PAGE}#{section}")

    def open_help(self) -> None:
        """Open the user guide in the web browser."""
        QDesktopServices.openUrl(self.help_url())

    def create_layout(self) -> None:
        """Build the layout from the widgets and open it in the layout designer."""
        options = self.options()
        attempt = options
        while True:
            try:
                # the first use of Natural Earth downloads it: show that QGIS is busy
                with _wait_cursor():
                    result = self.build_layout(attempt)
            except SeaOverflowError as err:
                if self.ask_sea_overflow(err.count):
                    attempt = replace(attempt, sea_overflow=True)
                    continue
                return
            except (LayoutBuildError, ValueError) as err:
                QMessageBox.warning(
                    self, translate("DlgMain", "Layout not created"), str(err)
                )
                return
            break

        self.last_result = result
        self._save_last_options(options)
        for message in result.messages:
            self.log(message=message, log_level=Qgis.MessageLevel.Warning, push=True)
        if self.iface is not None:
            self.iface.openLayoutDesigner(result.layout)
        self.accept()
