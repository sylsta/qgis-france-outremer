#! python3  # noqa: E265

"""
Presets: named sets of layout options, kept in the QGIS profile and shared as JSON
files.

A preset holds every choice of the dialog that does not depend on a project:
territories and their order, Corsica, framings, scale, page, decorations, basemap.
Legend layers and map theme belong to one project and are left out.
"""

# standard
import json
from dataclasses import asdict, fields
from pathlib import Path

# PyQGIS
from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication

# project
from carto_france_outremer.core.basemaps import CATALOGUE, NATURAL_EARTH_STYLES
from carto_france_outremer.core.composition import (
    PAGE_FORMATS,
    Arrangement,
    Orientation,
    ScaleMode,
)
from carto_france_outremer.core.layout_builder import (
    CORSICA_INSET,
    CORSICA_MODES,
    LayoutOptions,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# Qt translation function: pylupdate extracts the strings of translate("Context", ...)
translate = QCoreApplication.translate

PRESETS_KEY = "plugins/carto_france_outremer/presets"
FILE_FORMAT = "carto_france_outremer.presets"
FILE_VERSION = 1
FILE_SUFFIX = ".json"

# options that depend on one project: never stored in presets
PROJECT_KEYS: tuple[str, ...] = ("legend_layers", "map_theme")
_ENUMS = {
    "scale_mode": ScaleMode,
    "arrangement": Arrangement,
    "orientation": Orientation,
}
# largest margin around a territory, as a share of its extent
MAX_EXTENT_MARGIN = 1.0

# ############################################################################
# ########## Classes ###############
# ##################################


class PresetError(Exception):
    """Raised when a preset or a preset file cannot be read."""


# ############################################################################
# ########## Functions #############
# ##################################


def options_to_dict(options: LayoutOptions, project_keys: bool = False) -> dict:
    """Options as plain JSON values.

    :param project_keys: keep the options that belong to one project
    """
    data = asdict(options)
    for key in _ENUMS:
        data[key] = getattr(options, key).value
    if not project_keys:
        for key in PROJECT_KEYS:
            data.pop(key, None)
    return data


def _is_text_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_text_dict(value) -> bool:
    return isinstance(value, dict) and _is_text_list([*value, *value.values()])


def _is_margin(value) -> bool:
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return number and 0 <= value <= MAX_EXTENT_MARGIN


def _invalid_keys(options: LayoutOptions) -> list[str]:
    """Names of the options whose value cannot be used."""
    checks = {
        "territories": _is_text_list(options.territories),
        "views": _is_text_dict(options.views),
        "corsica": options.corsica in CORSICA_MODES,
        "page_format": options.page_format in tuple(PAGE_FORMATS),
        "basemap": options.basemap is None or options.basemap in tuple(CATALOGUE),
        "basemap_style": options.basemap_style in tuple(NATURAL_EARTH_STYLES),
        "extent_margin": _is_margin(options.extent_margin),
        "legend_layers": options.legend_layers is None
        or _is_text_list(options.legend_layers),
        "map_theme": options.map_theme is None or isinstance(options.map_theme, str),
    }
    defaults = LayoutOptions()
    for field in fields(LayoutOptions):
        if field.name not in checks and field.name not in _ENUMS:
            # texts and tick boxes: same type as the default value
            expected = type(getattr(defaults, field.name))
            checks[field.name] = isinstance(getattr(options, field.name), expected)
    return [key for key, valid in checks.items() if not valid]


def options_from_dict(data: dict) -> LayoutOptions:
    """Options from plain JSON values; unknown keys are ignored.

    :raises PresetError: if a value cannot be used
    """
    if not isinstance(data, dict):
        raise PresetError(translate("Presets", "A preset must be a JSON object."))
    data = dict(data)
    # in the first development versions, Corsica was a checkbox
    if data.pop("corsica_inset", False):
        data["corsica"] = CORSICA_INSET
    known = {field.name for field in fields(LayoutOptions)}
    kwargs = {key: value for key, value in data.items() if key in known}
    try:
        for key, enum in _ENUMS.items():
            if key in kwargs:
                kwargs[key] = enum(kwargs[key])
        options = LayoutOptions(**kwargs)
    except (TypeError, ValueError) as err:
        raise PresetError(
            translate("Presets", "Invalid preset: {}").format(err)
        ) from err
    invalid = _invalid_keys(options)
    if invalid:
        raise PresetError(
            translate("Presets", "Invalid preset: {}").format(", ".join(invalid))
        )
    return options


def presets_to_file_data(presets: dict[str, LayoutOptions]) -> dict:
    """Content of a preset file."""
    return {
        "format": FILE_FORMAT,
        "version": FILE_VERSION,
        "presets": {
            name: options_to_dict(options) for name, options in presets.items()
        },
    }


def presets_from_file_data(data) -> dict[str, LayoutOptions]:
    """Presets of a preset file.

    :raises PresetError: if the content is not a preset file of this plugin
    """
    if not isinstance(data, dict) or data.get("format") != FILE_FORMAT:
        raise PresetError(
            translate("Presets", "This file does not hold presets of this plugin.")
        )
    version = data.get("version")
    if not isinstance(version, int):
        raise PresetError(
            translate("Presets", "This file does not hold presets of this plugin.")
        )
    if version > FILE_VERSION:
        message = translate("Presets", "This file was written by a newer version of the plugin: update it.")  # fmt: skip
        raise PresetError(message)
    presets = data.get("presets")
    if not isinstance(presets, dict):
        raise PresetError(
            translate("Presets", "This file does not hold presets of this plugin.")
        )
    result = {}
    for name, options in presets.items():
        try:
            result[str(name)] = options_from_dict(options)
        except PresetError as err:
            raise PresetError(f"{name} - {err}") from err
    return result


def write_preset_file(path: Path, presets: dict[str, LayoutOptions]) -> None:
    """Write presets to a JSON file.

    :raises PresetError: if the file cannot be written
    """
    try:
        Path(path).write_text(
            json.dumps(presets_to_file_data(presets), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as err:
        raise PresetError(
            translate("Presets", "Could not write {}: {}").format(path, err.strerror)
        ) from err


def read_preset_file(path: Path) -> dict[str, LayoutOptions]:
    """Read presets from a JSON file.

    :raises PresetError: if the file cannot be read or is not a preset file
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as err:
        raise PresetError(
            translate("Presets", "Could not read {}: {}").format(path, err.strerror)
        ) from err
    except ValueError as err:
        raise PresetError(
            translate("Presets", "Could not read {}: {}").format(path, err)
        ) from err
    return presets_from_file_data(data)


def sorted_names(names) -> list[str]:
    """Preset names in alphabetical order, case ignored."""
    return sorted(names, key=lambda name: (name.casefold(), name))


class PresetStore:
    """Presets kept in the QGIS profile settings."""

    def __init__(self, settings_key: str = PRESETS_KEY) -> None:
        self.settings_key = settings_key

    def _stored(self) -> dict[str, dict]:
        """Every stored preset as plain JSON values, readable or not."""
        raw = QgsSettings().value(self.settings_key, "", type=str)
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def load(self) -> dict[str, LayoutOptions]:
        """Every preset, by name; unreadable presets are skipped."""
        presets = {}
        for name, options in self._stored().items():
            try:
                presets[str(name)] = options_from_dict(options)
            except PresetError:
                continue
        return presets

    def save_all(self, presets: dict[str, LayoutOptions]) -> None:
        """Replace every stored preset.

        A preset this version cannot read (written by a newer one, for instance) is
        kept as it is, unless another one takes its name.
        """
        readable = self.load()
        data = {n: raw for n, raw in self._stored().items() if n not in readable}
        data.update({n: options_to_dict(options) for n, options in presets.items()})
        QgsSettings().setValue(self.settings_key, json.dumps(data, ensure_ascii=False))

    def names(self) -> list[str]:
        """Preset names in alphabetical order."""
        return sorted_names(self.load())

    def get(self, name: str) -> LayoutOptions:
        """One preset.

        :raises PresetError: if there is no preset of that name
        """
        presets = self.load()
        if name not in presets:
            raise PresetError(translate("Presets", "Unknown preset: {}").format(name))
        return presets[name]

    def save(self, name: str, options: LayoutOptions) -> None:
        """Add a preset or replace the preset of the same name."""
        name = name.strip()
        if not name:
            raise PresetError(translate("Presets", "A preset needs a name."))
        presets = self.load()
        presets[name] = options
        self.save_all(presets)

    def delete(self, name: str) -> None:
        presets = self.load()
        presets.pop(name, None)
        self.save_all(presets)

    def rename(self, old_name: str, new_name: str) -> None:
        """Rename a preset; an existing preset with the new name is replaced."""
        new_name = new_name.strip()
        if not new_name:
            raise PresetError(translate("Presets", "A preset needs a name."))
        presets = self.load()
        if old_name not in presets:
            raise PresetError(
                translate("Presets", "Unknown preset: {}").format(old_name)
            )
        presets[new_name] = presets.pop(old_name)
        self.save_all(presets)

    def import_presets(
        self, imported: dict[str, LayoutOptions], replace: bool
    ) -> tuple[list[str], list[str]]:
        """Add presets read from a file.

        :param replace: replace the presets of the same name; otherwise keep them
        :return: names added, names replaced
        """
        presets = self.load()
        added, replaced = [], []
        for name, options in imported.items():
            if name in presets:
                if not replace:
                    continue
                replaced.append(name)
            else:
                added.append(name)
            presets[name] = options
        self.save_all(presets)
        return added, replaced
