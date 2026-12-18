"""Place online raster tiles beneath editable Matplotlib map layers."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import logging
import math
from pathlib import Path
from urllib.parse import quote

logger = logging.getLogger(__name__)
_HALF_WORLD = 20037508.342789244
_MAX_TILES = 64
_HILLSHADE_STRENGTH = 0.38


def _hillshade_url(basemap: str) -> str:
    service = "World_Hillshade_Dark" if basemap == "dark" else "World_Hillshade"
    return f"https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/{service}/MapServer/tile/{{z}}/{{y}}/{{x}}"


class _BasemapUnavailable(ValueError):
    pass


def _preferences() -> dict:
    try:
        data = json.loads((Path.home() / ".opengis-studio" / "settings.json").read_text(encoding="utf-8"))
        prefs = data.get("preferences", {})
        return prefs if isinstance(prefs, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def _tile_sources(basemap: str, labels: bool, prefs: dict) -> tuple[list[str], str]:
    """Return URL templates in bottom-to-top order and their attribution."""
    if basemap == "osm":
        return ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], "© OpenStreetMap contributors"
    carto = {
        "positron": ("light_all", "light_nolabels"),
        "dark": ("dark_all", "dark_nolabels"),
        "voyager": ("voyager", "voyager_nolabels"),
    }
    if basemap in carto:
        key = str(prefs.get("carto_api_key") or "").strip()
        if not key:
            raise _BasemapUnavailable("缺少 CARTO 密钥")
        layer = carto[basemap][0 if labels else 1]
        return [f"https://basemaps.cartocdn.com/rastertiles/{layer}/{{z}}/{{x}}/{{y}}.png?key={quote(key, safe='')}"], "© CARTO · © OpenStreetMap contributors"
    tianditu = {"tianditu_vec": ("vec", "cva"), "tianditu_img": ("img", "cia"), "tianditu_ter": ("ter", "cta")}
    if basemap in tianditu:
        token = str(prefs.get("tianditu_token") or "").strip()
        if not token:
            raise _BasemapUnavailable("缺少天地图密钥")
        def wmts(layer: str) -> str:
            return (
                f"https://t0.tianditu.gov.cn/{layer}_w/wmts?SERVICE=WMTS&REQUEST=GetTile"
                f"&VERSION=1.0.0&LAYER={layer}&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles"
                f"&TILEMATRIX={{z}}&TILEROW={{y}}&TILECOL={{x}}&tk={quote(token, safe='')}"
            )
        base, annotation = tianditu[basemap]
        return [wmts(base)] + ([wmts(annotation)] if labels else []), "© 天地图"
    esri = {
        "esri_street": "World_Street_Map", "esri_topo": "World_Topo_Map", "esri_imagery": "World_Imagery",
    }
    if basemap in esri:
        if basemap in ("esri_street", "esri_topo") and not labels:
            raise _BasemapUnavailable("Esri 栅格街道和地形服务的注记无法单独移除")
        def esri_url(service: str) -> str:
            return f"https://services.arcgisonline.com/ArcGIS/rest/services/{service}/MapServer/tile/{{z}}/{{y}}/{{x}}"
        urls = [esri_url(esri[basemap])]
        if basemap == "esri_imagery" and labels:
            urls.append(esri_url("Reference/World_Boundaries_and_Places"))
        return urls, "© Esri and data providers"
    raise _BasemapUnavailable("底图不可用")


def add_tile_basemap(ax, crs, *, basemap=None, labels=None, hillshade: bool | None = None, alpha=1.0, zoom=None):
    """Draw a reprojected tile image in the current axes extent, or warn and skip.

    Set the axes limits before calling. Defaults come from Studio preferences.
    Returns the image artist on success, otherwise None.
    """
    prefs = _preferences()
    basemap = basemap if basemap is not None else prefs.get("basemap", "offline")
    labels = labels if labels is not None else prefs.get("basemap_labels", True)
    if basemap in ("esri_hillshade", "esri_hillshade_dark"):
        basemap = "offline"
        if hillshade is None:
            hillshade = prefs.get("hillshade_overlay", True)
    hillshade = hillshade if hillshade is not None else prefs.get("hillshade_overlay", False)
    if basemap == "offline" and not hillshade:
        logger.warning("跳过在线底图：当前为离线底图")
        return None
    try:
        import httpx
        import numpy as np
        from PIL import Image, ImageChops
        from pyproj import CRS, Transformer
        from rasterio.enums import Resampling
        from rasterio.transform import from_bounds
        from rasterio.warp import reproject

        if basemap == "offline":
            templates, attribution = [], ""
        else:
            templates, attribution = _tile_sources(basemap, bool(labels), prefs)
        shade_template = _hillshade_url(basemap) if hillshade else None
        target = CRS.from_user_input(crs)
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        left, right = sorted(xlim)
        bottom, top = sorted(ylim)
        if not all(math.isfinite(v) for v in (left, bottom, right, top)) or left == right or bottom == top:
            raise _BasemapUnavailable("图框范围无效")
        bounds = Transformer.from_crs(target, "EPSG:3857", always_xy=True).transform_bounds(
            left, bottom, right, top, densify_pts=21, errcheck=True
        )
        west, south, east, north = bounds
        if not all(math.isfinite(v) for v in bounds) or west >= east or south >= north:
            raise _BasemapUnavailable("图框无法转换为墨卡托范围")
        west, south = max(west, -_HALF_WORLD), max(south, -_HALF_WORLD)
        east, north = min(east, _HALF_WORLD), min(north, _HALF_WORLD)
        if west >= east or south >= north:
            raise _BasemapUnavailable("图框超出瓦片覆盖范围")
        width = max(1, min(2048, round(ax.get_position().width * ax.figure.get_figwidth() * ax.figure.dpi)))
        height = max(1, min(2048, round(ax.get_position().height * ax.figure.get_figheight() * ax.figure.dpi)))
        def tile_range(z):
            n = 2 ** z
            def index(v):
                return min(n - 1, max(0, math.floor(v * n)))
            return (index((west + _HALF_WORLD) / (2 * _HALF_WORLD)),
                    index((east + _HALF_WORLD) / (2 * _HALF_WORLD)),
                    index((_HALF_WORLD - north) / (2 * _HALF_WORLD)),
                    index((_HALF_WORLD - south) / (2 * _HALF_WORLD)))
        if zoom is None:
            resolution = max((east - west) / width, (north - south) / height)
            z = max(0, min(18, math.ceil(math.log2(2 * _HALF_WORLD / (256 * resolution)))))
        else:
            z = max(0, min(18, int(zoom)))
        x0, x1, y0, y1 = tile_range(z)
        while (x1 - x0 + 1) * (y1 - y0 + 1) > _MAX_TILES and z > 0:
            z -= 1
            x0, x1, y0, y1 = tile_range(z)
        mosaic = Image.new("RGBA", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256),
                           (238, 238, 238, 255) if basemap == "offline" else (0, 0, 0, 0))
        shade_mosaic = Image.new("RGBA", mosaic.size) if hillshade else None
        def fetch(client, item):
            x, y = item
            def read_tile(template):
                response = client.get(template.format(z=z, x=x, y=y))
                response.raise_for_status()
                with Image.open(BytesIO(response.content)) as image:
                    if image.size != (256, 256):
                        raise ValueError("瓦片尺寸无效")
                    return image.convert("RGBA")
            tile = Image.new("RGBA", (256, 256), (238, 238, 238, 255) if basemap == "offline" else (0, 0, 0, 0))
            for template in templates:
                tile = Image.alpha_composite(tile, read_tile(template))
            try:
                shade = read_tile(shade_template) if shade_template else None
            except Exception:
                shade = None
            return x, y, tile, shade
        shade_failed = False
        with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": "OpenGIS-Studio/1.0"}) as client:
            with ThreadPoolExecutor(max_workers=8) as pool:
                for x, y, tile, shade in pool.map(lambda item: fetch(client, item),
                                           ((x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1))):
                    mosaic.paste(tile, ((x - x0) * 256, (y - y0) * 256))
                    if shade_mosaic is not None and shade is not None:
                        shade_mosaic.paste(shade, ((x - x0) * 256, (y - y0) * 256))
                    elif shade_mosaic is not None:
                        shade_failed = True
        if shade_failed:
            logger.warning("山体阴影瓦片获取失败，跳过阴影叠加")
            if basemap == "offline":
                return None
            shade_mosaic = None
        size = 2 * _HALF_WORLD / (2 ** z)
        src_left, src_top = -_HALF_WORLD + x0 * size, _HALF_WORLD - y0 * size
        src_right, src_bottom = -_HALF_WORLD + (x1 + 1) * size, _HALF_WORLD - (y1 + 1) * size
        def warp(image):
            src = np.moveaxis(np.asarray(image), -1, 0)
            dst = np.zeros((4, height, width), dtype=np.uint8)
            reproject(src, dst, src_transform=from_bounds(src_left, src_bottom, src_right, src_top, *image.size),
                      src_crs="EPSG:3857", dst_transform=from_bounds(left, bottom, right, top, width, height),
                      dst_crs=target, src_alpha=4, dst_alpha=4, resampling=Resampling.bilinear)
            return Image.fromarray(np.moveaxis(dst, 0, -1))
        result = warp(mosaic)
        if shade_mosaic is not None:
            shade = warp(shade_mosaic)
            multiplied = ImageChops.multiply(result.convert("RGB"), shade.convert("RGB"))
            blended = Image.blend(result.convert("RGB"), multiplied, _HILLSHADE_STRENGTH)
            blended = Image.composite(blended, result.convert("RGB"), shade.getchannel("A"))
            blended.putalpha(result.getchannel("A"))
            result = blended
            attribution = f"{attribution} · © Esri" if attribution else "© Esri and data providers"
        artist = ax.imshow(np.asarray(result), extent=(left, right, bottom, top),
                           origin="upper", alpha=alpha, zorder=0, aspect=ax.get_aspect())
        ax.set_xlim(xlim)
        ax.set_ylim(ylim)
        ax.text(0.995, 0.005, attribution, transform=ax.transAxes, ha="right", va="bottom",
                fontsize=5, color="#444444", zorder=1, clip_on=True,
                bbox={"facecolor": "white", "alpha": 0.75, "edgecolor": "none", "pad": 1})
        return artist
    except _BasemapUnavailable as exc:
        # Values raised here are local validation errors and contain no tile URLs.
        logger.warning("跳过在线底图：%s", exc)
    except Exception as exc:
        # HTTP errors can contain credentials in their URLs.
        logger.warning("跳过在线底图，瓦片获取或重投影失败（%s）", type(exc).__name__)
    return None
