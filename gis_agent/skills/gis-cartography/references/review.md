# Visual QA Hard-Defect Checklist & Stopping Rule

Check `layout_diagnostics` in `export_figure` output AND inspect the single full-image `preview.png` via `read_image`.

## Six Objective Hard-Defect Checks

1. **Typography Floor & Map != Report**: `small_text_warning == False` (`min_font_pt >= 10`), `non_even_font_warning == False`, `fragmented_font_tiers_warning == False` (`<= 4` even sizes `10/12/14/16 pt`), and `cluttered_annotation_warning == False` (no `>=4`-line KPI cards, disclaimers, or CRS prose on the map face). Zero missing-glyph warnings; one consistent language matching the prompt.
2. **All Hygiene & Collision Flags Clear (`False`)**: Verify zero warnings across `text_overlap_warning`, `legend_overlap_warning`, `scientific_offset_warning`, `duplicate_panel_badge_warning`, `subtitle_detected_warning`, `callout_box_warning`, `duplicate_axis_ticks_warning`, `bare_axis_label_warning`, `china_standard_map_warning`, `chrome_overlap_warning`, `component_crowding_warning`, `clipped_text_warning`, `frame_overflow_warning`, and `excessive_margin_warning`.
3. **No Visual Occlusions**: Inspect `layout_summary.details` if any flag fires. Scalebars, north arrows, badges, callouts, haloed place labels, and legends must NOT overlap each other or cover core map polygons/features.
4. **Honest Neighbor Context & Overlay Harmony**: Study zone sits on real `#efeeea`/`#c4c0b8` surrounding neighbors (NEVER a faked `boundary.buffer(...)` grey halo) and soft `#e8f1f8` ocean; primary boundaries stay crisp (`zorder=8`), and overlay lines use white casing without clashing bright blue on saturated warm red/orange surfaces.
5. **China Basemap & Scale Consistency**: National/cross-border China panels include `CHINA_ALBERS_PROJ`, ten-dash line, `south_china_sea_inset` (`scs_label=None`), and clean `set_axis_off()` without `1e6` offset leaks. Multi-panel locators keep scalebar placement consistent (main hero panel only unless panels share identical scale). Continuous colorbars show crisp plain numbers.
6. **Connector & Inset Discipline**: Local/provincial locators use clean highlight fills or dashed focus frames; optional `add_zoom_connectors` / `add_orthogonal_bus_connectors` appear only on compact adjacent panel gaps without crossing text or graticules.

## Stopping Rule (No Endless Polishing)

- Run **1 full-image `read_image`** on the fast PNG draft (`formats=("png",)`).
- If any hard defect above fails, batch **all** fixes into **1-2 targeted edits** and verify once.
- As soon as all hard defects above are zero, export `formats=("png", "svg")` immediately and call `finish_task`. NEVER loop on subjective tint tweaks or cut 4 zoomed crops of an already clean figure.
