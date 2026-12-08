---
name: gis-color-design
description: GIS cartography color design guide and multi-layer publication palette specification (Esri / Datawrapper / Economist / Nature / Crameri). Load this compact guide by default alongside gis-cartography for EVERY formal map; load references/palettes.md only when custom hex stop synthesis is needed.
compatibility: Requires gis_agent.integrations.plotting (palettes, theme) with Matplotlib/NumPy in GIS Python.
---

# GIS Cartographic Color Design

Load this concise guide by default for **all** thematic, locator, and overlay maps (`references/palettes.md` remains on-demand for full hex tables).

## Scenario-to-Palette Quick Lookup

| Cartographic Subject | Recommended Call | Visual Notes |
| :--- | :--- | :--- |
| **Elevation / DEM** | `get_scientific_cmap("sequential", "pub_dem_terrain")` or `"hypsometric"` | Always pair with subtle hillshade (`alpha=0.35`) and **true `[vmin, vmax]`**; never `zero_anchored=True` on non-zero elevation |
| **Precipitation / Runoff / Snow** | `get_scientific_cmap("sequential", "nordic_snow", zero_anchored=True)` + `build_perceptual_norm(vals)` | Anchors `0` to clean `#f7f7f7` while keeping `NoData` `#d9d9d9` distinct |
| **Moisture / Water / Flood** | `get_scientific_cmap("sequential", "carto_bluyl")` or `"slate_teal"` | Avoid saturated pure cyan; pair lakes with `GEO_COLORS["water_accent"]` (`#7eb6d9`) |
| **Vegetation / NDVI / Greening** | `get_scientific_cmap("sequential", "carto_mint")` or `"sage_forest"` | Keep midtones restrained (`C*` 20-45) so overlaid vector routes stay crisp |
| **Heat / Density / Population** | `get_scientific_cmap("sequential", "carto_oryel")` or `"lajolla_r"` (warm) OR `"nordic_snow"` (cool) | Sort high values to top `zorder`; apply white edge halos to markers |
| **Signed Delta / Anomaly** | `get_scientific_cmap("diverging", "vik")` / `"tol_burd"` / `"carto_temps"` | Always pair with `TwoSlopeNorm(vmin, vcenter=0.0, vmax)` |
| **Land Use / Categorical (<= 8)** | `get_palette("pub_lulc", n=k)` or `"okabe_ito"` / `"morandi_geo"` | Merge >8 minor categories into `"Other"` (`#cccccc`) |
| **Study-Area Highlight & Context** | Land `#efeeea`, Border `#c4c0b8`, Study fill `#f4a59a` / edge `GEO_COLORS["highlight_accent"]` (`#d64541`) | Use one unified coral/crimson highlight hue across macro, regional, and main panels |
| **Bivariate (X, Y)** | `get_bivariate_palette("teal_terracotta")` or `"stevens_pinkblue"` | Pair with `bivariate_classify` + `add_bivariate_legend` |

## Multi-Layer Overlay Color Pairing (Esri / Datawrapper / Economist / Nature)

Always enforce figure-ground tonal parity across overlaid layers rather than pairing two clashing saturated ramps:

| Overlay Combination | Surface Fill (Ground) | Overlaid Lines / Markers (Figure) | Casing & Anti-Pattern |
| :--- | :--- | :--- | :--- |
| **Warm Sequential Surface + Railways / Roads / Corridors** | `carto_oryel` or `lajolla_r` (warm cream-amber-crimson) | Deep charcoal `#22252a` or deep burgundy `#4a1424` centerline with white casing (`lw + 1.4`, `alpha=0.85`, `zorder=6`); buffer corridor as subtle translucent slate/amber outline (`#555b66` dashed or `#e6ab02` low `alpha=0.22`) | NEVER overlay saturated bright blue/cyan corridors on warm orange-red density surfaces |
| **Cool Desaturated Surface + Focal Facilities / Corridors** | `nordic_snow`, `carto_teal`, `slate_teal`, or `oslo_r` | Warm terracotta `#c84b31` or crimson `#d64541` (`edgecolor="#ffffff"`, `lw=0.7`) for markers/corridors; warm amber `#e6ab02` with dark casing on very deep navy | Avoid black-on-dark-navy lines without a white casing |
| **Provincial Choropleth + Point Markers + Distance Buffers** | Single-hue restrained ramp (`nordic_snow` / `carto_mint`, 0-value `#f2f1ed`) over real neighbor context (`#efeeea`) | Brick-red markers (`#c84b31` + white edge); keep distance buffers subtle dashed bronze/slate (`#7a6a58`) so points stay dominant | NEVER pair multi-hue dark-green + bright-ochre fills with unhaloed black Chinese labels |
| **Text Labels Over Polygon/Raster Fills** | Any choropleth or shaded surface | Dark charcoal `#1f2328` (or white `#ffffff` over dark cells) | MANDATORY `path_effects=[withStroke(linewidth=2.4, foreground="#ffffff", alpha=0.92)]` on map labels |

## 60-30-10 Figure-Ground Hierarchy

1. **60% Quiet Context**: Use real neighbor basemaps (`load_china_standard_basemap()` in China; `load_world_context_basemap(bbox_wgs84, target_crs=...)` internationally) so surrounding states/provinces render in `#efeeea` (`#c4c0b8` thin borders `0.4-0.6 pt`) over soft ocean `#e8f1f8` (`#9ab5c9` thin shoreline when cool thematic rasters like `nordic_snow` border the sea so cool snow never blends into ocean water) — NEVER leave pure blank white voids around a study zone, and NEVER fake land context using `study_boundary.buffer(...)`.
2. **30% Thematic Surface**: Low-to-moderate chroma sequential ramps (`nordic_snow`, `pub_dem_terrain`, `carto_teal`, `carto_oryel`).
3. **10% Focal Markers & Borders**: White-haloed points (`marker_high` `#d96f32`, `marker_extreme` `#9e2234`) and crisp `zorder=8` study boundary (`#d64541` or `#2b2b2b`).

For full stop-hex specifications, custom ramp synthesis, and CVD safety rules, inspect [the curated palette atlas](references/palettes.md).
