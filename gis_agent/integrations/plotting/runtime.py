import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
import re
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from time import perf_counter

import matplotlib
from matplotlib import colors as mcolors
from matplotlib import font_manager
from matplotlib.axes import Axes
from matplotlib.collections import LineCollection, PatchCollection, PathCollection, PolyCollection
from matplotlib.figure import Figure
from matplotlib.image import AxesImage
from matplotlib.legend import Legend
from matplotlib.lines import Line2D
from matplotlib.text import Text
from matplotlib.transforms import Bbox
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class MapPanel:
    name: str
    axes: Axes
    crs: str


_BUNDLED_FONTS_DIR = Path(__file__).resolve().parent / "fonts"

_DEFAULT_FONT_FILES: dict[str, tuple[str, ...]] = {
    "serif": (
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-Bold.ttf"),
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-It.ttf"),
        "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/timesi.ttf",
        "C:/Windows/Fonts/timesbi.ttf",
        "C:/Windows/Fonts/STSONG.TTF",
        "C:/Windows/Fonts/simsun.ttc",
        "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman Bold Italic.ttf",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Medium.ttf"),
    ),
    "kaiti": (
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-Bold.ttf"),
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-It.ttf"),
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Medium.ttf"),
        "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/timesi.ttf",
        "C:/Windows/Fonts/timesbi.ttf",
        "C:/Windows/Fonts/STKAITI.TTF",
        "C:/Windows/Fonts/simkai.ttf",
        "C:/Windows/Fonts/STSONG.TTF",
        "/System/Library/Fonts/Supplemental/Kaiti.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
    ),
    "fangsong": (
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-Bold.ttf"),
        str(_BUNDLED_FONTS_DIR / "SourceSerif4-It.ttf"),
        "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/timesi.ttf",
        "C:/Windows/Fonts/timesbi.ttf",
        "C:/Windows/Fonts/STFANGSO.TTF",
        "C:/Windows/Fonts/simfang.ttf",
        "/System/Library/Fonts/Supplemental/STFangsong.ttf",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Medium.ttf"),
    ),
    "sans": (
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/segoeuii.ttf",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/ariali.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
        "/System/Library/Fonts/ArialHB.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Regular.ttf"),
        str(_BUNDLED_FONTS_DIR / "LXGWWenKaiLite-Medium.ttf"),
    ),
}


def default_font_paths(font_style: str = "serif") -> list[Path]:
    style = font_style.strip().lower()
    if style not in _DEFAULT_FONT_FILES:
        raise ValueError(f"不支持的 font_style '{font_style}'；可选 'serif'、'kaiti'、'fangsong' 或 'sans'。")
    return [Path(p) for p in _DEFAULT_FONT_FILES[style] if Path(p).is_file()]


def configure_plotting(
    font_files: list[str | Path] | None = None,
    *,
    font_style: str | None = None,
    svg_editable_text: bool = True,
) -> dict[str, Any]:
    matplotlib.use("Agg")
    resolved_style = (font_style or "serif").strip().lower()
    if font_files is not None:
        paths = [Path(path).expanduser().resolve() for path in font_files]
    elif font_style is not None:
        paths = [path.expanduser().resolve() for path in default_font_paths(resolved_style)]
    else:
        configured = os.environ.get("GIS_AGENT_FONT_FILES")
        if configured:
            paths = [Path(item).expanduser().resolve() for item in configured.split(";") if item.strip()]
        else:
            paths = [path.expanduser().resolve() for path in default_font_paths(resolved_style)]
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"配置字体不存在：{path}")
        font_manager.fontManager.addfont(str(path))
    names = list(dict.fromkeys(font_manager.FontProperties(fname=str(path)).get_name() for path in paths))
    matplotlib.rcParams.update({
        "font.family": names or ["DejaVu Sans"],
        "axes.unicode_minus": False,
        "pdf.fonttype": 42,
        "svg.fonttype": "none" if svg_editable_text else "path",
    })
    return {
        "backend": matplotlib.get_backend(),
        "fonts": [str(path) for path in paths],
        "families": names,
        "font_style": resolved_style,
        "svg_editable_text": bool(svg_editable_text),
    }


def _fingerprints(paths: list[Path]) -> list[dict[str, str]]:
    files: set[Path] = set()
    for path in paths:
        path = path.expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"登记文件不存在：{path}。inputs需物理文件或目录，图层名请单独说明，不能使用GDB/layer或QGIS URI。")
        if path.is_dir():
            files.update(item for item in path.rglob("*") if item.is_file())
        else:
            files.add(path)
        if path.suffix.lower() == ".shp":
            files.update(item for item in path.parent.glob(path.stem + ".*") if item.is_file())
    records = []
    for path in sorted(files):
        with path.open("rb") as stream:
            records.append({"path": str(path), "sha256": hashlib.file_digest(stream, "sha256").hexdigest()})
    return records


def _compute_layout_diagnostics(preview_path: Path, threshold: float = 0.22) -> dict[str, Any]:
    """扫描导出预览图四边纯画布留白占比，辅助 1~2 轮精准收敛。"""
    with Image.open(preview_path) as image:
        arr = np.asarray(image.convert("RGB"), dtype=np.int16)
    height, width = arr.shape[:2]
    if height == 0 or width == 0:
        return {
            "margin_whitespace_ratio": {"top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0},
            "excessive_edges": [],
            "excessive_margin_warning": False,
            "threshold": threshold,
        }
    corners = np.vstack([arr[0, 0], arr[0, -1], arr[-1, 0], arr[-1, -1]])
    bg = np.median(corners, axis=0)
    non_bg = np.max(np.abs(arr - bg), axis=2) > 6
    if not np.any(non_bg):
        margins = {"top": 0.5, "bottom": 0.5, "left": 0.5, "right": 0.5}
    else:
        row_has = np.any(non_bg, axis=1)
        col_has = np.any(non_bg, axis=0)
        top_idx = int(np.argmax(row_has))
        bottom_idx = int(height - 1 - np.argmax(row_has[::-1]))
        left_idx = int(np.argmax(col_has))
        right_idx = int(width - 1 - np.argmax(col_has[::-1]))
        margins = {
            "top": round(top_idx / height, 4),
            "bottom": round((height - 1 - bottom_idx) / height, 4),
            "left": round(left_idx / width, 4),
            "right": round((width - 1 - right_idx) / width, 4),
        }
    excessive_edges = [edge for edge, ratio in margins.items() if ratio > threshold]
    return {
        "margin_whitespace_ratio": margins,
        "excessive_edges": excessive_edges,
        "excessive_margin_warning": bool(excessive_edges),
        "threshold": threshold,
    }


def _compute_typography_diagnostics(figure: Figure, height_inches: float) -> dict[str, Any]:
    """统计画面可见文字的字阶分布与可读性（检测过小字号、碎裂字阶与非偶数字号）。"""
    fig_height_pt = max(float(height_inches) * 72.0, 1e-6)
    sizes: set[float] = set()
    for txt in figure.findobj(Text):
        if not txt.get_visible() or not txt.get_text().strip():
            continue
        ax_parent = getattr(txt, "axes", None)
        if ax_parent is not None and not ax_parent.get_visible():
            continue
        size_val = round(float(txt.get_fontsize()), 1)
        if math.isfinite(size_val) and size_val > 0:
            sizes.add(size_val)
    sorted_sizes = sorted(sizes)
    if not sorted_sizes:
        return {
            "font_sizes_pt": [],
            "tier_count": 0,
            "min_font_pt": None,
            "max_font_pt": None,
            "min_font_height_ratio": None,
            "non_even_font_sizes": [],
            "small_text_warning": False,
            "fragmented_font_tiers_warning": False,
            "non_even_font_warning": False,
        }
    min_pt = sorted_sizes[0]
    max_pt = sorted_sizes[-1]
    min_ratio = round(min_pt / fig_height_pt, 4)
    non_even = [s for s in sorted_sizes if abs(s - round(s / 2.0) * 2.0) > 0.25]
    return {
        "font_sizes_pt": sorted_sizes,
        "tier_count": len(sorted_sizes),
        "min_font_pt": min_pt,
        "max_font_pt": max_pt,
        "min_font_height_ratio": min_ratio,
        "non_even_font_sizes": non_even,
        "small_text_warning": bool(min_pt < 9.5 or min_ratio < 0.017),
        "fragmented_font_tiers_warning": bool(len(sorted_sizes) > 5),
        "non_even_font_warning": bool(non_even),
    }


def _collect_inactive_tick_ids(figure: Figure) -> set[int]:
    """收集未被 Matplotlib 实际绘制的坐标轴刻度文本（含 axison=False 与视口外 out-of-range ticks）。"""
    inactive: set[int] = set()
    for ax in figure.axes:
        ax_drawn = bool(ax.get_visible() and getattr(ax, "axison", True))
        for axis, lim in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            vmin, vmax = min(float(lim[0]), float(lim[1])), max(float(lim[0]), float(lim[1]))
            axis_drawn = bool(ax_drawn and axis.get_visible())
            ticks_locs = list(zip(axis.get_major_ticks(), axis.get_majorticklocs())) + list(
                zip(axis.get_minor_ticks(), axis.get_minorticklocs())
            )
            if not axis_drawn:
                inactive.add(id(axis.label))
                inactive.add(id(axis.offsetText))
            for tick, loc in ticks_locs:
                in_view = math.isfinite(float(loc)) and (vmin - 1e-9 <= float(loc) <= vmax + 1e-9)
                if (not axis_drawn) or (not in_view):
                    inactive.add(id(tick.label1))
                    inactive.add(id(tick.label2))
    return inactive


def _compute_cartography_hygiene_diagnostics(
    figure: Figure,
    map_panels: tuple[MapPanel, ...],
) -> dict[str, Any]:
    """检测 AI 制图常见硬伤：堆叠副标题、白底贴片标注框、双刻度重叠与出界裁切文字。"""
    inactive_ids = _collect_inactive_tick_ids(figure)

    # 1. 堆叠副标题检测（figure.texts 顶部成对出现主标题 + 更小/更浅副标题）
    top_texts: list[tuple[float, float, Text]] = []
    inv_fig = figure.transFigure.inverted()
    for txt in figure.texts:
        if not txt.get_visible() or not txt.get_text().strip():
            continue
        try:
            disp_xy = txt.get_transform().transform(txt.get_position())
            fx, fy = inv_fig.transform(disp_xy)
        except Exception:
            continue
        if fy >= 0.78:
            top_texts.append((float(fx), float(fy), txt))

    subtitle_candidates: list[str] = []
    for i in range(len(top_texts)):
        for j in range(i + 1, len(top_texts)):
            fx1, fy1, t1 = top_texts[i]
            fx2, fy2, t2 = top_texts[j]
            if fy1 >= fy2:
                tx_top, ty_top, top_t = fx1, fy1, t1
                tx_low, ty_low, low_t = fx2, fy2, t2
            else:
                tx_top, ty_top, top_t = fx2, fy2, t2
                tx_low, ty_low, low_t = fx1, fy1, t1
            if not (0.008 <= abs(ty_top - ty_low) <= 0.14 and abs(tx_top - tx_low) <= 0.18):
                continue
            fs_top = float(top_t.get_fontsize())
            fs_low = float(low_t.get_fontsize())
            try:
                r1, g1, b1 = mcolors.to_rgba(top_t.get_color())[:3]
                r2, g2, b2 = mcolors.to_rgba(low_t.get_color())[:3]
                lum_top = 0.299 * r1 + 0.587 * g1 + 0.114 * b1
                lum_low = 0.299 * r2 + 0.587 * g2 + 0.114 * b2
            except Exception:
                lum_top, lum_low = 0.0, 0.0
            str_top = top_t.get_text().strip()
            str_low = low_t.get_text().strip()
            if (fs_low < fs_top) or (lum_low > lum_top + 0.10) or (len(str_top) >= 12 and len(str_low) >= 12):
                cand = str_low[:60]
                if cand not in subtitle_candidates:
                    subtitle_candidates.append(cand)
    # 补充检测：ax.title 多行堆叠解释性副标题，或 fig.suptitle 与上方子图标题紧邻堆叠元数据
    for ax in figure.axes:
        if not ax.get_visible() or ax.get_gid() in {"locator_inset", "south_china_sea_inset", "legend", "colorbar", "bivariate_legend", "size_legend"}:
            continue
        t_raw = (ax.get_title() or "").strip()
        if "\n" in t_raw:
            lines = [ln.strip() for ln in t_raw.splitlines() if ln.strip()]
            if len(lines) >= 2 and len(t_raw) >= 32:
                subtitle_candidates.append(lines[-1][:60])
    sup = getattr(figure, "_suptitle", None)
    if sup is not None and sup.get_visible() and sup.get_text().strip():
        sup_txt = sup.get_text().strip()
        if "\n" in sup_txt and len(sup_txt) >= 32:
            lines = [ln.strip() for ln in sup_txt.splitlines() if ln.strip()]
            if len(lines) >= 2:
                subtitle_candidates.append(lines[-1][:60])
    for ax in figure.axes:
        if not ax.get_visible():
            continue
        for t_obj in (ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None)):
            if t_obj is None or not t_obj.get_visible():
                continue
            tt = t_obj.get_text().strip()
            if sup is not None and sup.get_visible() and tt and any(k in tt for k in (" · ", "CGCS2000", "EPSG:", "Gauss", "高斯", "投影")):
                subtitle_candidates.append(tt[:60])
    subtitle_candidates = list(dict.fromkeys(subtitle_candidates))[:5]

    # 2. 实心白底/带框标注检测
    skip_gids = {"legend", "colorbar", "bivariate_legend", "size_legend"}
    boxed_annotations: list[str] = []
    metadata_texts: list[str] = []
    metadata_label = re.compile(r"^\s*(?:数据(?:来源)?|底图(?:来源)?|来源|(?:data\s+)?sources?|data|basemap)\s*[:：]", re.I)
    texts = [*figure.texts, *(text for ax in figure.axes if ax.get_visible() for text in ax.texts)]
    for text in texts:
        label = text.get_text().strip()
        if not text.get_visible() or not label or text.get_alpha() == 0:
            continue
        metadata_texts.extend(line.strip()[:60] for line in label.splitlines() if metadata_label.match(line))
        patch = text.get_bbox_patch()
        if patch is not None and patch.get_visible() and patch.get_facecolor()[3] > 0.15:
            boxed_annotations.append(label[:60])

    # 3. 坐标轴双刻度重叠检测（原始数字/1e6 刻度 与 °E/W/N/S 手写经纬度共存）
    tick_axes = (
        [p.axes for p in map_panels if p.axes.get_visible()]
        if map_panels
        else [ax for ax in figure.axes if ax.get_visible() and ax.get_gid() not in {"locator_inset", *skip_gids}]
    )
    duplicate_tick_axes: list[str] = []
    bare_axis_label_axes: list[str] = []
    scientific_offset_axes: list[str] = []
    duplicate_badges: list[str] = []
    cluttered_annotations: list[str] = []
    bare_coord_label_re = re.compile(r"^(?:easting|northing|x|y|longitude|latitude)\b", re.IGNORECASE)
    badge_re = re.compile(r"^\s*\(?([A-Za-z])\)?\s*$")
    title_badge_re = re.compile(r"^\s*\(?([A-Za-z])\)?(?:[\s.:：)\]]|$)")
    for idx, ax in enumerate(tick_axes):
        if not getattr(ax, "axison", True):
            continue
        x_num = 0
        y_num = 0
        x_any_ticks = 0
        y_any_ticks = 0
        off_x = ""
        off_y = ""
        if ax.xaxis.get_visible():
            try:
                off_x = ax.xaxis.get_major_formatter().get_offset().strip()
            except Exception:
                off_x = ""
            x_visible = [
                lbl.get_text().strip()
                for lbl in ax.get_xticklabels()
                if id(lbl) not in inactive_ids and lbl.get_visible() and lbl.get_text().strip()
            ]
            x_any_ticks = len(x_visible)
            x_num = sum(1 for txt in x_visible if re.fullmatch(r"-?\d+(?:\.\d+)?", txt))
        if ax.yaxis.get_visible():
            try:
                off_y = ax.yaxis.get_major_formatter().get_offset().strip()
            except Exception:
                off_y = ""
            y_visible = [
                lbl.get_text().strip()
                for lbl in ax.get_yticklabels()
                if id(lbl) not in inactive_ids and lbl.get_visible() and lbl.get_text().strip()
            ]
            y_any_ticks = len(y_visible)
            y_num = sum(1 for txt in y_visible if re.fullmatch(r"-?\d+(?:\.\d+)?", txt))
        ax_gid = str(ax.get_gid() or f"axes_{idx}")
        if (off_x and x_any_ticks > 0 and ax.xaxis.offsetText.get_visible()) or (off_y and y_any_ticks > 0 and ax.yaxis.offsetText.get_visible()):
            scientific_offset_axes.append(f"{ax_gid}: {off_x or off_y}")
        has_numeric = bool(off_x or off_y or x_num >= 2 or y_num >= 2)
        has_deg = any(
            t.get_visible() and re.search(r"°\s*[EWNS]", t.get_text())
            for t in ax.texts
        )
        if has_numeric and has_deg:
            duplicate_tick_axes.append(ax_gid)
        xlabel = ax.get_xlabel().strip() if ax.xaxis.get_visible() else ""
        ylabel = ax.get_ylabel().strip() if ax.yaxis.get_visible() else ""
        if not has_deg and (
            (xlabel and bare_coord_label_re.match(xlabel) and x_any_ticks == 0)
            or (ylabel and bare_coord_label_re.match(ylabel) and y_any_ticks == 0)
        ):
            bare_axis_label_axes.append(ax_gid)

    # 3b. 重复面板角标检测 & 杂乱长段说明框（防御性卡片）检测
    for idx, ax in enumerate(figure.axes):
        if not ax.get_visible():
            continue
        ax_gid = str(ax.get_gid() or f"axes_{idx}")
        badges = [
            (m.group(1).lower(), t.get_text().strip())
            for t in ax.texts
            if t.get_visible() and t.get_gid() == "panel_badge" and (m := badge_re.match(t.get_text().strip()))
        ]
        if badges:
            for t_obj in (ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None)):
                if t_obj is not None and t_obj.get_visible():
                    if tm := title_badge_re.match(t_obj.get_text().strip()):
                        for b_char, b_raw in badges:
                            if tm.group(1).lower() == b_char:
                                duplicate_badges.append(f"{ax_gid}: badge '{b_raw}' duplicated in title")
        if ax.get_gid() not in skip_gids:
            for t in ax.texts:
                if not t.get_visible() or t.get_gid() in {"panel_badge", "graticule_labels", "graticule_ticks", "approval_note", *skip_gids}:
                    continue
                txt_val = t.get_text().strip()
                non_empty_lines = [ln for ln in txt_val.splitlines() if ln.strip()]
                if len(non_empty_lines) >= 4 or len(txt_val) >= 120:
                    cluttered_annotations.append(non_empty_lines[0][:50])
    for t in figure.texts:
        if not t.get_visible() or t is getattr(figure, "_suptitle", None):
            continue
        txt_val = t.get_text().strip()
        non_empty_lines = [ln for ln in txt_val.splitlines() if ln.strip()]
        if len(non_empty_lines) >= 4 or len(txt_val) >= 120:
            cluttered_annotations.append(non_empty_lines[0][:50])

    # 4. 画布边界出界文字/图例裁切检测 与 主图内边框溢界检测 + 文本像素碰撞检测
    clipped_texts: list[str] = []
    frame_overflow_texts: list[str] = []
    text_overlap_pairs: list[tuple[float, str]] = []
    legend_overlaps: list[str] = []
    try:
        renderer = figure.canvas.get_renderer()
        fig_bbox = figure.bbox
        tol = 3.0
        legend_text_owner: dict[int, int] = {}
        for leg in figure.findobj(Legend):
            for t in leg.findobj(Text):
                legend_text_owner[id(t)] = id(leg)

        def _is_clipped(bb) -> bool:
            if bb is None or bb.width <= 0 or bb.height <= 0:
                return False
            return bool(
                bb.x0 < fig_bbox.x0 - tol
                or bb.x1 > fig_bbox.x1 + tol
                or bb.y0 < fig_bbox.y0 - tol
                or bb.y1 > fig_bbox.y1 + tol
            )

        for leg in figure.findobj(Legend):
            if not leg.get_visible():
                continue
            ax_parent = getattr(leg, "axes", None)
            if ax_parent is not None and not ax_parent.get_visible():
                continue
            try:
                if _is_clipped(leg.get_window_extent(renderer)):
                    title_txt = leg.get_title().get_text().strip() if leg.get_title() else ""
                    clipped_texts.append((title_txt or "legend")[:60])
            except Exception:
                pass

        active_text_boxes: list[tuple[Any, str, int | None, Any, str | None]] = []
        for txt in figure.findobj(Text):
            if id(txt) in inactive_ids:
                continue
            content = txt.get_text().strip()
            if not txt.get_visible() or not content:
                continue
            ax_parent = getattr(txt, "axes", None)
            if ax_parent is not None:
                if not ax_parent.get_visible():
                    continue
                if not getattr(ax_parent, "axison", True) and txt not in ax_parent.texts and txt is not ax_parent.title:
                    continue
            try:
                bb = txt.get_window_extent(renderer)
            except Exception:
                continue
            if bb is not None and bb.width > 0 and bb.height > 0:
                if len(clipped_texts) < 10 and _is_clipped(bb):
                    clipped_texts.append(content[:60])
                if txt.get_gid() != "graticule_ticks":
                    pad = 1.5 if (bb.width > 4.0 and bb.height > 4.0) else 0.0
                    shrunk = Bbox.from_extents(bb.x0 + pad, bb.y0 + pad, bb.x1 - pad, bb.y1 - pad)
                    active_text_boxes.append((shrunk, content, legend_text_owner.get(id(txt)), ax_parent, txt.get_gid()))

        # 文本-文本像素包围盒碰撞（跳过同 Legend 内部标签及同色标/比例尺内部文本）
        for i in range(len(active_text_boxes)):
            ba, ca, la, axa, ga = active_text_boxes[i]
            for j in range(i + 1, len(active_text_boxes)):
                bb, cb, lb, axb, gb = active_text_boxes[j]
                if la is not None and la == lb:
                    continue
                if axa is axb and axa is not None:
                    ax_gid = axa.get_gid()
                    if ax_gid in {"colorbar", "bivariate_legend", "size_legend"}:
                        continue
                    if ga == gb and ga in {"scalebar", "colorbar", "bivariate_legend", "size_legend", "graticule_labels"}:
                        continue
                if not ba.overlaps(bb):
                    continue
                inter = Bbox.intersection(ba, bb)
                if inter is None or inter.width <= 2.5 or inter.height <= 2.5:
                    continue
                min_area = max(min(ba.width * ba.height, bb.width * bb.height), 1.0)
                ratio = (inter.width * inter.height) / min_area
                if ratio > 0.10:
                    text_overlap_pairs.append((ratio, f"{ca.splitlines()[0][:24]} <-> {cb.splitlines()[0][:24]}"))

        # 5. 地图主框溢界检测（检测内部指北针/比例尺/标注是否撞穿或超出主图边框）
        for panel in map_panels:
            ax = panel.axes
            if not ax.get_visible():
                continue
            try:
                ax_bbox = ax.get_window_extent(renderer)
            except Exception:
                continue
            exterior_ids: set[int] = {
                id(ax.title),
                id(getattr(ax, "_left_title", None)),
                id(getattr(ax, "_right_title", None)),
                id(ax.xaxis.label),
                id(ax.yaxis.label),
                id(ax.xaxis.offsetText),
                id(ax.yaxis.offsetText),
            }
            for axis in (ax.xaxis, ax.yaxis):
                for tick in (*axis.get_major_ticks(), *axis.get_minor_ticks()):
                    exterior_ids.add(id(tick.label1))
                    exterior_ids.add(id(tick.label2))
            for leg in ax.findobj(Legend):
                if getattr(leg, "axes", None) is not ax or not leg.get_visible():
                    continue
                try:
                    lbb = leg.get_window_extent(renderer)
                    lcx, lcy = 0.5 * (lbb.x0 + lbb.x1), 0.5 * (lbb.y0 + lbb.y1)
                    if not ax_bbox.contains(lcx, lcy):
                        for t in leg.findobj(Text):
                            exterior_ids.add(id(t))
                except Exception:
                    pass

            for txt in ax.findobj(Text):
                if getattr(txt, "axes", None) is not ax:
                    continue
                if id(txt) in inactive_ids or id(txt) in exterior_ids:
                    continue
                content = txt.get_text().strip()
                if not txt.get_visible() or not content:
                    continue
                if txt.get_gid() in {"graticule_labels", "graticule_ticks"}:
                    continue
                try:
                    bb = txt.get_window_extent(renderer)
                except Exception:
                    continue
                if bb.width <= 0 or bb.height <= 0:
                    continue
                if content == "0°" or re.search(r"°\s*[EWNS]$", content):
                    tcx, tcy = 0.5 * (bb.x0 + bb.x1), 0.5 * (bb.y0 + bb.y1)
                    if not ax_bbox.contains(tcx, tcy):
                        continue
                if (
                    bb.x0 < ax_bbox.x0 + 1.0
                    or bb.x1 > ax_bbox.x1 - 1.0
                    or bb.y0 < ax_bbox.y0 + 1.0
                    or bb.y1 > ax_bbox.y1 - 1.0
                ):
                    frame_overflow_texts.append(content[:60])
    except Exception:
        pass

    # 6. 中国全图标准底图合规检测（覆盖中国全境的主图缺少 south_china_sea_inset 时告警，排除全球/超大洲底图）
    china_missing_inset_axes: list[str] = []
    if map_panels:
        has_scs_inset = any(
            ax.get_visible() and ax.get_gid() == "south_china_sea_inset"
            for ax in figure.axes
        )
        if not has_scs_inset:
            try:
                from pyproj import CRS, Transformer

                for panel in map_panels:
                    ax = panel.axes
                    if not ax.get_visible():
                        continue
                    x0, x1 = sorted(map(float, ax.get_xlim()))
                    y0, y1 = sorted(map(float, ax.get_ylim()))
                    xs = [x0, 0.5 * (x0 + x1), x1, x0, x1, x0, 0.5 * (x0 + x1), x1]
                    ys = [y0, y0, y0, 0.5 * (y0 + y1), 0.5 * (y0 + y1), y1, y1, y1]
                    src_crs = CRS.from_user_input(panel.crs)
                    if src_crs.to_epsg() in (4326, 4490):
                        lons, lats = xs, ys
                    else:
                        tf = Transformer.from_crs(src_crs, "EPSG:4326", always_xy=True)
                        lons, lats = tf.transform(xs, ys)
                    finite_lons = [v for v in lons if math.isfinite(v)]
                    finite_lats = [v for v in lats if math.isfinite(v)]
                    if finite_lons and finite_lats:
                        lon_min, lon_max = min(finite_lons), max(finite_lons)
                        lat_min, lat_max = min(finite_lats), max(finite_lats)
                        if (
                            lon_min <= 78.0 and lon_max >= 130.0
                            and lat_min <= 22.0 and lat_max >= 48.0
                            and (lon_max - lon_min) <= 95.0 and (lat_max - lat_min) <= 65.0
                        ):
                            china_missing_inset_axes.append(panel.name)
            except Exception:
                pass

    # 7. 装饰物 & 图例压盖底图 / 互相撞车检测（scalebar / north_arrow / approval_note / legend）
    chrome_overlaps: list[str] = []
    chrome_zone_issues: list[str] = []
    unhaloed_labels: list[str] = []
    if map_panels:
        try:
            from gis_agent.integrations.plotting.primitives import compute_ax_ink_mask

            ignore_chrome = {"scalebar", "north_arrow", "approval_note", "graticule_labels", "graticule_ticks"}
            ignore_with_legend = ignore_chrome | {"legend", "colorbar", "bivariate_legend", "size_legend", "panel_badge"}
            for panel in map_panels:
                ax = panel.axes
                if not ax.get_visible():
                    continue
                base_mask = compute_ax_ink_mask(ax, ignore_gids=ignore_chrome)
                mh, mw = base_mask.shape
                if mh <= 1 or mw <= 1:
                    continue
                renderer = figure.canvas.get_renderer()
                H_fig = int(np.asarray(figure.canvas.buffer_rgba()).shape[0])
                ax_bb = ax.get_window_extent(renderer)
                ax_c0 = int(round(ax_bb.x0)) + 3
                ax_r0 = H_fig - int(round(ax_bb.y1)) + 3

                def _union_gid_bbox(gid_name: str):
                    bbs = []
                    for obj in ax.get_children():
                        if getattr(obj, "get_gid", lambda: None)() == gid_name and obj.get_visible():
                            try:
                                obb = obj.get_window_extent(renderer)
                                if obb is not None and obb.width > 0 and obb.height > 0:
                                    bbs.append(obb)
                            except Exception:
                                pass
                    return Bbox.union(bbs) if bbs else None

                def _mask_overlap(bb_obj, mask_arr=base_mask) -> float:
                    ic0 = int(np.clip(math.floor(bb_obj.x0) - ax_c0, 0, mw))
                    ic1 = int(np.clip(math.ceil(bb_obj.x1) - ax_c0, 0, mw))
                    ir0 = int(np.clip((H_fig - math.ceil(bb_obj.y1)) - ax_r0, 0, mh))
                    ir1 = int(np.clip((H_fig - math.floor(bb_obj.y0)) - ax_r0, 0, mh))
                    if ir1 <= ir0 or ic1 <= ic0:
                        return 0.0
                    return float(np.mean(mask_arr[ir0:ir1, ic0:ic1]))

                # 装饰物检测排除 zorder <= 1.5 的淡灰邻区背景底图，避免比例尺落在墨西哥/邻省灰底上误报
                fg_toggled = [
                    ch for ch in ax.get_children()
                    if ch.get_visible() and getattr(ch, "get_zorder", lambda: 0)() <= 1.5
                    and getattr(ch, "get_gid", lambda: None)() not in ignore_chrome
                ]
                for ch in fg_toggled:
                    ch.set_visible(False)
                try:
                    fg_mask = compute_ax_ink_mask(ax, ignore_gids=ignore_chrome) if fg_toggled else base_mask
                finally:
                    for ch in fg_toggled:
                        ch.set_visible(True)
                if fg_mask.shape != base_mask.shape:
                    fg_mask = base_mask
                sb_bb = _union_gid_bbox("scalebar")
                na_bb = _union_gid_bbox("north_arrow")
                note_bb = _union_gid_bbox("approval_note")
                badge_bb = _union_gid_bbox("panel_badge")
                if sb_bb is not None:
                    sb_ratio = _mask_overlap(sb_bb, fg_mask)
                    if sb_ratio > 0.06:
                        chrome_overlaps.append(f"{panel.name}: scalebar overlaps map content ({sb_ratio:.0%})")
                if na_bb is not None:
                    na_ratio = _mask_overlap(na_bb, fg_mask)
                    if na_ratio > 0.12:
                        chrome_overlaps.append(f"{panel.name}: north_arrow overlaps map content ({na_ratio:.0%})")
                if sb_bb is not None:
                    for other_name, other_bb in (("north_arrow", na_bb), ("approval_note", note_bb)):
                        if other_bb is None or not sb_bb.overlaps(other_bb):
                            continue
                        inter = Bbox.intersection(sb_bb, other_bb)
                        if inter is None:
                            continue
                        min_area = max(min(sb_bb.width * sb_bb.height, other_bb.width * other_bb.height), 1.0)
                        if (inter.width * inter.height) / min_area > 0.05:
                            chrome_overlaps.append(f"{panel.name}: scalebar overlaps {other_name}")

                inner_legends = []
                for leg in ax.findobj(Legend):
                    if getattr(leg, "axes", None) is not ax or not leg.get_visible():
                        continue
                    try:
                        lbb = leg.get_window_extent(renderer)
                    except Exception:
                        continue
                    if lbb is None or lbb.width <= 0 or lbb.height <= 0:
                        continue
                    lcx, lcy = 0.5 * (lbb.x0 + lbb.x1), 0.5 * (lbb.y0 + lbb.y1)
                    if not ax_bb.contains(lcx, lcy):
                        continue
                    if badge_bb is not None and lbb.overlaps(badge_bb):
                        inter = Bbox.intersection(lbb, badge_bb)
                        if inter is not None:
                            ba = max(min(lbb.width * lbb.height, badge_bb.width * badge_bb.height), 1.0)
                            if (inter.width * inter.height) / ba > 0.02:
                                legend_overlaps.append(f"{panel.name}: legend overlaps panel_badge")
                    inner_legends.append((leg, lbb))
                if inner_legends:
                    for lg, _ in inner_legends:
                        lg.set_visible(False)
                    try:
                        data_only_mask = compute_ax_ink_mask(ax, ignore_gids=ignore_with_legend)
                    finally:
                        for lg, _ in inner_legends:
                            lg.set_visible(True)
                    if data_only_mask.shape == base_mask.shape:
                        for _, lbb in inner_legends:
                            cov = _mask_overlap(lbb, data_only_mask)
                            padded_lbb = Bbox.from_extents(lbb.x0 - 5.0, lbb.y0 - 5.0, lbb.x1 + 5.0, lbb.y1 + 5.0)
                            cov_pad = _mask_overlap(padded_lbb, data_only_mask)
                            if cov > 0.16 or (cov > 0.05 and cov_pad > 0.22):
                                legend_overlaps.append(f"{panel.name}: legend covers or crowds map features ({cov:.0%})")
                    # 关键边界线（zorder >= 6.5，如省界红线）即使面积占比小也不允许被图例压过
                    hi_artists = [
                        ch for ch in ax.get_children()
                        if ch.get_visible() and getattr(ch, "get_zorder", lambda: 0)() >= 6.5
                        and getattr(ch, "get_gid", lambda: None)() not in ignore_with_legend
                        and not isinstance(ch, (Legend, Text))
                    ]
                    if hi_artists:
                        toggled = [ch for ch in ax.get_children() if ch.get_visible() and ch not in hi_artists and getattr(ch, "get_gid", lambda: None)() not in ignore_with_legend and not isinstance(ch, Legend)]
                        for ch in toggled:
                            ch.set_visible(False)
                        for lg, _ in inner_legends:
                            lg.set_visible(False)
                        try:
                            hi_mask = compute_ax_ink_mask(ax, ignore_gids=ignore_with_legend)
                        finally:
                            for ch in toggled:
                                ch.set_visible(True)
                            for lg, _ in inner_legends:
                                lg.set_visible(True)
                        if hi_mask.shape == base_mask.shape:
                            for _, lbb in inner_legends:
                                if _mask_overlap(lbb, hi_mask) > 0.015:
                                    legend_overlaps.append(f"{panel.name}: legend crosses key boundary line")

                # 图例整框 vs 地图内部文字碰撞（包含 fig.legends 与 ax.legend）
                all_fig_legends = [
                    lg for lg in [*ax.findobj(Legend), *getattr(figure, "legends", [])]
                    if lg.get_visible()
                ]
                for lg in all_fig_legends:
                    try:
                        lbb = lg.get_window_extent(renderer)
                    except Exception:
                        continue
                    if lbb is None or lbb.width <= 0 or lbb.height <= 0 or not lbb.overlaps(ax_bb):
                        continue
                    for txt in ax.texts:
                        if not txt.get_visible() or id(txt) in inactive_ids or id(txt) in legend_text_owner:
                            continue
                        if txt.get_gid() in {"graticule_labels", "graticule_ticks"}:
                            continue
                        tstr = txt.get_text().strip()
                        if not tstr:
                            continue
                        try:
                            tbb = txt.get_window_extent(renderer)
                        except Exception:
                            continue
                        if tbb is None or not lbb.overlaps(tbb):
                            continue
                        inter = Bbox.intersection(lbb, tbb)
                        if inter is not None and inter.width > 2.5 and inter.height > 2.5:
                            tarea = max(tbb.width * tbb.height, 1.0)
                            if (inter.width * inter.height) / tarea > 0.08:
                                legend_overlaps.append(f"{panel.name}: legend hides label '{tstr.splitlines()[0][:20]}'")

                # 装饰物物理半区核验（指北针应在上半区，比例尺应在下半区）
                if na_bb is not None:
                    na_ry = (0.5 * (na_bb.y0 + na_bb.y1) - ax_bb.y0) / max(ax_bb.height, 1.0)
                    if na_ry < 0.45:
                        chrome_zone_issues.append(f"{panel.name}: north_arrow in lower half (rel_y={na_ry:.2f}); move to upper zone")
                if sb_bb is not None:
                    sb_ry = (0.5 * (sb_bb.y0 + sb_bb.y1) - ax_bb.y0) / max(ax_bb.height, 1.0)
                    if sb_ry > 0.55:
                        chrome_zone_issues.append(f"{panel.name}: scalebar in upper half (rel_y={sb_ry:.2f}); move to lower zone")

                # 地图内部单行标签缺失白色光晕检测（仅在标签实际压过边界线或高优先级要素时告警，避免淡底色误报）
                if ax.get_gid() not in {"locator_inset", "south_china_sea_inset"}:
                    hi_edge_artists = [
                        ch for ch in ax.get_children()
                        if ch.get_visible() and getattr(ch, "get_zorder", lambda: 0)() >= 6.5
                        and getattr(ch, "get_gid", lambda: None)() not in ignore_with_legend
                        and not isinstance(ch, (Legend, Text))
                    ]
                    if hi_edge_artists:
                        for txt in ax.texts:
                            if not txt.get_visible() or id(txt) in inactive_ids or id(txt) in legend_text_owner:
                                continue
                            if txt.get_gid() in {"panel_badge", "graticule_labels", "graticule_ticks", "scalebar", "north_arrow", "approval_note"}:
                                continue
                            tstr = txt.get_text().strip()
                            if not tstr or "\n" in tstr or txt.get_path_effects():
                                continue
                            try:
                                tbb = txt.get_window_extent(renderer)
                            except Exception:
                                continue
                            if tbb is not None and ax_bb.contains(0.5 * (tbb.x0 + tbb.x1), 0.5 * (tbb.y0 + tbb.y1)):
                                unhaloed_labels.append(tstr[:24])
        except Exception:
            pass

    # 7c. 同画布重复图例检测 & 面板/侧栏对齐、框线一致性检测
    duplicate_legends: list[str] = []
    alignment_issues: list[str] = []
    try:
        vis_legends: list[tuple[str, set[str]]] = []
        stop_words = {"the", "and", "with", "within", "total", "area", "per", "line"}
        for idx_lg, lg in enumerate([*figure.findobj(Legend), *getattr(figure, "legends", [])]):
            if not lg.get_visible():
                continue
            tokens: set[str] = set()
            for t in lg.get_texts():
                clean_t = re.sub(r"\([^)]*\)", "", t.get_text().lower()).strip()
                for tok in re.findall(r"[a-z]{3,}|[\u4e00-\u9fff]{2,}", clean_t):
                    if tok not in stop_words:
                        tokens.add(tok)
            if tokens:
                vis_legends.append((f"legend_{idx_lg}", tokens))
        for i in range(len(vis_legends)):
            for j in range(i + 1, len(vis_legends)):
                shared = sorted(vis_legends[i][1] & vis_legends[j][1])
                if len(shared) >= 2 or (shared and (vis_legends[i][1] <= vis_legends[j][1] or vis_legends[j][1] <= vis_legends[i][1])):
                    duplicate_legends.append(f"duplicate legends share entries: {shared[:4]}")

        # 框线语言一致性 & 侧栏左对齐检测
        rect_panels = [
            p.axes for p in map_panels
            if p.axes.get_visible() and p.axes.get_gid() != "south_china_sea_inset"
            and type(getattr(p.axes, "patch", None)).__name__ != "Circle"
        ]
        if len(rect_panels) >= 2:
            framed = [
                bool(getattr(ax, "axison", True) and any(sp.get_visible() for sp in ax.spines.values()))
                for ax in rect_panels
            ]
            if any(framed) and not all(framed):
                alignment_issues.append("inconsistent outer frame spines across map panels")
            pos_list = [ax.get_position() for ax in rect_panels]
            for i in range(len(pos_list)):
                for j in range(i + 1, len(pos_list)):
                    pa, pb = pos_list[i], pos_list[j]
                    if abs(pa.y0 - pb.y0) < 0.03 and 0.006 < abs(pa.y1 - pb.y1) < 0.05:
                        alignment_issues.append("sibling row panels misaligned at top edge")
                    if abs(pa.x0 - pb.x0) < 0.03 and 0.006 < abs(pa.width - pb.width) < 0.05:
                        alignment_issues.append("sibling column panels misaligned in width")
    except Exception:
        pass

    # 7b. 图例点符号与图内实际图层符号一致性检测（防止图内三角 ^ 与图例圆点 o 脱节）
    legend_symbol_mismatches: list[str] = []
    if map_panels:
        def _marker_family_from_str(m: Any) -> str | None:
            if m in {"o", "."}:
                return "circle"
            if m in {"^", "v", "<", ">"}:
                return "triangle"
            if m in {"s", "D", "d", "p", "h", "H"}:
                return "square_poly"
            if m in {"*", "P", "X", "+", "x"}:
                return "star_cross"
            return None

        def _marker_family_from_path(p0: Any) -> str | None:
            verts = getattr(p0, "vertices", None)
            if verts is None or len(verts) == 0:
                return None
            codes = getattr(p0, "codes", None)
            if codes is not None and any(int(c) in (3, 4) for c in codes):
                return "circle"
            n = len(verts)
            if n in (3, 4):
                return "triangle"
            if n == 5:
                return "square_poly"
            if n >= 9:
                return "star_cross"
            return None

        plotted_families: set[str] = set()
        ignore_sym_gids = {"scalebar", "north_arrow", "approval_note", "graticule_labels", "graticule_ticks", "panel_badge", "legend"}
        for panel in map_panels:
            pax = panel.axes
            if not pax.get_visible():
                continue
            for col in pax.collections:
                if not col.get_visible() or col.get_gid() in ignore_sym_gids:
                    continue
                if isinstance(col, PathCollection) and len(col.get_sizes()) > 0 and len(col.get_paths()) == 1:
                    if fam := _marker_family_from_path(col.get_paths()[0]):
                        plotted_families.add(fam)
            for ln in pax.lines:
                if not ln.get_visible() or ln.get_gid() in ignore_sym_gids:
                    continue
                if fam := _marker_family_from_str(ln.get_marker()):
                    plotted_families.add(fam)

        if plotted_families:
            for ax in figure.axes:
                if not ax.get_visible():
                    continue
                for leg in ax.findobj(Legend):
                    if not leg.get_visible():
                        continue
                    handles = getattr(leg, "legend_handles", None) or getattr(leg, "legendHandles", [])
                    texts = leg.get_texts()
                    for idx_h, h in enumerate(handles):
                        fam = None
                        if isinstance(h, Line2D) and str(h.get_linestyle()) in {"None", "", "none"}:
                            fam = _marker_family_from_str(h.get_marker())
                        elif isinstance(h, PathCollection) and len(h.get_paths()) == 1:
                            fam = _marker_family_from_path(h.get_paths()[0])
                        if fam and fam not in plotted_families:
                            lbl = texts[idx_h].get_text().strip() if idx_h < len(texts) else f"handle_{idx_h}"
                            legend_symbol_mismatches.append(
                                f"{lbl[:24]}: legend '{fam}' != map {sorted(plotted_families)}"
                            )

    # 8. 跨区块紧贴/拥挤检测（基于 tightbbox 实测 pt 间隙，覆盖刻度文字、色带标题与 suptitle）
    crowded_components: list[str] = []
    try:
        renderer = figure.canvas.get_renderer()
        dpi = max(float(figure.dpi or 100.0), 1.0)
        vis_axes = [ax for ax in figure.axes if ax.get_visible()]
        win_bbs = {}
        for ax in vis_axes:
            try:
                win_bbs[id(ax)] = ax.get_window_extent(renderer)
            except Exception:
                pass
        comp_boxes: list[tuple[str, Any]] = []
        for idx, ax in enumerate(vis_axes):
            wb = win_bbs.get(id(ax))
            if wb is None:
                continue
            # 跳过完全嵌套在另一 axes 内部的子框（如 south_china_sea_inset / locator_inset）
            is_nested = any(
                other is not ax and id(other) in win_bbs
                and win_bbs[id(other)].contains(wb.x0 + 1.0, wb.y0 + 1.0)
                and win_bbs[id(other)].contains(wb.x1 - 1.0, wb.y1 - 1.0)
                for other in vis_axes
            )
            if is_nested:
                continue
            try:
                tb = ax.get_tightbbox(renderer)
            except Exception:
                tb = wb
            if tb is not None and tb.width > 0 and tb.height > 0:
                comp_boxes.append((str(ax.get_gid() or f"axes_{idx}"), tb))
        inv_fig = figure.transFigure.inverted()
        for t_idx, txt in enumerate(figure.texts):
            if not txt.get_visible() or not txt.get_text().strip():
                continue
            try:
                _, fy = inv_fig.transform(txt.get_transform().transform(txt.get_position()))
                if fy >= 0.80:
                    tbb = txt.get_window_extent(renderer)
                    if tbb is not None and tbb.width > 0 and tbb.height > 0:
                        comp_boxes.append((f"fig_text_{t_idx}", tbb))
            except Exception:
                pass
        for i in range(len(comp_boxes)):
            na, ba = comp_boxes[i]
            for j in range(i + 1, len(comp_boxes)):
                nb, bb = comp_boxes[j]
                dx = max(0.0, float(bb.x0) - float(ba.x1), float(ba.x0) - float(bb.x1))
                dy = max(0.0, float(bb.y0) - float(ba.y1), float(ba.y0) - float(bb.y1))
                gap_pt = math.hypot(dx, dy) * 72.0 / dpi
                if gap_pt < 6.0:
                    crowded_components.append(f"{na} <-> {nb} ({gap_pt:.1f}pt)")
    except Exception:
        pass

    clipped_texts = list(dict.fromkeys(clipped_texts))[:10]
    frame_overflow_texts = list(dict.fromkeys(frame_overflow_texts))[:10]
    chrome_overlaps = list(dict.fromkeys(chrome_overlaps))[:5]
    crowded_components = list(dict.fromkeys(crowded_components))[:5]
    text_overlaps = list(dict.fromkeys(pair for _, pair in sorted(text_overlap_pairs, key=lambda x: -x[0])))[:8]
    legend_overlaps = list(dict.fromkeys(legend_overlaps))[:5]
    scientific_offset_axes = list(dict.fromkeys(scientific_offset_axes))[:5]
    duplicate_badges = list(dict.fromkeys(duplicate_badges))[:5]
    cluttered_annotations = list(dict.fromkeys(cluttered_annotations))[:5]
    legend_symbol_mismatches = list(dict.fromkeys(legend_symbol_mismatches))[:5]
    chrome_zone_issues = list(dict.fromkeys(chrome_zone_issues))[:5]
    unhaloed_labels = list(dict.fromkeys(unhaloed_labels))[:8]
    duplicate_legends = list(dict.fromkeys(duplicate_legends))[:4]
    alignment_issues = list(dict.fromkeys(alignment_issues))[:5]
    return {
        "subtitle_detected_warning": bool(subtitle_candidates),
        "subtitle_candidates": subtitle_candidates[:5],
        "callout_box_warning": bool(boxed_annotations),
        "boxed_annotations": boxed_annotations[:10],
        "metadata_text_warning": bool(metadata_texts),
        "metadata_texts": metadata_texts[:10],
        "duplicate_axis_ticks_warning": bool(duplicate_tick_axes),
        "duplicate_tick_axes": duplicate_tick_axes[:5],
        "bare_axis_label_warning": bool(bare_axis_label_axes),
        "bare_axis_label_axes": bare_axis_label_axes[:5],
        "china_standard_map_warning": bool(china_missing_inset_axes),
        "china_standard_map_axes": china_missing_inset_axes[:5],
        "chrome_overlap_warning": bool(chrome_overlaps),
        "chrome_overlaps": chrome_overlaps,
        "component_crowding_warning": bool(crowded_components),
        "crowded_components": crowded_components,
        "clipped_text_warning": bool(clipped_texts),
        "clipped_texts": clipped_texts,
        "frame_overflow_warning": bool(frame_overflow_texts),
        "frame_overflow_texts": frame_overflow_texts,
        "text_overlap_warning": bool(text_overlaps),
        "text_overlaps": text_overlaps,
        "legend_overlap_warning": bool(legend_overlaps),
        "legend_overlaps": legend_overlaps,
        "scientific_offset_warning": bool(scientific_offset_axes),
        "scientific_offset_axes": scientific_offset_axes,
        "duplicate_panel_badge_warning": bool(duplicate_badges),
        "duplicate_badges": duplicate_badges,
        "cluttered_annotation_warning": bool(cluttered_annotations),
        "cluttered_annotations": cluttered_annotations,
        "legend_symbol_mismatch_warning": bool(legend_symbol_mismatches),
        "legend_symbol_mismatches": legend_symbol_mismatches,
        "chrome_zone_warning": bool(chrome_zone_issues),
        "chrome_zone_issues": chrome_zone_issues,
        "missing_halo_warning": bool(unhaloed_labels),
        "unhaloed_labels": unhaloed_labels,
        "duplicate_legend_warning": bool(duplicate_legends),
        "duplicate_legends": duplicate_legends,
        "panel_alignment_warning": bool(alignment_issues),
        "alignment_issues": alignment_issues,
    }


def _build_layout_fix_hints(layout_diag: dict[str, Any]) -> list[str]:
    """为命中的制图卫生或排版告警生成单条可执行的代码级修复提示。"""
    hyg = layout_diag.get("hygiene") or {}
    typo = layout_diag.get("typography") or {}
    rules: tuple[tuple[bool, str], ...] = (
        (
            bool(hyg.get("text_overlap_warning")),
            "Separate colliding text labels listed in hygiene.text_overlaps using adjust_text / add_leader_callouts, nudged offsets, or moving stat notes outside the map frame.",
        ),
        (
            bool(hyg.get("legend_overlap_warning")),
            "Move the legend outside the map data area (into an outer sidebar/bottom axis or genuinely empty margin) and clear panel_badge at upper left.",
        ),
        (
            bool(hyg.get("duplicate_legend_warning")),
            "Remove duplicate legend boxes (keep one unified legend cleanly outside or in an empty sea margin).",
        ),
        (
            bool(hyg.get("chrome_zone_warning")),
            "Keep north arrow in upper half and scalebar in lower half (let finalize_map_panel(..., loc='auto', north_loc='auto') choose safe zones).",
        ),
        (
            bool(hyg.get("missing_halo_warning")),
            "Add white halo path_effects=[withStroke(linewidth=2.4, foreground='#ffffff')] to map labels listed in hygiene.unhaloed_labels.",
        ),
        (
            bool(hyg.get("panel_alignment_warning")),
            "Keep outer panel spines consistent across map panels (use set_xticks/yticks([]) instead of set_axis_off(), and adjustable='datalim').",
        ),
        (
            bool(hyg.get("legend_symbol_mismatch_warning")),
            "Ensure legend handles match plotted layer markers/colors by passing label=... to plot() or sharing one STYLE dict instead of mismatched Line2D proxies.",
        ),
        (
            bool(hyg.get("scientific_offset_warning")),
            "Clear residual 1e6/1e7 axis offsetText: use ax.set_xticks([]); ax.set_yticks([]); ax.xaxis.offsetText.set_visible(False); ax.yaxis.offsetText.set_visible(False) while keeping consistent spines on locator insets, or call add_graticule_frame(ax, crs=...) / finalize_map_panel on coordinate maps.",
        ),
        (
            bool(hyg.get("duplicate_panel_badge_warning")),
            "Avoid duplicate (a)/(b)/(c) panel labels: either pass panel_labels=() to create_*_layout when keeping titled badges, or omit (a)/(b)/(c) from ax.set_title.",
        ),
        (
            bool(hyg.get("cluttered_annotation_warning")),
            "Keep the map face clean (Map != Report): move multi-line methodology/CRS/disclaimer text into the text summary and limit in-figure notes to 1-2 short metric lines.",
        ),
        (
            bool(hyg.get("chrome_overlap_warning")),
            "Move scalebar/north arrow via finalize_map_panel(..., loc='auto', north_loc='auto') AFTER legends/colorbars, or pass an explicit quiet corner.",
        ),
        (
            bool(hyg.get("component_crowding_warning")),
            "Increase GridSpec hspace/wspace or use create_composite_layout / create_study_area_layout so panel labels, titles, and colorbars have >=6pt breathing room.",
        ),
        (
            bool(hyg.get("clipped_text_warning")),
            "Keep titles/legends/labels inside figure bounds by adjusting subplots_adjust margins, shortening labels, or moving legends inside lay.ax_legend.",
        ),
        (
            bool(hyg.get("frame_overflow_warning")),
            "Use label_context_polygons(ax, gdf, col, exclude_geom=...) for neighbor labels so text never overflows the map frame.",
        ),
        (
            bool(hyg.get("metadata_text_warning")),
            "Move data and basemap source notes from the canvas and legend to the written summary.",
        ),
        (
            bool(hyg.get("callout_box_warning")),
            "Remove opaque bbox= patches on map annotations; use plain haloed text or add_leader_callouts instead.",
        ),
        (
            bool(hyg.get("bare_axis_label_warning")),
            "Clear bare Easting/Northing/Longitude/Latitude axis labels or call finalize_map_panel(ax, crs=..., graticule=True).",
        ),
        (
            bool(hyg.get("duplicate_axis_ticks_warning")),
            "Call add_graticule_frame(ax, crs=...) / finalize_map_panel so raw numeric projected ticks are hidden when DMS ticks are drawn.",
        ),
        (
            bool(hyg.get("subtitle_detected_warning")),
            "Remove stacked secondary figure subtitle; keep a single clean title or panel headers.",
        ),
        (
            bool(hyg.get("china_standard_map_warning")),
            "Use plot_china_standard_map(..., add_scs_inset=True) with CHINA_ALBERS_PROJ and the bundled ten-dash line.",
        ),
        (
            bool(typo.get("small_text_warning")),
            "Keep all text >= 10 pt (use theme['fonts']['T4']=10, T3=12, T2=14, T1=16 from apply_publication_theme).",
        ),
        (
            bool(typo.get("non_even_font_warning")),
            "Snap custom font sizes to even integers (10/12/14/16 pt) via apply_publication_theme.",
        ),
        (
            bool(layout_diag.get("excessive_margin_warning")),
            "Tighten subplots_adjust margins or canvas aspect ratio to reduce empty outer whitespace.",
        ),
    )
    return [hint for triggered, hint in rules if triggered]


def _infer_map_panels(figure: Figure) -> tuple[MapPanel, ...]:
    """当调用方未传 map_panels 时自动识别画布中的地图面板，防止漏传参数绕过体检。"""
    skip_gids = {"colorbar", "legend", "bivariate_legend", "size_legend"}
    geo_gids = {"china_standard_map", "south_china_sea_inset", "locator_inset", "main"}
    chrome_gids = {"scalebar", "north_arrow", "graticule_ticks", "graticule_labels", "panel_badge"}
    inferred: list[MapPanel] = []
    for idx, ax in enumerate(figure.axes):
        if not ax.get_visible() or not ax.has_data():
            continue
        gid = ax.get_gid()
        if gid in skip_gids:
            continue
        if any(type(c).__name__ == "BarContainer" for c in getattr(ax, "containers", [])):
            continue
        has_chrome = any(getattr(ch, "get_gid", lambda: None)() in chrome_gids for ch in ax.get_children())
        is_equal = ax.get_aspect() in (1.0, "equal")
        has_geo_artist = any(
            isinstance(ch, (PolyCollection, PatchCollection, LineCollection, PathCollection, AxesImage))
            for ch in ax.get_children()
        )
        if gid in geo_gids or has_chrome or (is_equal and has_geo_artist):
            x0, x1 = sorted(map(float, ax.get_xlim()))
            y0, y1 = sorted(map(float, ax.get_ylim()))
            inferred_crs = "EPSG:4326" if (-185.0 <= x0 and x1 <= 185.0 and -95.0 <= y0 and y1 <= 95.0) else "EPSG:3857"
            inferred.append(MapPanel(str(gid or f"auto_map_{idx}"), ax, inferred_crs))
    return tuple(inferred)


def parse_manifest_hygiene(manifest_or_path: dict[str, Any] | str | Path) -> dict[str, Any]:
    """统一解析 manifest.json 的制图卫生与排版告警，供 Python 工具、MCP、Studio 与评测共用。"""
    if isinstance(manifest_or_path, (str, Path)):
        target = Path(manifest_or_path).expanduser().resolve()
        if not target.is_file():
            return {"ok": False, "error": f"未找到 manifest 文件：{target}"}
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"ok": False, "error": f"manifest 解析失败：{exc}"}
    elif isinstance(manifest_or_path, dict):
        data = manifest_or_path
    else:
        return {"ok": False, "error": "manifest 参数类型无效。"}

    diag = data.get("layout_diagnostics") if isinstance(data, dict) else None
    hyg = diag.get("hygiene") if isinstance(diag, dict) else None
    if not isinstance(hyg, dict) or not any(key.endswith("_warning") and isinstance(value, bool) for key, value in hyg.items()):
        return {"ok": False, "error": "manifest 缺少有效的地图体检结果。"}
    typo = diag.get("typography") or {}
    warnings = [
        *[k for k, v in hyg.items() if k.endswith("_warning") and v],
        *[k for k, v in typo.items() if k.endswith("_warning") and v],
        *(["excessive_margin_warning"] if diag.get("excessive_margin_warning") else []),
    ]
    detail_keys = (
        "text_overlaps", "legend_overlaps", "legend_symbol_mismatches", "chrome_zone_issues",
        "unhaloed_labels", "duplicate_legends", "alignment_issues",
        "scientific_offset_axes", "duplicate_badges", "cluttered_annotations",
        "chrome_overlaps", "crowded_components", "clipped_texts", "frame_overflow_texts",
        "subtitle_candidates", "boxed_annotations", "metadata_texts",
    )
    details = {k: hyg[k] for k in detail_keys if hyg.get(k)}
    if typo.get("non_even_font_sizes"):
        details["non_even_font_sizes"] = typo["non_even_font_sizes"]
    if diag.get("excessive_edges"):
        details["excessive_edges"] = diag["excessive_edges"]
    return {
        "ok": True,
        "passed": len(warnings) == 0,
        "warnings": warnings,
        "fix_hints": (diag.get("fix_hints") or [])[:5],
        "details": details,
        "figure": data.get("figure"),
        "files": data.get("files"),
    }


def export_figure(
    figure: Figure, output_dir: str | Path, *, formats: tuple[str, ...] = ("png",),
    dpi: int = 300, inputs: tuple[str | Path, ...] = (), map_panels: tuple[MapPanel, ...] = (),
) -> dict[str, Any]:
    if not formats or set(formats) - {"png", "svg", "pdf"}:
        raise ValueError("formats仅支持非空的png、svg、pdf集合。")
    if not math.isfinite(dpi) or dpi <= 0:
        raise ValueError("dpi必须为正数。")
    width, height = map(float, figure.get_size_inches())
    if any(not math.isfinite(value) or value <= 0 for value in (width, height)):
        raise ValueError("画布尺寸必须有限且大于零。")
    if not map_panels:
        map_panels = _infer_map_panels(figure)
    for panel in map_panels:
        if panel.axes.figure is not figure or not panel.crs or not panel.axes.has_data():
            raise ValueError(f"地图面板需要属于当前Figure，含实际图元并声明显示CRS：{panel.name}")
        if any(not math.isfinite(value) for value in (*panel.axes.get_xlim(), *panel.axes.get_ylim())):
            raise ValueError(f"地图范围存在非有限数值：{panel.name}")
    fonts = sorted({Path(font_manager.findfont(text.get_fontproperties()))
                    for text in figure.findobj(Text) if text.get_visible() and text.get_text()})
    measured = perf_counter()
    sources = _fingerprints([Path(path) for path in inputs])
    timings = {'input_fingerprint_ms': (perf_counter() - measured) * 1000}
    output_dir = Path(output_dir).expanduser().resolve()
    targets = [output_dir / f"map.{format}" for format in dict.fromkeys(formats)]
    targets += [output_dir / "preview.png", output_dir / "manifest.json"]
    if any(Path(item["path"]) in targets for item in sources):
        raise ValueError("导出路径与输入文件重合。")
    output_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    preview = output_dir / "preview.png"
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        measured = perf_counter()
        figure.canvas.draw()
        timings['draw_ms'] = (perf_counter() - measured) * 1000
        measured_hyg = perf_counter()
        hygiene_diag = _compute_cartography_hygiene_diagnostics(figure, map_panels)
        hygiene_ms = (perf_counter() - measured_hyg) * 1000
        measured = perf_counter()
        for format in dict.fromkeys(formats):
            path = output_dir / f"map.{format}"
            figure.savefig(path, format=format, dpi=dpi, bbox_inches=None)
            files[format] = str(path)
        timings['save_ms'] = (perf_counter() - measured) * 1000
        measured = perf_counter()
        figure.savefig(preview, format="png", dpi=min(160, 1800 / max(width, height)), bbox_inches=None)
        timings['preview_ms'] = (perf_counter() - measured) * 1000
    notices = list(dict.fromkeys(str(item.message) for item in captured))
    for notice in notices:
        print(notice, file=sys.stderr)
    if preview.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("预览超过8MiB，请简化预览内容或缩小画布。")
    measured = perf_counter()
    layout_diagnostics = _compute_layout_diagnostics(preview)
    layout_diagnostics["typography"] = _compute_typography_diagnostics(figure, height)
    layout_diagnostics["hygiene"] = hygiene_diag
    layout_diagnostics["fix_hints"] = _build_layout_fix_hints(layout_diagnostics)
    timings["diagnostics_ms"] = (perf_counter() - measured) * 1000 + hygiene_ms
    panels = [{"name": panel.name, "crs": panel.crs,
               "extent": [panel.axes.get_xlim()[0], panel.axes.get_ylim()[0], panel.axes.get_xlim()[1], panel.axes.get_ylim()[1]],
               "aspect": panel.axes.get_aspect(),
               "artists": [{"type": type(artist).__name__, "zorder": artist.get_zorder(), "visible": artist.get_visible()}
                           for artist in panel.axes.get_children()]}
              for panel in map_panels]
    environment = {"python": sys.version, "executable": sys.executable, "prefix": sys.prefix,
                   "backend": matplotlib.get_backend(), "fonts": _fingerprints(fonts), "libraries": {}}
    for name in ("matplotlib", "geopandas", "rasterio", "pandas", "numpy", "shapely", "pyproj", "pyogrio"):
        spec = importlib.util.find_spec(name)
        environment["libraries"][name] = {"version": importlib.metadata.version(name), "path": spec.origin if spec else None}
    manifest = output_dir / "manifest.json"
    result = {"version": 2, "ok": True, "files": files, "preview": str(preview), "manifest": str(manifest),
              "artifacts": list(files.values()), "figure": {"width_mm": width * 25.4, "height_mm": height * 25.4, "dpi": dpi},
              "map_panels": [{key: value for key, value in panel.items() if key != "artists"} for panel in panels],
              "layout_diagnostics": layout_diagnostics,
              "warnings": notices, "metrics": timings}
    manifest.write_text(json.dumps({**result, "map_panels": panels, "environment": environment, "inputs": sources,
                                   "implementation": _fingerprints([Path(__file__)]),
                                   "outputs": _fingerprints([Path(path) for path in [*files.values(), str(preview)]])},
                                  ensure_ascii=False, indent=2), encoding="utf-8")
    if destination := os.environ.get("GIS_AGENT_RESULT_PATH"):
        Path(destination).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result
