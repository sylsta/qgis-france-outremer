"""Photograph the plugin; runs inside QGIS.

Started by ``screenshots.py`` (``qgis --code``), never by hand: it refuses any other
profile than the throw-away one made for it.

Each picture is a method of :class:`Studio` registered with ``@shot``: to add one, write
a method that brings the plugin to the wanted state and calls ``dialog``, ``tab``,
``panel`` or ``designer``. A window gives two pictures: QGIS as a whole with the window
over it, which has the size asked, to the pixel, and the window alone (``-window``). So
does a panel (``-panel``). A picture that fails is reported and does not stop the next
ones.
"""

# standard
import json
import os
import time
import traceback
from dataclasses import replace
from pathlib import Path

# PyQGIS
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsLayoutExporter,
    QgsLayoutItemGroup,
    QgsMarkerSymbol,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsRendererCategory,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QPoint, QRect, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QLineEdit,
    QScrollArea,
    QTreeView,
    QWidget,
)
from qgis.utils import iface, plugins

# ############################################################################
# ########## Globals ###############
# ##################################

ORDER = json.loads(os.environ.get("CARTO_FRANCE_OUTREMER_SCREENSHOTS", "{}"))

# seconds left to the maps before the picture is taken as it is
WAIT = 60

# around a window shown over QGIS, in pixels: the margin left to QGIS, and the height of
# the title drawn (that of the system is not ours)
MARGIN = 24
TITLE = 30

# long side of the pages exported alone, in pixels
PAGE_SIZE = 1500

# the pictures, in order: (name, method)
SHOTS = []

# invented survey: one site near each of these towns, with an invented state
SITES = (
    (3.06, 50.63, 2),  # Lille
    (2.30, 49.89, 0),  # Amiens
    (1.10, 49.44, 1),  # Rouen
    (-0.37, 49.18, 2),  # Caen
    (-1.62, 49.63, 0),  # Cherbourg
    (4.03, 49.26, 1),  # Reims
    (6.18, 49.12, 1),  # Metz
    (7.75, 48.57, 2),  # Strasbourg
    (2.35, 48.85, 2),  # Paris
    (4.07, 48.30, 0),  # Troyes
    (1.49, 48.45, 1),  # Chartres
    (0.20, 48.00, 0),  # Le Mans
    (-1.68, 48.11, 2),  # Rennes
    (-4.10, 48.00, 1),  # Quimper
    (-3.05, 48.52, 0),  # Saint-Brieuc
    (-1.55, 47.22, 2),  # Nantes
    (0.69, 47.39, 1),  # Tours
    (2.40, 47.08, 0),  # Bourges
    (5.04, 47.32, 2),  # Dijon
    (6.02, 47.24, 1),  # Besançon
    (-1.15, 46.16, 1),  # La Rochelle
    (0.34, 46.58, 0),  # Poitiers
    (1.26, 45.83, 1),  # Limoges
    (3.08, 45.78, 2),  # Clermont-Ferrand
    (4.84, 45.76, 2),  # Lyon
    (6.13, 45.90, 0),  # Annecy
    (5.72, 45.19, 1),  # Grenoble
    (-0.58, 44.84, 2),  # Bordeaux
    (0.72, 45.18, 0),  # Périgueux
    (2.57, 44.35, 1),  # Rodez
    (4.89, 44.93, 0),  # Valence
    (6.08, 44.56, 1),  # Gap
    (-0.37, 43.30, 1),  # Pau
    (1.44, 43.60, 2),  # Toulouse
    (3.88, 43.61, 2),  # Montpellier
    (2.89, 42.70, 0),  # Perpignan
    (5.37, 43.30, 1),  # Marseille
    (7.26, 43.70, 0),  # Nice
    (8.74, 41.93, 1),  # Ajaccio
    (9.45, 42.70, 0),  # Bastia
    (-61.73, 16.00, 1),  # Basse-Terre
    (-61.50, 16.25, 2),  # Pointe-à-Pitre
    (-61.06, 14.62, 1),  # Fort-de-France
    (-60.96, 14.74, 0),  # Le Robert
    (-52.32, 4.93, 2),  # Cayenne
    (-54.03, 5.49, 0),  # Saint-Laurent-du-Maroni
    (-52.65, 5.16, 1),  # Kourou
    (55.45, -20.89, 2),  # Saint-Denis
    (55.48, -21.33, 1),  # Saint-Pierre
    (45.23, -12.78, 1),  # Mamoudzou
    (45.10, -12.80, 0),  # Sada
    (166.45, -22.27, 1),  # Nouméa
    (164.86, -21.06, 0),  # Koné
    (-149.57, -17.54, 1),  # Papeete
)

# extent of metropolitan France in the QGIS window (EPSG:2154)
FRANCE = QgsRectangle(60000, 6020000, 1290000, 7130000)

# ############################################################################
# ########## Functions #############
# ##################################


def shot(name):
    """Register a method of Studio as the picture of this name."""

    def register(method):
        SHOTS.append((name, method))
        return method

    return register


def pump(seconds=0.3):
    """Let QGIS work (events, drawing of the maps)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def text(french, english):
    """The invented texts: French, or English for every other language."""
    return french if ORDER["lang"] == "fr" else english


# ############################################################################
# ########## Classes ###############
# ##################################


class Studio:
    """The plugin, its invented survey, and the camera."""

    def __init__(self):
        self.out = Path(ORDER["out"])
        self.scale = ORDER["scale"]
        self.taken, self.failed, self.notes = [], [], []
        self.finished = False
        self.current = ""
        self.main = iface.mainWindow()
        self.canvas = iface.mapCanvas()
        self.project = QgsProject.instance()
        self.plugin = plugins["carto_france_outremer"]

    # -- Camera --------------------------------------------------------------------

    def photograph(self, widget):
        """The picture of a widget: one pixel per point (times --scale), even on a
        screen that has two (macOS, Windows at 150 %)."""
        size = widget.size() * self.scale
        image = QImage(size, QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(self.scale)
        image.fill(widget.palette().color(QPalette.ColorRole.Window))
        widget.render(image)
        return image

    def draw_menus(self, image, widget, menus, origin=QPoint(0, 0)):  # noqa: B008
        """Draw the open menus of a widget, which are windows apart.

        :param origin: place of the widget on the image
        :return: rectangles of the menus on the image
        """
        places = []
        painter = QPainter(image)
        for menu in menus:
            place = widget.mapFromGlobal(menu.mapToGlobal(QPoint(0, 0))) + origin
            painter.drawImage(place, self.photograph(menu))
            places.append(QRect(place, menu.size()))
        painter.end()
        return places

    def hold_size(self, window=None):
        """Give a window the size asked."""
        window = window or self.main
        size = QSize(*ORDER["size"])
        window.setFixedSize(size)
        pump()
        if window.size() != size:
            got = window.size()
            raise RuntimeError(
                f"window of {got.width()}x{got.height()}: screen too small? (--hidden)"
            )

    def save(self, image, suffix=""):
        """Write an image under the current name."""
        name = f"{self.current}{suffix}.png"
        if image.isNull() or not image.save(str(self.out / name)):
            raise OSError(f"cannot write {name}")
        self.taken.append(name)
        self.write_report()

    def save_over_qgis(self, window, menus=()):
        """Write a window in the middle of the QGIS window, with its title, then the
        window alone."""
        image = self.photograph(self.main)
        inside = self.photograph(window)
        width, height = window.width(), window.height()
        left = (self.main.width() - width) // 2
        # a menu may go past the right edge of its window: make room for it
        for menu in menus:
            right = window.mapFromGlobal(menu.mapToGlobal(QPoint(menu.width(), 0))).x()
            left = min(left, self.main.width() - MARGIN - right)
        left = max(left, MARGIN)
        top = (self.main.height() - height - TITLE) // 2
        frame = QRect(left, top, width, height + TITLE)
        colors = window.palette()
        painter = QPainter(image)
        painter.fillRect(self.main.rect(), QColor(0, 0, 0, 70))
        painter.fillRect(frame.adjusted(-1, -1, 1, 1), QColor(0, 0, 0, 140))
        painter.fillRect(frame, colors.color(QPalette.ColorRole.Window).darker(112))
        painter.setPen(colors.color(QPalette.ColorRole.WindowText))
        painter.setFont(window.font())
        painter.drawText(
            QRect(left, top, width, TITLE),
            Qt.AlignmentFlag.AlignCenter,
            window.windowTitle(),
        )
        origin = QPoint(left, top + TITLE)
        painter.drawImage(origin, inside)
        painter.end()
        alone = frame.adjusted(-1, -1, 1, 1)
        for place in self.draw_menus(image, window, menus, origin):
            alone = alone.united(place)
        self.save(image)
        corner, size = alone.topLeft() * self.scale, alone.size() * self.scale
        self.save(image.copy(QRect(corner, size)), "-window")

    def settle(self):
        """Wait for the map, and close the notices of QGIS."""
        pump()
        end = time.monotonic() + WAIT
        while self.canvas.isDrawing() and time.monotonic() < end:
            pump(0.2)
        iface.messageBar().clearWidgets()
        self.main.statusBar().clearMessage()
        pump()

    def fit(self, window, size=None):
        """Keep a window inside the picture."""
        room = QSize(
            self.main.width() - 2 * MARGIN, self.main.height() - 2 * MARGIN - TITLE
        )
        wanted = QSize(*size) if size else window.size()
        window.resize(wanted.boundedTo(room))
        pump(0.6)
        if window.width() > room.width() or window.height() > room.height():
            self.note(f"window larger than the picture: {window.windowTitle()}")

    def dialog(self, opening, prepare=None, size=None):
        """The window opened by a function over QGIS, closed without saving.

        The windows are modal: ``opening`` only returns once they are closed, so that a
        timer takes the picture meanwhile.

        :param opening: function that opens the window
        :param prepare: function that brings the window to the wanted state; it may
            return the menus it opened, to be shown on the picture
        :param size: size of the window, if not its own
        """
        self.hold_size()
        self.settle()
        problem, seen = [], []

        def look():
            window = QApplication.activeModalWidget()
            if window is None or seen:
                return
            seen.append(window)
            menus = []
            try:
                self.fit(window, size)
                menus = (prepare(window) if prepare else None) or []
                pump(0.6)
                self.save_over_qgis(window, menus)
            except Exception as err:  # noqa: BLE001 - said by the caller
                problem.append(err)
            finally:
                for menu in menus:
                    menu.close()
                window.reject() if isinstance(window, QDialog) else window.close()

        timer = QTimer()
        timer.timeout.connect(look)
        timer.start(300)
        try:
            opening()
        finally:
            timer.stop()
        if problem:
            raise problem[0]
        if not seen:
            raise RuntimeError("the window did not open")

    def note(self, reason):
        """Something to look at on a picture that was taken."""
        self.notes.append((self.current, reason))

    def write_report(self):
        """After each picture: a crash of QGIS leaves what was done."""
        done = {
            "taken": self.taken,
            "notes": self.notes,
            "failed": self.failed,
            "finished": self.finished,
        }
        Path(ORDER["report"]).write_text(
            json.dumps(done, ensure_ascii=False), encoding="utf-8"
        )

    # -- Set-up --------------------------------------------------------------------

    def add_sites(self):
        """A layer of points that does not exist, in three classes."""
        layer = QgsVectorLayer(
            "Point?crs=EPSG:4326&field=state:integer",
            text("Enquête (données fictives)", "Survey (invented data)"),
            "memory",
        )
        features = []
        for lon, lat, state in SITES:
            feature = QgsFeature(layer.fields())
            feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(lon, lat)))
            feature.setAttributes([state])
            features.append(feature)
        layer.dataProvider().addFeatures(features)
        layer.updateExtents()
        labels = (
            ("#7570b3", text("En projet", "Planned")),
            ("#d95f02", text("En cours", "In progress")),
            ("#1b9e77", text("Terminé", "Completed")),
        )
        layer.setRenderer(
            QgsCategorizedSymbolRenderer(
                "state",
                [
                    QgsRendererCategory(
                        state,
                        QgsMarkerSymbol.createSimple(
                            {
                                "name": "circle",
                                "size": "2.6",
                                "color": color,
                                "outline_color": "white",
                                "outline_width": "0.2",
                            }
                        ),
                        label,
                    )
                    for state, (color, label) in enumerate(labels)
                ],
            )
        )
        layer.setCustomProperty("skipMemoryLayersCheck", 1)
        self.project.addMapLayer(layer)

    def prepare(self):
        """The window, the map and the presets, before the first picture."""
        from carto_france_outremer.core.basemaps import NATURAL_EARTH, load_basemap
        from carto_france_outremer.core.presets import PresetStore

        if ORDER["theme"]:
            QgsApplication.setUITheme(ORDER["theme"])
        if ORDER["font_size"]:
            font = QApplication.font()
            font.setPointSize(ORDER["font_size"])
            QApplication.setFont(font)
        iface.newProject(False)
        self.main.showNormal()
        self.hold_size()
        for dock in self.main.findChildren(QDockWidget):
            dock.setVisible(dock.objectName() == "Layers")
        layers = self.main.findChild(QDockWidget, "Layers")
        width = round(ORDER["size"][0] * 0.25)
        self.main.resizeDocks([layers], [width], Qt.Orientation.Horizontal)
        self.add_sites()
        # the basemap of the pictures, shown in the QGIS window too
        basemap = load_basemap(self.project, NATURAL_EARTH, "blue")
        self.canvas.setCanvasColor(QColor(basemap.background_color))
        # the first layer of a project gives it its CRS and extent, a moment later
        pump(1)
        self.project.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
        pump()
        self.canvas.setExtent(FRANCE)
        self.canvas.refresh()

        self.store = PresetStore()
        a4 = text("DROM seuls A4", "DROM only A4")
        self.preset = "France + COM A3"
        self.store.save(a4, self.options())
        self.store.save(self.preset, self.with_com())
        pump(1)

    def options(self, **changes):
        """Options of the pictures: the defaults, with a title and a basemap."""
        from carto_france_outremer.core.basemaps import NATURAL_EARTH
        from carto_france_outremer.core.layout_builder import (
            CORSICA_MOVED,
            LayoutOptions,
        )
        from carto_france_outremer.core.map_language import relocalize_defaults

        options = replace(LayoutOptions(), language=ORDER["lang"])
        options = relocalize_defaults(options, LayoutOptions.language)
        texts = {
            "name": text("France et outre-mer", "France and overseas"),
            "title": text("Avancement de l'enquête", "Progress of the survey"),
            "sources": text(
                "Sources : enquête fictive, 2026", "Sources: invented survey, 2026"
            ),
            "author": text("Auteur : Camille Martin", "Author: Camille Martin"),
            "corsica": CORSICA_MOVED,
            "basemap": NATURAL_EARTH,
            "basemap_style": "blue",
        }
        return replace(options, **{**texts, **changes})

    def with_com(self):
        """Options with every territory, each at its own scale."""
        from carto_france_outremer.core.composition import ScaleMode

        return self.options(
            territories=self.everyone(),
            scale_mode=ScaleMode.INDEPENDENT,
            page_format="A3",
        )

    @staticmethod
    def everyone():
        """Every DROM and COM, in the default order."""
        from carto_france_outremer.core.territories import (
            default_inset_order,
            load_territories,
        )

        return [i for i in default_inset_order(load_territories()) if i != "corse"]

    # -- The plugin ----------------------------------------------------------------

    def tab(self, name, options, prepare=None):
        """The main window of the plugin, on one of its tabs."""

        def bring(window):
            window.apply_options(options)
            window.tab_main.setCurrentWidget(getattr(window, name))
            return prepare(window) if prepare else None

        self.dialog(self.plugin.open_main_dialog, bring)

    def new_window(self):
        """The main window of the plugin, not shown: to open the windows it asks."""
        from carto_france_outremer.gui.dlg_main import DlgMain

        return DlgMain(iface=iface, parent=self.main)

    def panel(self, widget, window=None):
        """The whole window as it is, then one of its panels alone."""
        self.save(self.photograph(window or self.main))
        self.save(self.photograph(widget), "-panel")

    def designer(self, options, prepare=None):
        """The layout designer on a new layout, then its page alone.

        :param prepare: function that brings the designer to the wanted state, from its
            window and the layout; it returns the panel to show alone instead of the page
        """
        from carto_france_outremer.core.layout_builder import LayoutBuilder

        result = LayoutBuilder(self.project).build(options)
        for message in result.messages:
            self.note(message)
        designer = iface.openLayoutDesigner(result.layout)
        window = designer.window()
        try:
            window.showNormal()
            self.hold_size(window)
            designer.view().zoomFull()
            # the maps are drawn in the background: nothing says when they are done
            pump(4)
            designer.messageBar().clearWidgets()
            pump()
            if prepare:
                widget = prepare(window, result.layout)
                pump(1)
                self.panel(widget, window)
            else:
                self.save(self.photograph(window))
        finally:
            designer.close()
            if prepare:
                self.project.layoutManager().removeLayout(result.layout)
                pump()
        if prepare:
            return
        page = result.layout.pageCollection().page(0).pageSize()
        dpi = PAGE_SIZE * self.scale * 25.4 / max(page.width(), page.height())
        self.save(
            QgsLayoutExporter(result.layout).renderPageToImage(0, dpi=dpi), "-page"
        )
        self.project.layoutManager().removeLayout(result.layout)
        pump()

    # -- Pictures ------------------------------------------------------------------

    @shot("menu")
    def menu(self):
        self.hold_size()
        self.settle()
        bar, plugins_menu = self.main.menuBar(), iface.pluginMenu()
        entry = plugins_menu.menuAction()
        ours = next(
            action
            for action in plugins_menu.actions()
            if action.menu() and self.plugin.action_main in action.menu().actions()
        )
        corner = bar.actionGeometry(entry).bottomLeft()
        plugins_menu.popup(bar.mapToGlobal(corner + QPoint(0, 1)))
        plugins_menu.setActiveAction(ours)
        side = plugins_menu.actionGeometry(ours).topRight()
        ours.menu().popup(plugins_menu.mapToGlobal(side))
        ours.menu().setActiveAction(self.plugin.action_main)
        try:
            pump(0.5)
            image = self.photograph(self.main)
            self.draw_menus(image, self.main, [plugins_menu, ours.menu()])
            self.save(image)
        finally:
            ours.menu().close()
            plugins_menu.close()

    @shot("tab-territories")
    def tab_territories(self):
        self.tab("tab_territories", self.options(territories=self.everyone()))

    @shot("tab-scale")
    def tab_scale(self):
        from carto_france_outremer.core.composition import Arrangement, ScaleMode

        options = self.options(
            scale_mode=ScaleMode.INDEPENDENT, arrangement=Arrangement.SEA
        )
        self.tab("tab_scale_layout", options)

    @shot("tab-texts")
    def tab_texts(self):
        self.tab("tab_decorations", self.options())

    @shot("tab-basemap")
    def tab_basemap(self):
        self.tab("tab_basemap", self.options())

    @shot("basemaps")
    def basemaps(self):
        def unfold(window):
            window.cbb_basemap.showPopup()
            pump()
            return [window.cbb_basemap.view().window()]

        self.tab("tab_basemap", self.options(), unfold)

    @shot("presets")
    def presets(self):
        def unfold(window):
            window.refresh_presets(self.preset)
            button = window.btn_preset_menu
            button.menu().popup(button.mapToGlobal(button.rect().bottomLeft()))
            return [button.menu()]

        self.tab("tab_territories", self.with_com(), unfold)

    @shot("preset-save")
    def preset_save(self):
        window = self.new_window()
        window.apply_options(self.options())
        # wide enough for its title
        self.dialog(window._ask_save_preset, size=(420, 130))
        window.deleteLater()

    @shot("sea-overflow")
    def sea_overflow(self):
        from carto_france_outremer.core.composition import Arrangement, ScaleMode
        from carto_france_outremer.core.layout_builder import (
            LayoutBuilder,
            SeaOverflowError,
        )

        options = self.options(
            territories=self.everyone(),
            arrangement=Arrangement.SEA,
            scale_mode=ScaleMode.COMMON,
        )
        try:
            LayoutBuilder(self.project).build(options, add_to_project=False)
        except SeaOverflowError as err:
            count = err.count
        else:
            raise RuntimeError("every inset fits in the sea: nothing is asked")
        window = self.new_window()
        self.dialog(lambda: window.ask_sea_overflow(count))
        window.deleteLater()

    @shot("messages")
    def messages(self):
        from carto_france_outremer.core.layout_builder import LayoutBuilder

        result = LayoutBuilder(self.project).build(self.options(), add_to_project=False)
        window = self.new_window()
        layers = self.main.findChild(QDockWidget, "Layers")
        layers.hide()  # room for the message on one line
        try:
            self.hold_size()
            self.settle()
            for message in result.messages:
                window.log(
                    message=message, log_level=Qgis.MessageLevel.Warning, push=True
                )
            pump(1)
            self.save(self.photograph(self.main))
            # without its right end, empty: the text stays readable in a page
            bar = self.photograph(iface.messageBar())
            self.save(bar.copy(0, 0, 1020 * self.scale, bar.height()), "-panel")
        finally:
            layers.show()
            self.settle()
            window.deleteLater()

    @shot("layout-group")
    def layout_group(self):
        """A map of the layout is selected with its name and its scale bar."""
        from carto_france_outremer.core.composition import ScaleMode

        def select(window, layout):
            groups = [i for i in layout.items() if isinstance(i, QgsLayoutItemGroup)]
            group = next(g for g in groups if g.id().endswith("Guadeloupe"))
            layout.setSelectedItem(group)
            return window.findChild(QDockWidget, "ItemsDock")

        self.designer(self.options(scale_mode=ScaleMode.INDEPENDENT), select)

    @shot("layout-scale")
    def layout_scale(self):
        """The variable of the common scale, in the properties of the layout."""

        def scroll(window, _layout):
            dock = window.findChild(QDockWidget, "LayoutDock")
            dock.raise_()
            pump()
            # by the name of their class: QGIS does not find them by their type
            widgets = {
                w: w.metaObject().className() for w in dock.findChildren(QWidget)
            }
            editor = next(
                w for w, c in widgets.items() if c == "QgsVariableEditorWidget"
            )
            for widget, name in widgets.items():
                if name.startswith("QgsCollapsibleGroupBox"):
                    widget.setProperty("collapsed", not widget.isAncestorOf(editor))
            pump()
            tree = editor.findChild(QTreeView)
            tree.setColumnWidth(0, 150)
            tree.scrollToBottom()
            for area in dock.findChildren(QScrollArea):
                if area.isAncestorOf(editor):
                    area.verticalScrollBar().setValue(
                        area.verticalScrollBar().maximum()
                    )
            return dock

        self.designer(self.options(), scroll)

    @shot("layout-column")
    def layout_column(self):
        self.designer(self.with_com())

    @shot("layout-common")
    def layout_common(self):
        self.designer(self.options())

    @shot("layout-band")
    def layout_band(self):
        from carto_france_outremer.core.composition import (
            Arrangement,
            Orientation,
            ScaleMode,
        )

        self.designer(
            self.options(
                arrangement=Arrangement.BOTTOM_BAND,
                orientation=Orientation.PORTRAIT,
                scale_mode=ScaleMode.INDEPENDENT,
            )
        )

    @shot("layout-sea")
    def layout_sea(self):
        from carto_france_outremer.core.composition import Arrangement, ScaleMode

        self.designer(
            self.options(arrangement=Arrangement.SEA, scale_mode=ScaleMode.INDEPENDENT)
        )

    @shot("toolbox")
    def toolbox(self):
        """The algorithm in the Processing toolbox."""
        toolbox = getattr(plugins["processing"], "toolbox", None)  # QGIS 3
        name = "ProcessingToolboxDockWidget"  # QGIS 4
        dock = toolbox or self.main.findChild(QDockWidget, name)
        dock.show()
        dock.raise_()
        width = round(ORDER["size"][0] * 0.3)
        self.main.resizeDocks([dock], [width], Qt.Orientation.Horizontal)
        dock.findChild(QLineEdit).setText(text("outre-mer", "overseas"))
        pump(1)
        dock.findChild(QTreeView).expandAll()
        try:
            self.hold_size()
            self.settle()
            self.panel(dock)
        finally:
            dock.hide()

    @shot("processing")
    def processing(self):
        import processing

        self.hold_size()
        self.settle()
        name = "carto_france_outremer:create_layout"
        widget = processing.createAlgorithmDialog(name, {})
        widget.show()
        # its last size and place are restored once it is shown
        pump(1)
        # QGIS 4 puts it inside a window that can be docked
        window = widget.window()
        try:
            self.fit(window, size=(1040, 780))
            self.save_over_qgis(window)
        finally:
            widget.close()

    @shot("settings")
    def settings(self):
        self.dialog(self.plugin.action_settings.trigger, size=(1000, 700))

    # -- Run -----------------------------------------------------------------------

    def run(self):
        """Every picture asked, whatever happens to the others."""
        self.current = "start"
        self.prepare()
        only = [word.lower() for word in ORDER["only"]]
        for name, method in SHOTS:
            if only and not any(word in name for word in only):
                continue
            self.current = name
            try:
                method(self)
            except Exception as err:  # noqa: BLE001 - reported, next one
                traceback.print_exc()
                self.failed.append((name, f"{type(err).__name__}: {err}"))
            self.write_report()
        if not self.taken and not self.failed:
            names = ", ".join(name for name, _method in SHOTS)
            self.failed.append((" ".join(only), f"no such picture among {names}"))


def start():
    """Take the pictures, then leave QGIS at once.

    ``os._exit``: the profile is thrown away, and a normal exit would ask to save the
    project.
    """
    studio = None
    try:
        studio = Studio()
        studio.run()
        studio.finished = True
    except Exception as err:  # noqa: BLE001 - told by screenshots.py
        traceback.print_exc()
        if studio is not None:
            studio.failed.append((studio.current, f"{type(err).__name__}: {err}"))
    finally:
        if studio is not None:
            studio.write_report()
        os._exit(0)


def is_our_profile():
    """True on the throw-away profile only: the script stores presets in it."""
    if not ORDER:
        return False
    active = Path(QgsApplication.qgisSettingsDirPath()).resolve()
    return active == Path(ORDER["profile"]).resolve()


if is_our_profile():
    QTimer.singleShot(3000, start)
else:
    print("screenshots_qgis.py is started by scripts/screenshots.py")
