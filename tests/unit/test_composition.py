#! python3  # noqa E265

"""Tests of the page composition (no QGIS needed).

.. code-block:: bash

    python -m pytest -p no:qgis tests/unit/test_composition.py
"""

# standard
import unittest

# project
from carto_france_outremer.core.composition import (
    GOOD_FREE_SIZE_MM,
    MAX_NAME_SHARE,
    PAGE_FORMATS,
    Arrangement,
    InsetsDoNotFitError,
    MapRequest,
    Orientation,
    Rect,
    SeaArea,
    _area_rect,
    compose,
    compose_sea,
    nice_distance,
    nice_scale,
    page_size,
)
from carto_france_outremer.core.territories import load_territories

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

    def test_com_do_not_reduce_the_common_scale(self):
        """In mixed mode, adding COM keeps the common scale of metropole + DROM."""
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

    def test_in_the_sea(self):
        """In the sea, the names above the frames keep clear of the other insets."""
        insets = named(DROM)
        composition = compose_sea(
            *page_size("A4"),
            MapRequest("metropole", *SIZES["metropole"]),
            MAIN_EXTENT,
            insets,
            list(load_territories()["metropole"].sea_areas),
        )
        self.check_names(composition, insets)
        self.assertEqual(set(composition.names), set(DROM) - {"guyane"})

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


# extent of metropolitan France without Corsica, 5 % margin (Lambert-93, metres)
MAIN_EXTENT = (-32000.0, 6098000.0, 1193000.0, 7197000.0)
AREAS = list(load_territories()["metropole"].sea_areas)
COM = [
    "saint_pierre_et_miquelon",
    "saint_martin_saint_barthelemy",
    "nouvelle_caledonie",
]


def sea_main(common: bool = True) -> MapRequest:
    width = MAIN_EXTENT[2] - MAIN_EXTENT[0]
    height = MAIN_EXTENT[3] - MAIN_EXTENT[1]
    return MapRequest("metropole", width, height, common_scale=common)


class TestComposeSea(unittest.TestCase):
    """Insets over the main map, in the sea areas."""

    def check(self, composition, reserved=(0.0, 0.0), obstacles=()):
        """Frames inside the page, insets in sea areas, nothing overlapping."""
        main = composition.main
        x_min, y_min, x_max, y_max = composition.main_extent
        # the extent grows to the shape of the frame and keeps the territory
        self.assertAlmostEqual(
            (x_max - x_min) / main.width, (y_max - y_min) / main.height, places=3
        )
        self.assertLessEqual(x_min, MAIN_EXTENT[0] + 1)
        self.assertGreaterEqual(x_max, MAIN_EXTENT[2] - 1)
        self.assertLessEqual(y_min, MAIN_EXTENT[1] + 1)
        self.assertGreaterEqual(y_max, MAIN_EXTENT[3] - 1)
        page = Rect(0, 0, composition.page_width, composition.page_height)
        self.assertTrue(page.contains(main))

        scale = (x_max - x_min) / main.width
        areas = [_area_rect(a, main, composition.main_extent, scale) for a in AREAS]
        frames = list(composition.insets.items())
        if composition.legend:
            frames.append(("legend", composition.legend))
        blocked = [Rect(main.x, main.y, *reserved)] if reserved[0] else []
        for ox_min, oy_min, ox_max, oy_max in obstacles:
            blocked.append(
                Rect(
                    main.x + (ox_min - x_min) / scale,
                    main.y + (y_max - oy_max) / scale,
                    (ox_max - ox_min) / scale,
                    (oy_max - oy_min) / scale,
                )
            )
        for name, rect in frames:
            in_column = rect.right <= main.x
            if not in_column:
                self.assertTrue(
                    any(area and area.contains(rect, 1e-3) for area in areas), name
                )
            for other in blocked:
                self.assertFalse(rect.intersects(other, 1e-3), name)
            blocked.append(rect)

    def test_formats_and_scale_modes(self):
        for page_format in PAGE_FORMATS:
            for orientation in Orientation:
                for common in (True, False):
                    with self.subTest(page_format, orientation=orientation, c=common):
                        width, height = page_size(page_format, orientation)
                        composition = compose_sea(
                            width,
                            height,
                            sea_main(common),
                            MAIN_EXTENT,
                            requests(DROM + COM[:2], common),
                            AREAS,
                            reserved=(45.0, 13.0),
                            legend_size=(30.0, 20.0),
                        )
                        self.assertEqual(list(composition.insets), DROM + COM[:2])
                        self.check(composition, reserved=(45.0, 13.0))
                        if common:
                            self.assertEqual(
                                composition.common_scale,
                                nice_scale(composition.common_scale),
                            )
                        else:
                            self.assertIsNone(composition.common_scale)

    def test_west_share(self):
        """With west_share 1, the extent grows westwards only."""
        composition = compose_sea(
            297, 210, sea_main(), MAIN_EXTENT, requests(DROM), AREAS, west_share=1.0
        )
        self.assertAlmostEqual(composition.main_extent[2], MAIN_EXTENT[2])
        self.assertLess(composition.main_extent[0], MAIN_EXTENT[0])

    def test_east_limit(self):
        """The extent stops at the limit and grows westwards instead."""
        limit = MAIN_EXTENT[2] + 20000
        composition = compose_sea(
            297, 210, sea_main(), MAIN_EXTENT, requests(DROM), AREAS, east_limit=limit
        )
        self.check(composition)
        self.assertAlmostEqual(composition.main_extent[2], limit)
        # a limit inside the territory never crops it
        composition = compose_sea(
            297, 210, sea_main(), MAIN_EXTENT, requests(DROM), AREAS, east_limit=0.0
        )
        self.assertAlmostEqual(composition.main_extent[2], MAIN_EXTENT[2])

    def test_legend(self):
        """The legend finds room with the insets, or a warning says it does not."""
        for size, fits in (((40.0, 60.0), True), ((40.0, 170.0), False)):
            with self.subTest(size=size):
                composition = compose_sea(
                    297,
                    210,
                    sea_main(False),
                    MAIN_EXTENT,
                    requests(DROM, False),
                    AREAS,
                    legend_size=size,
                )
                self.check(composition)
                codes = [code for code, _ in composition.warnings]
                self.assertEqual("legend_no_room" not in codes, fits)
                self.assertEqual(composition.legend is not None, fits)

    def test_obstacles(self):
        """Insets keep clear of an obstacle, here the whole Bay of Biscay."""
        biscay = (-500000.0, 6000000.0, 270000.0, 6680000.0)
        composition = compose_sea(
            297,
            210,
            sea_main(False),
            MAIN_EXTENT,
            requests(DROM, False),
            AREAS,
            obstacles_m=[biscay],
        )
        self.check(composition, obstacles=[biscay])

    def test_start_corner(self):
        """In an area, the first inset is the nearest to its start corner."""
        area = SeaArea("only", x_max=600000.0, start="bottom_left", flow="row")
        composition = compose_sea(
            297, 210, sea_main(False), MAIN_EXTENT, requests(DROM[:2], False), [area]
        )
        first, second = (composition.insets[i] for i in DROM[:2])
        main = composition.main
        self.assertAlmostEqual(first.bottom, main.bottom - 2.0)  # 2 mm padding
        self.assertAlmostEqual(first.x, main.x + 2.0)
        self.assertGreater(second.x, first.right)  # same row, to the right

    def test_overflow(self):
        """Insets that do not fit: error, or the last ones in a column."""
        insets = requests(DROM + ["polynesie_francaise"], True)
        small = [SeaArea("corner", x_max=100000.0, y_min=7100000.0)]
        with self.assertRaises(InsetsDoNotFitError) as context:
            compose_sea(297, 210, sea_main(), MAIN_EXTENT, insets, small)
        self.assertGreaterEqual(context.exception.count, 1)

        composition = compose_sea(
            297, 210, sea_main(), MAIN_EXTENT, insets, small, overflow=True
        )
        overflowed = [i for code, i in composition.warnings if code == "sea_overflow"]
        self.assertEqual(len(overflowed), context.exception.count)
        self.assertEqual(overflowed, [r.id for r in insets][-len(overflowed) :])
        main = composition.main
        for map_id in overflowed:
            self.assertLessEqual(composition.insets[map_id].right, main.x)
        self.assertEqual(list(composition.insets), [r.id for r in insets])

    def test_compose_refuses_sea(self):
        with self.assertRaises(ValueError):
            compose(297, 210, sea_main(), requests(DROM), Arrangement.SEA)

    def test_bad_area(self):
        with self.assertRaises(ValueError):
            SeaArea("x", start="middle")
        with self.assertRaises(ValueError):
            SeaArea("x", flow="spiral")


if __name__ == "__main__":
    unittest.main()
