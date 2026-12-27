#! python3  # noqa E265

"""Tests of the insets in the sea (no QGIS needed).

.. code-block:: bash

    python -m pytest -p no:qgis tests/unit/test_sea.py
"""

# standard
import math
import unittest

# project
from carto_france_outremer.core.composition import (
    PAGE_FORMATS,
    MapRequest,
    Orientation,
    Rect,
    nice_scale,
    page_size,
)
from carto_france_outremer.core.sea import (
    SEA_MAX_SIZE,
    SEA_PADDING_MM,
    SEA_ZOOMS,
    Grid,
    InsetsDoNotFitError,
    compose_sea,
)
from carto_france_outremer.core.territories import load_territories

# extents (metres, local CRS, 5 % margin) close to those of territoires.json
SIZES: dict[str, tuple[float, float]] = {
    "guadeloupe": (98000, 81000),
    "martinique": (53000, 63000),
    "guyane": (370000, 447000),
    "reunion": (73000, 66000),
    "mayotte": (36000, 48000),
    "saint_pierre_et_miquelon": (24500, 48000),
    "saint_martin_saint_barthelemy": (45000, 33500),
    "wallis_et_futuna": (249000, 145000),
    "polynesie_francaise": (2489000, 2493000),
    "nouvelle_caledonie": (531000, 398000),
}
DROM = list(SIZES)[:5]
EVERYONE = list(SIZES)

TERRITORIES = load_territories()
FRANCE = list(TERRITORIES["metropole"].outline)
# Corsica moved closer to the mainland
CORSICA = [
    tuple((x - 161000, y) for x, y in ring) for ring in TERRITORIES["corse"].outline
]
# framing of France with Corsica moved closer, 5 % margin (Lambert-93, metres)
MAIN_EXTENT = (49800.0, 5992750.0, 1132200.0, 7164250.0)
CORNER = (46.0, 13.0)


def requests(ids: list[str], common: bool = False) -> list[MapRequest]:
    return [MapRequest(i, *SIZES[i], common_scale=common) for i in ids]


def sea(ids, page_format="A4", orientation="landscape", common=False, **options):
    """Composition with the insets in the sea."""
    x_min, y_min, x_max, y_max = MAIN_EXTENT
    options = {"corner": CORNER, "west_share": 1.0, **options}
    outline = options.pop("outline", FRANCE + CORSICA)
    return compose_sea(
        *page_size(page_format, Orientation(orientation)),
        MapRequest("metropole", x_max - x_min, y_max - y_min, common_scale=common),
        MAIN_EXTENT,
        requests(ids, common),
        outline,
        **options,
    )


class TestGrid(unittest.TestCase):
    """Room taken in the frame, cell by cell."""

    def test_block_and_spots(self):
        grid = Grid(20, 10)
        grid.block(0, 0, 8, 10)
        self.assertEqual(grid.best_spot(5, 5, (1.0, 1.0)), (8, 0))
        self.assertIsNone(grid.best_spot(13, 5, (1.0, 1.0)))  # 12 mm left
        self.assertIsNone(grid.best_spot(5, 11, (1.0, 1.0)))
        self.assertTrue(grid.is_free(8, 0, 20, 10))
        self.assertFalse(grid.is_free(7.5, 0, 12, 5))
        self.assertFalse(grid.is_free(15, 0, 21, 5))  # out of the frame
        # nearest corner: top right
        self.assertEqual(grid.corner_spot(4, 3), (16, 0))

    def test_every_width(self):
        """Runs of free cells are found whatever their length."""
        for free in range(1, 30):
            grid = Grid(40, 3)
            grid.block(free, 0, 40, 3)
            self.assertEqual(grid.best_spot(free, 3, (1.0, 1.0)), (0, 0))
            self.assertIsNone(grid.best_spot(free + 1, 3, (1.0, 1.0)))

    def test_rings(self):
        """The inside of a ring is taken, and a margin around it."""
        grid = Grid(40, 40)
        square = ((10.0, 10.0), (30.0, 10.0), (30.0, 30.0), (10.0, 30.0))
        grid.block_rings([square], (0.0, 0.0, 40.0, 40.0), 1.0, 3)
        self.assertFalse(grid.is_free(19, 19, 21, 21))
        self.assertFalse(grid.is_free(0, 0, 8, 40))
        self.assertTrue(grid.is_free(0, 0, 6, 40))
        self.assertTrue(grid.is_free(0, 0, 40, 6))


class TestComposeSea(unittest.TestCase):
    """Insets wherever the main map does not show France."""

    def check(self, composition, outline=None) -> None:
        """Frames inside the page, clear of France and of each other."""
        main = composition.main
        x_min, y_min, x_max, y_max = composition.main_extent
        scale = (x_max - x_min) / main.width
        # the extent has the shape of the frame, and France is never cut
        self.assertAlmostEqual(scale, (y_max - y_min) / main.height, places=3)
        self.assertLessEqual(x_min, MAIN_EXTENT[0] + scale)
        self.assertGreaterEqual(x_max, MAIN_EXTENT[2] - 1)
        self.assertLessEqual(y_min, MAIN_EXTENT[1] + scale)
        self.assertGreaterEqual(y_max, MAIN_EXTENT[3] - scale)
        page = Rect(0, 0, composition.page_width, composition.page_height)
        self.assertTrue(page.contains(main))

        frames = dict(composition.cells)
        if composition.legend:
            frames["legend"] = composition.legend
        frames["corner"] = Rect(main.right - CORNER[0], main.y, *CORNER)
        coast = [
            (main.x + (x - x_min) / scale, main.y + (y_max - y) / scale)
            for ring in (FRANCE + CORSICA if outline is None else outline)
            for x, y in ring
        ]
        for name, rect in frames.items():
            if rect.right <= main.x:
                continue  # in a column, beside the main map
            self.assertTrue(main.contains(rect), name)
            if name == "corner":
                continue
            for x, y in coast:
                across = max(rect.x - x, 0.0, x - rect.right)
                down = max(rect.y - y, 0.0, y - rect.bottom)
                self.assertGreater(math.hypot(across, down), 2.4, (name, x, y))
            for other, frame in frames.items():
                if other != name:
                    self.assertFalse(rect.inflated(2.9).intersects(frame), name)

    def first_row(self, composition) -> list[str]:
        top = composition.main.y + SEA_PADDING_MM
        cells = composition.cells
        return [i for i, rect in cells.items() if abs(rect.y - top) < 1e-6]

    def check_first_row(self, composition) -> None:
        """An inset near the top is in the first row, against the top."""
        top = composition.main.y + SEA_PADDING_MM
        for name, rect in composition.cells.items():
            if rect.y > top + 1e-6:
                above = Rect(rect.x, composition.main.y, rect.width, rect.y - top)
                others = [r for i, r in composition.cells.items() if i != name]
                others.append(
                    Rect(composition.main.right - CORNER[0], top, CORNER[0], CORNER[1])
                )
                if composition.legend:
                    others.append(composition.legend)
                blocked = any(above.inflated(3).intersects(r) for r in others)
                # otherwise France is above
                self.assertTrue(blocked or rect.y - top > 8, name)

    def test_every_page(self):
        """Every format and orientation, at a common scale or not."""
        for page_format in PAGE_FORMATS:
            for orientation in Orientation:
                for ids, common in ((DROM, True), (DROM, False), (EVERYONE[:7], False)):
                    with self.subTest(page_format, o=orientation, n=len(ids), c=common):
                        composition = sea(
                            ids, page_format, orientation, common, legend_size=(30, 20)
                        )
                        self.assertEqual(list(composition.insets), ids)
                        self.check(composition)
                        self.check_first_row(composition)
                        self.assertIsNotNone(composition.legend)
                        scale = composition.common_scale
                        if common:
                            self.assertEqual(scale, nice_scale(scale))
                        else:
                            self.assertIsNone(scale)

    def test_same_page_every_time(self):
        """The same territories always give the same page."""
        first, second = sea(EVERYONE), sea(EVERYONE)
        self.assertEqual(first, second)

    def test_free_insets(self):
        """Same larger side for every free inset, with its own shape."""
        composition = sea(DROM)
        smaller = 210 - 2 * 8 - 14 - 8
        for name, rect in composition.insets.items():
            width, height = SIZES[name]
            self.assertAlmostEqual(rect.width / rect.height, width / height)
            self.assertAlmostEqual(max(rect.width, rect.height), SEA_MAX_SIZE * smaller)

    def test_room_is_used(self):
        """Ten territories on an A4 page: first row filled, large insets, France at
        most 10 % smaller."""
        composition = sea(EVERYONE)
        self.check(composition)
        self.assertGreaterEqual(len(self.first_row(composition)), 2)
        largest = max(r.width for r in composition.insets.values())
        self.assertGreater(largest, 48)  # 46 mm with the former sea areas
        height = MAIN_EXTENT[3] - MAIN_EXTENT[1]
        scale = composition.main_extent[3] - composition.main_extent[1]
        self.assertLessEqual(scale, height * SEA_ZOOMS[-1] * 1.001)

    def test_useless_sea_is_cut(self):
        """The fewer the territories, the narrower the frame, centred on the page."""
        widths = []
        for ids in (["guyane"], DROM[:3], EVERYONE):
            composition = sea(ids)
            main = composition.main
            self.check(composition)
            widths.append(main.width)
            self.assertAlmostEqual(main.x, 297 - main.right)
            # title and sources aligned with the frame
            self.assertAlmostEqual(composition.title.x, main.x)
            self.assertAlmostEqual(composition.footer.right, main.right)
            # France is as large as on the whole page
            if len(ids) < len(EVERYONE):
                height = composition.main_extent[3] - composition.main_extent[1]
                self.assertAlmostEqual(height, MAIN_EXTENT[3] - MAIN_EXTENT[1], delta=1)
        self.assertLess(widths[0], widths[1])
        self.assertLess(widths[1], widths[2])
        self.assertLess(widths[0], 200)

    def test_east_limit(self):
        """The extent stops at the limit and grows westwards instead."""
        limit = MAIN_EXTENT[2] + 20000
        composition = sea(DROM, west_share=2 / 3, east_limit=limit)
        self.check(composition)
        self.assertLessEqual(composition.main_extent[2], limit + 1e-6)
        # a limit inside the territory never crops it
        composition = sea(DROM, west_share=2 / 3, east_limit=0.0)
        self.assertAlmostEqual(composition.main_extent[2], MAIN_EXTENT[2])

    def test_both_sides(self):
        """With sea or foreign land on both sides, both hold insets."""
        real = FRANCE + list(TERRITORIES["corse"].outline)
        composition = sea(EVERYONE, west_share=0.5, outline=real)
        self.check(composition, outline=real)
        middle = composition.main.x + composition.main.width / 2
        sides = {rect.x > middle for rect in composition.insets.values()}
        self.assertEqual(sides, {True, False})

    def test_legend(self):
        """The legend finds room with the insets, or a warning says it does not."""
        for size, fits in (((40.0, 60.0), True), ((40.0, 170.0), False)):
            with self.subTest(size=size):
                composition = sea(DROM, legend_size=size)
                self.check(composition)
                codes = [code for code, _ in composition.warnings]
                self.assertEqual("legend_no_room" not in codes, fits)
                self.assertEqual(composition.legend is not None, fits)

    def test_name_that_goes_above_a_smaller_inset(self):
        """Slightly smaller insets may need more room: their names go above them."""
        names = {
            "guadeloupe": (17.14, 0.0),
            "martinique": (15.7, 0.0),
            "guyane": (11.95, 0.0),
            "reunion": (15.99, 12.81),
            "mayotte": (12.81, 0.0),
            "saint_pierre_et_miquelon": (30.99, 17.43),
            "saint_martin_saint_barthelemy": (37.63, 22.91),
            "wallis_et_futuna": (21.76, 14.26),
            "polynesie_francaise": (43.4, 24.93),
            "nouvelle_caledonie": (25.51, 14.83),
        }
        sizes = {
            "guadeloupe": (98280.507, 84744.564),
            "martinique": (52690.042, 62535.575),
            "guyane": (370022.668, 447623.278),
            "reunion": (72587.775, 66425.697),
            "mayotte": (35839.922, 47463.375),
            "saint_pierre_et_miquelon": (25580.481, 50351.042),
            "saint_martin_saint_barthelemy": (44285.434, 32874.204),
            "wallis_et_futuna": (249139.08, 145136.183),
            "polynesie_francaise": (99974.297, 56136.756),  # Tahiti and Moorea
            "nouvelle_caledonie": (531411.412, 398006.833),
        }
        insets = [
            MapRequest(
                i, *sizes[i], False, one_line, 3.55, two_lines, 6.436 * bool(two_lines)
            )
            for i, (one_line, two_lines) in names.items()
        ]
        composition = compose_sea(
            210.0,
            210.0,
            MapRequest("metropole", 1258400.0, 1171500.0, common_scale=False),
            (41800.0, 5992750.0, 1300200.0, 7164250.0),
            insets,
            FRANCE + list(TERRITORIES["corse"].outline),
            (45.0, 11.55),
            (22.89, 15.06),
        )
        self.assertEqual(list(composition.insets), list(names))

    def test_no_inset(self):
        """Without insets, the frame hugs France."""
        composition = sea([])
        self.assertEqual(composition.insets, {})
        self.assertLess(composition.main.width, 175)

    def test_overflow(self):
        """Insets that do not fit: error, or the last ones in a column."""
        ids = [*DROM, "nouvelle_caledonie", "polynesie_francaise"]
        with self.assertRaises(InsetsDoNotFitError) as context:
            sea(ids, common=True)
        self.assertGreaterEqual(context.exception.count, 1)

        composition = sea(ids, common=True, overflow=True)
        self.check(composition)
        overflowed = [i for code, i in composition.warnings if code == "sea_overflow"]
        self.assertGreaterEqual(len(overflowed), context.exception.count)
        self.assertEqual(overflowed, ids[-len(overflowed) :])
        for map_id in overflowed:
            self.assertLessEqual(
                composition.insets[map_id].right, composition.main.x + 1e-6
            )
        self.assertEqual(list(composition.insets), ids)


if __name__ == "__main__":
    unittest.main()
