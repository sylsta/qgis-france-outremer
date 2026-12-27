#! python3  # noqa: E265

"""Composition of the page: size and position of every map frame.

Pure computation, without PyQGIS: the extents are given as sizes in metres (projected
in the local CRS of each map), the result is a set of rectangles in millimetres,
measured from the top-left corner of the page, as in a QGIS print layout.
"""

# standard
import itertools
import math
from dataclasses import dataclass, field, replace
from enum import Enum

# ############################################################################
# ########## Globals ###############
# ##################################

# page formats in millimetres, landscape orientation (width >= height)
PAGE_FORMATS: dict[str, tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "square": (210.0, 210.0),
    "16:9": (320.0, 180.0),
}

# an inset map whose smaller side is under this size (mm) is reported as too small
MIN_READABLE_SIZE_MM: float = 8.0

# free (independently scaled) insets are never shrunk below this factor
MIN_FREE_SHRINK: float = 0.3

# nor under this size across the column, mm; they are kept above the second one if
# possible, even if the common scale has to be smaller
MIN_FREE_SIZE_MM: float = 5.0
GOOD_FREE_SIZE_MM: float = 15.0

# the insets are arranged on 1 to MAX_SUB_COLUMNS sub-columns (or sub-rows in a band)
MAX_SUB_COLUMNS: int = 4

# the name of an inset goes above its frame when it would hide more than this share of
# the map, or be wider than it
MAX_NAME_SHARE: float = 0.15

# insets in the sea: the main map is zoomed out step by step (factor of its scale)
# until the insets fit, with free insets at least SEA_PREFERRED_SIZE wide (share of
# the smaller side of the main frame, at least SEA_MIN_SIZE_MM); at the last step,
# free insets may go down to SEA_MIN_SIZE_MM
SEA_ZOOMS: tuple[float, ...] = (1.0, 1.1, 1.2, 1.35, 1.5, 1.7)
# the main map is zoomed out no further than this to find room for the legend too
SEA_LEGEND_MAX_ZOOM: float = 1.35
SEA_MIN_SIZE_MM: float = 15.0
SEA_PREFERRED_SIZE: float = 0.14
SEA_MAX_SIZE: float = 0.32
# room kept between the insets and the edge of the main frame, mm
SEA_PADDING_MM: float = 2.0

# ############################################################################
# ########## Classes ###############
# ##################################


class ScaleMode(str, Enum):
    """How the scales of the maps relate to each other."""

    COMMON = "common"  # every map at the scale of the main map
    INDEPENDENT = "independent"  # every inset framed on its own
    MIXED = "mixed"  # metropole and DROM at a common scale, COM framed on their own


class Arrangement(str, Enum):
    """Where the insets go around the main map."""

    LEFT_COLUMN = "left_column"
    BOTTOM_BAND = "bottom_band"
    SEA = "sea"  # over the main map, in the sea and abroad


class Orientation(str, Enum):
    """Page orientation."""

    LANDSCAPE = "landscape"
    PORTRAIT = "portrait"


@dataclass(frozen=True)
class Rect:
    """Rectangle in millimetres, from the top-left corner of the page."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        """X coordinate of the right side."""
        return self.x + self.width

    @property
    def bottom(self) -> float:
        """Y coordinate of the bottom side."""
        return self.y + self.height

    def contains(self, other: "Rect", tolerance: float = 1e-6) -> bool:
        """Tell if another rectangle is inside this one."""
        return (
            other.x >= self.x - tolerance
            and other.y >= self.y - tolerance
            and other.right <= self.right + tolerance
            and other.bottom <= self.bottom + tolerance
        )

    def inflated(self, margin: float) -> "Rect":
        """The rectangle grown by a margin on every side."""
        return Rect(
            self.x - margin,
            self.y - margin,
            self.width + 2 * margin,
            self.height + 2 * margin,
        )

    def clipped(self, other: "Rect") -> "Rect | None":
        """Intersection with another rectangle, None if they do not overlap."""
        x, y = max(self.x, other.x), max(self.y, other.y)
        right, bottom = min(self.right, other.right), min(self.bottom, other.bottom)
        if right <= x or bottom <= y:
            return None
        return Rect(x, y, right - x, bottom - y)

    def united(self, other: "Rect | None") -> "Rect":
        """Smallest rectangle holding this one and another one, if any."""
        if other is None:
            return self
        x, y = min(self.x, other.x), min(self.y, other.y)
        right, bottom = max(self.right, other.right), max(self.bottom, other.bottom)
        return Rect(x, y, right - x, bottom - y)

    def intersects(self, other: "Rect", tolerance: float = 1e-6) -> bool:
        """Tell if two rectangles overlap (touching sides do not count)."""
        return (
            self.x < other.right - tolerance
            and other.x < self.right - tolerance
            and self.y < other.bottom - tolerance
            and other.y < self.bottom - tolerance
        )


@dataclass(frozen=True)
class MapRequest:
    """A map to place: size of its extent in metres, in its local CRS."""

    id: str
    width_m: float
    height_m: float
    common_scale: bool = True  # False: framed on its own (independent scale)
    # size of its name on the page, mm; 0: no name to place
    name_width: float = 0.0
    name_height: float = 0.0

    def __post_init__(self) -> None:
        """Check the sizes."""
        if self.width_m <= 0 or self.height_m <= 0:
            raise ValueError(f"map '{self.id}': extent sizes must be positive")

    def name_above(self, width: float, height: float) -> bool:
        """Tell if the name goes above a frame of this size (mm), not inside it."""
        if self.name_width <= 0 or self.name_height <= 0:
            return False
        return (
            self.name_width > width
            or self.name_width * self.name_height > MAX_NAME_SHARE * width * height
        )

    def cell(self, width: float, height: float, above: bool) -> tuple[float, float]:
        """Room taken on the page by a frame (mm), and by its name if it is above."""
        if not above:
            return width, height
        return max(width, self.name_width), height + self.name_height

    def place(
        self, x: float, y: float, width: float, height: float, above: bool
    ) -> "tuple[Rect, Rect | None]":
        """Frame and name (None: inside the frame) in a cell, from its top left."""
        if not above:
            return Rect(x, y, width, height), None
        middle = x + max(width, self.name_width) / 2
        frame = Rect(middle - width / 2, y + self.name_height, width, height)
        name = Rect(middle - self.name_width / 2, y, self.name_width, self.name_height)
        return frame, name


@dataclass(frozen=True)
class SeaArea:
    """Part of the main map that inset maps may cover: sea or foreign land.

    Bounds in metres, in the CRS of the main map; None: unbounded on that side.
    The insets fill an area from its start corner ("top_left", "top_right",
    "bottom_left" or "bottom_right"), in columns or in rows (flow).
    """

    id: str
    x_min: float | None = None
    y_min: float | None = None
    x_max: float | None = None
    y_max: float | None = None
    start: str = "top_left"
    flow: str = "column"

    def __post_init__(self) -> None:
        """Check the start corner and the flow."""
        if self.start not in ("top_left", "top_right", "bottom_left", "bottom_right"):
            raise ValueError(f"sea area '{self.id}': unknown start '{self.start}'")
        if self.flow not in ("column", "row"):
            raise ValueError(f"sea area '{self.id}': unknown flow '{self.flow}'")


class InsetsDoNotFitError(ValueError):
    """Raised when the insets do not all fit in the sea areas."""

    def __init__(self, count: int) -> None:
        super().__init__(f"{count} inset map(s) do not fit in the sea areas")
        self.count = count  # insets that would go in a column


@dataclass
class Composition:
    """Result: every frame of the page, in millimetres."""

    page_width: float
    page_height: float
    title: Rect
    footer: Rect
    main: Rect
    insets: dict[str, Rect]
    # scale denominator shared by the maps at a common scale (None if there is none)
    common_scale: float | None
    # (code, map id) pairs: "too_small", "main_reduced", "sea_overflow",
    # "legend_no_room"
    warnings: list[tuple[str, str]] = field(default_factory=list)
    # insets in the sea: extent of the main map (x_min, y_min, x_max, y_max, metres),
    # chosen to fill its frame, and frame of the legend if it found room in the sea
    main_extent: tuple[float, float, float, float] | None = None
    legend: Rect | None = None
    # names placed above the frame of their inset, by map id; the others are inside
    names: dict[str, Rect] = field(default_factory=dict)
    arrangement: Arrangement = Arrangement.LEFT_COLUMN

    @property
    def cells(self) -> dict[str, Rect]:
        """Room taken by each inset: its frame, with its name if it is above."""
        return {
            map_id: rect.united(self.names.get(map_id))
            for map_id, rect in self.insets.items()
        }


# ############################################################################
# ########## Functions #############
# ##################################


def page_size(
    page_format: str, orientation: Orientation = Orientation.LANDSCAPE
) -> tuple[float, float]:
    """Width and height of a page format, in millimetres.

    :raises KeyError: if the format is unknown
    """
    width, height = PAGE_FORMATS[page_format]
    if Orientation(orientation) == Orientation.PORTRAIT:
        return height, width
    return width, height


def nice_scale(denominator: float) -> float:
    """Round a scale denominator up to two significant digits (5 612 345 -> 5 700 000).

    Rounding up keeps every map inside its frame.
    """
    if denominator <= 0:
        raise ValueError("scale denominator must be positive")
    step = 10 ** max(0, math.floor(math.log10(denominator)) - 1)
    return math.ceil(denominator / step - 1e-9) * step


def nice_distance(metres: float) -> float:
    """Largest round distance (1, 2 or 5 x 10^n metres) not above a distance.

    Used for scale bars: 80 023 m -> 50 000 m.
    """
    if metres <= 0:
        raise ValueError("distance must be positive")
    power = 10 ** math.floor(math.log10(metres))
    for step in (5, 2, 1):
        if step * power <= metres * (1 + 1e-9):
            return float(step * power)
    return float(power)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


@dataclass
class _Packing:
    """Insets split into sub-columns, with their common scale and free frames."""

    groups: list[list[int]]  # indexes of the insets, per sub-column
    widths: list[float]  # width of each sub-column (mm)
    scale: float  # common scale, metres per millimetre
    free: dict[int, tuple[float, float]]  # frames of the free insets (across, along)
    above: frozenset[int] = frozenset()  # insets whose name is above the frame

    @property
    def free_size(self) -> float:
        """Smallest size of the free insets across the column."""
        return min((across for across, _ in self.free.values()), default=0.0)

    @property
    def score(self) -> tuple[bool, float, float]:
        """To compare packings, the lowest is the best: readable free insets, then the
        largest common scale, then the largest free insets."""
        cramped = bool(self.free) and self.free_size < GOOD_FREE_SIZE_MM
        return cramped, round(self.scale, 6), -self.free_size


def _splits(count: int, parts: int):
    """Every split of a sequence into contiguous, non-empty groups."""
    for cuts in itertools.combinations(range(1, count), parts - 1):
        bounds = (0, *cuts, count)
        yield [list(range(a, b)) for a, b in zip(bounds, bounds[1:])]


class _Cells:
    """Room taken by the insets across and along the column (or band), in mm."""

    def __init__(self, insets: list[MapRequest], is_column: bool) -> None:
        self.insets = insets
        self.is_column = is_column
        # (across, along) extent of each inset, metres
        self.sizes = [self.turn(r.width_m, r.height_m) for r in insets]

    def turn(self, first: float, second: float) -> tuple[float, float]:
        """(width, height) to (across, along), and the other way round."""
        return (first, second) if self.is_column else (second, first)

    def above(self, index: int, across: float, along: float) -> bool:
        """Tell if the name of an inset goes above its frame."""
        return self.insets[index].name_above(*self.turn(across, along))

    def cell(self, index: int, across: float, along: float) -> tuple[float, float]:
        """(across, along) room of a frame, with its name if it goes above."""
        above = self.above(index, across, along)
        return self.turn(
            *self.insets[index].cell(*self.turn(across, along), above=above)
        )

    def common(self, index: int, scale: float) -> tuple[float, float]:
        """Frame of an inset at the common scale (metres per millimetre)."""
        across_m, along_m = self.sizes[index]
        return across_m / scale, along_m / scale

    def free(self, index: int, width: float, factor: float) -> tuple[float, float]:
        """Frame of an inset framed on its own, in a sub-column of a given width.

        :param factor: shrink of the frame, 1 for a frame as wide as the sub-column
        """
        across_m, along_m = self.sizes[index]
        ratio = along_m / across_m
        across = width * factor
        if not self.is_column and self.above(index, across, across * ratio):
            # in a band, the name above takes some of the height of the row
            across = min(across, width - self.insets[index].name_height)
        return across, across * ratio


def _free_factor(cells: _Cells, free: list[int], width: float, room: float) -> float:
    """Shrink needed by the free insets of a sub-column to fit in a length (mm)."""
    factor = 1.0
    # several passes: a smaller frame may send its name above it
    for _ in range(12):
        frames = [cells.free(i, width, factor) for i in free]
        length = sum(along for _, along in frames)
        names = sum(
            cells.cell(i, *frame)[1] - frame[1] for i, frame in zip(free, frames)
        )
        if length + names <= room + 1e-9:
            break
        smaller = max(MIN_FREE_SHRINK, factor * (room - names) / length)
        if smaller >= factor:
            break
        factor = smaller
    return factor


def _pack(
    groups: list[list[int]],
    cells: _Cells,
    thickness: float,
    scale: float,
    length: float,
    gap: float,
) -> _Packing | None:
    """Fit a split in the column (or band).

    Each sub-column is as wide as its widest inset at the common scale; the width
    left goes to the sub-columns holding insets framed on their own. If the insets
    are too long, the free insets are shrunk first, then the common scale. The names
    that go above their frame take room too.

    :param thickness: room for the insets across the column, mm
    :param scale: smallest common scale allowed, metres per millimetre
    :return: None if the split cannot fit
    """
    insets = cells.insets
    gaps_across = gap * (len(groups) - 1)
    commons = [[i for i in g if insets[i].common_scale] for g in groups]
    frees = [[i for i in g if not insets[i].common_scale] for g in groups]
    free_count = sum(bool(free) for free in frees)
    for _ in range(60):
        common_cells = {
            i: cells.cell(i, *cells.common(i, scale))
            for group in commons
            for i in group
        }
        common_widths = [
            max((common_cells[i][0] for i in group), default=0.0) for group in commons
        ]
        fixed = sum(w for w, free in zip(common_widths, frees) if not free)
        remaining = thickness - gaps_across - fixed
        widths = common_widths
        if free_count:
            share = remaining / free_count
            widths = [
                max(share, w) if free else w for w, free in zip(common_widths, frees)
            ]
        # common insets too wide: reduce the common scale (their widths shrink in
        # proportion), keeping at least 10 mm per sub-column of free insets
        available = thickness - gaps_across - 10.0 * free_count
        if fixed > available + 1e-6 or sum(widths) + gaps_across > thickness + 1e-6:
            if available <= 0:
                return None
            scale *= max(
                1.001, fixed / available, (sum(widths) + gaps_across) / thickness
            )
            continue

        # length of each sub-column
        rooms = [
            length - gap * (len(group) - 1) - sum(common_cells[i][1] for i in common)
            for group, common in zip(groups, commons)
        ]
        free_factor = min(
            (
                _free_factor(cells, free, width, room)
                for free, width, room in zip(frees, widths, rooms)
                if free
            ),
            default=1.0,
        )
        new_scale = scale
        above = set()
        free_frames = {}
        for group, common, free, width in zip(groups, commons, frees, widths):
            room = length - gap * (len(group) - 1)
            for i in free:
                frame = free_frames[i] = cells.free(i, width, free_factor)
                across, along = cells.cell(i, *frame)
                if across > width + 1e-6 or frame[0] < MIN_FREE_SIZE_MM:
                    return None  # no room for its name across the sub-column
                room -= along
                if cells.above(i, *frame):
                    above.add(i)
            common_m = sum(cells.sizes[i][1] for i in common)
            for i in common:
                frame = cells.common(i, scale)
                room -= common_cells[i][1] - frame[1]
                if cells.above(i, *frame):
                    above.add(i)
            if common_m > 0:
                if room <= 0:
                    return None
                new_scale = max(new_scale, common_m / room)
            elif room < -1e-6:
                return None
        if new_scale <= scale * (1 + 1e-9):
            return _Packing(groups, widths, scale, free_frames, frozenset(above))
        scale = new_scale
    return None


def _best_packing(
    cells: _Cells, thickness: float, scale: float, length: float, gap: float
) -> _Packing | None:
    """Best split of the insets on 1 to MAX_SUB_COLUMNS sub-columns, None if none fits.

    The maps at a common scale are as large as possible, then the free ones.
    """
    count = len(cells.insets)
    packings = (
        _pack(groups, cells, thickness, scale, length, gap)
        for parts in range(1, min(MAX_SUB_COLUMNS, count) + 1)
        for groups in _splits(count, parts)
    )
    return min(
        (packed for packed in packings if packed is not None),
        key=lambda packed: packed.score,
        default=None,
    )


def compose(
    page_width: float,
    page_height: float,
    main: MapRequest,
    insets: list[MapRequest],
    arrangement: Arrangement = Arrangement.LEFT_COLUMN,
    margin: float = 8.0,
    title_height: float = 14.0,
    footer_height: float = 8.0,
    gap: float = 3.0,
) -> Composition:
    """Compute the frames of the page.

    1. The main map gets the largest size its extent can take on the page; the room
       it leaves on the side (or at the bottom) goes to the insets.
    2. The insets are split, in display order, on 1 to 4 sub-columns (sub-rows in a
       band); the split that gives the largest maps is kept.
    3. Maps at a common scale share the scale of the main map. If the insets do not
       fit at that scale, the insets framed on their own are shrunk first (down to
       30 %), then the common scale is reduced for every map.
    4. The room the insets do not use goes back to the main map.

    The names that would hide too much of a small inset go above its frame, and are
    given room there.

    :param page_width: page width, mm
    :param page_height: page height, mm
    :param main: the main map
    :param insets: inset maps, in display order
    :param arrangement: column on the left or band at the bottom
    :return: the composition
    """
    arrangement = Arrangement(arrangement)
    if arrangement == Arrangement.SEA:
        raise ValueError("insets in the sea: use compose_sea")
    content = Rect(
        margin,
        margin + title_height,
        page_width - 2 * margin,
        page_height - 2 * margin - title_height - footer_height,
    )
    if content.width <= 0 or content.height <= 0:
        raise ValueError("page too small for its margins, title and footer")
    title = Rect(margin, margin, page_width - 2 * margin, title_height)
    footer = Rect(
        margin,
        page_height - margin - footer_height,
        page_width - 2 * margin,
        footer_height,
    )

    is_column = arrangement == Arrangement.LEFT_COLUMN
    # "along": direction of a sub-column (vertical in a column on the left);
    # "across": thickness of the column (horizontal in a column on the left)
    length = content.height if is_column else content.width
    across_space = content.width if is_column else content.height

    def main_area(thickness: float) -> Rect:
        if not insets or thickness <= 0:
            return content
        if is_column:
            return Rect(
                content.x + thickness + gap,
                content.y,
                content.width - thickness - gap,
                content.height,
            )
        return Rect(
            content.x, content.y, content.width, content.height - thickness - gap
        )

    def main_scale(area: Rect) -> float:
        return max(main.width_m / area.width, main.height_m / area.height)

    scale_any_common = main.common_scale or any(r.common_scale for r in insets)

    # 1. room left by the main map at its largest
    cells = _Cells(insets, is_column)
    main_across_m, main_along_m = cells.turn(main.width_m, main.height_m)
    natural_across = length * main_across_m / main_along_m
    slack = across_space - natural_across - gap
    thickness_min = min(_clamp(0.15 * across_space, 25.0, 45.0), 0.5 * across_space)
    thickness = _clamp(slack, thickness_min, 0.5 * across_space) if insets else 0.0
    base_scale = main_scale(main_area(thickness))

    # 2-3. best split of the insets on sub-columns
    packing: _Packing | None = None
    if insets:
        # a thicker column, up to half of the page, if the insets do not fit in it or
        # if it gives a larger common scale (the names of small insets take room too)
        limit = 0.5 * across_space
        while True:
            base_scale = main_scale(main_area(thickness))
            packed = _best_packing(cells, thickness, base_scale, length, gap)
            if packed is not None and (packing is None or packed.score < packing.score):
                packing = packed
            settled = packed is not None and (
                not scale_any_common or packed.scale <= base_scale * (1 + 1e-6)
            )
            if settled or thickness >= limit:
                break
            thickness = min(limit, thickness * 1.2)
        if packing is None:
            # no room for the names: they stay inside the frames
            cells = _Cells([replace(r, name_width=0.0) for r in insets], is_column)
            packing = _best_packing(cells, thickness, base_scale, length, gap)
        if packing is None:
            raise ValueError("not enough room for the insets on this page")

    # scale shared by the maps at a common scale
    scale = packing.scale if packing else base_scale
    common_scale: float | None = None
    if scale_any_common:
        common_scale = nice_scale(scale * 1000.0)
        scale = common_scale / 1000.0

    # sizes of the insets (across, along), in mm
    inset_sizes: list[tuple[float, float]] = []
    warnings: list[tuple[str, str]] = []
    for index, request in enumerate(insets):
        if request.common_scale:
            inset_sizes.append(cells.common(index, scale))
            if min(inset_sizes[-1]) < MIN_READABLE_SIZE_MM:
                warnings.append(("too_small", request.id))
        else:
            inset_sizes.append(packing.free[index])

    # 4. sub-columns as wide as their widest inset; the rest goes back to the main map
    placed: dict[str, Rect] = {}
    names: dict[str, Rect] = {}
    if packing:
        # the scale was rounded since: the names stay where the packing put them
        cell_sizes = [
            cells.turn(*r.cell(*cells.turn(*size), above=i in packing.above))
            for i, (r, size) in enumerate(zip(insets, inset_sizes))
        ]
        widths = [max(cell_sizes[i][0] for i in group) for group in packing.groups]
        used = sum(widths) + gap * (len(widths) - 1)
        offset_across = 0.0
        for group, width in zip(packing.groups, widths):
            offset_along = 0.0
            for i in group:
                across_mm, along_mm = cell_sizes[i]
                lateral = offset_across + (width - across_mm) / 2
                if is_column:
                    corner = (content.x + lateral, content.y + offset_along)
                else:
                    corner = (
                        content.x + offset_along,
                        content.bottom - used + lateral,
                    )
                frame, name = insets[i].place(
                    *corner, *cells.turn(*inset_sizes[i]), above=i in packing.above
                )
                placed[insets[i].id] = frame
                if name is not None:
                    names[insets[i].id] = name
                offset_along += along_mm + gap
            offset_across += width + gap
        thickness = used

    area = main_area(thickness)
    if scale_any_common and scale > main_scale(area) * 1.5:
        warnings.append(("main_reduced", main.id))

    return Composition(
        page_width=page_width,
        page_height=page_height,
        title=title,
        footer=footer,
        main=area,
        insets=placed,
        common_scale=common_scale,
        warnings=warnings,
        names=names,
        arrangement=arrangement,
    )


# -- Insets in the sea -----------------------------------------------------------


def _area_rect(area: SeaArea, frame: Rect, extent, scale: float) -> Rect | None:
    """Area in page millimetres, inside the frame of the main map."""
    x_min, y_min, x_max, y_max = extent
    big = 1e12

    def page_x(x: float | None, default: float) -> float:
        return frame.x + ((default if x is None else x) - x_min) / scale

    def page_y(y: float | None, default: float) -> float:
        return frame.y + (y_max - (default if y is None else y)) / scale

    left, top = page_x(area.x_min, -big), page_y(area.y_max, big)
    right, bottom = page_x(area.x_max, big), page_y(area.y_min, -big)
    if right <= left or bottom <= top:
        return None
    rect = Rect(left, top, right - left, bottom - top)
    return rect.clipped(frame.inflated(-SEA_PADDING_MM))


def _find_spot(
    width: float,
    height: float,
    areas: list[tuple[Rect, SeaArea]],
    blocked: list[Rect],
) -> Rect | None:
    """First free place for a rectangle, in the first area where it fits.

    In an area, the place nearest to its start corner wins: column after column
    (or row after row) from the start corner.
    """
    eps = 1e-6
    for rect, area in areas:
        if width > rect.width + eps or height > rect.height + eps:
            continue
        near = [b for b in blocked if b.intersects(rect)]
        xs = {rect.x, rect.right - width}
        ys = {rect.y, rect.bottom - height}
        for b in near:
            xs.update((b.right, b.x - width))
            ys.update((b.bottom, b.y - height))
        left = area.start.endswith("left")
        top = area.start.startswith("top")
        best, best_key = None, None
        for x in xs:
            if x < rect.x - eps or x + width > rect.right + eps:
                continue
            for y in ys:
                if y < rect.y - eps or y + height > rect.bottom + eps:
                    continue
                spot = Rect(x, y, width, height)
                if any(spot.intersects(b) for b in near):
                    continue
                across = (x - rect.x) if left else (rect.right - x - width)
                along = (y - rect.y) if top else (rect.bottom - y - height)
                if area.flow == "row":
                    across, along = along, across
                key = (round(across, 3), round(along, 3))
                if best_key is None or key < best_key:
                    best, best_key = spot, key
        if best is not None:
            return best
    return None


@dataclass
class _SeaResult:
    insets: dict[str, Rect]
    names: dict[str, Rect]
    legend: Rect | None
    extent: tuple[float, float, float, float]


def _pack_sea(
    frame: Rect,
    scale: float,
    main_extent,
    west_share: float,
    insets: list[MapRequest],
    areas: list[SeaArea],
    blocked: list[Rect],
    obstacles_m: list[tuple[float, float, float, float]],
    legend_size: tuple[float, float] | None,
    min_size: float,
    gap: float,
    east_limit: float | None = None,
) -> _SeaResult | None:
    """Insets in the sea areas of a main map filling its frame at a given scale.

    The extent of the main map grows to the shape of the frame: horizontally,
    west_share of the growth goes west, more if the east side would go past
    east_limit; vertically, half goes north.
    Free insets are as large as possible, their larger side between min_size and
    SEA_MAX_SIZE of the smaller side of the frame.

    :param legend_size: the legend must fit too; None: no legend to place
    """
    x_min, y_min, x_max, y_max = main_extent
    extra_w = frame.width * scale - (x_max - x_min)
    extra_h = frame.height * scale - (y_max - y_min)
    grown_east = x_max + extra_w * (1 - west_share)
    if east_limit is not None:
        grown_east = min(grown_east, max(east_limit, x_max))
    x_min = grown_east - frame.width * scale
    y_min -= extra_h / 2
    extent = (x_min, y_min, x_min + frame.width * scale, y_min + frame.height * scale)

    area_rects = []
    for area in areas:
        rect = _area_rect(area, frame, extent, scale)
        if rect is not None:
            area_rects.append((rect, area))
    fixed = list(blocked)
    for ox_min, oy_min, ox_max, oy_max in obstacles_m:
        obstacle = Rect(
            frame.x + (ox_min - extent[0]) / scale,
            frame.y + (extent[3] - oy_max) / scale,
            (ox_max - ox_min) / scale,
            (oy_max - oy_min) / scale,
        )
        fixed.append(obstacle.inflated(gap))

    def sizes(free_size: float) -> list[tuple[MapRequest, float, float]]:
        result = []
        for request in insets:
            if request.common_scale:
                width, height = request.width_m / scale, request.height_m / scale
            else:
                ratio = free_size / max(request.width_m, request.height_m)
                width, height = request.width_m * ratio, request.height_m * ratio
            result.append((request, width, height))
        return result

    def pack(free_size: float):
        placed: dict[str, Rect] = {}
        names: dict[str, Rect] = {}
        taken = list(fixed)
        for request, width, height in sizes(free_size):
            above = request.name_above(width, height)
            cell = request.cell(width, height, above)
            spot = _find_spot(*cell, area_rects, taken)
            if spot is None:
                return None
            frame_rect, name = request.place(spot.x, spot.y, width, height, above)
            placed[request.id] = frame_rect
            if name is not None:
                names[request.id] = name
            taken.append(spot.inflated(gap))
        if legend_size is None:
            return placed, names, None
        # the legend takes what the insets leave, starting from the last areas
        legend = _find_spot(*legend_size, list(reversed(area_rects)), taken)
        return None if legend is None else (placed, names, legend)

    max_size = max(min_size, SEA_MAX_SIZE * min(frame.width, frame.height))
    packed = pack(max_size)
    if packed is None and any(not r.common_scale for r in insets):
        low, high = min_size, max_size
        packed = pack(low)
        if packed is not None:
            for _ in range(8):
                middle = (low + high) / 2
                attempt = pack(middle)
                if attempt is None:
                    high = middle
                else:
                    low, packed = middle, attempt
    if packed is None:
        return None
    return _SeaResult(*packed, extent)


def compose_sea(
    page_width: float,
    page_height: float,
    main: MapRequest,
    main_extent: tuple[float, float, float, float],
    insets: list[MapRequest],
    areas: list[SeaArea],
    obstacles_m: list[tuple[float, float, float, float]] = (),
    reserved: tuple[float, float] = (0.0, 0.0),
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

    1. The main map fills the page: its extent grows to the shape of the page,
       mostly westwards (west_share), and its scale is the largest that shows the
       whole territory.
    2. The insets, in display order, take the first sea area where they fit, as
       near as possible to the start corner of the area. Free insets are as large
       as possible; maps at a common scale share the scale of the main map.
    3. If they do not fit, the main map is zoomed out step by step (SEA_ZOOMS). The
       legend is placed with them if it fits without zooming out too much
       (SEA_LEGEND_MAX_ZOOM); otherwise it is left out, with a warning.
    4. If they still do not fit: with overflow, the last insets go in a column on
       the left, beside the main map; otherwise InsetsDoNotFitError.

    :param main_extent: extent of the main map (x_min, y_min, x_max, y_max), metres
    :param areas: sea areas, in order of preference
    :param obstacles_m: extents (metres, CRS of the main map) the insets must not
        cover, such as Corsica moved closer to the mainland
    :param reserved: size (mm) kept free in the top-left corner of the main frame,
        for its title and scale bar
    :param legend_size: size of the legend (mm), placed in the sea after the insets if
        it finds room there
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
    title = Rect(margin, margin, page_width - 2 * margin, title_height)
    footer = Rect(
        margin,
        page_height - margin - footer_height,
        page_width - 2 * margin,
        footer_height,
    )
    width_m = main_extent[2] - main_extent[0]
    height_m = main_extent[3] - main_extent[1]
    any_common = main.common_scale or any(r.common_scale for r in insets)

    def round_scale(scale: float) -> float:
        return nice_scale(scale * 1000.0) / 1000.0 if any_common else scale

    def attempt(frame: Rect, scale: float, requests, min_size: float, legend=None):
        blocked = []
        if reserved[0] > 0 and reserved[1] > 0:
            blocked.append(Rect(frame.x, frame.y, *reserved).inflated(gap))
        return _pack_sea(
            frame,
            scale,
            main_extent,
            west_share,
            requests,
            areas,
            blocked,
            list(obstacles_m),
            legend,
            min_size,
            gap,
            east_limit,
        )

    def scale_for(frame: Rect, zoom: float) -> float:
        return round_scale(max(width_m / frame.width, height_m / frame.height) * zoom)

    smaller = min(content.width, content.height)
    preferred = max(SEA_MIN_SIZE_MM, SEA_PREFERRED_SIZE * smaller)
    frame, result, scale = content, None, 0.0
    column: Composition | None = None
    steps = [(zoom, None) for zoom in SEA_ZOOMS]
    if legend_size is not None:
        # first with the legend, then without it
        with_legend = [z for z in SEA_ZOOMS if z <= SEA_LEGEND_MAX_ZOOM]
        steps = [(zoom, legend_size) for zoom in with_legend] + steps
    for zoom, legend in steps:
        scale = scale_for(content, zoom)
        result = attempt(content, scale, insets, preferred, legend)
        if result is not None:
            break
    if result is None:
        result = attempt(content, scale, insets, SEA_MIN_SIZE_MM)
    in_sea = list(insets)
    if result is None:
        count = len(insets)
        while count > 0:
            count -= 1
            if attempt(content, scale, insets[:count], SEA_MIN_SIZE_MM) is not None:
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
            if column.common_scale:
                scale = column.common_scale / 1000.0
            else:
                scale = max(width_m / frame.width, height_m / frame.height)
            result = attempt(
                frame, scale, insets[:count], SEA_MIN_SIZE_MM, legend_size
            ) or attempt(frame, scale, insets[:count], SEA_MIN_SIZE_MM)
            if result is not None:
                in_sea = insets[:count]
                break

    placed, names = dict(result.insets), dict(result.names)
    warnings: list[tuple[str, str]] = []
    if column is not None:
        placed.update(column.insets)
        names.update(column.names)
        warnings.extend(
            ("sea_overflow", request.id) for request in insets[len(in_sea) :]
        )
    if legend_size is not None and result.legend is None:
        warnings.append(("legend_no_room", main.id))
    for request in insets:
        rect = placed[request.id]
        if request.common_scale and min(rect.width, rect.height) < MIN_READABLE_SIZE_MM:
            warnings.append(("too_small", request.id))
    return Composition(
        page_width=page_width,
        page_height=page_height,
        title=title,
        footer=footer,
        main=frame,
        insets={request.id: placed[request.id] for request in insets},
        common_scale=scale * 1000.0 if any_common else None,
        warnings=warnings,
        main_extent=result.extent,
        legend=result.legend,
        names=names,
        arrangement=Arrangement.SEA,
    )
