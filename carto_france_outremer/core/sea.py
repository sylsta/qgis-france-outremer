#! python3  # noqa: E265

"""Composition of the page with the insets over the main map, in the sea.

Pure computation, without PyQGIS, as in ``composition.py``. The insets go wherever the
main map does not show France: many arrangements are tried, always the same ones, so
that a selection of territories always gives the same page. The frame of the main map
depends on the insets: the country is slightly smaller if they gain a lot from it, and
the sea they do not need is cut off.
"""

# standard
import math
import random
from dataclasses import dataclass, field

# project
from carto_france_outremer.core.composition import (
    MIN_READABLE_SIZE_MM,
    Arrangement,
    Composition,
    MapRequest,
    Rect,
    compose,
    nice_scale,
)

# ############################################################################
# ########## Globals ###############
# ##################################

# the main map may be zoomed out by these factors to give more room to the insets, if
# their area grows by at least the same share
SEA_ZOOMS: tuple[float, ...] = (1.0, 1.05, 1.1)
# further, one step after the other, only if the insets do not fit
SEA_FALLBACK_ZOOMS: tuple[float, ...] = (1.2, 1.35, 1.5, 1.7)
# the main map is zoomed out no further than this to find room for the legend too
SEA_LEGEND_MAX_ZOOM: float = 1.35
# larger side of the free insets: smallest one, wanted one and largest one (the last two
# as shares of the smaller side of the main frame)
SEA_MIN_SIZE_MM: float = 15.0
SEA_PREFERRED_SIZE: float = 0.14
SEA_MAX_SIZE: float = 0.32
# room kept between the insets and the edge of the main frame, mm
SEA_PADDING_MM: int = 2
# the sea is not cut off for less than this, mm; and a little more of it is kept than
# strictly needed, to line up the insets
SEA_MIN_CUT_MM: float = 5.0
SEA_SLACK_MM: int = 5
# an inset may move this far to line up with another one, mm
SEA_SNAP_MM: float = 9.0

# arrangements tried: how much going right and going down cost when an inset looks for
# its place, and number of shuffled orders, besides the sorted ones
RULES: tuple[tuple[float, float], ...] = (
    (1.0, 0.01),  # column after column
    (0.01, 1.0),  # row after row
    (1.0, 1.0),
    (1.0, 0.4),
    (0.4, 1.0),
)
SHUFFLES: int = 12

Ring = tuple[tuple[float, float], ...]
Extent = tuple[float, float, float, float]

# ############################################################################
# ########## Classes ###############
# ##################################


class InsetsDoNotFitError(ValueError):
    """Raised when the insets do not all fit in the sea."""

    def __init__(self, count: int) -> None:
        super().__init__(f"{count} inset map(s) do not fit in the sea")
        self.count = count  # insets that would go in a column


class Grid:
    """Room taken in a frame, on cells of 1 mm: an integer per row, a bit per cell."""

    def __init__(self, width: float, height: float) -> None:
        self.width, self.height = int(width + 1e-6), int(height + 1e-6)
        self.full = (1 << self.width) - 1
        self.rows = [0] * self.height

    def copy(self) -> "Grid":
        """An independent copy."""
        grid = Grid(self.width, self.height)
        grid.rows = list(self.rows)
        return grid

    def block(self, x: float, y: float, right: float, bottom: float) -> None:
        """Take every cell a rectangle touches."""
        first = max(0, math.floor(x + 1e-6))
        last = min(self.width, math.ceil(right - 1e-6))
        if last <= first:
            return
        bits = ((1 << (last - first)) - 1) << first
        top = max(0, math.floor(y + 1e-6))
        for row in range(top, min(self.height, math.ceil(bottom - 1e-6))):
            self.rows[row] |= bits

    def block_rings(self, rings: list[Ring], extent: Extent, scale: float, gap: int):
        """Take the cells inside rings (metres), and those nearer than a gap (mm)."""
        shape = Grid(self.width, self.height)
        x_min, y_max = extent[0], extent[3]
        crossings: list[list[float]] = [[] for _ in range(self.height)]
        for ring in rings:
            points = [((x - x_min) / scale, (y_max - y) / scale) for x, y in ring]
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                if y1 > y2:
                    x1, y1, x2, y2 = x2, y2, x1, y1
                slope = (x2 - x1) / (y2 - y1) if y2 > y1 else 0.0
                for row in range(max(0, int(y1)), min(self.height, int(y2) + 1)):
                    # the part of the side in this row, then its middle line
                    a = x1 + slope * (max(y1, row) - y1)
                    b = x1 + slope * (min(y2, row + 1) - y1) if y2 > y1 else x2
                    shape.block(min(a, b), row, max(a, b) + 1e-3, row + 1)
                    if y1 <= row + 0.5 < y2:
                        crossings[row].append(x1 + slope * (row + 0.5 - y1))
        for row, xs in enumerate(crossings):
            xs.sort()
            for left, right in zip(xs[::2], xs[1::2]):
                shape.block(left, row, right, row + 1)
        for shift in range(-gap, gap + 1):
            reach = int(math.sqrt((gap + 0.5) ** 2 - shift**2))
            for row in range(max(0, -shift), min(self.height, self.height - shift)):
                bits = shape.rows[row + shift]
                if bits:
                    wide = bits
                    for step in range(1, reach + 1):
                        wide |= bits << step | bits >> step
                    self.rows[row] |= wide & self.full

    def is_free(self, x: float, y: float, right: float, bottom: float) -> bool:
        """Tell if no cell of a rectangle is taken, and if it is inside the frame."""
        if x < -1e-6 or y < -1e-6:
            return False
        if right > self.width + 1e-6 or bottom > self.height + 1e-6:
            return False
        probe = Grid(self.width, 0)
        probe.height = 1
        probe.rows = [0]
        probe.block(x, 0, right, 1)
        rows = range(math.floor(y + 1e-6), math.ceil(bottom - 1e-6))
        return not any(self.rows[row] & probe.rows[0] for row in rows)

    def spots(self, width: float, height: float):
        """For each row, the columns where a rectangle may have its top-left corner.

        :return: (row, bits) pairs, without the rows that have none
        """
        columns, rows = math.ceil(width - 1e-6), math.ceil(height - 1e-6)
        if columns > self.width or rows > self.height:
            return
        # cells taken in `span` rows under each one, by doubling
        taken, span = self.rows, 1
        while span * 2 <= rows:
            taken = [a | b for a, b in zip(taken, taken[span:])]
            span *= 2
        rest = rows - span
        inside = (1 << (self.width - columns + 1)) - 1
        for row in range(self.height - rows + 1):
            free = ~(taken[row] | taken[row + rest]) & self.full
            run = 1
            while free and run * 2 <= columns:
                free &= free >> run
                run *= 2
            free &= free >> (columns - run)
            free &= inside
            if free:
                yield row, free

    def best_spot(
        self, width: float, height: float, rule: tuple[float, float]
    ) -> tuple[int, int] | None:
        """Free place with the lowest cost, from the top-left corner."""
        right_cost, down_cost = rule
        best, best_cost = None, math.inf
        for row, free in self.spots(width, height):
            if row * down_cost >= best_cost:
                break
            column = (free & -free).bit_length() - 1
            cost = column * right_cost + row * down_cost
            if cost < best_cost:
                best, best_cost = (column, row), cost
        return best

    def corner_spot(self, width: float, height: float) -> tuple[int, int] | None:
        """Free place nearest to a corner: top right, or bottom right, or left."""
        best, best_cost = None, math.inf
        for row, free in self.spots(width, height):
            last, first = free.bit_length() - 1, (free & -free).bit_length() - 1
            from_right = self.width - last - width
            from_bottom = self.height - row - height
            for column, cost in (
                (last, from_right + row),
                (last, from_right + from_bottom + 5),
                (first, first + from_bottom + 10),
            ):
                if cost < best_cost:
                    best, best_cost = (column, row), cost
        return best


@dataclass
class _Sea:
    """What does not change from one arrangement to the next."""

    insets: list[MapRequest]
    outline: list[Ring]
    legend: tuple[float, float] | None
    corner: tuple[float, float]  # kept free at the top right
    gap: float
    attempts: list[tuple[list[int], tuple[float, float]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        """List the arrangements to try: orders of the insets and rules."""
        indexes = list(range(len(self.insets)))
        shape = [(r.width_m, r.height_m) for r in self.insets]

        def ratio(i: int) -> float:
            return shape[i][1] / shape[i][0]

        orders = [
            indexes,
            sorted(indexes, key=lambda i: -ratio(i)),
            sorted(indexes, key=ratio),
            sorted(indexes, key=lambda i: abs(math.log(ratio(i)))),
            sorted(indexes, key=lambda i: -shape[i][0] * shape[i][1]),
        ]
        shuffler = random.Random(0)  # noqa: S311 - always the same orders
        for _ in range(SHUFFLES):
            shuffled = list(indexes)
            shuffler.shuffle(shuffled)
            orders.append(shuffled)
        seen = set()
        for order in orders:
            if tuple(order) not in seen:
                seen.add(tuple(order))
                self.attempts += [(order, rule) for rule in RULES]

    def frames(self, size: float, scale: float) -> list[tuple[float, float]]:
        """Width and height of the insets, the free ones with a given larger side."""
        result = []
        for request in self.insets:
            ratio = 1 / scale
            if not request.common_scale:
                ratio = size / max(request.width_m, request.height_m)
            result.append((request.width_m * ratio, request.height_m * ratio))
        return result

    def cells(self, size: float, scale: float) -> list[tuple[float, float]]:
        """Room of the insets, with the names that go above their frame."""
        return [
            request.cell(*frame, request.name_above(*frame))
            for request, frame in zip(self.insets, self.frames(size, scale))
        ]


@dataclass
class _View:
    """A main map: its frame (size only), its extent and the room it leaves."""

    width: float
    height: float
    extent: Extent
    scale: float
    grid: Grid


@dataclass
class _Arrangement:
    """Places of the insets (top-left corner and room) and of the legend."""

    cells: list[Rect]
    legend: Rect | None


# ############################################################################
# ########## Functions #############
# ##################################


def _arrange(
    sea: _Sea, grid: Grid, cells: list[tuple[float, float]], attempt
) -> _Arrangement | None:
    """Put the insets one after the other where a rule sends them, then the legend."""
    order, rule = attempt
    taken = grid.copy()
    placed: list[Rect | None] = [None] * len(cells)
    for index in order:
        width, height = cells[index]
        spot = taken.best_spot(width, height, rule)
        if spot is None:
            return None
        rect = placed[index] = Rect(*spot, width, height)
        room = rect.inflated(sea.gap)
        taken.block(room.x, room.y, room.right, room.bottom)
    legend = None
    if sea.legend is not None:
        spot = taken.corner_spot(*sea.legend)
        if spot is None:
            return None
        legend = Rect(*spot, *sea.legend)
    return _Arrangement(placed, legend)


def _first_fit(sea: _Sea, view: _View, size: float, attempts=None):
    """First arrangement that fits with free insets of a given size, or None."""
    cells = sea.cells(size, view.scale)
    free = sum(view.width - bin(row).count("1") for row in view.grid.rows)
    if sum(w * h for w, h in cells) > free:
        return None
    for attempt in attempts or sea.attempts:
        found = _arrange(sea, view.grid, cells, attempt)
        if found is not None:
            return found
    return None


def _largest_size(
    sea: _Sea, view: _View, low: float, high: float, thorough: bool = True
) -> float | None:
    """Largest size of the free insets, None if they do not fit at the lowest one.

    :param thorough: try every arrangement; otherwise the first ones only
    """
    attempts = sea.attempts if thorough else sea.attempts[: 4 * len(RULES)]
    if _first_fit(sea, view, low, attempts) is None:
        return None
    if not _has_free(sea.insets):
        return high
    size = low
    for step in (1.08, 1.015) if thorough else (1.08, 1.03):
        for attempt in attempts:
            while size < high:
                larger = min(high, size * step)
                cells = sea.cells(larger, view.scale)
                if _arrange(sea, view.grid, cells, attempt) is None:
                    break
                size = larger
    return size


def _tidy(sea: _Sea, view: _View, found: _Arrangement) -> _Arrangement:
    """Slide the insets up then left as far as they go, and line them up.

    The first row is so against the top of the frame.
    """
    cells = list(found.cells)

    def is_free(index: int, rect: Rect) -> bool:
        room = rect.inflated(sea.gap - 1e-6)
        if any(room.intersects(o) for i, o in enumerate(cells) if i != index):
            return False
        if found.legend is not None and room.intersects(found.legend):
            return False
        return view.grid.is_free(rect.x, rect.y, rect.right, rect.bottom)

    def slide(index: int, upwards: bool) -> Rect:
        """As far as possible up, or left: against another inset, France or the edge."""
        rect = cells[index]
        start = rect.y if upwards else rect.x
        stops = {float(SEA_PADDING_MM)}
        stops.update((o.bottom if upwards else o.right) + sea.gap for o in cells)
        stops.update(float(n) for n in range(SEA_PADDING_MM, int(start) + 1))
        best = rect
        for stop in sorted((s for s in stops if s < start - 1e-6), reverse=True):
            moved = (
                Rect(rect.x, stop, rect.width, rect.height)
                if upwards
                else Rect(stop, rect.y, rect.width, rect.height)
            )
            if not is_free(index, moved):
                break
            best = moved
        return best

    def raise_to_first_row(index: int) -> Rect:
        """Against the top of the frame, a little to the side if needed."""
        rect = cells[index]
        reach = int(SEA_SNAP_MM)
        for shift in sorted(range(-reach, reach + 1), key=abs):
            moved = Rect(rect.x + shift, float(SEA_PADDING_MM), rect.width, rect.height)
            if is_free(index, moved):
                return moved
        return rect

    for _ in range(4):
        before = list(cells)
        for index in sorted(range(len(cells)), key=lambda i: (cells[i].y, cells[i].x)):
            if cells[index].y > SEA_PADDING_MM + 1e-6:
                cells[index] = raise_to_first_row(index)
        for index in sorted(range(len(cells)), key=lambda i: (cells[i].y, cells[i].x)):
            cells[index] = slide(index, upwards=True)
        for index in sorted(range(len(cells)), key=lambda i: (cells[i].x, cells[i].y)):
            cells[index] = slide(index, upwards=False)
        if cells == before:
            break

    # line up with an inset a little further right (same left side) or down (same top)
    for index in sorted(range(len(cells)), key=lambda i: (cells[i].y, cells[i].x)):
        rect = cells[index]
        for other in sorted(cells, key=lambda o: abs(o.x - rect.x)):
            if 1e-6 < other.x - rect.x <= SEA_SNAP_MM:
                moved = Rect(other.x, rect.y, rect.width, rect.height)
                if is_free(index, moved):
                    rect = cells[index] = moved
                    break
        if rect.y <= SEA_PADDING_MM + 1e-6:
            continue  # the first row stays at the top
        for other in sorted(cells, key=lambda o: abs(o.y - rect.y)):
            if 1e-6 < other.y - rect.y <= SEA_SNAP_MM:
                moved = Rect(rect.x, other.y, rect.width, rect.height)
                if is_free(index, moved):
                    cells[index] = moved
                    break
    return _Arrangement(cells, found.legend)


def _disorder(cells: list[Rect]) -> float:
    """How untidy an arrangement looks: sides that do not line up, few insets in the
    first row, order not kept."""
    lefts = {round(rect.x, 1) for rect in cells}
    tops = {round(rect.y, 1) for rect in cells}
    reading = sorted(range(len(cells)), key=lambda i: (cells[i].y, cells[i].x))
    swaps = sum(
        first > second
        for rank, first in enumerate(reading)
        for second in reading[rank + 1 :]
    )
    pairs = max(1, len(cells) * (len(cells) - 1) / 2)
    first_row = sum(rect.y <= SEA_PADDING_MM + 1e-6 for rect in cells)
    return len(lefts) + len(tops) - first_row / 2 + 2 * swaps / pairs


def _tidiest(sea: _Sea, view: _View, size: float) -> _Arrangement | None:
    """The arrangement that looks best, among those that fit at a given size."""
    cells = sea.cells(size, view.scale)
    best, best_score = None, math.inf
    seen = set()
    for attempt in sea.attempts:
        found = _arrange(sea, view.grid, cells, attempt)
        if found is None or tuple(found.cells) in seen:
            continue
        seen.add(tuple(found.cells))
        found = _tidy(sea, view, found)
        score = _disorder(found.cells)
        if score < best_score:
            best, best_score = found, score
    return best


def compose_sea(
    page_width: float,
    page_height: float,
    main: MapRequest,
    main_extent: Extent,
    insets: list[MapRequest],
    outline: list[Ring],
    corner: tuple[float, float] = (0.0, 0.0),
    legend_size: tuple[float, float] | None = None,
    west_share: float = 2 / 3,
    overflow: bool = False,
    east_limit: float | None = None,
    margin: float = 8.0,
    title_height: float = 14.0,
    footer_height: float = 8.0,
    gap: float = 3.0,
) -> Composition:
    """Compute the frames of the page, the insets over the main map, in the sea.

    1. The main map is as large as the page allows; its extent grows over the sea to
       the shape of the page, mostly westwards (west_share).
    2. The insets go where the main map does not show France, in any order, the first
       row against the top of the frame. Free insets have the same larger side, as large
       as possible; maps at a common scale share the scale of the main map.
    3. The main map is zoomed out by up to 10 % (SEA_ZOOMS) if the insets gain more than
       it loses, and further (SEA_FALLBACK_ZOOMS) only if they do not fit.
    4. The sea the insets do not need is cut off: the frame is smaller than the page, right
       under the title and centred horizontally.
    5. If the insets still do not fit: with overflow, the last ones go in a column on the
       left, beside the main map; otherwise InsetsDoNotFitError.

    :param main_extent: extent of the main map (x_min, y_min, x_max, y_max), metres
    :param outline: what the insets must not cover (metres, CRS of the main map): the
        rings of France, and of Corsica where it is drawn
    :param corner: size (mm) kept free in the top-right corner of the main frame, for its
        title and scale bar
    :param legend_size: size of the legend (mm), placed after the insets if it finds room
    :param west_share: share of the horizontal growth of the extent on the west side
    :param overflow: put the insets that do not fit in a column on the left
    :param east_limit: x (metres) the main map must not go past on the east side, such
        as the real Corsica when it is in an inset; the map grows westwards instead
    :raises InsetsDoNotFitError: if the insets do not fit and overflow is False
    """
    content = Rect(
        margin,
        margin + title_height,
        page_width - 2 * margin,
        page_height - 2 * margin - title_height - footer_height,
    )
    if content.width <= 0 or content.height <= 0:
        raise ValueError("page too small for its margins, title and footer")
    x_min, y_min, x_max, y_max = main_extent
    width_m, height_m = x_max - x_min, y_max - y_min
    any_common = main.common_scale or any(r.common_scale for r in insets)

    def scale_for(width: float, height: float, zoom: float) -> float:
        scale = max(width_m / width, height_m / height) * zoom
        return nice_scale(scale * 1000.0) / 1000.0 if any_common else scale

    def view(width: float, height: float, scale: float, north: float = 0.5) -> _View:
        """Main map filling a frame at a scale: its extent grows over the sea."""
        extra_w, extra_h = width * scale - width_m, height * scale - height_m
        east = x_max + extra_w * (1 - west_share)
        if east_limit is not None:
            east = min(east, max(east_limit, x_max))
        top = y_max + extra_h * north
        extent = (east - width * scale, top - height * scale, east, top)
        grid = Grid(width, height)
        pad = SEA_PADDING_MM
        for band in (
            (0, 0, width, pad),
            (0, height - pad, width, height),
            (0, 0, pad, height),
            (width - pad, 0, width, height),
        ):
            grid.block(*band)
        if corner[0] > 0 and corner[1] > 0:
            grid.block(width - corner[0] - gap, 0, width, corner[1] + gap)
        grid.block_rings(outline, extent, scale, round(gap))
        return _View(width, height, extent, scale, grid)

    def sea_for(requests: list[MapRequest], legend) -> _Sea:
        return _Sea(requests, outline, legend, corner, gap)

    smaller = min(content.width, content.height)
    preferred = max(SEA_MIN_SIZE_MM, SEA_PREFERRED_SIZE * smaller)
    largest = max(preferred, SEA_MAX_SIZE * smaller)

    def best_view(sea: _Sea, zoom: float, low: float) -> tuple[float, _View] | None:
        """Largest insets at a zoom, whatever the side the main map grows on."""
        scale = scale_for(content.width, content.height, zoom)
        candidates = [view(content.width, content.height, scale)]
        if content.height * scale - height_m > 20 * scale:
            candidates += [
                view(content.width, content.height, scale, north)
                for north in (1.0, 0.0)
            ]
            # a quick look at the three, then the best one
            sizes = [
                _largest_size(sea, c, low, largest, False) or 0 for c in candidates
            ]
            best = max(range(3), key=lambda i: (sizes[i] > sizes[0] * 1.02, sizes[i]))
            if sizes[best] or sizes[0]:
                candidates = [candidates[best]]
                low = sizes[best]
        for candidate in candidates:
            size = _largest_size(sea, candidate, low, largest)
            if size is not None:
                return size, candidate
        return None

    def search(requests: list[MapRequest], legend) -> tuple[_Sea, float, _View] | None:
        """Zoom, extent and size of the insets, None if they do not fit."""
        sea = sea_for(requests, legend)
        chosen: tuple[float, _View] | None = None
        for zoom in SEA_ZOOMS:
            wanted = preferred
            if chosen is not None:
                # the area of the insets grows at least by the same share as the scale
                shrink = scale_for(content.width, content.height, zoom)
                wanted = chosen[0] * math.sqrt(shrink / chosen[1].scale)
            chosen = best_view(sea, zoom, wanted) or chosen
            if chosen and (chosen[0] >= largest or not _has_free(requests)):
                break
        if chosen is None:
            for zoom in SEA_FALLBACK_ZOOMS:
                if legend is not None and zoom > SEA_LEGEND_MAX_ZOOM:
                    break
                chosen = best_view(sea, zoom, preferred)
                if chosen is not None:
                    break
        return (sea, *chosen) if chosen else None

    result = None
    if legend_size is not None:
        result = search(insets, legend_size)
    if result is None:
        result = search(insets, None)
    if result is None:
        last = best_view(sea_for(insets, None), SEA_FALLBACK_ZOOMS[-1], SEA_MIN_SIZE_MM)
        result = (sea_for(insets, None), *last) if last else None

    column: Composition | None = None
    in_sea = list(insets)
    if result is None:
        scale = scale_for(content.width, content.height, SEA_FALLBACK_ZOOMS[-1])
        whole = view(content.width, content.height, scale)
        count = len(insets)
        while count > 0:
            count -= 1
            if _first_fit(sea_for(insets[:count], None), whole, SEA_MIN_SIZE_MM):
                break
        if not overflow:
            raise InsetsDoNotFitError(len(insets) - count)
        # the last insets in a column, beside the main map; the others in the sea
        for count in range(len(insets) - 1, -1, -1):
            column = compose(
                page_width,
                page_height,
                main,
                insets[count:],
                Arrangement.LEFT_COLUMN,
                margin,
                title_height,
                footer_height,
                gap,
            )
            frame = column.main
            scale = max(width_m / frame.width, height_m / frame.height)
            if column.common_scale:
                scale = column.common_scale / 1000.0
            beside = view(frame.width, frame.height, scale)
            in_sea = insets[:count]
            for legend in dict.fromkeys((legend_size, None)):
                sea = sea_for(in_sea, legend)
                size = _largest_size(sea, beside, SEA_MIN_SIZE_MM, largest)
                if size is not None:
                    result = (sea, size, beside)
                    break
            if result is not None:
                break

    sea, size, chosen = result
    frame = column.main if column else content
    if column is None:
        # a little smaller than the largest size: it leaves room to line them up
        if size < largest:
            reduced = max(min(size, SEA_MIN_SIZE_MM), size * 0.985)
            # not if a name then goes above its inset, which takes more room
            if _first_fit(sea, chosen, reduced) is not None:
                size = reduced
        chosen = _cut(sea, chosen, size, view, (width_m, height_m), main_extent)
        # right under the title
        frame = Rect(
            content.x + (content.width - chosen.width) / 2,
            content.y,
            chosen.width,
            chosen.height,
        )
    arrangement = _tidiest(sea, chosen, size)

    placed: dict[str, Rect] = {}
    names: dict[str, Rect] = {}
    frames = sea.frames(size, chosen.scale)
    for request, cell, inset in zip(in_sea, arrangement.cells, frames):
        above = request.name_above(*inset)
        rect, name = request.place(frame.x + cell.x, frame.y + cell.y, *inset, above)
        placed[request.id] = rect
        if name is not None:
            names[request.id] = name
    legend = arrangement.legend
    if legend is not None:
        legend = Rect(
            frame.x + legend.x, frame.y + legend.y, legend.width, legend.height
        )

    warnings: list[tuple[str, str]] = []
    if column is not None:
        placed.update(column.insets)
        names.update(column.names)
        warnings.extend(
            ("sea_overflow", request.id) for request in insets[len(in_sea) :]
        )
    if legend_size is not None and legend is None:
        warnings.append(("legend_no_room", main.id))
    for request in insets:
        rect = placed[request.id]
        if request.common_scale and min(rect.width, rect.height) < MIN_READABLE_SIZE_MM:
            warnings.append(("too_small", request.id))
    left = min([frame.x, *(rect.x for rect in placed.values())])
    return Composition(
        page_width=page_width,
        page_height=page_height,
        # title and sources aligned with the maps
        title=Rect(left, margin, frame.right - left, title_height),
        footer=Rect(
            left,
            page_height - margin - footer_height,
            frame.right - left,
            footer_height,
        ),
        main=frame,
        insets={request.id: placed[request.id] for request in insets},
        common_scale=chosen.scale * 1000.0 if any_common else None,
        warnings=warnings,
        main_extent=chosen.extent,
        legend=legend,
        names=names,
        arrangement=Arrangement.SEA,
    )


def _has_free(requests: list[MapRequest]) -> bool:
    """Tell if some insets are framed on their own."""
    return any(not request.common_scale for request in requests)


def _cut(
    sea: _Sea,
    whole: _View,
    size: float,
    view,
    size_m: tuple[float, float],
    main_extent: Extent,
) -> _View:
    """Smallest main map where the insets still fit: less sea, same scale."""
    scale = whole.scale
    growth = whole.height * scale - size_m[1]
    north = (whole.extent[3] - main_extent[3]) / growth if growth > scale else 0.5
    best = whole
    for across in (True, False):
        # the country itself is never cut
        smallest = math.ceil(size_m[0 if across else 1] / scale)
        low, high = smallest, int(best.width if across else best.height)
        while low < high:
            middle = (low + high) // 2
            candidate = (
                view(middle, best.height, scale, north)
                if across
                else view(best.width, middle, scale, north)
            )
            if _first_fit(sea, candidate, size) is None:
                low = middle + 1
            else:
                high, best = middle, candidate
    width = min(whole.width, best.width + SEA_SLACK_MM)
    height = min(whole.height, best.height + SEA_SLACK_MM)
    if max(whole.width - width, whole.height - height) < SEA_MIN_CUT_MM:
        return whole
    roomier = view(width, height, scale, north)
    return roomier if _first_fit(sea, roomier, size) else best
