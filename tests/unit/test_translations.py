#! python3  # noqa E265

"""Checks of the translatable strings, without QGIS.

pylupdate5 reads the sources with a simple parser: it only extracts calls written
with plain ASCII string literals and drops calls with a trailing comma (as Black
writes a call spread on several lines). Every string must also be translated in
the French translation file.

.. code-block:: bash

    python -m pytest tests/unit/test_translations.py
"""

# standard
import ast
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = Path(__file__).parents[2] / "carto_france_outremer"
TS_FILE = PACKAGE / "resources" / "i18n" / "carto_france_outremer_fr.ts"


def _calls():
    """Every translate() and tr() call: file, line, context, arguments, source."""
    for path in sorted(PACKAGE.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else None
            name = name or getattr(func, "id", None)
            if name == "translate" and len(node.args) >= 2:
                if ast.unparse(node.args[0]) == "self.__class__.__name__":
                    continue  # the tr() method itself
                context, args = node.args[0], node.args[1:]
            elif name == "tr" and isinstance(func, ast.Attribute) and node.args:
                owner = [
                    c.name
                    for c in classes
                    if c.lineno <= node.lineno <= (c.end_lineno or c.lineno)
                ]
                context, args = ast.Constant(owner[-1] if owner else ""), node.args
            else:
                continue
            yield path, node.lineno, context, args, ast.get_source_segment(source, node)


def _source_strings() -> dict[str, set[str]]:
    """Translatable strings of the sources and UI files, by context."""
    strings: dict[str, set[str]] = {}
    for _, _, context, args, _ in _calls():
        if isinstance(context, ast.Constant) and isinstance(args[0], ast.Constant):
            strings.setdefault(context.value, set()).add(args[0].value)
    for path in PACKAGE.rglob("*.ui"):
        root = ET.parse(path).getroot()
        context = root.find("class").text
        for string in root.iter("string"):
            if string.text and string.attrib.get("notr") != "true":
                strings.setdefault(context, set()).add(string.text)
    return strings


class TestTranslatableStrings(unittest.TestCase):
    """What pylupdate5 can extract, and what is translated."""

    def test_calls_readable_by_pylupdate(self):
        for path, line, context, args, source in _calls():
            with self.subTest(file=path.name, line=line):
                self.assertIsInstance(context, ast.Constant)
                self.assertIsInstance(args[0], ast.Constant)
                self.assertIsInstance(args[0].value, str)
                self.assertTrue(args[0].value.isascii(), "non ASCII source text")
                self.assertIsNone(
                    re.search(r",\s*\)$", source),
                    "trailing comma: write the call on one line with # fmt: skip",
                )

    def test_french_translations(self):
        translated: dict[str, set[str]] = {}
        for context in ET.parse(TS_FILE).getroot().iter("context"):
            name = context.find("name").text
            for message in context.iter("message"):
                translation = message.find("translation")
                if translation.text and translation.get("type") != "unfinished":
                    translated.setdefault(name, set()).add(message.find("source").text)
        for context, strings in _source_strings().items():
            for string in strings:
                with self.subTest(context=context, string=string):
                    self.assertIn(string, translated.get(context, set()))


if __name__ == "__main__":
    unittest.main()
