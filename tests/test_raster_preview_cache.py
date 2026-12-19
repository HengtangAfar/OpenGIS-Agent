"""Tests for two-level raster preview caching, fast reprojection, and inspect_fast optimization."""
from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import gis_agent.server  # noqa: F401 - Sanitize host PROJ/GDAL env vars first.
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

from gis_agent.runtime.inspect_fast import _inspect_raster_rasterio
from gis_agent.server.app import create_app
from gis_agent.server.figure_service import FigureService
from gis_agent.server.session_manager import SessionManager
from gis_agent.server.spatial_service import SpatialService
from gis_agent.server.workspace_service import WorkspaceService


def _write_test_tif(path: Path, data: np.ndarray, *, crs: str, transform, nodata: float | None = -9999.0) -> None:
    count = 1 if data.ndim == 2 else data.shape[0]
    height, width = data.shape[-2], data.shape[-1]
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=count,
        dtype=data.dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
    ) as dst:
        if data.ndim == 2:
            dst.write(data, 1)
        else:
            dst.write(data)


def test_raster_preview_epsg4326_and_nodata(tmp_path: Path) -> None:
    tif = tmp_path / "dem_4326.tif"
    arr = np.arange(64 * 48, dtype=np.float32).reshape(48, 64)
    arr[0:6, 0:6] = -9999.0
    _write_test_tif(tif, arr, crs="EPSG:4326", transform=from_origin(118.0, 33.0, 0.01, 0.01), nodata=-9999.0)

    svc = SpatialService()
    res = svc.get_raster_preview(str(tif), width=256, height=256, band=1, colormap="viridis")
    assert res["band_count"] == 1
    assert res["stats"]["mode"] == "single"
    assert res["stats"]["min"] is not None
    assert res["stats"]["max"] > res["stats"]["min"]
    w, s, e, n = res["bounds_wgs84"]
    assert w == pytest.approx(118.0, abs=1e-4)
    assert n == pytest.approx(33.0, abs=1e-4)
    assert e == pytest.approx(118.64, abs=1e-4)
    assert s == pytest.approx(32.52, abs=1e-4)

    img = Image.open(io.BytesIO(res["png_bytes"]))
    assert img.mode == "RGBA"
    rgba = np.array(img)
    assert rgba[0, 0, 3] == 0  # NoData pixel is transparent
    assert rgba[-1, -1, 3] == 255  # Valid pixel is opaque


def test_raster_preview_projected_crs_reprojection_and_bbox(tmp_path: Path) -> None:
    tif = tmp_path / "dem_utm.tif"
    arr = np.linspace(10.0, 500.0, 80 * 60, dtype=np.float32).reshape(60, 80)
    arr[0:4, 0:4] = -9999.0
    transform = from_origin(600000.0, 3600000.0, 100.0, 100.0)
    _write_test_tif(tif, arr, crs="EPSG:32650", transform=transform, nodata=-9999.0)

    with rasterio.open(tif) as src:
        expected_wgs84 = transform_bounds(src.crs, "EPSG:4326", *src.bounds, densify_pts=21)

    svc = SpatialService()
    res = svc.get_raster_preview(str(tif), width=256, height=256, band=1, colormap="terrain")
    assert res["band_count"] == 1
    assert res["stats"]["mode"] == "single"
    for got, exp in zip(res["bounds_wgs84"], expected_wgs84):
        assert got == pytest.approx(exp, abs=1e-4)

    img = Image.open(io.BytesIO(res["png_bytes"]))
    assert img.mode == "RGBA"
    assert img.width <= 256 and img.height <= 256

    # Sub-bbox crop
    ew, es, ee, en = expected_wgs84
    sub_bbox = (ew + (ee - ew) * 0.25, es + (en - es) * 0.25, ew + (ee - ew) * 0.75, es + (en - es) * 0.75)
    cropped = svc.get_raster_preview(str(tif), bbox=sub_bbox, width=256, height=256, band=1, colormap="terrain")
    assert cropped["bounds_wgs84"][0] == pytest.approx(sub_bbox[0], abs=1e-4)
    assert cropped["bounds_wgs84"][1] == pytest.approx(sub_bbox[1], abs=1e-4)
    assert cropped["bounds_wgs84"][2] == pytest.approx(sub_bbox[2], abs=1e-4)
    assert cropped["bounds_wgs84"][3] == pytest.approx(sub_bbox[3], abs=1e-4)


def test_raster_preview_colormap_switch_hits_l1_cache(tmp_path: Path) -> None:
    tif = tmp_path / "cached.tif"
    arr = np.linspace(0.0, 100.0, 64 * 64, dtype=np.float32).reshape(64, 64)
    _write_test_tif(tif, arr, crs="EPSG:4326", transform=from_origin(118.0, 32.0, 0.01, 0.01), nodata=-9999.0)

    svc = SpatialService()
    with patch.object(rasterio, "open", wraps=rasterio.open) as open_spy:
        r1 = svc.get_raster_preview(str(tif), width=128, height=128, band=1, colormap="viridis")
        assert open_spy.call_count == 1

        # Switching colormap should hit L1 data cache: ZERO extra rasterio.open calls.
        r2 = svc.get_raster_preview(str(tif), width=128, height=128, band=1, colormap="plasma")
        assert open_spy.call_count == 1
        assert r1["png_bytes"] != r2["png_bytes"]
        assert r1["bounds_wgs84"] == r2["bounds_wgs84"]

        # Exact same colormap hits L2 PNG cache directly.
        r3 = svc.get_raster_preview(str(tif), width=128, height=128, band=1, colormap="plasma")
        assert open_spy.call_count == 1
        assert r3["png_bytes"] == r2["png_bytes"]


def test_raster_preview_endpoint_cache_control_header(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gis_agent.config.load_dotenv", lambda _: None)
    project = tmp_path / "proj"
    project.mkdir()
    tif = project / "sample.tif"
    arr = np.linspace(1.0, 10.0, 32 * 32, dtype=np.float32).reshape(32, 32)
    _write_test_tif(tif, arr, crs="EPSG:4326", transform=from_origin(118.0, 32.0, 0.01, 0.01), nodata=-9999.0)

    workspace = WorkspaceService(project, settings_path=tmp_path / "settings.json")
    figures = FigureService()
    manager = SessionManager(workspace, figures)
    spatial = SpatialService()
    app = create_app(workspace, manager, spatial, figures, token="tok-test")
    client = TestClient(app)

    resp = client.get(
        "/api/spatial/raster/preview",
        params={"path": str(tif), "colormap": "viridis"},
        headers={"X-OpenGIS-Token": "tok-test"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "private, max-age=300"


def test_inspect_raster_multiband_limits_overview_stats_to_first_4_bands(tmp_path: Path) -> None:
    tif = tmp_path / "multi6.tif"
    arr = np.ones((6, 32, 32), dtype=np.float32)
    _write_test_tif(tif, arr, crs="EPSG:4326", transform=from_origin(118.0, 32.0, 0.01, 0.01), nodata=-9999.0)

    info = _inspect_raster_rasterio(str(tif))
    assert info["kind"] == "raster"
    assert len(info["bands"]) == 6
    for i in range(4):
        assert info["bands"][i]["overview_sample"] is not None
    for i in range(4, 6):
        assert info["bands"][i]["overview_sample"] is None


def test_spatial_service_inflight_locks_cleared_after_concurrent_requests(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    tif = tmp_path / "concurrent.tif"
    arr = np.linspace(0.0, 100.0, 64 * 64, dtype=np.float32).reshape(64, 64)
    _write_test_tif(tif, arr, crs="EPSG:4326", transform=from_origin(118.0, 32.0, 0.01, 0.01), nodata=-9999.0)

    svc = SpatialService()

    def _fetch(colormap: str) -> bytes:
        return svc.get_raster_preview(str(tif), width=128, height=128, band=1, colormap=colormap)["png_bytes"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_fetch, ["viridis", "viridis", "plasma", "plasma", "inferno", "viridis"]))

    assert len(results) == 6
    assert all(len(b) > 0 for b in results)
    assert svc._inflight == {}

