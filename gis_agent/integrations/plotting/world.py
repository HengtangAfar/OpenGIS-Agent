"""Bundled lightweight Natural Earth world context basemap loader (clip-then-project).

WARNING: NEVER use ``load_world_context_basemap`` for China national or provincial
borders — always use ``load_china_standard_basemap()`` / ``plot_china_standard_map()``
for any China boundary or study-area inset.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
from shapely.geometry import box
from shapely.validation import make_valid

WORLD_CONTEXT_GPKG = (
    Path(__file__).resolve().parents[2] / "assets" / "basemaps" / "world" / "world_context.gpkg"
)


def _repair_valid_nonempty(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if gdf.empty:
        return gdf
    geom = gdf.geometry.apply(lambda g: make_valid(g) if g is not None and not g.is_valid else g)
    out = gdf.copy()
    out["geometry"] = geom
    return out[out.geometry.notna() & ~out.geometry.is_empty].copy()


def load_world_context_basemap(
    bbox_wgs84: tuple[float, float, float, float] | None = None,
    *,
    target_crs: str = "EPSG:4326",
    pad_ratio: float = 0.5,
    layers: tuple[str, ...] = ("countries", "states_provinces", "coastline", "lakes"),
) -> dict[str, gpd.GeoDataFrame]:
    """Load bundled world context layers, safely clipping in WGS84 before reprojection.

    NEVER use this function for China national or provincial boundaries; use
    ``load_china_standard_basemap()`` / ``plot_china_standard_map()`` for China.

    Args:
        bbox_wgs84: Optional ``(minx, miny, maxx, maxy)`` study extent in EPSG:4326.
            When provided, expands by ``max(pad_ratio * max(dx, dy), 2.0)`` degrees,
            clamps strictly inside ``(-179.5, -84.0, 179.5, 84.0)``, and clips before
            reprojection so antimeridian/polar wrap-around artifacts never occur.
        target_crs: Destination CRS (PROJ string or ``EPSG:xxxx``).
        pad_ratio: Relative expansion factor applied around ``bbox_wgs84``.
        layers: Subset of ``("countries", "states_provinces", "coastline", "lakes")``.
    """
    if not WORLD_CONTEXT_GPKG.is_file():
        raise FileNotFoundError(f"Bundled world context basemap missing: {WORLD_CONTEXT_GPKG}")

    clip_geom = None
    bbox_hint = None
    if bbox_wgs84 is not None:
        minx, miny, maxx, maxy = map(float, bbox_wgs84)
        if minx > maxx:
            minx, maxx = maxx, minx
        if miny > maxy:
            miny, maxy = maxy, miny
        pad = max(float(pad_ratio) * max(maxx - minx, maxy - miny), 2.0)
        cx0 = max(-179.5, minx - pad)
        cy0 = max(-84.0, miny - pad)
        cx1 = min(179.5, maxx + pad)
        cy1 = min(84.0, maxy + pad)
        if cx0 < cx1 and cy0 < cy1:
            clip_geom = box(cx0, cy0, cx1, cy1)
            bbox_hint = (cx0, cy0, cx1, cy1)

    result: dict[str, gpd.GeoDataFrame] = {}
    for layer in layers:
        gdf = gpd.read_file(WORLD_CONTEXT_GPKG, layer=layer, bbox=bbox_hint)
        if clip_geom is not None and not gdf.empty:
            gdf = _repair_valid_nonempty(gdf)
            if not gdf.empty:
                gdf = gpd.clip(gdf, clip_geom)
        gdf = _repair_valid_nonempty(gdf)
        if target_crs and not gdf.empty and str(gdf.crs) != str(target_crs):
            gdf = gdf.to_crs(target_crs)
            gdf = _repair_valid_nonempty(gdf)
        result[layer] = gdf
    return result
