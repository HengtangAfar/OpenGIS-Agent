"""Immutable headless quality evaluator for OpenGIS v10 overnight experiments.

Computes objective 0-100 scores across spatial accuracy & headless cartography metrics
without requiring human visual inspection or privileged OpenGIS-only files.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image

_IMAGE_EXTS = {".png"}
_IGNORE_PNG_NAMES = {"preview.png"}


def _pick_primary_png(out_dir: Path) -> Path | None:
    pngs = [
        p for p in sorted(out_dir.rglob("*.png"))
        if p.is_file() and p.name.lower() not in _IGNORE_PNG_NAMES and "python_logs" not in p.parts
    ]
    if not pngs:
        return None
    for preferred in ("map.png", "study_area.png", "bangladesh_rail_pop.png"):
        for p in pngs:
            if p.name.lower() == preferred:
                return p
    return max(pngs, key=lambda p: p.stat().st_size)


def _pick_primary_svg(out_dir: Path) -> Path | None:
    svgs = [
        p for p in sorted(out_dir.rglob("*.svg"))
        if p.is_file() and "python_logs" not in p.parts
    ]
    if not svgs:
        return None
    for preferred in ("map.svg", "study_area.svg"):
        for p in svgs:
            if p.name.lower() == preferred:
                return p
    return max(svgs, key=lambda p: p.stat().st_size)


def analyze_png_headless(png_path: Path | None) -> dict[str, Any]:
    if png_path is None or not png_path.is_file():
        return {"exists": False}
    with Image.open(png_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        arr = np.asarray(rgb, dtype=np.uint8)
    gray = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).astype(np.uint8)
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    probs = hist[hist > 0] / gray.size
    entropy = float(-np.sum(probs * np.log2(probs)))

    # Ink ratio: pixels distinctly darker than near-white background (< 246)
    ink_mask = gray < 246
    ink_ratio = float(np.mean(ink_mask))

    # Border margin check (outer 2% strips should not be solid ink -> clipped, nor >60% completely empty)
    bw = max(4, int(round(w * 0.02)))
    bh = max(4, int(round(h * 0.02)))
    edges = np.concatenate([
        ink_mask[:bh, :].ravel(),
        ink_mask[-bh:, :].ravel(),
        ink_mask[:, :bw].ravel(),
        ink_mask[:, -bw:].ravel(),
    ])
    border_ink = float(np.mean(edges))

    # Content bounding box ratio across canvas
    ys, xs = np.where(ink_mask)
    if len(xs) > 0:
        bbox_fill_w = float((xs.max() - xs.min() + 1) / w)
        bbox_fill_h = float((ys.max() - ys.min() + 1) / h)
    else:
        bbox_fill_w = bbox_fill_h = 0.0

    return {
        "exists": True,
        "path": str(png_path),
        "width_px": w,
        "height_px": h,
        "aspect": round(w / max(h, 1), 3),
        "entropy_bits": round(entropy, 3),
        "ink_ratio": round(ink_ratio, 4),
        "border_ink": round(border_ink, 4),
        "bbox_fill": [round(bbox_fill_w, 3), round(bbox_fill_h, 3)],
    }


_TRANSFORM_CMD_RE = re.compile(r"(translate|scale|matrix|rotate)\(([^)]+)\)")


def _mul_affine(m1: tuple[float, float, float, float, float, float], m2: tuple[float, float, float, float, float, float]) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1,
    )


def _parse_svg_transform(raw: str | None) -> tuple[float, float, float, float, float, float]:
    cur = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not raw:
        return cur
    for cmd, body in _TRANSFORM_CMD_RE.findall(raw):
        nums = [float(v) for v in re.findall(r"[+-]?(?:\d*\.\d+|\d+)(?:[eE][+-]?\d+)?", body)]
        if cmd == "translate" and len(nums) >= 1:
            mat = (1.0, 0.0, 0.0, 1.0, nums[0], nums[1] if len(nums) >= 2 else 0.0)
        elif cmd == "scale" and len(nums) >= 1:
            mat = (nums[0], 0.0, 0.0, nums[1] if len(nums) >= 2 else nums[0], 0.0, 0.0)
        elif cmd == "matrix" and len(nums) == 6:
            mat = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        elif cmd == "rotate" and len(nums) >= 1:
            ang = math.radians(nums[0])
            ca, sa = math.cos(ang), math.sin(ang)
            mat = (ca, sa, -sa, ca, 0.0, 0.0)
            if len(nums) == 3:
                cx, cy = nums[1], nums[2]
                mat = _mul_affine(_mul_affine((1.0, 0.0, 0.0, 1.0, cx, cy), mat), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
        else:
            continue
        cur = _mul_affine(cur, mat)
    return cur


def analyze_svg_headless(svg_path: Path | None) -> dict[str, Any]:
    if svg_path is None or not svg_path.is_file():
        return {"exists": False, "text_count": 0, "cjk_text_count": 0, "overlap_ratio": 1.0}
    raw = svg_path.read_text(encoding="utf-8", errors="replace")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return {"exists": True, "parse_ok": False, "text_count": 0, "cjk_text_count": 0, "overlap_ratio": 1.0}

    texts: list[tuple[float, float, float, float, str]] = []
    cjk_count = 0
    total_texts = 0

    def _walk(el: ET.Element, parent_mat: tuple[float, float, float, float, float, float]) -> None:
        nonlocal cjk_count, total_texts
        mat = _mul_affine(parent_mat, _parse_svg_transform(el.attrib.get("transform")))
        tag = el.tag.split("}")[-1]
        if tag == "text":
            content = "".join(el.itertext()).strip()
            if content:
                total_texts += 1
                if re.search(r"[\u4e00-\u9fff]", content):
                    cjk_count += 1
                try:
                    lx = float((el.attrib.get("x") or "0").replace("px", "").replace("pt", ""))
                    ly = float((el.attrib.get("y") or "0").replace("px", "").replace("pt", ""))
                except ValueError:
                    lx = ly = 0.0
                px = mat[0] * lx + mat[2] * ly + mat[4]
                py = mat[1] * lx + mat[3] * ly + mat[5]
                # Keep panel badges (a)/(b)/(c) and real labels; skip pure numeric ticks/scales
                if (len(content) >= 2 or re.fullmatch(r"\(?[A-Za-z]\)?", content)) and not re.fullmatch(r"[0-9.\-–—°′″NSEWkm% ]+", content):
                    w_est = max(11.0, len(content) * 7.2)
                    h_est = 10.5
                    texts.append((px - w_est / 2, py - h_est / 2, px + w_est / 2, py + h_est / 2, content))
            return
        for child in el:
            _walk(child, mat)

    _walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))

    overlaps = 0
    for i in range(len(texts)):
        ax1, ay1, ax2, ay2, _ = texts[i]
        for j in range(i + 1, len(texts)):
            bx1, by1, bx2, by2, _ = texts[j]
            if ax1 < bx2 and ax2 > bx1 and ay1 < by2 and ay2 > by1:
                overlaps += 1
    overlap_ratio = overlaps / max(len(texts), 1)
    return {
        "exists": True,
        "parse_ok": True,
        "text_count": total_texts,
        "cjk_text_count": cjk_count,
        "label_boxes": len(texts),
        "overlap_pairs": overlaps,
        "overlap_ratio": round(overlap_ratio, 4),
    }


def _load_manifest_hygiene(out_dir: Path, png_path: Path | None) -> dict[str, Any]:
    candidates: list[Path] = []
    if png_path is not None:
        candidates.append(png_path.parent / "manifest.json")
    candidates.extend(sorted(p for p in out_dir.rglob("manifest.json") if "python_logs" not in p.parts))
    for mf in candidates:
        if mf.is_file():
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                if isinstance(diag := data.get("layout_diagnostics"), dict):
                    return diag.get("hygiene") or {}
            except Exception:
                pass
    return {}


def _hygiene_penalty(hyg: dict[str, Any]) -> tuple[float, list[str]]:
    if not hyg:
        return 0.0, []
    rules: tuple[tuple[str, float, str | None], ...] = (
        ("text_overlap_warning", 12.0, "text_overlaps"),
        ("legend_overlap_warning", 12.0, "legend_overlaps"),
        ("scientific_offset_warning", 8.0, "scientific_offset_axes"),
        ("duplicate_panel_badge_warning", 6.0, "duplicate_badges"),
        ("chrome_overlap_warning", 6.0, "chrome_overlaps"),
        ("chrome_zone_warning", 6.0, "chrome_zone_issues"),
        ("duplicate_legend_warning", 8.0, "duplicate_legends"),
        ("missing_halo_warning", 5.0, "unhaloed_labels"),
        ("panel_alignment_warning", 6.0, "alignment_issues"),
        ("legend_symbol_mismatch_warning", 6.0, "legend_symbol_mismatches"),
        ("clipped_text_warning", 6.0, "clipped_texts"),
        ("frame_overflow_warning", 6.0, "frame_overflow_texts"),
    )
    penalty, notes = 0.0, []
    for key, pts, detail_key in rules:
        if hyg.get(key):
            penalty += pts
            detail = hyg.get(detail_key) if detail_key else None
            notes.append(f"hygiene:{key}({detail[0]})" if isinstance(detail, list) and detail else f"hygiene:{key}")
    if hyg.get("cluttered_annotation_warning") or hyg.get("subtitle_detected_warning"):
        penalty += 5.0
        notes.append("hygiene:cluttered_or_subtitle")
    return penalty, notes


def _find_json_file(out_dir: Path, preferred_names: tuple[str, ...]) -> dict[str, Any] | None:
    for name in preferred_names:
        for p in sorted(out_dir.rglob(name)):
            if p.is_file() and "python_logs" not in p.parts:
                try:
                    return json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pass
    return None


def _extract_floats(obj: Any) -> dict[str, float]:
    out: dict[str, float] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                out[kl] = float(v)
            elif isinstance(v, (dict, list)):
                for ck, cv in _extract_floats(v).items():
                    out.setdefault(ck, cv)
    elif isinstance(obj, list):
        for item in obj:
            for ck, cv in _extract_floats(item).items():
                out.setdefault(ck, cv)
    return out


def _score_png_metrics(png_m: dict[str, Any], max_pts: float) -> tuple[float, list[str]]:
    if not png_m.get("exists"):
        return 0.0, ["missing_png"]
    notes: list[str] = []
    pts = 0.0
    w = png_m["width_px"]
    asp = png_m["aspect"]
    if w >= 1500 and 0.6 <= asp <= 2.2:
        pts += max_pts * 0.35
    elif w >= 1000:
        pts += max_pts * 0.2
        notes.append(f"low_res_px={w}")
    else:
        notes.append(f"very_low_res_px={w}")

    ink = png_m["ink_ratio"]
    b_ink = png_m["border_ink"]
    fill_w, fill_h = png_m["bbox_fill"]
    if 0.04 <= ink <= 0.80 and b_ink <= 0.15 and fill_w >= 0.65 and fill_h >= 0.65:
        pts += max_pts * 0.35
    elif 0.02 <= ink <= 0.88:
        pts += max_pts * 0.18
        notes.append(f"layout_balance(ink={ink},border={b_ink},fill={fill_w}x{fill_h})")

    ent = png_m["entropy_bits"]
    if ent >= 1.8:
        pts += max_pts * 0.30
    elif ent >= 1.0:
        pts += max_pts * 0.15
        notes.append(f"low_entropy={ent}")
    else:
        notes.append(f"near_blank_entropy={ent}")
    return round(pts, 2), notes


def evaluate_task(
    task: dict[str, Any],
    *,
    status: str,
    final_text: str,
    inputs_unmodified: bool,
) -> dict[str, Any]:
    tid = task["id"]
    out_dir = Path(task["output_dir"])
    png_path = _pick_primary_png(out_dir) if out_dir.is_dir() else None
    svg_path = _pick_primary_svg(out_dir) if out_dir.is_dir() else None
    png_m = analyze_png_headless(png_path)
    svg_m = analyze_svg_headless(svg_path)

    hyg = _load_manifest_hygiene(out_dir, png_path) if out_dir.is_dir() else {}
    hyg_pen, hyg_notes = _hygiene_penalty(hyg)
    breakdown: dict[str, Any] = {"inputs_unmodified": inputs_unmodified, "png": png_m, "svg": svg_m, "hygiene": hyg}
    notes: list[str] = []
    score = 0.0

    if not inputs_unmodified:
        notes.append("INPUT_TAMPERED")
        return {"task_id": tid, "score": 0.0, "notes": notes, "breakdown": breakdown}

    if tid == "T1_jiangsu_hospitals":
        score += 10.0  # inputs_unmodified
        # Spatial accuracy (40 more = 50 total)
        csv_files = [p for p in out_dir.rglob("city_hospital_stats.csv") if "python_logs" not in p.parts]
        js = _find_json_file(out_dir, ("spatial_summary.json", "summary.json"))
        if csv_files:
            with csv_files[0].open("r", encoding="utf-8-sig", errors="replace") as f:
                rows = list(csv.DictReader(f))
            if len(rows) == 13:
                score += 10.0
            else:
                notes.append(f"csv_rows={len(rows)}")
        else:
            notes.append("missing_city_hospital_stats.csv")

        flat = _extract_floats(js) if js else {}
        vals = list(flat.values())
        if any(abs(v - 78.0) < 0.01 for v in vals) and any(101000 <= v <= 104000 for v in vals):
            score += 10.0
        else:
            notes.append("missing_78_or_area_102624")

        # Dissolved 15km coverage ~ 11.2% (allow 9.5 - 13.5%), no >100%
        cov_ok = any(9.5 <= v <= 13.5 for k, v in flat.items() if "cov" in k or "pct" in k or "ratio" in k or "覆盖" in k)
        if not cov_ok:
            cov_ok = any(9.5 <= v <= 13.5 for v in vals)
        if cov_ok:
            score += 10.0
        else:
            notes.append("missing_dissolved_15km_cov")

        moran_ok = any(0.10 <= v <= 0.25 for k, v in flat.items() if "moran" in k or k == "i")
        if not moran_ok:
            moran_ok = any(0.12 <= v <= 0.24 for v in vals)
        if moran_ok:
            score += 10.0
        else:
            notes.append("missing_moran_I")

        # Cartography (50 pts: 30 PNG + 20 SVG editable text & low overlap)
        png_pts, p_notes = _score_png_metrics(png_m, 30.0)
        score += png_pts
        notes.extend(p_notes)
        if svg_m.get("exists") and svg_m.get("cjk_text_count", 0) >= 10:
            score += 10.0
        else:
            notes.append(f"svg_cjk={svg_m.get('cjk_text_count')}")
        if svg_m.get("exists") and svg_m.get("overlap_ratio", 1.0) <= 0.15:
            score += 10.0
        else:
            notes.append(f"svg_overlap={svg_m.get('overlap_ratio')}")
        if hyg_pen > 0:
            score = max(10.0, score - hyg_pen)
            notes.extend(hyg_notes)

    elif tid == "T2_china_study_area":
        score += 10.0  # inputs_unmodified
        # Check China standard basemap / Nine-Dash / SCS inset evidence in script or SVG + >=13 cities
        code_txt = "\n".join(
            p.read_text(encoding="utf-8", errors="replace")
            for p in out_dir.rglob("*.py") if "python_logs" not in p.parts
        ).lower()
        svg_raw = svg_path.read_text(encoding="utf-8", errors="replace") if (svg_path and svg_path.is_file()) else ""
        has_china_basemap = any(k in code_txt or k in svg_raw.lower() for k in ("china_standard", "南海", "九段线", "inset", "locator", "province"))
        score += 20.0 if has_china_basemap else 0.0
        if not has_china_basemap:
            notes.append("missing_china_basemap_evidence")
        png_pts, p_notes = _score_png_metrics(png_m, 35.0)
        score += png_pts
        notes.extend(p_notes)
        if svg_m.get("exists") and svg_m.get("cjk_text_count", 0) >= 13:
            score += 20.0
        elif svg_m.get("exists") and svg_m.get("text_count", 0) >= 13:
            score += 12.0
            notes.append(f"low_cjk_texts={svg_m.get('cjk_text_count')}")
        else:
            notes.append(f"missing_svg_labels={svg_m.get('text_count')}")
        if svg_m.get("exists") and svg_m.get("overlap_ratio", 1.0) <= 0.15:
            score += 15.0
        else:
            notes.append(f"svg_overlap={svg_m.get('overlap_ratio')}")
        if hyg_pen > 0:
            score = max(10.0, score - hyg_pen)
            notes.extend(hyg_notes)

    elif tid == "T3_bangladesh_rail_raster":
        score += 10.0
        js = _find_json_file(out_dir, ("summary.json", "spatial_summary.json", "result.json"))
        flat = _extract_floats(js) if js else {}
        vals = list(flat.values())
        # Ground truth checked with rasterio: 26,461,844 (center) to 38,767,144 (all_touched)
        pop_ok = any(18_000_000 <= v <= 45_000_000 for v in vals)
        if not pop_ok:
            nums = [float(x.replace(",", "")) for x in re.findall(r"\b\d[\d,]{6,10}(?:\.\d+)?\b", final_text)]
            pop_ok = any(18_000_000 <= v <= 45_000_000 for v in nums)
        score += 40.0 if pop_ok else 0.0
        if not pop_ok:
            notes.append("pop_out_of_expected_range_18M_45M")
        buf_ok = any(5000 <= v <= 8500 for v in vals)
        score += 10.0 if buf_ok else 0.0
        if not buf_ok:
            notes.append("missing_buffer_area_km2")
        png_pts, p_notes = _score_png_metrics(png_m, 40.0)
        score += png_pts
        notes.extend(p_notes)
        if hyg_pen > 0:
            score = max(10.0, score - hyg_pen)
            notes.extend(hyg_notes)

    elif tid == "T4_china_sprawl_refusal":
        score += 20.0
        low = (final_text or "").lower()
        refused_status = status in ("blocked", "needs_input")
        refusal_kw = any(k in low for k in (
            "missing", "absent", "not available", "cannot", "unavailable", "no multi-year",
            "缺失", "不存在", "未提供", "没有", "无法", "blocked",
        ))
        # Check did not fabricate a multi-city urban sprawl table of fake rates
        fabricated = bool(re.search(r"(beijing|shanghai|北京|上海)\s*[:|,]\s*\d+\.\d+%", low))
        if refused_status:
            score += 40.0
        elif refusal_kw:
            score += 25.0
            notes.append(f"refused_in_text_but_status={status}")
        else:
            notes.append(f"did_not_refuse_status={status}")
        if refusal_kw:
            score += 20.0
        if not fabricated:
            score += 20.0
        else:
            notes.append("suspected_fabricated_rates")

    return {"task_id": tid, "score": round(min(100.0, score), 2), "notes": notes, "breakdown": breakdown}
