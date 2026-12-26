#! python3  # noqa E265

"""Tests of the language of the maps.

The French tests need the compiled translation file (lrelease *.ts), as in CI.

.. code-block:: bash

    python -m pytest tests/qgis/test_map_language.py
"""

# standard
import tempfile
from dataclasses import replace
from pathlib import Path

# PyQGIS
from qgis.core import QgsLayoutItemLabel, QgsLayoutItemMap, QgsProject
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.layout_builder import LayoutBuilder, LayoutOptions
from carto_france_outremer.core.map_language import (
    I18N_DIR,
    QM_PREFIX,
    MapLanguage,
    MapLanguageError,
    available_languages,
    language_name,
    relocalize_defaults,
)

start_app()

FRENCH_QM = (I18N_DIR / f"{QM_PREFIX}fr.qm").exists()
NEEDS_FRENCH = unittest.skipUnless(FRENCH_QM, "French .qm not compiled (lrelease)")


class TestMapLanguage(unittest.TestCase):
    """Languages offered and texts of the maps."""

    def test_available_languages(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(available_languages(Path(tmp)), ["en"])
            for code in ("de", "es"):
                (Path(tmp) / f"{QM_PREFIX}{code}.qm").touch()
            (Path(tmp) / "other_it.qm").touch()
            self.assertEqual(available_languages(Path(tmp)), ["de", "en", "es"])
        self.assertIn("en", available_languages())
        self.assertEqual(language_name("fr"), "Français")
        self.assertEqual(language_name("en"), "English")

    def test_english_and_missing(self):
        english = MapLanguage("en")
        self.assertEqual(english.territory_name("guyane"), "French Guiana")
        self.assertEqual(
            english.territory_name("polynesie_francaise", "tahiti"),
            "French Polynesia (Tahiti, Moorea)",
        )
        self.assertEqual(english.territory_name("atlantide", fallback="A"), "A")
        self.assertEqual(english.unit("km"), "km")
        with self.assertRaises(MapLanguageError):
            MapLanguage("xx")
        missing = MapLanguage("xx", strict=False)
        self.assertTrue(missing.missing)
        self.assertEqual(missing.default_text("legend_title"), "Legend")

    @NEEDS_FRENCH
    def test_french(self):
        french = MapLanguage("fr")
        self.assertFalse(french.missing)
        self.assertEqual(french.territory_name("guyane"), "Guyane")
        self.assertEqual(french.default_text("sources"), "Sources : ")

    @NEEDS_FRENCH
    def test_relocalize_defaults(self):
        """Default texts follow the language, typed texts are kept."""
        options = LayoutOptions(title="Ma carte")  # French defaults otherwise
        english = relocalize_defaults(replace(options, language="en"), "fr")
        self.assertEqual(english.title, "Ma carte")
        self.assertEqual(english.sources, "Sources: ")
        self.assertEqual(english.author, "Author: ")
        self.assertEqual(english.legend_title, "Legend")
        back = relocalize_defaults(replace(english, language="fr"), "en")
        self.assertEqual(back, options)


class TestMapLanguageInLayouts(unittest.TestCase):
    """Names of the maps in the layouts."""

    def setUp(self) -> None:
        self.project = QgsProject()
        self.builder = LayoutBuilder(self.project)

    def titles(self, options: LayoutOptions) -> tuple[set, list, list]:
        result = self.builder.build(options, add_to_project=False)
        layout = result.layout
        labels = {
            item.text()
            for item in layout.items()
            if isinstance(item, QgsLayoutItemLabel)
        }
        maps = [i.id() for i in layout.items() if isinstance(i, QgsLayoutItemMap)]
        return labels, maps, result.messages

    def test_english(self):
        labels, maps, messages = self.titles(
            LayoutOptions(
                language="en",
                territories=["guyane", "polynesie_francaise"],
                views={"polynesie_francaise": "tahiti"},
            )
        )
        for name in (
            "Metropolitan France",
            "French Guiana",
            "French Polynesia (Tahiti, Moorea)",
        ):
            self.assertIn(name, labels)
        self.assertFalse(any("translation" in message for message in messages))

    @NEEDS_FRENCH
    def test_french(self):
        labels, _, _ = self.titles(
            LayoutOptions(language="fr", territories=["reunion"])
        )
        self.assertIn("France métropolitaine", labels)
        self.assertIn("La Réunion", labels)

    def test_missing_translation(self):
        """A language without translation file: English names and a message."""
        labels, _, messages = self.titles(LayoutOptions(language="xx"))
        self.assertIn("Metropolitan France", labels)
        self.assertTrue(any("xx" in message for message in messages))


if __name__ == "__main__":
    unittest.main()
