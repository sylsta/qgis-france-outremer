#! python3  # noqa: E265

"""Composition of the page: size and position of every map frame.

Pure computation, without PyQGIS: the extents are given as sizes in metres (projected
in the local CRS of each map), the result is a set of rectangles in millimetres,
measured from the top-left corner of the page, as in a QGIS print layout.
"""

# standard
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


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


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

    The main map fills the area left by the insets. Maps at a common scale share the
    scale of the main map: if the insets do not fit at that scale, the common scale is
    reduced (the main map then shows more than its extent). Maps framed on their own
    get the thickness of the column (or band) and are shrunk if needed.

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
    # "along": direction in which the insets are stacked; "across": thickness of the
    # column (or band)
    length = content.height if is_column else content.width
    across_space = content.width if is_column else content.height
    thickness_max = 0.4 * across_space
    thickness_min = _clamp(0.22 * across_space, 30.0, 60.0)
    thickness_min = min(thickness_min, thickness_max)

    def across_along(request: MapRequest) -> tuple[float, float]:
        if is_column:
            return request.width_m, request.height_m
        return request.height_m, request.width_m

    def main_area(thickness: float) -> Rect:
        if not insets:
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

    common = [r for r in insets if r.common_scale]
    free = [r for r in insets if not r.common_scale]
    gaps_total = gap * max(0, len(insets) - 1)
    scale_any_common = main.common_scale or bool(common)

    thickness = thickness_min
    scale = 0.0  # metres per millimetre
    free_factor = 1.0
    for _ in range(50):
        area = main_area(thickness)
        scale_main = max(main.width_m / area.width, main.height_m / area.height)
        scale_new = max(scale, scale_main)

        # thickness: wide enough for the widest common inset, within limits
        widest_m = max((across_along(r)[0] for r in common), default=0.0)
        if widest_m / scale_new > thickness_max:
            scale_new = widest_m / thickness_max
        # the default thickness only matters for insets framed on their own
        thickness_new = _clamp(
            widest_m / scale_new, thickness_min if free else 0.0, thickness_max
        )

        # length: shrink free insets first, then the common scale
        common_along = sum(across_along(r)[1] for r in common) / scale_new
        free_along = sum(
            thickness_new * across_along(r)[1] / across_along(r)[0] for r in free
        )
        available = length - gaps_total
        free_factor = 1.0
        if common_along + free_along > available:
            if free_along > 0:
                free_factor = max(
                    MIN_FREE_SHRINK, (available - common_along) / free_along
                )
            room_for_common = available - free_factor * free_along
            if common_along > room_for_common and common:
                if room_for_common <= 0:
                    raise ValueError("not enough room for the insets on this page")
                scale_new = (
                    sum(across_along(r)[1] for r in common) / room_for_common
                )

        converged = abs(scale_new - scale) <= 1e-9 * max(1.0, scale_new) and (
            abs(thickness_new - thickness) < 1e-6
        )
        scale, thickness = scale_new, thickness_new
        if converged:
            break

    # the column (or band) only needs to be as thick as its widest inset: give the
    # rest back to the main map (this cannot break the common scale, the main area
    # only grows)
    if insets:
        used = [across_along(r)[0] / scale for r in common]
        if free:
            used.append(thickness * free_factor)
        thickness = min(thickness, max(used))
    area = main_area(thickness)
    scale_main = max(main.width_m / area.width, main.height_m / area.height)
    common_scale: float | None = None
    if scale_any_common:
        common_scale = nice_scale(scale * 1000.0)
        scale = common_scale / 1000.0

    # place the insets one after the other
    placed: dict[str, Rect] = {}
    warnings: list[tuple[str, str]] = []
    offset = 0.0
    for request in insets:
        across_m, along_m = across_along(request)
        if request.common_scale:
            across_mm, along_mm = across_m / scale, along_m / scale
            if min(across_mm, along_mm) < MIN_READABLE_SIZE_MM:
                warnings.append(("too_small", request.id))
        else:
            across_mm = thickness * free_factor
            along_mm = across_mm * along_m / across_m
        lateral = (thickness - across_mm) / 2
        if is_column:
            rect = Rect(content.x + lateral, content.y + offset, across_mm, along_mm)
        else:
            band_y = content.bottom - thickness
            rect = Rect(content.x + offset, band_y + lateral, along_mm, across_mm)
        placed[request.id] = rect
        offset += along_mm + gap

    if scale_any_common and scale > scale_main * 1.5:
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
