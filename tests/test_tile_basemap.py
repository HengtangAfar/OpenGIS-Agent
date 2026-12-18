from io import BytesIO
import json
import logging

import pytest

from gis_agent.integrations.plotting import add_tile_basemap
from gis_agent.integrations.plotting import tile_basemap as tiles


def test_tile_urls_and_labels():
    prefs = {"carto_api_key": "a & b", "tianditu_token": "t & k"}
    for name, style in [("positron", "light"), ("dark", "dark"), ("voyager", "voyager")]:
        for labels in (True, False):
            urls, _ = tiles._tile_sources(name, labels, prefs)
            assert "?key=a%20%26%20b" in urls[0]
            assert ("nolabels" not in urls[0]) == labels
            assert style in urls[0]
    for name, base, labels in [("tianditu_vec", "vec", "cva"), ("tianditu_img", "img", "cia"),
                               ("tianditu_ter", "ter", "cta")]:
        urls, _ = tiles._tile_sources(name, True, prefs)
        assert f"/{base}_w/wmts?" in urls[0]
        assert f"/{labels}_w/wmts?" in urls[1]
        assert all("TILEMATRIXSET=w" in url and "&tk=t%20%26%20k" in url for url in urls)
        assert len(tiles._tile_sources(name, False, prefs)[0]) == 1
    assert "openstreetmap.org" in tiles._tile_sources("osm", True, {})[0][0]
    assert len(tiles._tile_sources("esri_imagery", True, {})[0]) == 2


def test_hillshade_url_follows_basemap():
    assert "/World_Hillshade/" in tiles._hillshade_url("offline")
    assert "/World_Hillshade/" in tiles._hillshade_url("tianditu_img")
    assert "/World_Hillshade_Dark/" in tiles._hillshade_url("dark")


@pytest.mark.parametrize(("basemap", "expected", "service"), [
    ("osm", 162, "World_Hillshade"), ("dark", 162, "World_Hillshade_Dark"),
    ("offline", 192, "World_Hillshade"),
])
def test_hillshade_multiply_after_reprojection(monkeypatch, basemap, expected, service):
    import httpx
    import matplotlib.pyplot as plt
    import numpy as np
    from PIL import Image

    urls = []
    class Client:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get(self, url):
            urls.append(url)
            color = 128 if "World_Hillshade" in url else 200
            buffer = BytesIO()
            Image.new("RGBA", (256, 256), (color, color, color, 255)).save(buffer, format="PNG")
            return httpx.Response(200, content=buffer.getvalue(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "Client", Client)
    monkeypatch.setattr(tiles, "_preferences", lambda: {"hillshade_overlay": True, "carto_api_key": "test"})
    fig, ax = plt.subplots()
    ax.set_xlim(-10, 10)
    ax.set_ylim(-10, 10)
    line, = ax.plot([-10, 10], [-10, 10], zorder=4)
    artist = add_tile_basemap(ax, "EPSG:4326", basemap=basemap, hillshade=True, zoom=0)
    assert artist is not None
    pixels = np.asarray(artist.get_array())
    assert tuple(pixels[pixels.shape[0] // 2, pixels.shape[1] // 2]) == (expected, expected, expected, 255)
    assert any(f"/{service}/" in url for url in urls)
    assert artist.get_zorder() == 0 and line.get_zorder() == 4
    if basemap == "offline":
        assert len(urls) == 1
    urls.clear()
    if basemap != "offline":
        add_tile_basemap(ax, "EPSG:4326", basemap=basemap, zoom=0)
        assert any(f"/{service}/" in url for url in urls)
        urls.clear()
        add_tile_basemap(ax, "EPSG:4326", basemap=basemap, hillshade=False, zoom=0)
        assert not any("World_Hillshade" in url for url in urls)
    plt.close(fig)


def test_preferences_read_from_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".opengis-studio" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"preferences": {"basemap": "osm", "basemap_labels": False}}))
    assert tiles._preferences() == {"basemap": "osm", "basemap_labels": False}


@pytest.mark.parametrize("crs", ["EPSG:3857", "EPSG:4326"])
def test_reprojection_alignment_and_editable_layers(monkeypatch, crs):
    import httpx
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from PIL import Image
    from pyproj import Transformer

    class Client:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get(self, url):
            # At zoom 2, the equator and prime meridian divide tiles 1 and 2.
            _, x, y = url.rsplit("/", 2)
            x, y = int(x), int(y.removesuffix(".png"))
            image = Image.new("RGBA", (256, 256), (x * 60, y * 60, 30, 255))
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            return httpx.Response(200, content=buffer.getvalue(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "Client", Client)
    monkeypatch.setattr(tiles, "_preferences", lambda: {"basemap": "osm"})
    fig, ax = plt.subplots(figsize=(4, 4), dpi=60)
    transform = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    left, bottom = transform.transform(-10, -10)
    right, top = transform.transform(10, 10)
    ax.set_xlim(left, right)
    ax.set_ylim(bottom, top)
    line, = ax.plot([left, right], [bottom, top], zorder=3)
    artist = add_tile_basemap(ax, crs, zoom=2)
    assert artist is not None
    pixels = np.asarray(artist.get_array())
    assert tuple(pixels[pixels.shape[0] // 4, pixels.shape[1] // 4, :3]) == (60, 60, 30)
    assert tuple(pixels[3 * pixels.shape[0] // 4, 3 * pixels.shape[1] // 4, :3]) == (120, 120, 30)
    assert tuple(artist.get_extent()) == (left, right, bottom, top)
    assert artist.get_zorder() == 0 and line.get_zorder() == 3
    assert ax.get_xlim() == (left, right) and ax.get_ylim() == (bottom, top)
    assert "OpenStreetMap" in ax.texts[-1].get_text()
    plt.close(fig)


def test_missing_keys_and_failed_requests_skip_without_secrets(monkeypatch, caplog):
    import httpx
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    monkeypatch.setattr(tiles, "_preferences", lambda: {})
    with caplog.at_level(logging.WARNING):
        assert add_tile_basemap(ax, "EPSG:4326", basemap="positron") is None
        assert "缺少 CARTO" in caplog.text
        assert add_tile_basemap(ax, "EPSG:4326", basemap="offline") is None
    monkeypatch.setattr(tiles, "_preferences", lambda: {"carto_api_key": "secret"})
    class FailingClient:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get(self, url):
            raise httpx.ConnectError(url)
    monkeypatch.setattr(httpx, "Client", FailingClient)
    assert add_tile_basemap(ax, "EPSG:4326", basemap="positron", zoom=0) is None
    assert "secret" not in caplog.text
    assert len(ax.images) == 0
    plt.close(fig)
