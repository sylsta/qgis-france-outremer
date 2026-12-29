# CHANGELOG

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to [Semantic Versioning](https://semver.org/).

<!--

## Unreleased - YYYY-DD-mm

-->

## 1.0.0 - 2026-12-29

First release.

Maps and layout:

- Print layout of hexagonal France with its overseas territories as inset maps: the 5 DROM and the COM (Saint-Pierre-et-Miquelon, Saint-Martin and Saint-Barthélemy, Wallis-et-Futuna, French Polynesia, New Caledonia), each one in its local CRS
- Tight framing of hexagonal France, from exact Lambert-93 extents
- Corsica at its place, moved closer to the mainland at the same scale (borderless inset cut along the coast, with a black separation line), or in a separate inset
- French Polynesia framed as a whole, on the Society Islands or on Tahiti and Moorea
- Common, independent or mixed scales; common scale carried by the `@layout_scale` layout variable
- Insets in a column on the left or in a band at the bottom, on 1 to 4 sub-columns using the room left by the main map, the longest sub-column next to it
- Insets over the main map, in the sea and neighbouring countries: many arrangements are tried to make them as large as possible, with the first row lined up at the top; the main map gives up to a tenth of its size if the insets gain more, the sea that is not needed is cut off, and the insets that do not fit can go in a column on the left
- Order of the inset maps chosen by the user (free in the sea)
- A4, A3, square and 16:9 pages, landscape or portrait, with an option to fit the page to its content

Texts, legend and basemaps:

- Titles, round-length scale bars, sources, author, and a legend without basemaps, measured so that it covers no inset map
- Name of each territory inside its frame, on two lines if needed, or above it when it would hide too much of a small inset
- Map language: names of the territories, default texts and scale units in English, French or any language with a translation file, independently of the language of QGIS
- Title, sources and author in HTML if wanted
- Basemaps: Natural Earth (3 styles, downloaded once), IGN Géoplateforme (Plan IGN vector and raster tiles, orthophotos), and XYZ tiles from OpenStreetMap data and Esri; the sources mention the basemaps the maps really show, and a message lists the insets a basemap does not cover
- Map themes, locked layers and locked styles

Around the layout:

- Presets: named sets of options, kept in the QGIS profile, exported to and imported from JSON files
- Export as a layout template (`.qpt`)
- Processing algorithm "Create a layout of France and overseas territories" for models, batch mode and scripts, with the same options
- Main dialog in 4 tabs, plugin menu entry and dedicated toolbar, choices remembered
- Help buttons and F1 in the main dialog: they open the user guide at the section of the current tab
- French translation
- Compatible with QGIS 3.40 LTR and QGIS 4.x; tested on QGIS 3.40, the latest release and the development version
