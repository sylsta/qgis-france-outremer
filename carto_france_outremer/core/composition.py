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

# ############################################################################
# ########## Classes ###############
# ##################################


class ScaleMode(str, Enum):
    """How the scales of the maps relate to each other."""

    COMMON = "common"  # every map at the scale of the main map
    INDEPENDENT = "independent"  # every inset framed on its own
    MIXED = "mixed"  # all but the COM at a common scale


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
    # the same, with the name on two lines; 0: it cannot be split
    wrapped_width: float = 0.0
    wrapped_height: float = 0.0

    def __post_init__(self) -> None:
        """Check the sizes."""
        if self.width_m <= 0 or self.height_m <= 0:
            raise ValueError(f"map '{self.id}': extent sizes must be positive")

    def name_above(self, width: float, height: float) -> bool:
        """Tell if the name goes above a frame of this size (mm), not inside it."""
        if self.name_width <= 0 or self.name_height <= 0:
            return False

        def fits(name_width: float, name_height: float) -> bool:
            hidden = name_width * name_height
            return name_width <= width and hidden <= MAX_NAME_SHARE * width * height

        if fits(self.name_width, self.name_height):
            return False
        return self.wrapped_width <= 0 or not fits(
            self.wrapped_width, self.wrapped_height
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
    lengths: list[float]  # length of each sub-column (mm)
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
        return cramped, round(self.scale, 6), -round(self.free_size, 1)

    @property
    def imbalance(self) -> tuple[int, float]:
        """To choose between packings with maps of the same size: the fewest sub-columns,
        then the closest lengths."""
        return len(self.groups), max(self.lengths) - min(self.lengths)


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
            lengths = [
                gap * (len(group) - 1)
                + sum(common_cells[i][1] for i in common)
                + sum(cells.cell(i, *free_frames[i])[1] for i in free)
                for group, common, free in zip(groups, commons, frees)
            ]
            return _Packing(
                groups, widths, scale, free_frames, lengths, frozenset(above)
            )
        scale = new_scale
    return None


def _best_packing(
    cells: _Cells, thickness: float, scale: float, length: float, gap: float
) -> _Packing | None:
    """Best split of the insets on 1 to MAX_SUB_COLUMNS sub-columns, None if none fits.

    The maps at a common scale are as large as possible, then the free ones. Between
    splits with maps of the same size, the most balanced one is kept.
    """
    count = len(cells.insets)
    packings = (
        _pack(groups, cells, thickness, scale, length, gap)
        for parts in range(1, min(MAX_SUB_COLUMNS, count) + 1)
        for groups in _splits(count, parts)
    )
    return min(
        (packed for packed in packings if packed is not None),
        key=lambda packed: (packed.score, packed.imbalance),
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
       band); the split that gives the largest maps is kept, the most balanced one if
       several give the same size. The sub-columns go from the shortest, on the left, to
       the longest, next to the main map.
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
    :param title_height: from the top margin to the maps, the space under the title
        included, mm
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
        groups = packing.groups
        if is_column:
            # from the shortest to the longest, which is next to the main map; to the
            # millimetre: in display order if they end at the same height
            groups = sorted(
                groups,
                key=lambda group: round(
                    sum(cell_sizes[i][1] for i in group) + gap * (len(group) - 1)
                ),
            )
        widths = [max(cell_sizes[i][0] for i in group) for group in groups]
        used = sum(widths) + gap * (len(widths) - 1)
        offset_across = 0.0
        for group, width in zip(groups, widths):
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
        insets={r.id: placed[r.id] for r in insets},  # in display order
        common_scale=common_scale,
        warnings=warnings,
        names=names,
        arrangement=arrangement,
    )
