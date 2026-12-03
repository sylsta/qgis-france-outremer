#! python3  # noqa: E265

"""Business logic of the plugin.

The ``territories`` and ``composition`` modules do not depend on PyQGIS, so they can
be tested without QGIS. Only ``layout_builder`` uses the QGIS API: import it explicitly.
"""
