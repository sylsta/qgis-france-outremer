#! python3  # noqa E265

"""Texts of the maps: every territory and framing has one, in step with the data.

.. code-block:: bash

    python -m pytest tests/unit/test_map_texts.py
"""

# standard
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

# project
from carto_france_outremer.core.map_texts import (
    DEFAULT_TEXTS,
    MAP_CONTEXT,
    TERRITORY_NAMES,
    VIEW_NAMES,
)
from carto_france_outremer.core.territories import load_territories

I18N_DIR = Path(__file__).parents[2] / "carto_france_outremer" / "resources" / "i18n"


def map_texts(language: str) -> dict[str, str]:
    """Translations of the texts of the maps."""
    path = I18N_DIR / f"carto_france_outremer_{language}.ts"
    for context in ET.parse(path).getroot().iter("context"):
        if context.find("name").text == MAP_CONTEXT:
            return {
                message.find("source").text: message.find("translation").text
                for message in context.iter("message")
            }
    return {}


class TestMapTexts(unittest.TestCase):
    """English names of the maps and their French translation."""

    def test_every_territory_and_view(self):
        territories = load_territories()
        self.assertEqual(set(TERRITORY_NAMES), set(territories))
        views = {
            (territory.id, view_id)
            for territory in territories.values()
            for view_id in territory.views
            if view_id != "default"
        }
        self.assertEqual(set(VIEW_NAMES), views)

    def test_french_names_match_the_data(self):
        """The French names of the maps are those of territoires.json."""
        french = map_texts("fr")
        for territory in load_territories().values():
            with self.subTest(territory=territory.id):
                source = TERRITORY_NAMES[territory.id]
                self.assertEqual(french[source], territory.name)
            for view_id, view in territory.views.items():
                if view_id != "default":
                    with self.subTest(view=view_id):
                        source = VIEW_NAMES[(territory.id, view_id)]
                        self.assertEqual(french[source], view.name)

    def test_english_names_match_the_data(self):
        """English names with their accents: the sources are plain ASCII."""
        english = map_texts("en")
        for territory in load_territories().values():
            with self.subTest(territory=territory.id):
                source = TERRITORY_NAMES[territory.id]
                self.assertEqual(english.get(source, source), territory.name_en)

    def test_french_defaults(self):
        """The French defaults are those of the layout options."""
        french = map_texts("fr")
        self.assertEqual(french[DEFAULT_TEXTS["title"]], "Titre de la carte")
        self.assertEqual(french[DEFAULT_TEXTS["sources"]], "Sources : ")
        self.assertEqual(french[DEFAULT_TEXTS["author"]], "Auteur : ")
        self.assertEqual(french[DEFAULT_TEXTS["legend_title"]], "Légende")


if __name__ == "__main__":
    unittest.main()
