---
name: gis-cartography
description: Design and revise publication-grade thematic maps, study-area locator maps, and multi-panel figures with Matplotlib layout skeletons and composable cartographic primitives. Uses progressive archetype loading and fast convergence.
compatibility: Requires the checkout's plotting helpers plus Matplotlib, GeoPandas and Rasterio in GIS Python (optional Cartopy, cmcrameri, matplotlib-scalebar, adjustText enhance Tier B). Other hosts must expose the checkout on PYTHONPATH.
---

# Thematic Cartography (Progressive Router)

**Map != Report.** Use a single title. No subtitles, gray or white explanation boxes, or source footnotes such as `Sources:`, `数据：` or `底图：`. Put attribution and methods in the written summary. Check these first with `read_image`.

**Always use `export_figure()`** for the final PNG and its matching `manifest.json`. Never deliver a bare `fig.savefig()` export.

Reuse verified analytical layers, fields, units, and CRS directly; never fabricate unverified geometry or re-stage already prepared datasets. Match figure text language cleanly to the user prompt (never mix Chinese and English headers). Always pair this skill with [gis-color-design](../gis-color-design/SKILL.md) on formal thematic/overlay figures.

## 1. Five Non-Negotiable Floors
1. **China Basemap & Unified Panel Frames**: At national or cross-border scale, NEVER use Natural Earth, GADM, or Cartopy `BORDERS` for China; ALWAYS call `plot_china_standard_map` / `load_china_standard_basemap` (`CHINA_ALBERS_PROJ`, ten-dash line, `south_china_sea_inset`, `scs_label=None`) or user-supplied official boundaries (`china_standard_map_warning == False`). Keep outer frame language consistent across all panels on a figure (either all framed with clean `0.6-0.8 pt` spines or all frameless). Small overview/locator insets do not need graticules: hide ticks and `offsetText` with `ax.set_xticks([]); ax.set_yticks([]); ax.xaxis.offsetText.set_visible(False); ax.yaxis.offsetText.set_visible(False)` instead of `set_axis_off()` so outer spines stay intact without `1e6` leaks (`scientific_offset_warning == False`).
2. **Typography, Halo & Map != Report Discipline**: Call `configure_plotting(font_style="serif")` (or `"kaiti"`/`"sans"`) BEFORE importing `pyplot`, and `apply_publication_theme(..., fig_width=...)` so fonts stay `<= 4` even-integer sizes (`10 / 12 / 14 / 16 pt`, hard floor `>= 10 pt`). Add white halo (`path_effects=[withStroke(linewidth=2.4, foreground="#ffffff")]`) to map labels over shaded polygons. **Map != Report**: keep only a single clean title, legend/colorbar, scalebar, north arrow, haloed place labels, and at most `1-2` short lines of headline metric (e.g., `Moran's I = 0.21, p = 0.003`); NEVER put subtitles, projection/CRS metadata lines, permutation details, data-gap disclaimers, or `>=4`-line KPI cards on the map (`subtitle_detected_warning == False`, `cluttered_annotation_warning == False`) — put those in your final text summary.
3. **Breathing Room, Neighbor Context & Legend Consistency**: Never float a province or country in blank white or an undifferentiated ocean rectangle: for China single-province/regional maps, load `load_china_standard_basemap(crs=...)` for real neighboring provinces (`#efeeea` fill, `#c4c0b8` borders) + pale `#e8f1f8` sea; for international maps (outside China), load `load_world_context_basemap(bbox_wgs84, target_crs=...)` so real neighbors (`#efeeea`/`#c4c0b8`) cleanly separate from soft ocean `#e8f1f8` (NEVER fake a shell via `study_boundary.buffer(...)`). Leave comfortable breathing room (~60-70% subject fill inside the map frame, generous geographic context around coastlines, and clear air gaps >= 5-6 px between legends/scalebars and data features). Keep legend styling natural (`frameon=False` in outer sidebars; subtle translucent `alpha=0.90` frame when placed over sea/context), and **strictly match legend handles to plotted markers/colors** via `plot(..., label=...)` or a shared `STYLE` dict (`legend_symbol_mismatch_warning == False`). Prefer a right-hand sidebar legend/colorbar column on tall north-south study areas (aspect > 1.25), avoid duplicate `(a)/(b)/(c)` badges (`duplicate_panel_badge_warning == False`), and resolve every collision in `layout_summary.details` before final export.
4. **Honest Multi-Layer Color & Scale Encoding**: Pair surface ramps with high-contrast white-cased overlays (`gis-color-design`: dark charcoal `#22252a` + white casing on warm `carto_oryel`/`lajolla_r`; warm `#c84b31`/`#e6ab02` on cool `nordic_snow`/`carto_teal` — NEVER bright blue lines on saturated warm red/orange surfaces). Pair non-negative continuous fields with `get_scientific_cmap(..., zero_anchored=True)` + `build_perceptual_norm(vals)` + `add_continuous_colorbar(..., zero_label=None)`; render DEM elevation with true `[vmin, vmax]` terrain ramps over subtle hillshade. Vectorize plotting and set `rasterized=True` on heavy rasters.
5. **Two-Stage Export**: Develop with fast PNG (`formats=("png",)`), inspect `layout_summary.details` + `read_image`, fix all objective collisions once, then run one final `formats=("png", "svg")` (`svg.fonttype="none"`).

## 2. Progressive Archetype Routing (Read ONLY What You Need)

Read **ONLY the single booklet + single short script** for your current map type, plus [API quick reference](references/api.md). **Do NOT bulk-read unrelated `references/` files.**

| Task Map Type | Read ONLY These Files | Skeleton / Recipe |
| :--- | :--- | :--- |
| **Study Area / Locator Map** | [study-area.md](references/study-area.md) + [study_area_china.py](scripts/study_area_china.py) | `create_study_area_layout` + `finalize_map_panel` |
| **Choropleth / Bivariate / Categorical** | [thematic-choropleth.md](references/thematic-choropleth.md) + [choropleth.py](scripts/choropleth.py) | `create_thematic_layout` + `finalize_map_panel` |
| **DEM / Continuous Raster / Multi-panel** | [flow-and-raster.md](references/flow-and-raster.md) + [raster_dem.py](scripts/raster_dem.py) | `create_thematic_layout` + `add_continuous_colorbar` |
| **OD Flow / Hub Network** | [flow-and-raster.md](references/flow-and-raster.md) + [flow_od.py](scripts/flow_od.py) | `add_flow_arcs` + `add_size_legend` |
| **API Signatures** | [api.md](references/api.md) (trust signatures directly — do NOT run `inspect.signature` probes or read plotting source unless an unresolved runtime error occurs) | — |
| **Custom Palette Tuning** | Load skill `gis-color-design` on demand | `get_scientific_cmap` / `get_palette` |
| **Visual QA / Troubleshooting** | [review.md](references/review.md) / (on error only) [gotchas.md](references/gotchas.md) | — |

## 3. Convergence & Cost Discipline ("1 Draft + 1-2 Hard-Defect Fixes")

- **Two-Stage Data vs. Draw Split**: For large raw vectors/rasters (>20 MB or multi-layer reprojection/clipping), write a one-shot `stage_data.py` that saves lightweight projected `.gpkg`/`.npz` caches, then iterate only in a fast `draw_map.py` (~2 s per PNG). Skip staging if inputs are already prepared.
- **Target rhythm**: `1 data inspect -> 1 complete script producing PNG -> 1 full-image read_image QA -> (only if hard defects exist) 1-2 targeted edits -> final PNG+SVG export & finish_task`.
- **Hard bans**:
  - NEVER write scratch probe scripts (`explore_*.py`, `test_cmap*.py`, `probe_*.py`, `read_diag.py`).
  - NEVER call `read_image` more than **3 times total** on a task (never slice/crop the same image 4 times in a row).
  - **Skeleton Integrity**: When you use `create_study_area_layout`, `create_composite_layout`, or `create_thematic_layout`, draw directly inside the returned axes (`ax_macro`, `ax_region`, `ax_main`, `ax_cbar`, `ax_legend`, `stat_axes`) and NEVER override them with `ax.set_position(...)` or extra `fig.add_axes(...)`. Keep city/place labels inside or adjacent to their own polygon (`<= 14 pt` offset) with `withStroke` halo rather than letting `adjustText` fling names into the sea.
  - Stop and deliver once `layout_diagnostics` warnings are clear and no overlap/clipping exists — do NOT burn extra turns chasing subjective tint tweaks (users have editable SVG).

For Studio figures, apply the current task's explicit choices first, then saved cartography preferences (`north_style`, `scale_style`), then defaults above.
