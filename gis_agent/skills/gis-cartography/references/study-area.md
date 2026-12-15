# Study-Area & Multi-Scale Locator Map Guide

Distilled from publication benchmarks (Yunnan, Dongting Basin, Tianjin, Taihu study-area figures). Copy [study_area_china.py](../scripts/study_area_china.py) and adapt data layers rather than probing plotting source files or building `GridSpec` from scratch.

## Layout & Composition Rules

Use `add_locator_inset(..., shape="circle")` for a globe. Keep only the circular outline. Do not add a rectangular frame or re-enable rectangular spines around the globe.

1. **Default `"3panel_left"` Hierarchy & Flush Grid Alignment**:
   - Call `create_study_area_layout("3panel_left")` (`(a)` macro top-left, `(b)` region bottom-left, `(c)` main study hero on right occupying ~65% canvas). Pass `legend_pos="right"` if you want a dedicated flush right-hand `lay.ax_legend` sidebar aligned cleanly with `(a)` and `(c)` (never call `set_position(...)` or extra `fig.add_axes(...)` to override a skeleton!). Use `"3panel_top"` only for wide east-west regions, or `"2panel_side"` for 2-scale locators.
   - Lock panel frames flush with `ax.set_aspect("equal", adjustable="datalim")` (built into `finalize_map_panel`) so `GridSpec` outer borders align cleanly across `(a)`, `(b)`, `(c)` instead of shrinking unevenly.
   - Keep one unified language across all panels, titles, badges, and legends.
2. **Exact Basemap Schema & Neighbor Context**:
   - **Projection Consistency**: Keep `(b)` and `(c)` in a consistent **metric projection** — either unify `(a)/(b)/(c)` on one equal-area CRS (`CHINA_ALBERS_PROJ`) or keep the input's native Gauss-Kruger / UTM projection on `(b)` and `(c)` — rather than falling back to geographic lon/lat (`EPSG:4326`/`4490`), which vertically stretches mid-latitude provinces.
   - **China context**: `load_china_standard_basemap(crs=CHINA_ALBERS_PROJ)` returns `{"provinces", "ten_dash_line", "national_boundary"}` (`provinces` columns `["adcode", "name", "short_name", "geometry"]`).
   - **International context** (non-China regions such as Brazil/US): `load_world_context_basemap(bbox_wgs84, target_crs=crs)` returns clipped-then-projected `{"countries", "states_provinces", "coastline", "lakes"}` without antimeridian wrap artifacts (NEVER use it for China borders).
   - Never float a lone province, state, or country on blank white or a solid blue box: set sea/figure ocean background `#e8f1f8` (`ocean_soft`) and paint real neighbors at `zorder=1` in `#efeeea` with `#c4c0b8` borders, leaving comfortable geographic breathing room (~60-70% subject fill).
   - Label quiet surrounding neighbors/provinces via `label_context_polygons(ax, context_gdf, name_col, exclude_geom=study_union)` so names stay strictly inside the viewport and clear of the study-area boundary (`frame_overflow_warning == False`).
   - On small overview/locator panels (`(a)` and international `(b)`): omit graticules and keep outer panel spines consistent across `(a)`, `(b)`, and `(c)` by clearing ticks/offsetText via `ax_macro.set_xticks([]); ax_macro.set_yticks([]); ax_macro.xaxis.offsetText.set_visible(False); ax_macro.yaxis.offsetText.set_visible(False)` rather than `set_axis_off()`. Call `plot_china_standard_map(ax_macro, scs_label=None)` for China macro panels and never place a scalebar on overview insets.
3. **Unified Cross-Panel Study Highlight & Clean Annotations**:
   - Highlight the study polygon consistently across `(a)`, `(b)`, `(c)` using `#f4a59a` fill and `GEO_COLORS["highlight_accent"]` (`#d64541`) edge (`zorder=8`).
   - For place annotations (county seat, rivers, neighbors), use halo-only `path_effects=[withStroke(linewidth=2.5, foreground="#ffffff")]` or `add_leader_callouts` — NEVER add white `bbox=dict(...)` pills (`callout_box_warning`).
   - Prefer clean highlights over long cross-panel diagonal connectors; reserve `add_zoom_connectors` / `add_orthogonal_bus_connectors` strictly for compact adjacent gaps.
4. **Masked Terrain / DEM + Hillshade (Zero Gray Box Leakage)**:
   - Compute `LightSource(azdeg=315, altdeg=45).hillshade(...)`, mask it strictly with `dem_array.mask` (`np.ma.masked_where(dem_array.mask, shade)`), and use a transparent bad-value colormap (`gray_cmap = plt.get_cmap("gray").copy(); gray_cmap.set_bad(alpha=0.0)`) so NO gray rectangle leaks outside the county boundary!
   - Pair DEM elevation with true `[vmin, vmax]` range and `"pub_dem_terrain"` / `"hypsometric"` (never `zero_anchored=True` on non-zero elevation). Draw rivers (`zorder=4`) and roads (`zorder=5`) beneath the county outline (`zorder=8`).
5. **Human-Natural Chrome & Legend Placement**:
   - Place legends/colorbars either cleanly **outside** the map face (`frameon=False` works best in dedicated outer sidebars) or inside a genuinely empty ocean/margin corner with a soft translucent frame (`alpha=0.90`, `0.5 pt` grey border) leaving a visible air gap (`>= 5-6 px`) from coastlines, polygons, and `(a)/(b)/(c)` `panel_badge` (`legend_overlap_warning == False`).
   - Strictly share one `STYLE` dict or pass `label=...` directly to `plot()` so legend markers and colors match the plotted layers identically (`legend_symbol_mismatch_warning == False`).
   - Always put panel titles in `ax.set_title(...)` **outside** the frame (`pad=8`); if your titles already begin with `(a)` / `(b)` / `(c)`, pass `panel_labels=()` to `create_study_area_layout(...)` so badges never appear twice (`duplicate_panel_badge_warning == False`).
   - Call `finalize_map_panel(lay.ax_main, crs=crs, loc="auto", north=True, north_loc="auto")` LAST (`loc="auto"` keeps scalebars strictly in the lower zone `lower left|right|center`; `north_loc="auto"` keeps north arrows strictly in the upper zone `upper right|left`). Keep a single unified hero scalebar + north arrow on `(c)` and set `scalebar=False, north=False` on `(a)`/`(b)` so scales never conflict across mismatched extents.
