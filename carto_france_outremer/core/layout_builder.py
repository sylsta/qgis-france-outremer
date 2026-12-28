#! python3  # noqa: E265

"""Build a QGIS print layout of France with its overseas territories as insets.

Every map frame gets the local CRS of its territory, an extent computed by QGIS from
the longitude/latitude bounds of ``territoires.json``, a title and, depending on the
scale mode, its own scale bar. Maps at a common scale share the ``@layout_scale``
layout variable through a data-defined scale.
"""

# standard
import math
from dataclasses import dataclass, field, replace
from html import escape
from pathlib import Path

# PyQGIS
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsExpressionContextUtils,
    QgsFillSymbol,
    QgsGeometry,
    QgsLayoutItem,
    QgsLayoutItemGroup,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPage,
    QgsLayoutItemPolygon,
    QgsLayoutItemPolyline,
    QgsLayoutItemScaleBar,
    QgsLayoutMeasurement,
    QgsLayoutObject,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLayoutUtils,
    QgsLegendRenderer,
    QgsLegendStyle,
    QgsLineSymbol,
    QgsPointXY,
    QgsPrintLayout,
    QgsProject,
    QgsProperty,
    QgsReadWriteContext,
    QgsRectangle,
    QgsRenderContext,
    QgsScaleBarSettings,
    QgsTextFormat,
    QgsTextRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QCoreApplication, QPointF, QRectF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QImage, QPainter, QPolygonF

# project
from carto_france_outremer.core.basemaps import (
    BACKGROUND_PROPERTY,
    BASEMAP_PROPERTY,
    CATALOGUE,
    Basemap,
    BasemapError,
    is_basemap_layer,
    load_basemap,
    show_basemap,
    shown_basemaps,
    theme_with_basemap,
)
from carto_france_outremer.core.composition import (
    Arrangement,
    Composition,
    MapRequest,
    Orientation,
    Rect,
    ScaleMode,
    compose,
    nice_distance,
    page_size,
)
from carto_france_outremer.core.map_language import SOURCE_LANGUAGE, MapLanguage
from carto_france_outremer.core.map_texts import BASEMAP_PREFIX
from carto_france_outremer.core.sea import InsetsDoNotFitError, compose_sea
from carto_france_outremer.core.territories import (
    GROUP_COM,
    Territory,
    TerritoryView,
    load_territories,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# Qt translation function: pylupdate extracts the strings of translate("Context", ...)
translate = QCoreApplication.translate

MM = Qgis.LayoutUnit.Millimeters
WGS84 = "EPSG:4326"
LAYOUT_SCALE_VARIABLE = "layout_scale"
# smallest font size used by QGIS dialogs (points), for an empty legend title
MIN_FONT_SIZE = 1.0
DROM_IDS: tuple[str, ...] = ("guadeloupe", "martinique", "guyane", "reunion", "mayotte")

# where Corsica goes
CORSICA_IN_PLACE = "in_place"  # at its real place, in the main map
CORSICA_MOVED = "moved"  # moved west, closer to the mainland, same scale, no frame
CORSICA_INSET = "inset"  # in its own framed inset, with the other insets
CORSICA_MODES: tuple[str, ...] = (CORSICA_IN_PLACE, CORSICA_MOVED, CORSICA_INSET)

# gap kept between the moved Corsica and the east edge of France, metres
CORSICA_MOVED_GAP_M = 2000.0
# the main map stops this far west of the real Corsica when Corsica is elsewhere
CORSICA_CLEARANCE_M = 10000.0

# names of the maps (points), and room left under those above a frame (mm)
NAME_FONT_SIZE = 7
NAME_GAP_MM = 0.4
# room between a name and the sides of the frame it is in (mm)
NAME_MARGIN_MM = 0.5
# white above the capitals of a name, under its letters that go down, and on each side
NAME_WHITE_ABOVE_MM = 0.6
NAME_WHITE_BELOW_MM = 0.4
NAME_WHITE_SIDE_MM = 1.2
# more than the longest name, to measure it on one line (mm)
NAME_MAX_WIDTH_MM = 120.0

# margins of the page, and space between two maps, or between the title and the maps (mm)
PAGE_MARGIN_MM = 8.0
MAP_GAP_MM = 3.0
# a very long title does not take more than this share of the page
TITLE_MAX_SHARE = 0.25

# space between the sources and the author, at the bottom of the page (mm)
AUTHOR_GAP_MM = 5.0

# the map of the moved Corsica is cut along the coast, this far from it on the page: the
# symbols of the coastal towns are not cut (mm)
CORSICA_COAST_MM = 1.0

# insets in the sea: room for the title of the main map, then its scale bar, in the
# top-right corner of the main frame (mm)
SEA_SCALEBAR_WIDTH = 45.0
SEA_SCALEBAR_HEIGHT = 7.0


def _segment_mode(name: str):
    """Scale bar segment size mode, wherever this QGIS version defines it."""
    for owner, enum_name in (
        (Qgis, "ScaleBarSegmentSizeMode"),
        (QgsScaleBarSettings, "SegmentSizeMode"),
    ):
        enum = getattr(owner, enum_name, None)
        if enum is not None and hasattr(enum, name):
            return getattr(enum, name)
    return None


_SEGMENT_FIXED = _segment_mode("Fixed")

# ############################################################################
# ########## Classes ###############
# ##################################


class LayoutBuildError(Exception):
    """Raised when the layout cannot be built."""


class SeaOverflowError(LayoutBuildError):
    """Raised when the insets do not all fit in the sea and overflow is not allowed.

    :param count: number of insets that would go in a column on the left
    """

    def __init__(self, count: int) -> None:
        message = translate("LayoutBuilder", "{} inset map(s) do not fit in the sea. Allow them to go in a column on the left, or choose fewer inset maps, a larger page or another scale mode.")  # fmt: skip
        super().__init__(message.format(count))
        self.count = count


@dataclass
class LayoutOptions:
    """Everything the user can choose for a layout."""

    name: str = "France et outre-mer"
    # inset territories, in display order (ids of territoires.json); Corsica may be
    # listed to set its place when it is in an inset, otherwise it comes first
    territories: list[str] = field(default_factory=lambda: list(DROM_IDS))
    # where Corsica goes: CORSICA_IN_PLACE, CORSICA_MOVED or CORSICA_INSET
    corsica: str = CORSICA_IN_PLACE
    # alternative framings, by territory id (e.g. {"polynesie_francaise": "tahiti"})
    views: dict[str, str] = field(default_factory=dict)
    scale_mode: ScaleMode = ScaleMode.COMMON
    arrangement: Arrangement = Arrangement.LEFT_COLUMN
    page_format: str = "A4"
    orientation: Orientation = Orientation.LANDSCAPE
    title: str = "Titre de la carte"
    sources: str = "Sources : "
    # bottom right of the page; empty: no label
    author: str = "Auteur : "
    # title, sources and author written in HTML (text engine of QGIS)
    html_labels: bool = False
    # maps keep the layers visible now (and their styles), as "Lock layers" and
    # "Lock styles for layers" of QGIS; ignored with a map theme, which already
    # decides the layers and styles
    lock_layers: bool = False
    lock_styles: bool = False
    # language of the texts the plugin writes on the maps (names, scale units)
    language: str = "fr"
    show_legend: bool = True
    legend_title: str = "Légende"
    # layer ids to show in the legend; None: every vector layer of the project
    legend_layers: list[str] | None = None
    # map theme followed by every map frame; None: current layer visibility
    map_theme: str | None = None
    # basemap id of core.basemaps.CATALOGUE; None: project layers only
    basemap: str | None = None
    # Natural Earth style: grey, blue or dark
    basemap_style: str = "grey"
    # shrink the page around its content (maps, legend, texts)
    fit_page_to_content: bool = False
    # margin around each territory, as a share of its extent
    extent_margin: float = 0.05
    # insets in the sea: put those that do not fit in a column on the left
    sea_overflow: bool = False


@dataclass
class LayoutBuildResult:
    """A built layout and what the user should know about it."""

    layout: QgsPrintLayout
    composition: Composition
    messages: list[str] = field(default_factory=list)


@dataclass
class _MapSpec:
    """A map to draw: territory framing, projected extent and scale behaviour."""

    id: str
    title: str
    crs: QgsCoordinateReferenceSystem
    extent: QgsRectangle
    common_scale: bool
    # size of the name of an inset on the page, on one line then on two lines (mm)
    name_size: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    # Corsica moved closer: x (metres) where it ends, the east edge of France
    corsica_east: float | None = None
    # Corsica elsewhere: x (metres) the main map must not go past, or it would show the
    # real Corsica too
    east_limit: float | None = None


@dataclass
class _Background:
    """What the maps show under the data: basemaps, theme followed, sea colour."""

    basemaps: list[Basemap] = field(default_factory=list)  # from bottom to top
    map_theme: str | None = None
    color: str | None = None
    messages: list[str] = field(default_factory=list)

    def covers(self, territory_id: str) -> bool:
        """Tell if every basemap covers a territory."""
        return all(basemap.covers(territory_id) for basemap in self.basemaps)


# ############################################################################
# ########## Functions #############
# ##################################


def _text_format(
    size: float, bold: bool = False, color: str = "#323232", html: bool = False
):
    """Text format with the default font family.

    :param html: read the text as HTML (the subset of the QGIS text engine: b, i,
        u, br, span with a style, etc.)
    """
    text_format = QgsTextFormat()
    text_format.setAllowHtmlFormatting(html)
    font = QFont()
    font.setBold(bold)
    text_format.setFont(font)
    text_format.setSize(size)
    text_format.setSizeUnit(Qgis.RenderUnit.Points)
    text_format.setColor(QColor(color))
    return text_format


def _set_manual_legend(legend: QgsLayoutItemLegend) -> None:
    """Stop the legend following the project layers, so it can be filtered.

    QGIS 4 replaces ``setAutoUpdateModel(False)`` by a manual synchronization mode.
    """
    sync_modes = getattr(Qgis, "LegendSyncMode", None)
    manual = getattr(sync_modes, "Manual", None)
    if manual is not None and hasattr(legend, "setSyncMode"):
        legend.setSyncMode(manual)
    else:
        legend.setAutoUpdateModel(False)


def _free_rects(composition: Composition, gap: float = 3.0) -> list[Rect]:
    """Free room left by the insets: under each sub-column (or right of each row).

    Largest first.
    """
    insets = list(composition.cells.values())
    if not insets:
        return []
    content_bottom = composition.footer.y
    content_right = composition.footer.right
    column = composition.arrangement == Arrangement.LEFT_COLUMN
    groups: dict[int, list[Rect]] = {}
    for rect in insets:
        centre = rect.x + rect.width / 2 if column else rect.y + rect.height / 2
        key = round(centre)
        groups.setdefault(key, []).append(rect)
    # sub-columns share their centre only roughly: merge overlapping groups
    lanes: list[list[Rect]] = []
    for rects in groups.values():
        for lane in lanes:
            if column and any(
                r.x < o.right and o.x < r.right for r in rects for o in lane
            ):
                lane.extend(rects)
                break
            if not column and any(
                r.y < o.bottom and o.y < r.bottom for r in rects for o in lane
            ):
                lane.extend(rects)
                break
        else:
            lanes.append(list(rects))
    free: list[Rect] = []
    for lane in lanes:
        x = min(r.x for r in lane)
        y = min(r.y for r in lane)
        if column:
            right = max(r.right for r in lane)
            bottom = max(r.bottom for r in lane) + gap
            free.append(Rect(x, bottom, right - x, content_bottom - bottom))
        else:
            bottom = max(r.bottom for r in lane)
            right = max(r.right for r in lane) + gap
            free.append(Rect(right, y, content_right - right, bottom - y))
    # the whole column (or band) under (or right of) the last inset
    if column:
        x = min(r.x for r in insets)
        bottom = max(r.bottom for r in insets) + gap
        right = max(r.right for r in insets)
        free.append(Rect(x, bottom, right - x, content_bottom - bottom))
    else:
        y = min(r.y for r in insets)
        right = max(r.right for r in insets) + gap
        bottom = max(r.bottom for r in insets)
        free.append(Rect(right, y, content_right - right, bottom - y))
    free = [r for r in free if r.width > 0 and r.height > 0]
    return sorted(free, key=lambda r: r.width * r.height, reverse=True)


def _fit_page(layout: QgsPrintLayout, margin: float) -> None:
    """Shrink the page around its items, with a margin (mm).

    QgsLayoutPageCollection.resizeToContents() moves grouped items twice (with
    their group and on their own): only top-level items are moved here.
    """
    items = [
        item
        for item in layout.items()
        if isinstance(item, QgsLayoutItem)
        and not isinstance(item, (QgsLayoutItemPage, QgsLayoutItemGroup))
    ]
    if not items:
        return
    bounds = items[0].sceneBoundingRect()
    for item in items[1:]:
        bounds = bounds.united(item.sceneBoundingRect())
    dx, dy = margin - bounds.left(), margin - bounds.top()

    top_level = [
        item
        for item in layout.items()
        if isinstance(item, QgsLayoutItem)
        and not isinstance(item, QgsLayoutItemPage)
        and item.parentGroup() is None
    ]
    for item in top_level:
        position = item.positionWithUnits()
        item.attemptMove(
            QgsLayoutPoint(position.x() + dx, position.y() + dy, MM),
            useReferencePoint=True,
        )
    layout.pageCollection().page(0).setPageSize(
        QgsLayoutSize(bounds.width() + 2 * margin, bounds.height() + 2 * margin, MM)
    )


def _fit_label(label: QgsLayoutItemLabel, max_width: float, max_height: float) -> None:
    """Resize a label to its text, wrapped over several lines if it is too long.

    :param max_width: width (mm) the label must not go past
    :param max_height: height (mm) the label must not go past
    """
    label.adjustSizeToText()
    width = label.sizeWithUnits().width()
    height = label.sizeWithUnits().height()
    if width > max_width:
        width = max_width
        context = QgsLayoutUtils.createRenderContextForLayout(label.layout(), None)
        pixels = context.convertToPainterUnits(1, Qgis.RenderUnit.Millimeters)
        height = (
            QgsTextRenderer.textHeight(
                context,
                label.textFormat(),
                label.text().split("\n"),
                Qgis.TextLayoutMode.Rectangle,
                None,
                Qgis.TextRendererFlag.WrapLines,
                (width - 2 * label.marginX()) * pixels,
            )
            / pixels
            + 2 * label.marginY()
        )
    label.attemptResize(QgsLayoutSize(width, min(height, max_height), MM))


def _letters_box(
    text: str,
    text_format: QgsTextFormat,
    width: float,
    height: float,
    alignment: Qgis.TextHorizontalAlignment = Qgis.TextHorizontalAlignment.Left,
    pixels: int = 20,
) -> Rect | None:
    """Where QGIS draws the letters of a label without margins (mm).

    The size QGIS gives to a text is the one of its lines, not of its letters: the
    white around them depends on the font.

    :param width: width of the label, mm: longer lines are wrapped
    :param height: height that is looked at, mm
    :param pixels: precision, in pixels per millimetre
    :return: None if nothing is drawn
    """
    image = QImage(
        math.ceil(width * pixels),
        math.ceil(height * pixels),
        QImage.Format.Format_ARGB32,
    )
    image.setDotsPerMeterX(1000 * pixels)
    image.setDotsPerMeterY(1000 * pixels)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QgsTextRenderer.drawText(
        QRectF(image.rect()),
        0,
        alignment,
        text.split("\n"),
        QgsRenderContext.fromQPainter(painter),
        text_format,
        True,
        Qgis.TextVerticalAlignment.Top,
        Qgis.TextRendererFlag.WrapLines,
    )
    painter.end()
    # one byte per pixel; its highest bit is set where the text is more than half opaque
    image = image.convertToFormat(QImage.Format.Format_Alpha8)
    line = image.bytesPerLine()
    alpha = image.constBits().asstring(line * image.height())
    opaque = int.from_bytes(b"\x80" * image.width(), "little")
    rows, merged = [], 0
    for y in range(image.height()):
        start = y * line
        row = int.from_bytes(alpha[start : start + image.width()], "little") & opaque
        if row:
            rows.append(y)
            merged |= row
    if not rows:
        return None
    drawn = merged.to_bytes(image.width(), "little")
    columns = (drawn.index(b"\x80"), drawn.rindex(b"\x80"))
    left, top = columns[0] / pixels, rows[0] / pixels
    right, bottom = (columns[1] + 1) / pixels, (rows[-1] + 1) / pixels
    return Rect(left, top, right - left, bottom - top)


def _two_lines(name: str) -> str | None:
    """A name cut where its two lines are the most even, None if it has one word.

    "Saint-Pierre-et-Miquelon" -> "Saint-Pierre-", "et-Miquelon"
    """
    cuts = [i + 1 for i, letter in enumerate(name[:-1]) if letter in " -"]
    if not cuts:
        return None
    cut = min(cuts, key=lambda i: max(i, len(name) - i))
    return f"{name[:cut].rstrip()}\n{name[cut:]}"


def _place(item: QgsLayoutItem, rect: Rect) -> None:
    item.attemptMove(QgsLayoutPoint(rect.x, rect.y, MM))
    item.attemptResize(QgsLayoutSize(rect.width, rect.height, MM))


# ############################################################################
# ########## Builder ###############
# ##################################


class LayoutBuilder:
    """Build print layouts from :class:`LayoutOptions`."""

    def __init__(
        self,
        project: QgsProject | None = None,
        territories: dict[str, Territory] | None = None,
        basemap_cache_dir: Path | None = None,
    ) -> None:
        """Constructor.

        :param project: project the layouts belong to, defaults to the current one
        :param territories: territories, defaults to the file shipped with the plugin
        :param basemap_cache_dir: where downloaded basemaps are kept, defaults to
            the profile cache
        """
        self.project = project or QgsProject.instance()
        self.territories = territories or load_territories()
        self.basemap_cache_dir = basemap_cache_dir
        self._last_scalebar: QgsLayoutItemScaleBar | None = None
        # size of the label of each name (see _name_box)
        self._name_boxes: dict[str, tuple[float, float, float] | None] = {}
        self.language = MapLanguage(SOURCE_LANGUAGE)

    # -- Public ------------------------------------------------------------------

    def build(
        self, options: LayoutOptions, add_to_project: bool = True
    ) -> LayoutBuildResult:
        """Build a layout.

        :param options: user choices
        :param add_to_project: register the layout in the project layout manager
        :raises LayoutBuildError: if an option is invalid
        """
        scale_mode = ScaleMode(options.scale_mode)
        if options.corsica not in CORSICA_MODES:
            raise LayoutBuildError(
                translate("LayoutBuilder", "Unknown Corsica option: {}").format(
                    options.corsica
                )
            )
        self.language = MapLanguage(options.language, strict=False)
        main_spec, inset_specs = self._map_specs(options, scale_mode)

        width, height = page_size(options.page_format, options.orientation)
        layout = QgsPrintLayout(self.project)
        layout.initializeDefaults()
        layout.setName(self._unique_name(options.name))
        layout.pageCollection().page(0).setPageSize(QgsLayoutSize(width, height, MM))
        # the legend is measured first: in the sea, it takes room like an inset
        legend = self._new_legend(layout, options) if options.show_legend else None
        if legend and not (legend.title().strip() or legend.model().rowCount()):
            legend = None  # no title, no layer: it would be a small white box
        legend_size = self._legend_size(legend) if legend else None
        # so are the names: those too big for a small inset go above its frame
        self._name_boxes = {}
        for spec in inset_specs:
            wrapped = _two_lines(spec.title)
            spec.name_size = (
                *self._name_size(layout, spec.title),
                *(self._name_size(layout, wrapped) if wrapped else (0.0, 0.0)),
            )

        sea = Arrangement(options.arrangement) == Arrangement.SEA
        composition = self._compose(
            layout, options, main_spec, inset_specs, width, height, legend
        )
        main_rect = composition.main
        if sea:
            # the main map fills its frame: its extent grows over the sea
            main_spec.extent = QgsRectangle(*composition.main_extent)
        if options.fit_page_to_content:
            composition = self._raise_footer(composition, None if sea else legend_size)
        if composition.common_scale:
            QgsExpressionContextUtils.setLayoutVariable(
                layout, LAYOUT_SCALE_VARIABLE, composition.common_scale
            )

        # once the maps are known to fit: a failure above leaves the project untouched
        background = self._background(options)
        options = replace(options, map_theme=background.map_theme)

        # one scale bar for the maps at a common scale, one per map otherwise
        main_map = self._add_map(
            layout,
            main_spec,
            main_rect,
            composition.common_scale,
            options,
            frame=True,
            scalebar=True,
            background=background.color,
            title_right=sea,
        )
        main_scalebar = self._last_scalebar
        corsica_left: float | None = None
        if options.corsica == CORSICA_MOVED:
            corsica_map = self._add_moved_corsica(
                layout, main_map, main_spec, main_rect, options
            )
            corsica_left = corsica_map.positionWithUnits().x()
        elif options.corsica == CORSICA_IN_PLACE:
            corsica_left = self._corsica_left(main_map, main_rect)
        if sea and main_scalebar is not None:
            # in the sea, the left and the bottom of the map are for the insets: top
            # right, under the title
            main_scalebar.attemptMove(
                QgsLayoutPoint(
                    main_rect.right - main_scalebar.sizeWithUnits().width() - 0.5,
                    main_rect.y + self._name_size(layout, main_spec.title)[1] + 1.0,
                    MM,
                )
            )
        elif main_scalebar is not None and corsica_left is not None:
            # the main scale bar goes just left of Corsica
            size = main_scalebar.sizeWithUnits()
            main_scalebar.attemptMove(
                QgsLayoutPoint(
                    max(main_rect.x, corsica_left - size.width() - 4.0),
                    main_rect.bottom - size.height() - 1.0,
                    MM,
                )
            )
        for spec in inset_specs:
            self._add_map(
                layout,
                spec,
                composition.insets[spec.id],
                composition.common_scale,
                options,
                frame=True,
                scalebar=not spec.common_scale,
                background=background.color,
                name=composition.names.get(spec.id),
            )

        html = options.html_labels
        title = self._add_label(
            layout,
            options.title,
            composition.title,
            _text_format(16, bold=True, html=html),
        )
        title.setId(translate("LayoutBuilder", "Title"))
        sources = options.sources
        if background.basemaps:
            attribution = self.language.text(BASEMAP_PREFIX) + "; ".join(
                self.language.text(basemap.attribution)
                for basemap in background.basemaps
            )
            if html:
                attribution = escape(attribution, quote=False)
            line_break = "<br>" if html else "\n"
            sources = (
                f"{sources}{line_break}{attribution}"
                if sources.strip()
                else attribution
            )
        footer = composition.footer
        author_label = None
        if options.author.strip():
            # bottom right, as wide as its text; the sources take the rest
            author_label = self._add_label(
                layout, options.author, footer, _text_format(7, html=html)
            )
            author_label.setId(translate("LayoutBuilder", "Author"))
            author_label.setHAlign(Qt.AlignmentFlag.AlignRight)
            author_label.setReferencePoint(QgsLayoutItem.ReferencePoint.UpperRight)
            author_label.adjustSizeToText()
            author_label.attemptMove(QgsLayoutPoint(footer.right, footer.y, MM))
            author_width = author_label.sizeWithUnits().width() + AUTHOR_GAP_MM
            footer = Rect(
                footer.x,
                footer.y,
                max(footer.width - author_width, footer.width / 2),
                footer.height,
            )
        sources_label = self._add_label(
            layout, sources, footer, _text_format(7, html=html)
        )
        sources_label.setId(translate("LayoutBuilder", "Sources"))
        if legend is not None:
            layout.addLayoutItem(legend)
            layout.moveItemToTop(legend)  # created first, drawn above the maps
            legend.setLinkedMap(main_map)
            if sea:
                rect = composition.legend
                anchor = (rect.x, rect.bottom) if rect else None
                if anchor is None:
                    anchor = (main_rect.x + 2, main_rect.bottom - 2)
                legend.setReferencePoint(QgsLayoutItem.ReferencePoint.LowerLeft)
                legend.attemptMove(QgsLayoutPoint(*anchor, MM))
            else:
                self._place_legend(legend, legend_size, main_rect, composition)

        if options.fit_page_to_content:
            # texts as wide as their content, so that they do not hold the page
            # width, then the page around every item; long texts stay wrapped: they
            # neither widen the page nor run over the author
            _fit_label(title, composition.title.width, composition.title.height)
            _fit_label(sources_label, footer.width, height)
            if author_label is not None:
                author_label.adjustSizeToText()
            _fit_page(layout, margin=PAGE_MARGIN_MM)

        if add_to_project:
            self.project.layoutManager().addLayout(layout)

        return LayoutBuildResult(
            layout=layout,
            composition=composition,
            messages=self._messages(composition, main_spec, inset_specs, background)
            + ([self.language.missing_message()] if self.language.missing else []),
        )

    @staticmethod
    def export_template(layout: QgsPrintLayout, path: Path) -> bool:
        """Save a layout as a .qpt template.

        :return: True if the file was written
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False
        return layout.saveAsTemplate(str(path), QgsReadWriteContext())

    # -- Maps --------------------------------------------------------------------

    def _territory(self, territory_id: str) -> Territory:
        try:
            return self.territories[territory_id]
        except KeyError as exc:
            raise LayoutBuildError(
                translate("LayoutBuilder", "Unknown territory: {}").format(territory_id)
            ) from exc

    def _spec(
        self,
        territory: Territory,
        view: TerritoryView,
        common: bool,
        margin: float,
    ) -> _MapSpec:
        """Project the framing of a territory in its local CRS."""
        crs = QgsCoordinateReferenceSystem(territory.crs)
        if not crs.isValid():
            raise LayoutBuildError(
                translate("LayoutBuilder", "Invalid CRS {} for {}").format(
                    territory.crs, territory.name
                )
            )
        transform = QgsCoordinateTransform(
            QgsCoordinateReferenceSystem(WGS84), crs, self.project.transformContext()
        )
        if view.extent is not None:
            extent = QgsRectangle(*view.extent)
        else:
            extent = transform.transformBoundingBox(QgsRectangle(*view.bbox.as_tuple()))
        extent.scale(1 + 2 * margin)
        return _MapSpec(
            id=territory.id,
            title=territory.name,
            crs=crs,
            extent=extent,
            common_scale=common,
        )

    def _map_specs(
        self, options: LayoutOptions, scale_mode: ScaleMode
    ) -> tuple[_MapSpec, list[_MapSpec]]:
        """Main map and inset maps, with their scale behaviour."""

        def is_common(territory: Territory) -> bool:
            if scale_mode == ScaleMode.COMMON:
                return True
            if scale_mode == ScaleMode.INDEPENDENT:
                return False
            return territory.group != GROUP_COM  # mixed

        metropole = self._territory("metropole")
        main_view = metropole.view(
            {
                CORSICA_INSET: "sans_corse",
                CORSICA_MOVED: "corse_rapprochee",
            }.get(options.corsica)
        )
        main = self._spec(
            metropole,
            main_view,
            scale_mode != ScaleMode.INDEPENDENT,
            options.extent_margin,
        )
        main.title = self.language.territory_name("metropole", fallback=metropole.name)
        if options.corsica != CORSICA_IN_PLACE:
            # the same margin on the east side as elsewhere, but the real Corsica
            # stays out of the map
            corsica = self._territory("corse")
            real = self._spec(corsica, corsica.view(), True, 0.0).extent
            main.east_limit = real.xMinimum() - CORSICA_CLEARANCE_M
            main.extent.setXMaximum(min(main.extent.xMaximum(), main.east_limit))
        if options.corsica == CORSICA_MOVED:
            # the moved Corsica ends where France does
            tight = self._spec(metropole, main_view, True, 0.0).extent
            main.corsica_east = tight.xMaximum()

        inset_ids = list(dict.fromkeys(options.territories))  # in order, no repeats
        if options.corsica != CORSICA_INSET:
            inset_ids = [i for i in inset_ids if i != "corse"]
        elif "corse" not in inset_ids:
            inset_ids.insert(0, "corse")  # first, unless the user placed it
        insets: list[_MapSpec] = []
        for territory_id in inset_ids:
            if territory_id == "metropole":
                continue
            territory = self._territory(territory_id)
            try:
                view = territory.view(options.views.get(territory_id))
            except KeyError as exc:
                raise LayoutBuildError(
                    translate("LayoutBuilder", "Unknown view {} for {}").format(
                        options.views.get(territory_id), territory.name
                    )
                ) from exc
            spec = self._spec(
                territory, view, is_common(territory), options.extent_margin
            )
            view_id = view.id if view.id != "default" else None
            spec.title = self.language.territory_name(
                territory.id, view_id, fallback=view.name if view_id else territory.name
            )
            insets.append(spec)
        return main, insets

    def _moved_corsica(
        self, main_spec: _MapSpec, options: LayoutOptions
    ) -> tuple[_MapSpec, float]:
        """Corsica moved closer to the mainland: its framing and its x shift (m)."""
        corsica = self._territory("corse")
        spec = self._spec(
            corsica, corsica.view(), main_spec.common_scale, options.extent_margin / 2
        )
        east = main_spec.corsica_east or main_spec.extent.xMaximum()
        return spec, (east - CORSICA_MOVED_GAP_M) - spec.extent.xMaximum()

    def _compose_sea(
        self,
        layout: QgsPrintLayout,
        options: LayoutOptions,
        main_spec: _MapSpec,
        inset_specs: list[_MapSpec],
        width: float,
        height: float,
        legend: QgsLayoutItemLegend | None,
        title_height: float,
    ) -> Composition:
        """Composition with the insets over the main map, in the sea.

        :raises SeaOverflowError: if the insets do not fit and overflow is not
            allowed
        """
        outline = list(self._territory("metropole").outline)
        corsica = self._territory("corse").outline
        west_share = 2 / 3
        if options.corsica == CORSICA_MOVED:
            # the main map is anchored on its east edge: it grows westwards only
            west_share = 1.0
            _, shift = self._moved_corsica(main_spec, options)
            outline += [tuple((x + shift, y) for x, y in ring) for ring in corsica]
        elif options.corsica == CORSICA_IN_PLACE:
            outline += corsica
        # name of the main map and its scale bar, in the top-right corner
        name_width, name_height = self._name_size(layout, main_spec.title)
        corner = (
            max(name_width, SEA_SCALEBAR_WIDTH),
            name_height + 1.0 + SEA_SCALEBAR_HEIGHT,
        )
        extent = main_spec.extent
        try:
            return compose_sea(
                width,
                height,
                self._request(main_spec),
                (
                    extent.xMinimum(),
                    extent.yMinimum(),
                    extent.xMaximum(),
                    extent.yMaximum(),
                ),
                [self._request(spec) for spec in inset_specs],
                outline,
                corner,
                self._legend_size(legend) if legend is not None else None,
                west_share,
                options.sea_overflow,
                main_spec.east_limit,
                PAGE_MARGIN_MM,
                title_height,
                gap=MAP_GAP_MM,
            )
        except InsetsDoNotFitError as err:
            raise SeaOverflowError(err.count) from err

    @staticmethod
    def _request(spec: _MapSpec) -> MapRequest:
        return MapRequest(
            spec.id,
            spec.extent.width(),
            spec.extent.height(),
            spec.common_scale,
            *spec.name_size,
        )

    def _add_map(
        self,
        layout: QgsPrintLayout,
        spec: _MapSpec,
        rect: Rect,
        common_scale: float | None,
        options: LayoutOptions,
        frame: bool,
        scalebar: bool,
        background: str | None = None,
        name: Rect | None = None,
        title_right: bool = False,
    ) -> QgsLayoutItemMap:
        """Add a map frame with its title and, if asked, its scale bar, grouped.

        :param name: place of the title above the frame; None: inside, at the top left
        :param title_right: title inside the frame, at the top right
        """
        layout_map = QgsLayoutItemMap(layout)
        layout_map.setId(spec.title)
        layout.addLayoutItem(layout_map)
        _place(layout_map, rect)
        layout_map.setCrs(spec.crs)
        layout_map.zoomToExtent(spec.extent)
        if spec.common_scale and common_scale:
            layout_map.setScale(common_scale)
            layout_map.dataDefinedProperties().setProperty(
                QgsLayoutObject.DataDefinedProperty.MapScale,
                QgsProperty.fromExpression(f"@{LAYOUT_SCALE_VARIABLE}"),
            )
        if options.map_theme:
            layout_map.setFollowVisibilityPreset(True)
            layout_map.setFollowVisibilityPresetName(options.map_theme)
        else:
            self._lock_layers(layout_map, options)
        if background:
            layout_map.setBackgroundEnabled(True)
            layout_map.setBackgroundColor(QColor(background))
        layout_map.setFrameEnabled(frame)
        layout_map.setFrameStrokeColor(QColor("#787878"))
        layout_map.setFrameStrokeWidth(QgsLayoutMeasurement(0.2, MM))

        members: list[QgsLayoutItem] = [layout_map]
        text = spec.title
        if name is None and spec.name_size[0] > rect.width:
            text = _two_lines(spec.title) or text
        title = self._add_name(
            layout, text, rect.x + NAME_MARGIN_MM, rect.y + NAME_MARGIN_MM
        )
        title.setId(translate("LayoutBuilder", "Title {}").format(spec.title))
        if name is not None:
            title.attemptMove(QgsLayoutPoint(name.x + NAME_MARGIN_MM, name.y, MM))
        elif title_right:
            left = rect.right - title.sizeWithUnits().width() - NAME_MARGIN_MM
            title.attemptMove(QgsLayoutPoint(left, rect.y + NAME_MARGIN_MM, MM))
        members.append(title)

        self._last_scalebar = None
        if scalebar:
            self._last_scalebar = self._add_scalebar(
                layout, layout_map, spec.title, rect
            )
            members.append(self._last_scalebar)

        group = layout.groupItems(members)
        group.setId(translate("LayoutBuilder", "Group {}").format(spec.title))
        return layout_map

    def _compose(
        self,
        layout: QgsPrintLayout,
        options: LayoutOptions,
        main_spec: _MapSpec,
        inset_specs: list[_MapSpec],
        width: float,
        height: float,
        legend: QgsLayoutItemLegend | None,
    ) -> Composition:
        """Composition of the page, with the maps right under the title."""
        title_width = width - 2 * PAGE_MARGIN_MM
        title_height = self._title_height(layout, options, title_width, height)
        while True:
            if Arrangement(options.arrangement) == Arrangement.SEA:
                composition = self._compose_sea(
                    layout,
                    options,
                    main_spec,
                    inset_specs,
                    width,
                    height,
                    legend,
                    title_height,
                )
            else:
                composition = compose(
                    width,
                    height,
                    self._request(main_spec),
                    [self._request(spec) for spec in inset_specs],
                    Arrangement(options.arrangement),
                    PAGE_MARGIN_MM,
                    title_height,
                    gap=MAP_GAP_MM,
                )
                # main frame fitted to hexagonal France at its scale
                composition = self._fit_main_frame(main_spec, composition)
            # the title is as wide as the maps: it may take more lines above them
            title_width = composition.title.width
            needed = self._title_height(layout, options, title_width, height)
            if needed <= title_height + 1e-3:
                return composition
            title_height = needed

    def _title_height(
        self,
        layout: QgsPrintLayout,
        options: LayoutOptions,
        width: float,
        page_height: float,
    ) -> float:
        """Room for the title: down to the bottom of its letters, then the same space
        as between two maps (mm). No title: no room.
        """
        highest = page_height * TITLE_MAX_SHARE
        text_format = _text_format(16, bold=True, html=options.html_labels)
        label = self._add_label(
            layout, options.title, Rect(0, 0, width, highest), text_format
        )
        text = label.currentText()  # with the expressions evaluated
        layout.removeLayoutItem(label)
        if not text.strip():
            return 0.0
        letters = _letters_box(text, text_format, width, highest, pixels=10)
        return min(letters.bottom + MAP_GAP_MM, highest) if letters else 0.0

    @staticmethod
    def _raise_footer(
        composition: Composition, legend_size: tuple[float, float] | None
    ) -> Composition:
        """Composition with the footer right under the maps, and under the legend if it
        goes in the room left by the insets: the page can then be cut there.
        """
        frames = [composition.main, *composition.cells.values()]
        lowest = max(rect.bottom for rect in frames)
        if legend_size is not None:
            bottoms = [
                free.y + legend_size[1]
                for free in _free_rects(composition)
                if free.width >= legend_size[0] and free.height >= legend_size[1]
            ]
            lowest = max(lowest, min(bottoms, default=lowest))
        footer = composition.footer
        raised = min(footer.y, lowest)
        return replace(
            composition, footer=Rect(footer.x, raised, footer.width, footer.height)
        )

    @staticmethod
    def _fit_main_frame(
        main_spec: _MapSpec, composition: Composition, gap: float = MAP_GAP_MM
    ) -> Composition:
        """The composition with every frame in place.

        The main frame hugs the extent at its scale. It sits next to the insets, with
        the same gap as between two insets. The whole group (insets and main map) is
        right under the title, and centred horizontally on the page.
        """
        area = composition.main
        extent = main_spec.extent
        if main_spec.common_scale and composition.common_scale:
            scale_m_per_mm = composition.common_scale / 1000.0
        else:
            scale_m_per_mm = max(
                extent.width() / area.width, extent.height() / area.height
            )
        width = min(area.width, extent.width() / scale_m_per_mm)
        height = min(area.height, extent.height() / scale_m_per_mm)

        # with the names above the frames
        insets = composition.cells
        if not insets:
            centred = Rect(area.x + (area.width - width) / 2, area.y, width, height)
            return replace(composition, main=centred)

        content_left, content_right = composition.title.x, composition.title.right
        if composition.arrangement == Arrangement.LEFT_COLUMN:
            # next to the column, then the group is centred
            left = min(r.x for r in insets.values())
            main = Rect(
                max(r.right for r in insets.values()) + gap, area.y, width, height
            )
            dx = ((content_right - main.right) - (left - content_left)) / 2
            dy = 0.0
        else:
            # above the band, centred; then the band goes up with it
            main = Rect(area.x + (area.width - width) / 2, area.y, width, height)
            dx = 0.0
            dy = main.bottom + gap - min(r.y for r in insets.values())

        def shift(rect: Rect) -> Rect:
            return Rect(rect.x + dx, rect.y + dy, rect.width, rect.height)

        main = Rect(main.x + dx, main.y, main.width, main.height)
        # title and sources aligned on the left and right edges of the group
        frames = [main, *(shift(rect) for rect in insets.values())]
        left = min(r.x for r in frames)
        right = max(r.right for r in frames)
        title, footer = composition.title, composition.footer
        return replace(
            composition,
            main=main,
            insets={key: shift(rect) for key, rect in composition.insets.items()},
            names={key: shift(rect) for key, rect in composition.names.items()},
            title=Rect(left, title.y, right - left, title.height),
            footer=Rect(left, footer.y, right - left, footer.height),
        )

    def _corsica_left(self, main_map: QgsLayoutItemMap, rect: Rect) -> float | None:
        """Page x (mm) of the west coast of Corsica in the main map, if visible."""
        corsica = self._territory("corse")
        spec = self._spec(corsica, corsica.view(), True, 0.0)
        extent = main_map.extent()
        if spec.extent.xMinimum() >= extent.xMaximum():
            return None
        return rect.x + (spec.extent.xMinimum() - extent.xMinimum()) / (
            extent.width() / rect.width
        )

    def _add_moved_corsica(
        self,
        layout: QgsPrintLayout,
        main_map: QgsLayoutItemMap,
        main_spec: _MapSpec,
        rect: Rect,
        options: LayoutOptions,
    ) -> QgsLayoutItemMap:
        """Corsica moved west, under Provence, at the scale of the main map.

        The main map is anchored on its east edge, which stops before the real
        Corsica. Corsica is drawn in a map without frame nor background, shifted
        west so that it ends where France does, at its real latitude, and separated
        from the mainland by a black line. This map is cut along the coast: the sea of
        a basemap would not match that of the main map around the island.
        """
        scale = main_map.scale()
        width_m = rect.width * scale / 1000.0
        height_m = rect.height * scale / 1000.0
        east = main_spec.extent.xMaximum()
        center_y = main_spec.extent.center().y()
        main_extent = QgsRectangle(
            east - width_m, center_y - height_m / 2, east, center_y + height_m / 2
        )
        main_map.setExtent(main_extent)

        spec, shift = self._moved_corsica(main_spec, options)
        x_m = spec.extent.xMinimum() + shift - main_extent.xMinimum()
        x = rect.x + x_m / scale * 1000
        y = rect.y + (main_extent.yMaximum() - spec.extent.yMaximum()) / scale * 1000
        width = spec.extent.width() / scale * 1000
        height = spec.extent.height() / scale * 1000
        y = min(y, rect.bottom - height)  # keep it inside the main frame
        inset = Rect(x, y, width, height)
        # a little larger, for the sea kept along the coast, inside the main frame
        metres = scale / 1000.0
        frame = inset.inflated(CORSICA_COAST_MM).clipped(rect) or inset
        extent = QgsRectangle(
            spec.extent.xMinimum() + (frame.x - inset.x) * metres,
            spec.extent.yMinimum() - (frame.bottom - inset.bottom) * metres,
            spec.extent.xMaximum() + (frame.right - inset.right) * metres,
            spec.extent.yMaximum() - (frame.y - inset.y) * metres,
        )

        layout_map = QgsLayoutItemMap(layout)
        layout_map.setId(spec.title)
        layout.addLayoutItem(layout_map)
        _place(layout_map, frame)
        layout_map.setCrs(spec.crs)
        layout_map.zoomToExtent(extent)
        layout_map.setScale(scale)
        if main_spec.common_scale:
            layout_map.dataDefinedProperties().setProperty(
                QgsLayoutObject.DataDefinedProperty.MapScale,
                QgsProperty.fromExpression(f"@{LAYOUT_SCALE_VARIABLE}"),
            )
        if options.map_theme:
            layout_map.setFollowVisibilityPreset(True)
            layout_map.setFollowVisibilityPresetName(options.map_theme)
        else:
            self._lock_layers(layout_map, options)
        layout_map.setFrameEnabled(False)
        layout_map.setBackgroundEnabled(False)

        # separation line, north-west of Corsica
        line = QgsLayoutItemPolyline(
            QPolygonF(
                [
                    QPointF(inset.x - 3.0, inset.y + 0.3 * inset.height),
                    QPointF(inset.x + 0.55 * inset.width, inset.y - 3.0),
                ]
            ),
            layout,
        )
        line.setId(translate("LayoutBuilder", "Separation line {}").format(spec.title))
        line.setSymbol(
            QgsLineSymbol.createSimple(
                {
                    "line_color": "#000000",
                    "line_width": "0.5",
                    "line_width_unit": "MM",
                    "capstyle": "round",
                }
            )
        )
        layout.addLayoutItem(line)

        members = [layout_map, line]
        coast = self._corsica_coast(layout, frame, extent, metres)
        if coast is not None:
            clipping = layout_map.itemClippingSettings()
            clipping.setEnabled(True)
            clipping.setSourceItem(coast)
            clipping.setForceLabelsInsideClipPath(True)
            members.append(coast)
        group = layout.groupItems(members)
        group.setId(translate("LayoutBuilder", "Group {}").format(spec.title))
        return layout_map

    def _corsica_coast(
        self, layout: QgsPrintLayout, inset: Rect, extent: QgsRectangle, scale: float
    ) -> QgsLayoutItemPolygon | None:
        """Invisible shape around the moved Corsica, that cuts its map.

        :param inset: frame of the map of Corsica on the page (mm)
        :param extent: extent of this map (metres)
        :param scale: metres per millimetre
        """
        rings = self._territory("corse").outline
        if not rings:
            return None
        around = QgsGeometry.unaryUnion(
            [
                QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in ring]])
                for ring in rings
            ]
        ).buffer(CORSICA_COAST_MM * scale, 8)
        parts = around.asGeometryCollection() or [around]
        largest = max(parts, key=lambda part: part.area())
        coast = QgsLayoutItemPolygon(
            QPolygonF(
                [
                    QPointF(
                        inset.x + (point.x() - extent.xMinimum()) / scale,
                        inset.y + (extent.yMaximum() - point.y()) / scale,
                    )
                    for point in largest.asPolygon()[0]
                ]
            ),
            layout,
        )
        coast.setId(translate("LayoutBuilder", "Coast of Corsica"))
        coast.setSymbol(
            QgsFillSymbol.createSimple({"style": "no", "outline_style": "no"})
        )
        layout.addLayoutItem(coast)
        return coast

    def _lock_layers(
        self, layout_map: QgsLayoutItemMap, options: LayoutOptions
    ) -> None:
        """Lock the layers visible now, in drawing order, and maybe their styles."""
        if not options.lock_layers:
            return
        root = self.project.layerTreeRoot()
        layers = []
        for layer in root.layerOrder():
            node = root.findLayer(layer.id())
            if node is not None and node.isVisible():
                layers.append(layer)
        layout_map.setLayers(layers)
        layout_map.setKeepLayerSet(True)
        if options.lock_styles:
            layout_map.setKeepLayerStyles(True)
            layout_map.storeCurrentLayerStyles()

    def _add_scalebar(
        self,
        layout: QgsPrintLayout,
        layout_map: QgsLayoutItemMap,
        name: str,
        rect: Rect,
    ) -> QgsLayoutItemScaleBar:
        """Scale bar with a round length, in the bottom-right corner of a map.

        The length is the largest round distance (1, 2 or 5 x 10^n) that fits in
        about 30 % of the frame width: in kilometres, or in metres under 1 km.
        """
        scale = layout_map.scale()
        target_mm = max(8.0, min(35.0, rect.width * 0.3))
        distance_m = nice_distance(target_mm * scale / 1000.0)

        scalebar = QgsLayoutItemScaleBar(layout)
        scalebar.setId(translate("LayoutBuilder", "Scale bar {}").format(name))
        scalebar.setStyle("Line Ticks Up")
        if distance_m >= 1000:
            scalebar.setUnits(Qgis.DistanceUnit.Kilometers)
            scalebar.setUnitLabel(self.language.unit("km"))
            scalebar.setUnitsPerSegment(distance_m / 1000.0)
        else:
            scalebar.setUnits(Qgis.DistanceUnit.Meters)
            scalebar.setUnitLabel(self.language.unit("m"))
            scalebar.setUnitsPerSegment(distance_m)
        # QGIS already converts the map units: keep the label multiplier at 1
        scalebar.setMapUnitsPerScaleBarUnit(1)
        scalebar.setNumberOfSegments(1)
        scalebar.setNumberOfSegmentsLeft(0)
        if _SEGMENT_FIXED is not None:
            scalebar.setSegmentSizeMode(_SEGMENT_FIXED)
        scalebar.setHeight(1.2)
        scalebar.setBoxContentSpace(0.5)  # box margin, mm
        scalebar.setLabelBarSpace(1.0)  # label margin, mm
        scalebar.setTextFormat(_text_format(6))
        scalebar.setBackgroundEnabled(True)
        scalebar.setBackgroundColor(QColor(255, 255, 255, 200))
        layout.addLayoutItem(scalebar)
        scalebar.setLinkedMap(layout_map)  # last: computes the bar length
        scalebar.update()
        # as small as its content, in both directions (QGIS only fits the width)
        scalebar.attemptResize(scalebar.minimumSize())
        size = scalebar.sizeWithUnits()
        scalebar.attemptMove(
            QgsLayoutPoint(
                rect.right - size.width() - 1.0, rect.bottom - size.height() - 1.0, MM
            )
        )
        return scalebar

    # -- Texts and legend --------------------------------------------------------

    def _name_size(self, layout: QgsPrintLayout, name: str) -> tuple[float, float]:
        """Room for the name of a map, above or inside its frame (mm)."""
        label = self._add_name(layout, name, 0, 0)
        size = label.sizeWithUnits()
        layout.removeLayoutItem(label)
        return size.width() + 2 * NAME_MARGIN_MM, size.height() + NAME_GAP_MM

    def _add_name(
        self, layout: QgsPrintLayout, name: str, x: float, y: float
    ) -> QgsLayoutItemLabel:
        """Name of a map, with the same white around its letters whatever the font."""
        text_format = _text_format(NAME_FONT_SIZE)
        label = self._add_label(layout, name, Rect(x, y, 60, 5), text_format, True)
        if name not in self._name_boxes:
            self._name_boxes[name] = self._name_box(name, text_format)
        box = self._name_boxes[name]
        if box is None:
            label.adjustSizeToText()
            return label
        margin, width, height = box
        # centred: the white is the same on both sides, at any zoom
        label.setHAlign(Qt.AlignmentFlag.AlignHCenter)
        label.setMarginX(0)
        label.setMarginY(margin)
        label.attemptResize(QgsLayoutSize(width, height, MM))
        return label

    @staticmethod
    def _name_box(
        name: str, text_format: QgsTextFormat
    ) -> tuple[float, float, float] | None:
        """Margin above the text of a name, then size of its label (mm)."""
        lines = name.count("\n") + 1
        # as high for every name, with or without letters that go down
        rows = _letters_box(
            "\n".join(["H"] * (lines - 1) + ["Hgpq"]), text_format, 10.0, 5.0 * lines
        )
        letters = _letters_box(
            name,
            text_format,
            NAME_MAX_WIDTH_MM,
            5.0 * lines,
            Qgis.TextHorizontalAlignment.Center,
        )
        if rows is None or letters is None:
            return None
        margin = max(0.0, NAME_WHITE_ABOVE_MM - rows.y)
        return (
            margin,
            letters.width + 2 * NAME_WHITE_SIDE_MM,
            margin + rows.bottom + NAME_WHITE_BELOW_MM,
        )

    @staticmethod
    def _add_label(
        layout: QgsPrintLayout,
        text: str,
        rect: Rect,
        text_format: QgsTextFormat,
        background: bool = False,
    ) -> QgsLayoutItemLabel:
        label = QgsLayoutItemLabel(layout)
        label.setText(text)
        label.setTextFormat(text_format)
        label.setBackgroundEnabled(background)
        if background:
            label.setBackgroundColor(QColor(255, 255, 255, 220))
            label.setMarginX(1)
            label.setMarginY(0.5)
        layout.addLayoutItem(label)
        _place(label, rect)
        return label

    @staticmethod
    def _new_legend(
        layout: QgsPrintLayout, options: LayoutOptions
    ) -> QgsLayoutItemLegend:
        """Legend of the project layers, without basemaps, not yet in the layout.

        It is added on top of the maps and linked to the main map once they exist.
        """
        legend = QgsLayoutItemLegend(layout)
        legend.setId(translate("LayoutBuilder", "Legend"))
        legend.setTitle(options.legend_title)

        _set_manual_legend(legend)
        root = legend.model().rootGroup()
        for node in list(root.findLayers()):
            layer = node.layer()
            keep = isinstance(layer, QgsVectorLayer)
            if options.legend_layers is not None:
                keep = layer is not None and layer.id() in options.legend_layers
            if is_basemap_layer(layer):
                keep = False
            if not keep:
                node.parent().removeChildNode(node)

        # legend components: Qgis.LegendComponent since QGIS 3.40
        components = getattr(Qgis, "LegendComponent", QgsLegendStyle.Style)
        for style, size, bold in (
            (components.Title, 9, True),
            (components.Group, 8, True),
            (components.Subgroup, 8, False),
            (components.SymbolLabel, 7, False),
        ):
            legend.rstyle(style).setTextFormat(_text_format(size, bold))
        if not options.legend_title.strip():
            # legend ticked but untitled: the title takes as little room as possible
            title_style = legend.rstyle(components.Title)
            title_style.setTextFormat(_text_format(MIN_FONT_SIZE))
            title_style.setMargin(0.0)
        legend.setBackgroundEnabled(True)
        legend.setBackgroundColor(QColor(255, 255, 255, 220))
        legend.setResizeToContents(True)
        return legend

    @staticmethod
    def _legend_size(legend: QgsLayoutItemLegend) -> tuple[float, float]:
        """Size of the legend (mm), measured by the QGIS legend renderer.

        The layout item itself has no size until it is drawn.
        """
        context = QgsLayoutUtils.createRenderContextForLayout(legend.layout(), None)
        renderer = QgsLegendRenderer(legend.model(), legend.legendSettings())
        size = renderer.minimumSize(context)
        return size.width(), size.height()

    @staticmethod
    def _place_legend(
        legend: QgsLayoutItemLegend,
        size: tuple[float, float],
        main_rect: Rect,
        composition: Composition,
    ) -> None:
        """Put the legend in the free room left by the insets if it fits there,
        otherwise in the bottom-left corner of the main map.

        The legend is anchored by its lower-left corner: if it grows later (new
        layer, longer name), it goes upwards and stays inside the page.
        """
        width, height = size
        anchor = None
        for free in _free_rects(composition):
            if width <= free.width + 1e-6 and height <= free.height + 1e-6:
                anchor = (free.x, free.bottom)
                break
        if anchor is None:
            anchor = (main_rect.x + 2, main_rect.bottom - 2)
        legend.setReferencePoint(QgsLayoutItem.ReferencePoint.LowerLeft)
        legend.attemptMove(QgsLayoutPoint(*anchor, MM))

    # -- Helpers -------------------------------------------------------------------

    def _unique_name(self, name: str) -> str:
        """Avoid a name already used by a layout of the project."""
        manager = self.project.layoutManager()
        candidate, index = name, 2
        while manager.layoutByName(candidate) is not None:
            candidate = f"{name} ({index})"
            index += 1
        return candidate

    def _background(self, options: LayoutOptions) -> _Background:
        """Prepare the basemap chosen, and find out what the maps will show.

        The maps follow the visible layers of the project, or a map theme. Either way,
        the basemaps to mention in the sources are those the maps really show.

        :raises LayoutBuildError: if the basemap or the map theme is not available
        """
        theme = options.map_theme or None
        themes = self.project.mapThemeCollection()
        if theme and not themes.hasMapTheme(theme):
            raise LayoutBuildError(
                translate("LayoutBuilder", "Unknown map theme: {}").format(theme)
            )
        messages = []
        before = {layer.id() for layer in shown_basemaps(self.project)}
        if options.basemap:
            try:
                result = load_basemap(
                    self.project,
                    options.basemap,
                    options.basemap_style,
                    self.basemap_cache_dir,
                    show=theme is None,
                )
            except BasemapError as err:
                raise LayoutBuildError(str(err)) from err
            if theme:
                followed = theme_with_basemap(self.project, theme, result.layers[0])
                if followed != theme:
                    message = translate("LayoutBuilder", "The map theme {} does not show this basemap: the maps follow a copy of it, {}.")  # fmt: skip
                    messages.append(message.format(theme, followed))
                theme = followed
        elif not theme:
            show_basemap(self.project, None)

        if before != {layer.id() for layer in shown_basemaps(self.project)}:
            others = self._layouts_following_project()
            if others:
                message = translate("LayoutBuilder", "The basemap also changes in these layouts, which follow the visible layers of the project: {}. To avoid it, lock the layers when you create a layout.")  # fmt: skip
                messages.append(message.format(", ".join(others)))

        shown = shown_basemaps(self.project, theme)
        ids = [layer.customProperty(BASEMAP_PROPERTY) for layer in shown]
        colors = [layer.customProperty(BACKGROUND_PROPERTY) for layer in shown]
        return _Background(
            basemaps=[CATALOGUE[i] for i in ids if i in CATALOGUE],
            map_theme=theme,
            color=next((color for color in colors if color), None),
            messages=messages,
        )

    def _layouts_following_project(self) -> list[str]:
        """Names of the layouts with a map that shows the visible layers."""
        names = []
        for layout in self.project.layoutManager().printLayouts():
            maps = [i for i in layout.items() if isinstance(i, QgsLayoutItemMap)]
            if any(
                not m.keepLayerSet() and not m.followVisibilityPreset() for m in maps
            ):
                names.append(layout.name())
        return names

    @staticmethod
    def _messages(
        composition: Composition,
        main: _MapSpec,
        insets: list[_MapSpec],
        background: _Background,
    ) -> list[str]:
        """User-facing messages for the composition and basemap warnings."""
        titles = {spec.id: spec.title for spec in [main, *insets]}
        messages = list(background.messages)
        uncovered = [spec.title for spec in insets if not background.covers(spec.id)]
        if uncovered:
            message = translate("LayoutBuilder", "The basemap does not cover: {}.")
            messages.append(message.format(", ".join(uncovered)))
        for code, map_id in composition.warnings:
            if code == "too_small":
                message = translate("LayoutBuilder", "{} is very small at the common scale: consider the mixed or independent scale mode.")  # fmt: skip
                messages.append(message.format(titles.get(map_id, map_id)))
            elif code == "main_reduced":
                message = translate("LayoutBuilder", "The common scale had to be reduced so that the insets fit: the main map is smaller than its frame.")  # fmt: skip
                messages.append(message)
            elif code == "legend_no_room":
                message = translate("LayoutBuilder", "No room for the legend in the sea: it may cover inset maps. Move it, or choose fewer inset maps or a larger page.")  # fmt: skip
                messages.append(message)
        overflow = [
            titles.get(map_id, map_id)
            for code, map_id in composition.warnings
            if code == "sea_overflow"
        ]
        if overflow:
            message = translate("LayoutBuilder", "Not enough room in the sea for: {}. These inset maps are in a column on the left.")  # fmt: skip
            messages.append(message.format(", ".join(overflow)))
        return messages
