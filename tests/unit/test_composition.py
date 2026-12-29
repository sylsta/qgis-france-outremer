#! python3  # noqa E265

"""Tests of the page composition (no QGIS needed).

.. code-block:: bash

    python -m pytest -p no:qgis tests/unit/test_composition.py
"""

# standard
import unittest
from collections import Counter

# project
from carto_france_outremer.core.composition import (
    GOOD_FREE_SIZE_MM,
    MAX_NAME_SHARE,
    PAGE_FORMATS,
    Arrangement,
    MapRequest,
    Orientation,
    Rect,
    compose,
    nice_distance,
    nice_scale,
    page_size,
)

# extents (metres, local CRS, 5 % margin) close to those of territoires.json
SIZES: dict[str, tuple[float, float]] = {
    "metropole": (1366000, 1237000),
    "guadeloupe": (99000, 84000),
    "martinique": (53000, 62000),
    "guyane": (370000, 448000),
    "reunion": (73000, 66000),
    "mayotte": (36000, 48000),
    "nouvelle_caledonie": (531000, 398000),
    "saint_pierre_et_miquelon": (24000, 48000),
    "saint_martin_saint_barthelemy": (42000, 31000),
    "polynesie_francaise": (2489000, 2493000),
}
DROM = ["guadeloupe", "martinique", "guyane", "reunion", "mayotte"]
COM = ["saint_pierre_et_miquelon", "saint_martin_saint_barthelemy"]
COM += ["nouvelle_caledonie"]
# width of the names on the page (mm), and their height
NAME_WIDTHS: dict[str, float] = {
    "guadeloupe": 16.0,
    "martinique": 15.0,
    "guyane": 11.0,
    "reunion": 15.0,
    "mayotte": 12.0,
    "nouvelle_caledonie": 25.0,
    "saint_pierre_et_miquelon": 30.0,
    "saint_martin_saint_barthelemy": 37.0,
}
NAME_HEIGHT = 4.6


def requests(ids: list[str], common: bool = True) -> list[MapRequest]:
    return [MapRequest(i, *SIZES[i], common_scale=common) for i in ids]


def named(ids: list[str], common: bool = True) -> list[MapRequest]:
    """Insets whose names take room on the page."""
    return [MapRequest(i, *SIZES[i], common, NAME_WIDTHS[i], NAME_HEIGHT) for i in ids]


class TestHelpers(unittest.TestCase):
    def test_page_size(self):
        self.assertEqual(page_size("A4"), (297.0, 210.0))
        self.assertEqual(page_size("A4", Orientation.PORTRAIT), (210.0, 297.0))
        self.assertEqual(page_size("A3", "portrait"), (297.0, 420.0))
        with self.assertRaises(KeyError):
            page_size("A5")

    def test_nice_scale(self):
        self.assertEqual(nice_scale(5_612_345), 5_700_000)
        self.assertEqual(nice_scale(5_600_000), 5_600_000)
        self.assertEqual(nice_scale(12_345), 13_000)
        self.assertEqual(nice_scale(42), 42)
        with self.assertRaises(ValueError):
            nice_scale(0)

    def test_nice_distance(self):
        self.assertEqual(nice_distance(80_023.537), 50_000)
        self.assertEqual(nice_distance(29_182), 20_000)
        self.assertEqual(nice_distance(1_000), 1_000)
        self.assertEqual(nice_distance(999), 500)
        self.assertEqual(nice_distance(0.3), 0.2)
        with self.assertRaises(ValueError):
            nice_distance(0)

    def test_map_request_check(self):
        with self.assertRaises(ValueError):
            MapRequest("x", 0, 10)


class TestCompose(unittest.TestCase):
    def _check_layout(self, composition, ids):
        """Frames inside the page, no overlap, every inset placed."""
        page = composition
        page_rect_w, page_rect_h = page.page_width, page.page_height
        frames = [composition.main, *composition.insets.values()]
        self.assertEqual(sorted(composition.insets), sorted(ids))
        for rect in frames:
            self.assertGreater(rect.width, 0)
            self.assertGreater(rect.height, 0)
            self.assertGreaterEqual(rect.x, 0)
            self.assertGreaterEqual(rect.y, composition.title.bottom - 1e-6)
            self.assertLessEqual(rect.right, page_rect_w)
            self.assertLessEqual(rect.bottom, composition.footer.y + 1e-6)
            self.assertLessEqual(rect.bottom, page_rect_h)
        for i, first in enumerate(frames):
            for second in frames[i + 1 :]:
                self.assertFalse(first.intersects(second), (first, second))

    def test_all_formats_and_arrangements(self):
        """Every combination gives a valid page."""
        for page_format in PAGE_FORMATS:
            for orientation in Orientation:
                for arrangement in (Arrangement.LEFT_COLUMN, Arrangement.BOTTOM_BAND):
                    for common in (True, False):
                        with self.subTest(
                            f"{page_format} {orientation} {arrangement} {common}"
                        ):
                            width, height = page_size(page_format, orientation)
                            composition = compose(
                                width,
                                height,
                                MapRequest("metropole", *SIZES["metropole"], common),
                                requests(DROM, common),
                                arrangement,
                            )
                            self._check_layout(composition, DROM)

    def test_common_scale(self):
        """At a common scale, every inset has the size of its extent at that scale."""
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            requests(DROM),
            Arrangement.LEFT_COLUMN,
        )
        scale = composition.common_scale
        self.assertIsNotNone(scale)
        self.assertEqual(scale, nice_scale(scale))
        for inset_id, rect in composition.insets.items():
            width_m, height_m = SIZES[inset_id]
            self.assertAlmostEqual(rect.width, width_m / scale * 1000, places=6)
            self.assertAlmostEqual(rect.height, height_m / scale * 1000, places=6)
        # the main map fits in its frame at this scale
        main_w, main_h = SIZES["metropole"]
        self.assertLessEqual(main_w / scale * 1000, composition.main.width + 1e-6)
        self.assertLessEqual(main_h / scale * 1000, composition.main.height + 1e-6)
        # tiny islands are reported
        self.assertIn(("too_small", "mayotte"), composition.warnings)

    def test_independent_scale(self):
        """Insets framed on their own keep their aspect ratio, no common scale."""
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"], common_scale=False),
            requests(DROM, common=False),
        )
        self.assertIsNone(composition.common_scale)
        self.assertEqual(composition.warnings, [])
        for inset_id, rect in composition.insets.items():
            width_m, height_m = SIZES[inset_id]
            self.assertAlmostEqual(rect.width / rect.height, width_m / height_m)

    def test_independent_insets_fill_the_column(self):
        """Regression: free insets were shrunk twice (7 mm wide instead of 21 mm).

        The insets use the room the main map leaves on the side, on as many
        sub-columns as needed, and each fills the width of its sub-column.
        """
        ids = DROM + ["saint_pierre_et_miquelon"]
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"], common_scale=False),
            requests(ids, common=False),
        )
        self._check_layout(composition, ids)
        widths = {round(r.width, 6) for r in composition.insets.values()}
        self.assertEqual(len(widths), 1)  # same sub-column width, nothing shrunk
        self.assertGreater(widths.pop(), 30)
        # the column ends where the main map starts
        right = max(r.right for r in composition.insets.values())
        self.assertAlmostEqual(right + 3.0, composition.main.x)
        # the main map keeps the full height of the content area
        main_w, main_h = SIZES["metropole"]
        self.assertGreaterEqual(
            composition.main.width / composition.main.height, main_w / main_h - 1e-6
        )

    def test_columns_from_the_shortest_to_the_longest(self):
        """The longest sub-column is next to the main map; in each of them, the insets
        stay in display order."""
        several = 0
        for ids in (DROM, DROM + COM, COM + DROM, [*DROM, *COM, "polynesie_francaise"]):
            for page_format in PAGE_FORMATS:
                for orientation in Orientation:
                    for common in (True, False):
                        with self.subTest(
                            ids=ids, page=page_format, to=orientation, common=common
                        ):
                            composition = compose(
                                *page_size(page_format, orientation),
                                MapRequest("metropole", *SIZES["metropole"], common),
                                requests(ids, common),
                            )
                            self.assertEqual(list(composition.insets), ids)
                            columns: list[list] = []
                            for frame in composition.insets.values():
                                for column in columns:
                                    if any(
                                        frame.x < o.right and o.x < frame.right
                                        for o in column
                                    ):
                                        self.assertGreater(frame.y, column[-1].bottom)
                                        column.append(frame)
                                        break
                                else:
                                    columns.append([frame])
                            columns.sort(key=lambda column: column[0].x)
                            bottoms = [column[-1].bottom for column in columns]
                            for left, right in zip(bottoms, bottoms[1:]):
                                self.assertLessEqual(left, right + 1.0)
                            several += len(columns) > 1
        self.assertGreater(several, 10)

    def test_balanced_split(self):
        """Between splits with maps of the same size, the sub-columns of the one kept
        have the closest lengths."""
        # squares of the same size, that can be split in many ways
        insets = [MapRequest(f"inset_{i}", 1000, 1000, False) for i in range(8)]
        for arrangement, orientation in (
            (Arrangement.LEFT_COLUMN, Orientation.LANDSCAPE),
            (Arrangement.BOTTOM_BAND, Orientation.PORTRAIT),
        ):
            with self.subTest(arrangement=arrangement):
                composition = compose(
                    *page_size("A4", orientation),
                    MapRequest("metropole", *SIZES["metropole"], False),
                    insets,
                    arrangement,
                )
                column = arrangement == Arrangement.LEFT_COLUMN
                counts = Counter(
                    round(frame.x if column else frame.y)
                    for frame in composition.insets.values()
                )
                self.assertGreater(len(counts), 1)
                self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)

    def test_com_do_not_reduce_the_common_scale(self):
        """In mixed mode, adding COM keeps the common scale of France + DROM."""
        drom_only = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            requests(DROM),
        )
        com = ["saint_pierre_et_miquelon", "saint_martin_saint_barthelemy"]
        mixed = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            requests(DROM) + requests(com, common=False),
        )
        self.assertEqual(mixed.common_scale, drom_only.common_scale)
        self._check_layout(mixed, DROM + com)

    def test_mixed_scale(self):
        """Common scale for the DROM, own framing for a COM."""
        insets = requests(DROM) + requests(["nouvelle_caledonie"], common=False)
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            insets,
        )
        self.assertIsNotNone(composition.common_scale)
        self._check_layout(composition, [r.id for r in insets])

    def test_common_scale_reduced_when_insets_do_not_fit(self):
        """Polynesia at a common scale forces a smaller scale for every map."""
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            requests(DROM + ["polynesie_francaise"]),
        )
        self._check_layout(composition, DROM + ["polynesie_francaise"])
        self.assertIn(("main_reduced", "metropole"), composition.warnings)

    def test_bottom_band(self):
        """In a band, the insets are side by side under the main map."""
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"], common_scale=False),
            requests(DROM, common=False),
            Arrangement.BOTTOM_BAND,
        )
        rects = list(composition.insets.values())
        for previous, current in zip(rects, rects[1:]):
            self.assertLessEqual(previous.right, current.x)
        for rect in rects:
            self.assertGreaterEqual(rect.y, composition.main.bottom)

    def test_no_inset(self):
        """Without insets, the main map takes the whole content area."""
        composition = compose(
            *page_size("A4"), MapRequest("metropole", *SIZES["metropole"]), []
        )
        self.assertEqual(composition.insets, {})
        self.assertEqual(composition.main.width, 297 - 2 * 8)


class TestNames(unittest.TestCase):
    """The names of the small insets go above their frame, with their own room."""

    def check_names(self, composition, insets: list[MapRequest]) -> None:
        """No name hides much of its map, nor covers another inset."""
        page = Rect(0, 0, composition.page_width, composition.page_height)
        for request in insets:
            frame = composition.insets[request.id]
            name = composition.names.get(request.id)
            if name is None:  # inside the frame
                self.assertLessEqual(request.name_width, frame.width * 1.02)
                share = request.name_width * NAME_HEIGHT / frame.width / frame.height
                # the scale is rounded once the names are placed
                self.assertLess(share, MAX_NAME_SHARE * 1.1, request.id)
            else:  # just above it, centred
                self.assertAlmostEqual(name.bottom, frame.y)
                self.assertAlmostEqual(
                    name.x + name.width / 2, frame.x + frame.width / 2
                )
        cells = list(composition.cells.values())
        for index, cell in enumerate(cells):
            self.assertTrue(page.contains(cell))
            for other in cells[index + 1 :]:
                self.assertFalse(cell.intersects(other), (cell, other))
            if composition.main_extent is None:
                self.assertFalse(cell.intersects(composition.main))

    def test_small_islands(self):
        """At a common scale, only the name of Guyane stays inside its frame."""
        insets = named(DROM)
        composition = compose(
            *page_size("A4"), MapRequest("metropole", *SIZES["metropole"]), insets
        )
        self.check_names(composition, insets)
        self.assertEqual(set(composition.names), set(DROM) - {"guyane"})
        # there was room for them: the maps are as large as without names
        without = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            requests(DROM),
        )
        self.assertEqual(composition.common_scale, without.common_scale)
        self.assertEqual(without.names, {})

    def test_every_page(self):
        """Every format, arrangement and scale mode, with DROM only or COM too."""
        for page_format in PAGE_FORMATS:
            for orientation in Orientation:
                for arrangement in (Arrangement.LEFT_COLUMN, Arrangement.BOTTOM_BAND):
                    for drom, com in ((True, None), (True, True), (True, False)) + (
                        (False, False),
                    ):
                        with self.subTest(
                            f"{page_format} {orientation} {arrangement} {drom} {com}"
                        ):
                            insets = named(DROM, drom)
                            if com is not None:
                                insets += named(COM, com)
                            composition = compose(
                                *page_size(page_format, orientation),
                                MapRequest("metropole", *SIZES["metropole"], drom),
                                insets,
                                arrangement,
                            )
                            self.check_names(composition, insets)

    def test_two_lines(self):
        """A name too long for its frame goes on two lines, if they fit inside."""
        long_name = {"name_width": 30, "name_height": 4.6}
        two_lines = {"wrapped_width": 17, "wrapped_height": 7.5}
        one = MapRequest("spm", 24000, 48000, **long_name)
        two = MapRequest("spm", 24000, 48000, **long_name, **two_lines)
        for frame, above_on_one, above_on_two in (
            ((31, 62), False, False),
            ((25, 50), True, False),
            ((16, 32), True, True),  # too narrow
            ((18, 36), True, True),  # it would hide too much
        ):
            with self.subTest(frame=frame):
                self.assertEqual(one.name_above(*frame), above_on_one)
                self.assertEqual(two.name_above(*frame), above_on_two)

    def test_compose_refuses_sea(self):
        main = MapRequest("metropole", *SIZES["metropole"])
        with self.assertRaises(ValueError):
            compose(297, 210, main, requests(DROM), Arrangement.SEA)

    def test_column_grows_for_a_larger_scale(self):
        """On a portrait page, the column is as thick as Guyane needs, instead of
        shrinking every map to fit a thin one."""
        composition = compose(
            *page_size("A4", Orientation.PORTRAIT),
            MapRequest("metropole", *SIZES["metropole"]),
            requests(DROM),
        )
        across = composition.main.right - composition.insets["guyane"].x
        self.assertGreater(across, 0.97 * (210 - 2 * 8))

    def test_free_insets_stay_readable(self):
        """The common scale does not grow at the expense of the free insets."""
        insets = named(DROM) + named(COM, common=False)
        composition = compose(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            insets,
            Arrangement.BOTTOM_BAND,
        )
        self.check_names(composition, insets)
        for inset_id in COM:
            height = composition.insets[inset_id].height
            self.assertGreaterEqual(height, GOOD_FREE_SIZE_MM)

    def test_no_room_for_the_names(self):
        """Names that fit nowhere stay inside the frames: the page is still made."""
        insets = [
            MapRequest(i, *SIZES[i], True, name_width=500, name_height=5) for i in DROM
        ]
        composition = compose(
            *page_size("A4"), MapRequest("metropole", *SIZES["metropole"]), insets
        )
        self.assertEqual(composition.names, {})
        self.assertEqual(len(composition.insets), len(DROM))


if __name__ == "__main__":
    unittest.main()
