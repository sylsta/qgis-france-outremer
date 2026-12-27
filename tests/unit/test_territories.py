#! python3  # noqa E265

"""Tests of the territories file and its loader (no QGIS needed).

.. code-block:: bash

    python -m pytest -p no:qgis tests/unit/test_territories.py
"""

# standard
import json
import tempfile
import unittest
from pathlib import Path

# project
from carto_france_outremer.core.territories import (
    GROUP_COM,
    GROUP_DROM,
    GROUP_METROPOLE,
    BBox,
    TerritoryError,
    default_inset_order,
    insert_at_default_place,
    load_territories,
    territories_by_group,
)


class TestShippedTerritories(unittest.TestCase):
    """The file shipped with the plugin."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.territories = load_territories()

    def test_expected_territories(self):
        """Every territory of the design document is there, in the right group."""
        expected = {
            GROUP_METROPOLE: ["metropole", "corse"],
            GROUP_DROM: ["guadeloupe", "martinique", "guyane", "reunion", "mayotte"],
            GROUP_COM: [
                "saint_pierre_et_miquelon",
                "saint_martin_saint_barthelemy",
                "wallis_et_futuna",
                "polynesie_francaise",
                "nouvelle_caledonie",
            ],
        }
        for group, ids in expected.items():
            self.assertEqual(
                [t.id for t in territories_by_group(self.territories, group)], ids
            )

    def test_antilles_crs(self):
        """Decision: RGAF09 / UTM 20N (EPSG:5490) for the French Antilles."""
        for territory_id in (
            "guadeloupe",
            "martinique",
            "saint_martin_saint_barthelemy",
        ):
            self.assertEqual(self.territories[territory_id].crs, "EPSG:5490")

    def test_metropole_contains_corse(self):
        """Corsica is inside the metropole extent, not inside the 'sans_corse' view."""
        metropole = self.territories["metropole"]
        corse = self.territories["corse"].bbox
        self.assertLessEqual(metropole.bbox.lon_min, corse.lon_min)
        self.assertGreaterEqual(metropole.bbox.lon_max, corse.lon_max)
        self.assertLess(metropole.view("sans_corse").bbox.lon_max, corse.lon_min)

    def test_views(self):
        """Default view and alternative views of French Polynesia."""
        polynesie = self.territories["polynesie_francaise"]
        self.assertEqual(polynesie.view().bbox, polynesie.bbox)
        tahiti = polynesie.view("tahiti").bbox
        societe = polynesie.view("societe").bbox
        # Tahiti is inside the Society Islands, themselves inside the territory
        for inner, outer in ((tahiti, societe), (societe, polynesie.bbox)):
            self.assertGreaterEqual(inner.lon_min, outer.lon_min)
            self.assertLessEqual(inner.lon_max, outer.lon_max)
            self.assertGreaterEqual(inner.lat_min, outer.lat_min)
            self.assertLessEqual(inner.lat_max, outer.lat_max)
        with self.assertRaises(KeyError):
            polynesie.view("unknown")


class TestExtents(unittest.TestCase):
    """Exact extents of the framings of metropolitan France (Lambert-93)."""

    def test_metropole(self):
        metropole = load_territories()["metropole"]
        self.assertEqual(metropole.view().extent, (99000, 6046000, 1243000, 7111000))
        sans_corse = metropole.view("sans_corse").extent
        # Ouessant to Lauterbourg, Lamanere to Bray-Dunes
        self.assertEqual(sans_corse, (99000, 6137000, 1083000, 7111000))
        self.assertIsNone(load_territories()["guyane"].view().extent)


class TestOutline(unittest.TestCase):
    """Simplified outlines, in the CRS of the territory."""

    def test_outlines(self):
        territories = load_territories()
        for territory_id, bounds, area_km2 in (
            ("metropole", (99000, 6136000, 1083000, 7111000), 543000),
            ("corse", (1155000, 6047000, 1243000, 6237000), 8700),
        ):
            with self.subTest(territory_id):
                rings = territories[territory_id].outline
                x_min, y_min, x_max, y_max = bounds
                area = 0.0
                for ring in rings:
                    self.assertNotEqual(ring[0], ring[-1])
                    for x, y in ring:
                        self.assertTrue(x_min <= x <= x_max and y_min <= y <= y_max)
                    area += abs(
                        sum(
                            x1 * y2 - x2 * y1
                            for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])
                        )
                        / 2
                    )
                self.assertAlmostEqual(area / 1e6 / area_km2, 1, delta=0.03)
        self.assertEqual(territories["guyane"].outline, ())

    def test_invalid_outline(self):
        for outline in ([[[0, 0], [1, 1]]], [[0, 1, 2]], ["abc"]):
            raw = {
                "id": "x",
                "name": "x",
                "name_en": "x",
                "group": "drom",
                "crs": "EPSG:2154",
                "bbox": [0, 0, 1, 1],
                "outline": outline,
            }
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "t.json"
                path.write_text(json.dumps({"territories": [raw]}), encoding="utf-8")
                with self.assertRaises(TerritoryError):
                    load_territories(path)


class TestInsetOrder(unittest.TestCase):
    """Default inset order and default place of a ticked territory."""

    def test_default_order(self):
        order = default_inset_order(load_territories())
        self.assertNotIn("metropole", order)
        self.assertEqual(order[:3], ["corse", "guadeloupe", "martinique"])
        self.assertEqual(order[-1], "nouvelle_caledonie")

    def test_insert_at_default_place(self):
        default = ["a", "b", "c", "d", "e"]
        for order, territory, expected in (
            ([], "c", ["c"]),
            (["a", "d"], "c", ["a", "c", "d"]),
            (["b", "d"], "a", ["a", "b", "d"]),
            (["a", "b"], "e", ["a", "b", "e"]),
            # the user moved d before a: c still goes right after a
            (["d", "a"], "c", ["d", "a", "c"]),
            (["d", "b"], "a", ["a", "d", "b"]),  # first: nothing precedes it
            (["a", "c"], "c", ["a", "c"]),  # already there
            (["a"], "unknown", ["a", "unknown"]),  # unknown ids go last
        ):
            with self.subTest(order=order, territory=territory):
                self.assertEqual(
                    insert_at_default_place(order, territory, default), expected
                )


class TestValidation(unittest.TestCase):
    """Malformed files are rejected with a clear error."""

    def test_invalid_extent(self):
        for extent in ([1, 2, 3], [0, 0, 0, 1], ["a", 0, 1, 1]):
            with self.subTest(extent=extent), self.assertRaises(TerritoryError):
                self._load({"territories": [self._territory(extent=extent)]})

    def _load(self, data: dict):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "territoires.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return load_territories(path)

    @staticmethod
    def _territory(**changes) -> dict:
        territory = {
            "id": "test",
            "name": "Test",
            "name_en": "Test",
            "group": "drom",
            "crs": "EPSG:2154",
            "bbox": [0, 0, 1, 1],
        }
        territory.update(changes)
        return territory

    def test_valid(self):
        territories = self._load({"territories": [self._territory()]})
        self.assertEqual(list(territories), ["test"])

    def test_invalid_files(self):
        cases = {
            "no list": {"territories": {}},
            "missing key": {"territories": [{"id": "x"}]},
            "bad group": {"territories": [self._territory(group="dom")]},
            "bad crs": {"territories": [self._territory(crs="2154")]},
            "bad bbox size": {"territories": [self._territory(bbox=[0, 0, 1])]},
            "inverted bbox": {"territories": [self._territory(bbox=[1, 0, 0, 1])]},
            "latitude out of range": {
                "territories": [self._territory(bbox=[0, 0, 1, 95])]
            },
            "duplicated id": {"territories": [self._territory(), self._territory()]},
            "bad view": {"territories": [self._territory(views={"v": {"name": "V"}})]},
        }
        for label, data in cases.items():
            with self.subTest(label), self.assertRaises(TerritoryError):
                self._load(data)

    def test_bbox_tuple(self):
        self.assertEqual(BBox.from_list([1, 2, 3, 4]).as_tuple(), (1.0, 2.0, 3.0, 4.0))


if __name__ == "__main__":
    unittest.main()
