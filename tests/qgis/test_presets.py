#! python3  # noqa E265

"""Tests of the presets: conversion, profile storage and preset files.

.. code-block:: bash

    python -m pytest tests/qgis/test_presets.py
"""

# standard
import json
import tempfile
from pathlib import Path

# PyQGIS
from qgis.core import QgsSettings
from qgis.testing import start_app, unittest

# project
from carto_france_outremer.core.composition import Arrangement, Orientation, ScaleMode
from carto_france_outremer.core.layout_builder import CORSICA_INSET, LayoutOptions
from carto_france_outremer.core.presets import (
    FILE_FORMAT,
    PresetError,
    PresetStore,
    options_from_dict,
    options_to_dict,
    read_preset_file,
    write_preset_file,
)

start_app()

TEST_KEY = "plugins/carto_france_outremer/test_presets"


def _options(**changes) -> LayoutOptions:
    options = LayoutOptions(
        territories=["mayotte", "guyane", "polynesie_francaise"],
        views={"polynesie_francaise": "tahiti"},
        scale_mode=ScaleMode.MIXED,
        arrangement=Arrangement.BOTTOM_BAND,
        orientation=Orientation.PORTRAIT,
        page_format="A3",
        title="Carte d'essai é",
        legend_layers=["layer_id"],
        map_theme="theme",
    )
    for key, value in changes.items():
        setattr(options, key, value)
    return options


class TestConversion(unittest.TestCase):
    """Options <-> plain JSON values."""

    def test_round_trip_without_project_keys(self):
        options = _options()
        data = json.loads(json.dumps(options_to_dict(options)))
        self.assertNotIn("legend_layers", data)
        self.assertNotIn("map_theme", data)
        self.assertEqual(data["scale_mode"], ScaleMode.MIXED.value)
        restored = options_from_dict(data)
        options.legend_layers = None
        options.map_theme = None
        self.assertEqual(restored, options)
        # the order of the territories is kept
        self.assertEqual(
            restored.territories, ["mayotte", "guyane", "polynesie_francaise"]
        )

    def test_project_keys_on_demand(self):
        data = options_to_dict(_options(), project_keys=True)
        self.assertEqual(data["legend_layers"], ["layer_id"])

    def test_tolerant_reading(self):
        """Unknown keys are ignored, the 0.1 Corsica checkbox is converted."""
        options = options_from_dict({"corsica_inset": True, "future_option": 3})
        self.assertEqual(options.corsica, CORSICA_INSET)

    def test_invalid_values(self):
        for data in (
            [],
            {"scale_mode": "nope"},
            {"territories": "guyane"},
            {"views": ["tahiti"]},
            {"territories": [["guyane"]]},
            {"title": 5},
            {"show_legend": "no"},
            {"page_format": "A5"},
            {"page_format": ["A4"]},
            {"corsica": "moon"},
            {"basemap": "google"},
            {"basemap_style": None},
            {"extent_margin": "x"},
            {"extent_margin": -0.6},
            {"extent_margin": True},
        ):
            with self.subTest(data=data), self.assertRaises(PresetError):
                options_from_dict(data)

    def test_every_option_is_checked(self):
        """Whatever the option, a value of the wrong type is refused by name."""
        for key in options_to_dict(LayoutOptions(), project_keys=True):
            with self.subTest(key=key), self.assertRaises(PresetError):
                options_from_dict({key: {"wrong": 1}})


class TestPresetStore(unittest.TestCase):
    """Presets kept in the profile settings."""

    def setUp(self) -> None:
        QgsSettings().remove(TEST_KEY)
        self.store = PresetStore(TEST_KEY)

    def tearDown(self) -> None:
        QgsSettings().remove(TEST_KEY)

    def test_save_get_rename_delete(self):
        self.assertEqual(self.store.names(), [])
        self.store.save("  b preset ", _options())
        self.store.save("A preset", LayoutOptions())
        self.assertEqual(self.store.names(), ["A preset", "b preset"])
        self.assertEqual(self.store.get("b preset").page_format, "A3")
        self.assertIsNone(self.store.get("b preset").legend_layers)

        self.store.rename("b preset", "C preset")
        self.assertEqual(self.store.names(), ["A preset", "C preset"])
        self.store.delete("A preset")
        self.assertEqual(self.store.names(), ["C preset"])

        with self.assertRaises(PresetError):
            self.store.get("A preset")
        with self.assertRaises(PresetError):
            self.store.save("  ", LayoutOptions())
        with self.assertRaises(PresetError):
            self.store.rename("A preset", "D")

    def test_broken_settings(self):
        """A broken setting or preset does not prevent reading the others."""
        QgsSettings().setValue(TEST_KEY, "not json")
        self.assertEqual(self.store.load(), {})
        QgsSettings().setValue(
            TEST_KEY, json.dumps({"ok": {}, "broken": {"scale_mode": "nope"}})
        )
        self.assertEqual(self.store.names(), ["ok"])

    def test_unreadable_preset_is_kept(self):
        """Saving another preset does not erase one this version cannot read."""
        future = {"scale_mode": "from_a_newer_version"}
        QgsSettings().setValue(TEST_KEY, json.dumps({"future": future}))
        self.store.save("mine", LayoutOptions())
        self.assertEqual(self.store.names(), ["mine"])
        self.store.delete("mine")
        stored = json.loads(QgsSettings().value(TEST_KEY, "", type=str))
        self.assertEqual(stored, {"future": future})

    def test_import(self):
        self.store.save("kept", LayoutOptions(title="old"))
        imported = {"kept": LayoutOptions(title="new"), "new": LayoutOptions()}

        added, replaced = self.store.import_presets(imported, replace=False)
        self.assertEqual((added, replaced), (["new"], []))
        self.assertEqual(self.store.get("kept").title, "old")

        added, replaced = self.store.import_presets(imported, replace=True)
        self.assertEqual((added, replaced), ([], ["kept", "new"]))
        self.assertEqual(self.store.get("kept").title, "new")


class TestPresetFiles(unittest.TestCase):
    """Presets shared as JSON files."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "presets.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_round_trip(self):
        presets = {"DROM seuls A4": _options(legend_layers=None, map_theme=None)}
        write_preset_file(self.path, presets)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["format"], FILE_FORMAT)
        self.assertIn("Carte d'essai é", self.path.read_text(encoding="utf-8"))
        self.assertEqual(read_preset_file(self.path), presets)

    def test_bad_files(self):
        contents = (
            "not json",
            json.dumps({"presets": {}}),
            json.dumps({"format": FILE_FORMAT, "version": 99, "presets": {}}),
            json.dumps({"format": FILE_FORMAT, "version": "1", "presets": {}}),
            json.dumps({"format": FILE_FORMAT, "presets": {}}),
            json.dumps({"format": FILE_FORMAT, "version": 1, "presets": []}),
        )
        for content in contents:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(PresetError):
                    read_preset_file(self.path)
        # the message tells which preset is wrong, and why
        presets = {"ok": {}, "Atlas": {"title": 5}}
        data = {"format": FILE_FORMAT, "version": 1, "presets": presets}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(PresetError, "Atlas.*title"):
            read_preset_file(self.path)
        with self.assertRaises(PresetError):
            read_preset_file(Path(self.tmp.name) / "missing.json")
        with self.assertRaises(PresetError):
            write_preset_file(Path(self.tmp.name) / "no" / "dir.json", {})


if __name__ == "__main__":
    unittest.main()
