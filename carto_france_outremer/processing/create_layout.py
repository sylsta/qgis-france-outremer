#! python3  # noqa: E265

"""
Processing algorithm: create a print layout of France with its overseas territories.

Same options as the main dialog of the plugin, so that layouts can be created from
a model, in batch mode or from a script (``processing.run``).
"""

# standard
from pathlib import Path

# PyQGIS
from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterMapTheme,
    QgsProcessingParameterMultipleLayers,
    QgsProcessingParameterString,
    QgsProject,
)
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QIcon

# project
from carto_france_outremer.__about__ import __icon_path__
from carto_france_outremer.core.basemaps import (
    IGN_ORTHOPHOTOS,
    NATURAL_EARTH,
    PLAN_IGN_RASTER,
    PLAN_IGN_VECTOR,
    XYZ_BASEMAPS,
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
    DROM_IDS,
    LayoutBuilder,
    LayoutBuildError,
    LayoutOptions,
)
from carto_france_outremer.core.map_language import (
    available_languages,
    language_name,
    relocalize_defaults,
)
from carto_france_outremer.core.presets import PresetError, PresetStore
from carto_france_outremer.core.territories import (
    GROUP_COM,
    GROUP_DROM,
    default_inset_order,
    load_territories,
    territories_by_group,
)

# ############################################################################
# ########## Globals ###############
# ##################################

POLYNESIA_ID = "polynesie_francaise"

# values of the enumeration parameters, in the order of their labels
CORSICA_MODES = [CORSICA_IN_PLACE, CORSICA_MOVED, CORSICA_INSET]
SCALE_MODES = [ScaleMode.COMMON, ScaleMode.INDEPENDENT, ScaleMode.MIXED]
ARRANGEMENTS = [Arrangement.LEFT_COLUMN, Arrangement.BOTTOM_BAND, Arrangement.SEA]
ORIENTATIONS = [Orientation.LANDSCAPE, Orientation.PORTRAIT]
BASEMAPS = [
    None,
    NATURAL_EARTH,
    PLAN_IGN_VECTOR,
    PLAN_IGN_RASTER,
    IGN_ORTHOPHOTOS,
    *XYZ_BASEMAPS,
]
BASEMAP_STYLES = ["grey", "blue", "dark"]


# ############################################################################
# ########## Classes ###############
# ##################################


class CreateLayoutAlgorithm(QgsProcessingAlgorithm):
    """Create a print layout of France with its overseas territories as insets."""

    PRESET = "PRESET"
    NAME = "NAME"
    TERRITORIES = "TERRITORIES"
    INSET_ORDER = "INSET_ORDER"
    CORSICA = "CORSICA"
    POLYNESIA_VIEW = "POLYNESIA_VIEW"
    SCALE_MODE = "SCALE_MODE"
    ARRANGEMENT = "ARRANGEMENT"
    SEA_OVERFLOW = "SEA_OVERFLOW"
    PAGE_FORMAT = "PAGE_FORMAT"
    ORIENTATION = "ORIENTATION"
    FIT_PAGE = "FIT_PAGE"
    LANGUAGE = "LANGUAGE"
    TITLE = "TITLE"
    SOURCES = "SOURCES"
    AUTHOR = "AUTHOR"
    HTML_LABELS = "HTML_LABELS"
    LEGEND = "LEGEND"
    LEGEND_TITLE = "LEGEND_TITLE"
    LEGEND_LAYERS = "LEGEND_LAYERS"
    MAP_THEME = "MAP_THEME"
    LOCK_LAYERS = "LOCK_LAYERS"
    LOCK_STYLES = "LOCK_STYLES"
    BASEMAP = "BASEMAP"
    BASEMAP_STYLE = "BASEMAP_STYLE"
    OUTPUT_TEMPLATE = "OUTPUT_TEMPLATE"
    LAYOUT_NAME = "LAYOUT_NAME"

    def __init__(self) -> None:
        super().__init__()
        territories = load_territories()
        self.default_order = default_inset_order(territories)
        self.inset_territories = territories_by_group(
            territories, GROUP_DROM
        ) + territories_by_group(territories, GROUP_COM)
        polynesia = territories.get(POLYNESIA_ID)
        self.polynesia_views = [None] + (list(polynesia.views) if polynesia else [])
        self.polynesia_view_names = [self.tr("Whole territory")] + (
            [view.name for view in polynesia.views.values()] if polynesia else []
        )

    # -- Identification -----------------------------------------------------------

    def tr(self, message: str) -> str:
        """Translate a message with the Qt translation API."""
        return QCoreApplication.translate(self.__class__.__name__, message)

    def createInstance(self):  # noqa: N802
        return CreateLayoutAlgorithm()

    def name(self) -> str:
        return "create_layout"

    def displayName(self) -> str:  # noqa: N802
        return self.tr("Create a layout of France and overseas territories")

    def shortHelpString(self) -> str:  # noqa: N802
        return self.tr(
            "Creates a print layout of metropolitan France with the chosen overseas territories as inset maps, each one in its local projection, with titles, scale bars, legend and sources. The layout is added to the project and can also be saved as a template (.qpt). A preset saved in the dialog of the plugin can give every layout option at once."  # noqa: E501
        )

    def icon(self) -> QIcon:
        return QIcon(str(__icon_path__))

    def flags(self):
        # layouts and project layers must be created in the main thread
        return super().flags() | Qgis.ProcessingAlgorithmFlag.NoThreading

    # -- Parameters -----------------------------------------------------------------

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(
            QgsProcessingParameterString(
                self.PRESET,
                self.tr(
                    "Preset (if set, its options replace the layout parameters below)"
                ),
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.NAME, self.tr("Layout name"), defaultValue="France et outre-mer"
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.TERRITORIES,
                self.tr("Overseas territories (inset maps)"),
                options=[territory.name for territory in self.inset_territories],
                allowMultiple=True,
                defaultValue=[
                    index
                    for index, territory in enumerate(self.inset_territories)
                    if territory.id in DROM_IDS
                ],
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.INSET_ORDER,
                self.tr(
                    "Order of the inset maps (territory ids separated by commas, default order if empty)"
                ),
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.CORSICA,
                self.tr("Corsica"),
                options=[
                    self.tr("At its place"),
                    self.tr("Moved closer to the mainland (same scale)"),
                    self.tr("In a separate inset map"),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.POLYNESIA_VIEW,
                self.tr("French Polynesia framing"),
                options=self.polynesia_view_names,
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.SCALE_MODE,
                self.tr("Scale"),
                options=[
                    self.tr("Common scale"),
                    self.tr("Independent scales"),
                    self.tr("Mixed: common for DROM, independent for COM"),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.ARRANGEMENT,
                self.tr("Inset maps"),
                options=[
                    self.tr("In a column on the left"),
                    self.tr("In a band at the bottom"),
                    self.tr("Over the main map, in the sea"),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.SEA_OVERFLOW,
                self.tr(
                    "In the sea: put the inset maps that do not fit in a column on the left"
                ),
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.PAGE_FORMAT,
                self.tr("Page format"),
                options=list(PAGE_FORMATS),
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.ORIENTATION,
                self.tr("Orientation"),
                options=[self.tr("Landscape"), self.tr("Portrait")],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.FIT_PAGE,
                self.tr("Fit the page to its content (no empty margins)"),
                defaultValue=False,
            )
        )
        self.languages = available_languages()
        self.addParameter(
            QgsProcessingParameterEnum(
                self.LANGUAGE,
                self.tr(
                    "Language of the maps (names of the territories, default texts, units)"
                ),
                options=[f"{language_name(c)} ({c})" for c in self.languages],
                defaultValue=(
                    self.languages.index("fr") if "fr" in self.languages else 0
                ),
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.TITLE, self.tr("Title"), defaultValue="Titre de la carte"
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.SOURCES,
                self.tr("Sources"),
                defaultValue="Sources : ",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.AUTHOR,
                self.tr("Author"),
                defaultValue="Auteur : ",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.HTML_LABELS,
                self.tr("Title, sources and author in HTML (b, i, u, br, span style)"),
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LEGEND, self.tr("Legend"), defaultValue=True
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.LEGEND_TITLE,
                self.tr("Legend title"),
                defaultValue="Légende",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterMultipleLayers(
                self.LEGEND_LAYERS,
                self.tr("Layers in the legend (all vector layers if empty)"),
                layerType=Qgis.ProcessingSourceType.VectorAnyGeometry,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterMapTheme(
                self.MAP_THEME, self.tr("Map theme"), optional=True
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOCK_LAYERS,
                self.tr("Lock layers (the layers visible now; not with a map theme)"),
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOCK_STYLES,
                self.tr("Lock styles for layers (with locked layers)"),
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.BASEMAP,
                self.tr("Basemap"),
                options=[
                    self.tr("None (project layers only)"),
                    self.tr("Natural Earth - countries"),
                    self.tr("IGN - Plan IGN (vector tiles)"),
                    self.tr("IGN - Plan IGN v2 (raster tiles)"),
                    self.tr("IGN - orthophotos"),
                    *(basemap.name for basemap in XYZ_BASEMAPS.values()),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.BASEMAP_STYLE,
                self.tr("Natural Earth style"),
                options=[
                    self.tr("Neutral grey"),
                    self.tr("Blue sea"),
                    self.tr("Dark"),
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterFileDestination(
                self.OUTPUT_TEMPLATE,
                self.tr("Layout template"),
                fileFilter=self.tr("QGIS layout template (*.qpt)"),
                optional=True,
                createByDefault=False,
            )
        )
        self.addOutput(
            QgsProcessingOutputString(self.LAYOUT_NAME, self.tr("Layout name"))
        )

    # -- Processing -------------------------------------------------------------------

    def ordered_territories(self, territories: list[str], order: str) -> list[str]:
        """Sort the inset territories by the order parameter.

        :param territories: ids of the ticked territories
        :param order: ids separated by commas; the territories it does not name
            come after, in the default order; ``corse`` places Corsica when it is in
            an inset
        """
        wanted = [i.strip() for i in order.split(",") if i.strip()]
        if not wanted:
            return territories
        unknown = [i for i in wanted if i not in self.default_order]
        if unknown:
            message = self.tr("Unknown territories in the order: {}. Known ids: {}")
            raise QgsProcessingException(
                message.format(", ".join(unknown), ", ".join(self.default_order))
            )
        if "corse" in wanted and "corse" not in territories:
            territories = [*territories, "corse"]
        rank = {tid: index for index, tid in enumerate(self.default_order)}
        return sorted(
            territories,
            key=lambda tid: (
                wanted.index(tid) if tid in wanted else len(wanted) + rank[tid]
            ),
        )

    def options_from_parameters(self, parameters, context) -> LayoutOptions:
        """Translate the algorithm parameters into layout options.

        With a preset, the options come from the preset, except the legend layers
        and the map theme, which belong to the project.
        """
        layers = self.parameterAsLayerList(parameters, self.LEGEND_LAYERS, context)
        legend_layers = [layer.id() for layer in layers] if layers else None
        map_theme = self.parameterAsString(parameters, self.MAP_THEME, context) or None
        preset = self.parameterAsString(parameters, self.PRESET, context).strip()
        if preset:
            try:
                options = PresetStore().get(preset)
            except PresetError as err:
                raise QgsProcessingException(str(err)) from err
            options.legend_layers = legend_layers
            options.map_theme = map_theme
            options.lock_layers = self.parameterAsBool(
                parameters, self.LOCK_LAYERS, context
            )
            options.lock_styles = self.parameterAsBool(
                parameters, self.LOCK_STYLES, context
            )
            options.sea_overflow = self.parameterAsBool(
                parameters, self.SEA_OVERFLOW, context
            )
            return options

        territories = self.ordered_territories(
            [
                self.inset_territories[index].id
                for index in self.parameterAsEnums(
                    parameters, self.TERRITORIES, context
                )
            ],
            self.parameterAsString(parameters, self.INSET_ORDER, context),
        )
        view = self.polynesia_views[
            self.parameterAsEnum(parameters, self.POLYNESIA_VIEW, context)
        ]
        options = LayoutOptions(
            language=self.languages[
                self.parameterAsEnum(parameters, self.LANGUAGE, context)
            ],
            name=self.parameterAsString(parameters, self.NAME, context).strip()
            or "France et outre-mer",
            territories=territories,
            corsica=CORSICA_MODES[
                self.parameterAsEnum(parameters, self.CORSICA, context)
            ],
            views={POLYNESIA_ID: view} if view else {},
            scale_mode=SCALE_MODES[
                self.parameterAsEnum(parameters, self.SCALE_MODE, context)
            ],
            arrangement=ARRANGEMENTS[
                self.parameterAsEnum(parameters, self.ARRANGEMENT, context)
            ],
            sea_overflow=self.parameterAsBool(parameters, self.SEA_OVERFLOW, context),
            page_format=list(PAGE_FORMATS)[
                self.parameterAsEnum(parameters, self.PAGE_FORMAT, context)
            ],
            orientation=ORIENTATIONS[
                self.parameterAsEnum(parameters, self.ORIENTATION, context)
            ],
            fit_page_to_content=self.parameterAsBool(
                parameters, self.FIT_PAGE, context
            ),
            title=self.parameterAsString(parameters, self.TITLE, context),
            sources=self.parameterAsString(parameters, self.SOURCES, context),
            author=self.parameterAsString(parameters, self.AUTHOR, context),
            html_labels=self.parameterAsBool(parameters, self.HTML_LABELS, context),
            lock_layers=self.parameterAsBool(parameters, self.LOCK_LAYERS, context),
            lock_styles=self.parameterAsBool(parameters, self.LOCK_STYLES, context),
            show_legend=self.parameterAsBool(parameters, self.LEGEND, context),
            legend_title=self.parameterAsString(parameters, self.LEGEND_TITLE, context),
            legend_layers=legend_layers,
            map_theme=map_theme,
            basemap=BASEMAPS[self.parameterAsEnum(parameters, self.BASEMAP, context)],
            basemap_style=BASEMAP_STYLES[
                self.parameterAsEnum(parameters, self.BASEMAP_STYLE, context)
            ],
        )
        # the default texts of the parameters are French: in the map language
        return relocalize_defaults(options, "fr")

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        options = self.options_from_parameters(parameters, context)
        project = context.project() or QgsProject.instance()
        try:
            result = LayoutBuilder(project).build(options)
        except (LayoutBuildError, ValueError) as err:
            raise QgsProcessingException(str(err)) from err

        for message in result.messages:
            feedback.pushWarning(message)
        feedback.pushInfo(self.tr("Layout created: {}").format(result.layout.name()))

        outputs = {self.LAYOUT_NAME: result.layout.name()}
        template = self.parameterAsFileOutput(parameters, self.OUTPUT_TEMPLATE, context)
        if template:
            if not LayoutBuilder.export_template(result.layout, Path(template)):
                raise QgsProcessingException(
                    self.tr("Could not save the template: {}").format(template)
                )
            outputs[self.OUTPUT_TEMPLATE] = template
        return outputs
