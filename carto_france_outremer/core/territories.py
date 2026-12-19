#! python3  # noqa: E265

"""Territories of France: local CRS and extent of each one.

The data lives in ``resources/data/territoires.json``. This module reads and validates
it. It does not depend on PyQGIS.
"""

# standard
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# project
from carto_france_outremer.core.composition import SeaArea

# ############################################################################
# ########## Globals ###############
# ##################################

DEFAULT_TERRITORIES_FILE: Path = (
    Path(__file__).parent.parent / "resources" / "data" / "territoires.json"
)

GROUP_METROPOLE: str = "metropole"
GROUP_DROM: str = "drom"
GROUP_COM: str = "com"
GROUPS: tuple[str, ...] = (GROUP_METROPOLE, GROUP_DROM, GROUP_COM)
# the main map; every other territory can be an inset map
MAINLAND_ID: str = "metropole"

_CRS_PATTERN = re.compile(r"^EPSG:\d{4,5}$")

# ############################################################################
# ########## Classes ###############
# ##################################


class TerritoryError(ValueError):
    """Raised when the territories file is invalid."""


@dataclass(frozen=True)
class BBox:
    """Extent in WGS 84 longitude/latitude."""

    lon_min: float
    lat_min: float
    lon_max: float
    lat_max: float

    @classmethod
    def from_list(cls, values: list, context: str = "") -> "BBox":
        """Build and validate a bbox from [lon_min, lat_min, lon_max, lat_max].

        :param values: the four values
        :param context: label used in error messages
        :raises TerritoryError: if the bbox is malformed or out of range
        """
        if not isinstance(values, (list, tuple)) or len(values) != 4:
            raise TerritoryError(f"{context}: bbox must be a list of 4 numbers")
        if not all(isinstance(v, (int, float)) for v in values):
            raise TerritoryError(f"{context}: bbox values must be numbers")
        bbox = cls(*(float(v) for v in values))
        if not (-180 <= bbox.lon_min < bbox.lon_max <= 180):
            raise TerritoryError(f"{context}: invalid longitudes {values}")
        if not (-90 <= bbox.lat_min < bbox.lat_max <= 90):
            raise TerritoryError(f"{context}: invalid latitudes {values}")
        return bbox

    def as_tuple(self) -> tuple[float, float, float, float]:
        """Return (lon_min, lat_min, lon_max, lat_max)."""
        return (self.lon_min, self.lat_min, self.lon_max, self.lat_max)


@dataclass(frozen=True)
class TerritoryView:
    """Alternative framing of a territory (e.g. Tahiti only)."""

    id: str
    name: str
    bbox: BBox
    # exact extent in the CRS of the territory (x_min, y_min, x_max, y_max), used
    # for the framing instead of the projected bbox, which a conic projection such
    # as Lambert-93 inflates (meridians converge, parallels are arcs)
    extent: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class Territory:
    """A territory with its local CRS and extent."""

    id: str
    name: str
    name_en: str
    group: str
    crs: str
    bbox: BBox
    views: dict[str, TerritoryView] = field(default_factory=dict)
    # exact extent of the default framing in the CRS of the territory (see
    # TerritoryView.extent)
    extent: tuple[float, float, float, float] | None = None
    # parts of the map that inset maps may cover (sea, foreign land), in the CRS of
    # the territory, in order of preference
    sea_areas: tuple[SeaArea, ...] = ()

    def view(self, view_id: str | None = None) -> TerritoryView:
        """Return a framing of the territory.

        :param view_id: id of an alternative view, None for the default framing
        :raises KeyError: if the view does not exist
        """
        if view_id is None:
            return TerritoryView(
                id="default", name=self.name, bbox=self.bbox, extent=self.extent
            )
        return self.views[view_id]


# ############################################################################
# ########## Functions #############
# ##################################


def _parse_extent(raw: dict, context: str) -> tuple[float, float, float, float] | None:
    """Optional "extent": [x_min, y_min, x_max, y_max] in the CRS of the territory."""
    if "extent" not in raw:
        return None
    values = raw["extent"]
    try:
        x_min, y_min, x_max, y_max = (float(v) for v in values)
    except (TypeError, ValueError) as err:
        raise TerritoryError(f"{context}: extent must be 4 numbers") from err
    if x_min >= x_max or y_min >= y_max:
        raise TerritoryError(f"{context}: empty extent {values}")
    return (x_min, y_min, x_max, y_max)


def _parse_territory(raw: dict, index: int) -> Territory:
    """Validate and build one territory from its JSON object."""
    context = f"territory #{index}"
    if not isinstance(raw, dict):
        raise TerritoryError(f"{context}: must be an object")
    for key in ("id", "name", "name_en", "group", "crs", "bbox"):
        if key not in raw:
            raise TerritoryError(f"{context}: missing key '{key}'")
    context = f"territory '{raw['id']}'"
    if raw["group"] not in GROUPS:
        raise TerritoryError(f"{context}: unknown group '{raw['group']}'")
    if not _CRS_PATTERN.match(str(raw["crs"])):
        raise TerritoryError(f"{context}: CRS must look like 'EPSG:2154'")

    views: dict[str, TerritoryView] = {}
    for view_id, raw_view in raw.get("views", {}).items():
        if "name" not in raw_view or "bbox" not in raw_view:
            raise TerritoryError(f"{context}, view '{view_id}': needs name and bbox")
        views[view_id] = TerritoryView(
            id=view_id,
            name=raw_view["name"],
            bbox=BBox.from_list(raw_view["bbox"], f"{context}, view '{view_id}'"),
            extent=_parse_extent(raw_view, f"{context}, view '{view_id}'"),
        )

    sea_areas = []
    for raw_area in raw.get("sea_areas", []):
        area_context = f"{context}, sea area {raw_area.get('id')!r}"
        bounds = raw_area.get("bounds", {})
        if not isinstance(bounds, dict) or set(bounds) - {
            "x_min",
            "y_min",
            "x_max",
            "y_max",
        }:
            raise TerritoryError(f"{area_context}: bounds must be x_min, y_min, ...")
        try:
            sea_areas.append(
                SeaArea(
                    id=raw_area["id"],
                    start=raw_area.get("start", "top_left"),
                    flow=raw_area.get("flow", "column"),
                    **{key: float(value) for key, value in bounds.items()},
                )
            )
        except (KeyError, TypeError, ValueError) as err:
            raise TerritoryError(f"{area_context}: {err}") from err

    return Territory(
        id=raw["id"],
        name=raw["name"],
        name_en=raw["name_en"],
        group=raw["group"],
        crs=raw["crs"],
        bbox=BBox.from_list(raw["bbox"], context),
        views=views,
        sea_areas=tuple(sea_areas),
        extent=_parse_extent(raw, context),
    )


def load_territories(path: Path | None = None) -> dict[str, Territory]:
    """Load the territories file.

    :param path: JSON file, defaults to the file shipped with the plugin
    :raises TerritoryError: if the file is invalid
    :return: territories by id, in file order
    """
    path = path or DEFAULT_TERRITORIES_FILE
    with path.open(encoding="utf-8") as in_file:
        data = json.load(in_file)

    if not isinstance(data, dict) or not isinstance(data.get("territories"), list):
        raise TerritoryError("the file must contain a 'territories' list")

    territories: dict[str, Territory] = {}
    for index, raw in enumerate(data["territories"]):
        territory = _parse_territory(raw, index)
        if territory.id in territories:
            raise TerritoryError(f"duplicated territory id '{territory.id}'")
        territories[territory.id] = territory
    return territories


def territories_by_group(
    territories: dict[str, Territory], group: str
) -> list[Territory]:
    """Return the territories of a group, in file order."""
    return [t for t in territories.values() if t.group == group]


def default_inset_order(territories: dict[str, Territory]) -> list[str]:
    """Ids of every territory that can be an inset map, in file order.

    Corsica first, then the DROM, then the COM: the order used when the user has
    not chosen another one.
    """
    return [territory_id for territory_id in territories if territory_id != MAINLAND_ID]


def insert_at_default_place(
    order: list[str], territory_id: str, default_order: list[str]
) -> list[str]:
    """Add a territory to an inset order, at its default place.

    It goes right after the territory that precedes it in the default order (the
    nearest one in the list), or first when no territory of the list precedes it,
    so that a territory ticked again finds its usual neighbour even when the user
    has moved the others.

    :param order: current inset order (territory ids)
    :param territory_id: territory to add; returned unchanged if already there
    :param default_order: default inset order (see :func:`default_inset_order`)
    :return: new order
    """
    if territory_id in order:
        return list(order)
    rank = {tid: index for index, tid in enumerate(default_order)}
    if territory_id not in rank:
        return [*order, territory_id]
    own = rank[territory_id]
    before = [tid for tid in order if rank.get(tid, len(rank)) < own]
    if not before:
        return [territory_id, *order]
    index = order.index(max(before, key=lambda tid: rank[tid])) + 1
    return [*order[:index], territory_id, *order[index:]]
