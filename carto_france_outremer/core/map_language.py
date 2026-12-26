#! python3  # noqa: E265

"""
Language of the texts written on the maps.

The languages offered are the source language (English) and those of the compiled
translation files of the plugin (``resources/i18n/*.qm``). Each map language has its
own translator, independent of the language of QGIS.

The texts in the source code are plain ASCII, as pylupdate5 needs: the English file only
restores the accents and symbols they lack (Réunion, ©).
"""

# standard
from dataclasses import replace
from pathlib import Path

# PyQGIS
from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QCoreApplication, QLocale, QTranslator

# project
from carto_france_outremer.core.map_texts import (
    DEFAULT_TEXTS,
    MAP_CONTEXT,
    TERRITORY_NAMES,
    UNITS,
    VIEW_NAMES,
)

# ############################################################################
# ########## Globals ###############
# ##################################

translate = QCoreApplication.translate

SOURCE_LANGUAGE = "en"
I18N_DIR = Path(__file__).parent.parent / "resources" / "i18n"
QM_PREFIX = "carto_france_outremer_"

# ############################################################################
# ########## Classes ###############
# ##################################


class MapLanguageError(ValueError):
    """Raised when a map language has no translation file."""


def available_languages(i18n_dir: Path = I18N_DIR) -> list[str]:
    """Language codes offered for the maps: the source language and the .qm files."""
    codes = {SOURCE_LANGUAGE}
    for path in Path(i18n_dir).glob(f"{QM_PREFIX}*.qm"):
        codes.add(path.stem[len(QM_PREFIX) :])
    return sorted(codes)


def language_name(code: str) -> str:
    """Name of a language in that language, such as Français; the code if unknown."""
    if code == SOURCE_LANGUAGE:
        return "English"  # Qt says "American English"
    name = QLocale(code).nativeLanguageName()
    return name[:1].upper() + name[1:] if name else code


def ui_language(i18n_dir: Path = I18N_DIR) -> str:
    """Language of QGIS if the plugin has it, otherwise the source language."""
    locale = QgsSettings().value("locale/userLocale", QLocale().name(), type=str)
    code = locale[:2]
    return code if code in available_languages(i18n_dir) else SOURCE_LANGUAGE


class MapLanguage:
    """Texts of the maps in one language.

    :param code: language code, such as fr
    :param strict: raise an error if the language has no translation file;
        otherwise the texts stay in the source language (see :attr:`missing`)
    :raises MapLanguageError: if strict and the language has no translation file
    """

    def __init__(
        self, code: str, i18n_dir: Path = I18N_DIR, strict: bool = True
    ) -> None:
        self.code = code
        self.missing = False  # no translation file: texts in the source language
        self._translator: QTranslator | None = None
        path = Path(i18n_dir) / f"{QM_PREFIX}{code}.qm"
        translator = QTranslator()
        if not path.exists() or not translator.load(str(path)):
            if code == SOURCE_LANGUAGE:
                return
            if strict:
                raise MapLanguageError(self.missing_message())
            self.missing = True
            return
        self._translator = translator

    def missing_message(self) -> str:
        message = translate("MapLanguage", "No translation file for the map language {}: the texts of the maps are in English.")  # fmt: skip
        return message.format(self.code)

    def text(self, source: str) -> str:
        """Translation of an English text of the maps; the text itself if missing."""
        if self._translator is None or not source.isascii():
            # translated sources are ASCII: other texts (attributions of the XYZ
            # tiles) are kept as written
            return source
        lookup = self._translator.translate
        return lookup(MAP_CONTEXT, source) or source

    def territory_name(
        self, territory_id: str, view_id: str | None = None, fallback: str = ""
    ) -> str:
        """Name of a territory, or of one of its framings.

        :param fallback: name used for a territory without a text of the maps
        """
        source = VIEW_NAMES.get((territory_id, view_id or ""))
        source = source or TERRITORY_NAMES.get(territory_id)
        return self.text(source) if source else fallback or territory_id

    def default_text(self, key: str) -> str:
        """Default text of an option: title, sources, author or legend_title."""
        return self.text(DEFAULT_TEXTS[key])

    def unit(self, unit: str) -> str:
        return self.text(UNITS[unit])


def relocalize_defaults(options, old_code: str, i18n_dir: Path = I18N_DIR):
    """Options whose texts still equal the defaults of a language take those of
    the language of the options; texts typed by the user are kept.

    :param options: layout options, with the new language
    :param old_code: language whose defaults the texts may hold
    """
    old = MapLanguage(old_code, i18n_dir, strict=False)
    new = MapLanguage(options.language, i18n_dir, strict=False)
    changes = {
        key: new.default_text(key)
        for key in DEFAULT_TEXTS
        if getattr(options, key) == old.default_text(key)
    }
    return replace(options, **changes)
