#! python3  # noqa: E265

"""Composition of the page: size and position of every map frame.

Pure computation, without PyQGIS: the extents are given as sizes in metres (projected
in the local CRS of each map), the result is a set of rectangles in millimetres,
measured from the top-left corner of the page, as in a QGIS print layout.
"""

# standard
import itertools
import math
from dataclasses import dataclass, field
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

# the insets are arranged on 1 to MAX_SUB_COLUMNS sub-columns (or sub-rows in a band)
MAX_SUB_COLUMNS: int = 4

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

    def __post_init__(self) -> None:
        """Check the sizes."""
        if self.width_m <= 0 or self.height_m <= 0:
            raise ValueError(f"map '{self.id}': extent sizes must be positive")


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
    # (code, map id) pairs: "too_small", "main_reduced"
    warnings: list[tuple[str, str]] = field(default_factory=list)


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
    """Insets split into sub-columns, with their common scale and free shrink."""

    groups: list[list[int]]  # indexes of the insets, per sub-column
    widths: list[float]  # width of each sub-column (mm)
    scale: float  # common scale, metres per millimetre
    free_factor: float  # shrink applied to the insets framed on their own

    @property
    def free_size(self) -> float:
        """Width of the narrowest sub-column holding free insets, after shrinking."""
        return self.free_factor * min(self.widths, default=0.0)


def _splits(count: int, parts: int):
    """Every split of a sequence into contiguous, non-empty groups."""
    for cuts in itertools.combinations(range(1, count), parts - 1):
        bounds = (0, *cuts, count)
        yield [list(range(a, b)) for a, b in zip(bounds, bounds[1:])]


def _pack(
    groups: list[list[int]],
    insets: list[MapRequest],
    sizes: list[tuple[float, float]],
    thickness: float,
    scale: float,
    length: float,
    gap: float,
) -> _Packing | None:
    """Fit a split in the column (or band).

    Each sub-column is as wide as its widest inset at the common scale; the width
    left goes to the sub-columns holding insets framed on their own. If the insets
    are too long, the free insets are shrunk first, then the common scale.

    :param sizes: (across, along) extent of each inset, metres
    :param thickness: room for the insets across the column, mm
    :param scale: smallest common scale allowed, metres per millimetre
    :return: None if the split cannot fit
    """
    gaps_across = gap * (len(groups) - 1)
    has_free = [any(not insets[i].common_scale for i in g) for g in groups]
    widths: list[float] = []
    free_factor = 1.0
    for _ in range(60):
        common_widths = [
            max(
                (sizes[i][0] / scale for i in group if insets[i].common_scale),
                default=0.0,
            )
            for group in groups
        ]
        fixed = sum(w for w, free in zip(common_widths, has_free) if not free)
        free_count = sum(has_free)
        remaining = thickness - gaps_across - fixed
        if free_count:
            share = remaining / free_count
            widths = [
                max(share, w) if free else w for w, free in zip(common_widths, has_free)
            ]
        else:
            widths = common_widths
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
        free_factor = 1.0
        for group, width in zip(groups, widths):
            gaps_total = gap * (len(group) - 1)
            common_mm = sum(
                sizes[i][1] / scale for i in group if insets[i].common_scale
            )
            free_mm = sum(
                width * sizes[i][1] / sizes[i][0]
                for i in group
                if not insets[i].common_scale
            )
            if free_mm > 0 and common_mm + free_mm + gaps_total > length:
                free_factor = min(
                    free_factor,
                    max(MIN_FREE_SHRINK, (length - gaps_total - common_mm) / free_mm),
                )
        new_scale = scale
        for group, width in zip(groups, widths):
            gaps_total = gap * (len(group) - 1)
            common_m = sum(sizes[i][1] for i in group if insets[i].common_scale)
            free_mm = free_factor * sum(
                width * sizes[i][1] / sizes[i][0]
                for i in group
                if not insets[i].common_scale
            )
            room = length - gaps_total - free_mm
            if common_m > 0:
                if room <= 0:
                    return None
                new_scale = max(new_scale, common_m / room)
            elif room < -1e-6:
                return None
        if new_scale <= scale * (1 + 1e-9):
            free_widths = [w for w, free in zip(widths, has_free) if free]
            return (
                _Packing(groups, widths, scale, free_factor)
                if (free_widths or not free_count)
                else None
            )
        scale = new_scale
    return None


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

    :param page_width: page width, mm
    :param page_height: page height, mm
    :param main: the main map
    :param insets: inset maps, in display order
    :param arrangement: column on the left or band at the bottom
    :return: the composition
    """
    arrangement = Arrangement(arrangement)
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

    def across_along(request: MapRequest) -> tuple[float, float]:
        if is_column:
            return request.width_m, request.height_m
        return request.height_m, request.width_m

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
    main_across_m, main_along_m = across_along(main)
    natural_across = length * main_across_m / main_along_m
    slack = across_space - natural_across - gap
    thickness_min = min(_clamp(0.15 * across_space, 25.0, 45.0), 0.5 * across_space)
    thickness = _clamp(slack, thickness_min, 0.5 * across_space) if insets else 0.0
    base_scale = main_scale(main_area(thickness))

    # 2-3. best split of the insets on sub-columns
    packing: _Packing | None = None
    if insets:
        sizes = [across_along(r) for r in insets]
        candidates: list[tuple[tuple, _Packing]] = []
        for parts in range(1, min(MAX_SUB_COLUMNS, len(insets)) + 1):
            for groups in _splits(len(insets), parts):
                packed = _pack(
                    groups, insets, sizes, thickness, base_scale, length, gap
                )
                if packed is None:
                    continue
                free_widths = [
                    w
                    for w, g in zip(packed.widths, groups)
                    if any(not insets[i].common_scale for i in g)
                ]
                free_size = packed.free_factor * min(free_widths, default=0.0)
                # common maps as large as possible, then free maps as large as
                # possible
                score = (
                    round(packed.scale, 6) if scale_any_common else 0.0,
                    -free_size,
                )
                candidates.append((score, packed))
        if not candidates:
            raise ValueError("not enough room for the insets on this page")
        packing = min(candidates, key=lambda item: item[0])[1]

    # scale shared by the maps at a common scale
    scale = packing.scale if packing else base_scale
    common_scale: float | None = None
    if scale_any_common:
        common_scale = nice_scale(scale * 1000.0)
        scale = common_scale / 1000.0

    # sizes of the insets (across, along), in mm
    group_width: dict[int, float] = {}
    if packing:
        for group, width in zip(packing.groups, packing.widths):
            for i in group:
                group_width[i] = width
    inset_sizes: list[tuple[float, float]] = []
    warnings: list[tuple[str, str]] = []
    for index, request in enumerate(insets):
        across_m, along_m = across_along(request)
        if request.common_scale:
            across_mm, along_mm = across_m / scale, along_m / scale
            if min(across_mm, along_mm) < MIN_READABLE_SIZE_MM:
                warnings.append(("too_small", request.id))
        else:
            across_mm = group_width[index] * packing.free_factor
            along_mm = across_mm * along_m / across_m
        inset_sizes.append((across_mm, along_mm))

    # 4. sub-columns as wide as their widest inset; the rest goes back to the main map
    placed: dict[str, Rect] = {}
    if packing:
        widths = [max(inset_sizes[i][0] for i in group) for group in packing.groups]
        used = sum(widths) + gap * (len(widths) - 1)
        offset_across = 0.0
        for group, width in zip(packing.groups, widths):
            offset_along = 0.0
            for i in group:
                across_mm, along_mm = inset_sizes[i]
                lateral = offset_across + (width - across_mm) / 2
                if is_column:
                    rect = Rect(
                        content.x + lateral,
                        content.y + offset_along,
                        across_mm,
                        along_mm,
                    )
                else:
                    rect = Rect(
                        content.x + offset_along,
                        content.bottom - used + lateral,
                        along_mm,
                        across_mm,
                    )
                placed[insets[i].id] = rect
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
    )
