# CHANGELOG

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to [Semantic Versioning](https://semver.org/).

<!--

## Unreleased - YYYY-DD-mm

-->

## Unreleased

- Presets: named sets of options, kept in the QGIS profile, exported to and imported from JSON files, also usable from the Processing algorithm (`PRESET` parameter)
- Order of the inset maps chosen by the user (drag and drop or arrows, default order button); a ticked territory goes right after the one that precedes it by default; `INSET_ORDER` parameter of the Processing algorithm
- Insets in the sea: the main map fills the page and the insets lie over it, in predefined sea areas and neighbouring countries (at least 15 km from French coasts and borders); the main map is zoomed out if needed, and the insets that still do not fit can go in a column on the left (the dialog asks; `SEA_OVERFLOW` parameter of the Processing algorithm)
- Author: new field, shown at the bottom right of the page beside the sources (`AUTHOR` parameter of the Processing algorithm)
- Map language: names of the territories, default texts and scale units in English or in any language with a compiled translation file (`.qm`), independently of the language of QGIS; `LANGUAGE` parameter of the Processing algorithm
- XYZ basemaps (`resources/data/fonds_xyz.json`): CARTO Positron and Dark Matter, OpenStreetMap, OpenStreetMap H.O.T., OpenTopoMap and ten Esri layers, with their attribution; basemap attributions in the language of the map
- Texts in HTML: one checkbox to write the title, the sources and the author with the HTML subset of the QGIS text engine (`HTML_LABELS` parameter of the Processing algorithm)
- Lock layers and lock styles for layers: the maps keep the layers visible when the layout is created, and their styles (`LOCK_LAYERS` and `LOCK_STYLES` parameters of the Processing algorithm)
- Framing of metropolitan France: exact Lambert-93 extents (Ouessant to Lauterbourg, Lamanère or the Lavezzi islands to Bray-Dunes) instead of the projected longitude/latitude box, which Lambert-93 inflates; separation line of the moved Corsica in black
- Translations: French translation of the settings page; a unit test checks that every translatable string can be extracted by pylupdate5 and is translated

## 0.1.0 - 2026-12-17

First release, experimental.

- Print layout of metropolitan France with its overseas territories as inset maps: the 5 DROM and the COM (Saint-Pierre-et-Miquelon, Saint-Martin and Saint-Barthélemy, Wallis-et-Futuna, French Polynesia, New Caledonia), each one in its local CRS
- Corsica at its place, moved closer to the mainland at the same scale (borderless inset with a separation line), or in a separate inset
- French Polynesia framed as a whole, on the Society Islands or on Tahiti and Moorea
- Common, independent or mixed scales; common scale carried by the `@layout_scale` layout variable
- Insets in a column on the left or in a band at the bottom, on 1 to 4 sub-columns using the room left by the main map
- A4, A3, square and 16:9 pages, landscape or portrait, with an option to fit the page to its content
- Titles, round-length scale bars, legend without basemaps, title and sources, all aligned and grouped per map
- Basemaps: Natural Earth (3 styles, downloaded once) and IGN Géoplateforme (Plan IGN vector and raster tiles, orthophotos), with automatic attribution and coverage warnings
- Export as a layout template (`.qpt`)
- Processing algorithm "Create a layout of France and overseas territories" for models, batch mode and scripts
- Main dialog in 4 tabs, plugin menu entry and dedicated toolbar, choices remembered
- French translation
- Compatible with QGIS 3.40 LTR and QGIS 4.x; tested on QGIS 3.40, the latest release and the development version
