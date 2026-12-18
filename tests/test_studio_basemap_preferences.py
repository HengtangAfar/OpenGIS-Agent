import json

import pytest
from pydantic import ValidationError

from fastapi.testclient import TestClient
from gis_agent.server.app import create_app
from gis_agent.server.figure_service import FigureService
from gis_agent.server.session_manager import SessionManager
from gis_agent.server.spatial_service import SpatialService
from gis_agent.server.workspace_service import StudioPreferences, WorkspaceService


PREFERENCES = {
    "north_style": "compass_star",
    "scale_style": "cartographic",
    "label_language": "随任务",
    "execution_policy": "auto",
}
EMPTY_CONFIG = {"carto_api_key": "", "tianditu_token": ""}


@pytest.mark.parametrize("basemap", ["offline", "osm", "positron", "dark", "voyager", "tianditu_vec", "tianditu_img", "tianditu_ter", "esri_street", "esri_imagery", "esri_topo"])
def test_basemap_preferences_round_trip(tmp_path, basemap):
    settings_path = tmp_path / "settings.json"
    legacy = {"preferences": {**PREFERENCES, "basemap": "positron"}, "window": "main"}
    settings_path.write_text(json.dumps(legacy), encoding="utf-8")
    workspace = WorkspaceService(tmp_path, settings_path=settings_path)

    assert workspace.preferences() == {**legacy["preferences"], **EMPTY_CONFIG, "basemap_labels": True, "hillshade_overlay": False}
    saved = workspace.save_preferences(StudioPreferences(**PREFERENCES, basemap=basemap))
    assert saved["basemap"] == basemap
    assert workspace.preferences() == saved
    assert json.loads(settings_path.read_text(encoding="utf-8"))["window"] == "main"


def test_unknown_basemap_is_rejected():
    with pytest.raises(ValidationError):
        StudioPreferences(**PREFERENCES, basemap="unknown")


def test_removed_basemap_migrates_to_offline(tmp_path):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({"preferences": {
        **PREFERENCES, "basemap": "opentopo", "basemap_labels": False,
    }}), encoding="utf-8")
    workspace = WorkspaceService(tmp_path, settings_path=settings_path)
    assert workspace.preferences()["basemap"] == "offline"
    assert workspace.preferences()["basemap_labels"] is False
    saved = workspace.save_preferences(StudioPreferences(**PREFERENCES, basemap="opentopo"))
    assert saved["basemap"] == "offline"


def test_legacy_terrain_basemap_migrates_to_imagery(tmp_path):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({"preferences": {
        **PREFERENCES, "basemap": "tianditu_3d",
    }}), encoding="utf-8")
    workspace = WorkspaceService(tmp_path, settings_path=settings_path)
    assert workspace.preferences()["basemap"] == "tianditu_img"
    assert StudioPreferences(**PREFERENCES, basemap="tianditu_3d").basemap == "tianditu_img"


@pytest.mark.parametrize("legacy", ["esri_hillshade", "esri_hillshade_dark"])
def test_legacy_hillshade_migrates_to_overlay(tmp_path, legacy):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({"preferences": {**PREFERENCES, "basemap": legacy}}))
    workspace = WorkspaceService(tmp_path, settings_path=settings_path)
    assert workspace.preferences()["basemap"] == "offline"
    assert workspace.preferences()["hillshade_overlay"] is True
    migrated = StudioPreferences(**PREFERENCES, basemap=legacy)
    assert migrated.basemap == "offline" and migrated.hillshade_overlay is True


def test_hillshade_overlay_persistence_and_legacy_clients(tmp_path):
    workspace = WorkspaceService(tmp_path, settings_path=tmp_path / "settings.json")
    figures = FigureService()
    app = create_app(workspace, SessionManager(workspace, figures), SpatialService(), figures, token="test")
    with TestClient(app, headers={"X-OpenGIS-Token": "test"}) as client:
        url = "/api/settings/preferences"
        flag = f"{url}/hillshade-overlay"
        assert client.patch(flag, json={"hillshade_overlay": True}).json()["hillshade_overlay"] is True
        saved = client.put(url, json={**PREFERENCES, "basemap": "osm"}).json()
        assert saved["hillshade_overlay"] is True
        assert client.patch(flag, json={"hillshade_overlay": False}).json()["hillshade_overlay"] is False
        assert client.patch(flag, json={"hillshade_overlay": "invalid"}).status_code == 422
    assert WorkspaceService(tmp_path, settings_path=workspace.settings_path).preferences()["hillshade_overlay"] is False


def test_basemap_config_read_write_and_clear(tmp_path):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({"window": "main", "preferences": {
        **PREFERENCES, "basemap": "offline",
    }}), encoding="utf-8")
    workspace = WorkspaceService(tmp_path, settings_path=settings_path)
    figures = FigureService()
    app = create_app(workspace, SessionManager(workspace, figures), SpatialService(), figures, token="test")
    with TestClient(app, headers={"X-OpenGIS-Token": "test"}) as client:
        url = "/api/settings/preferences"
        prefs = client.get(url).json()
        assert {key: prefs[key] for key in EMPTY_CONFIG} == EMPTY_CONFIG
        assert client.get("/api/env").json()["preferences"] == prefs

        configured = {**prefs, "carto_api_key": " carto-key ", "tianditu_token": " tdt-token "}
        saved = client.put(url, json=configured).json()
        assert saved["carto_api_key"] == "carto-key"
        assert saved["tianditu_token"] == "tdt-token"
        assert WorkspaceService(tmp_path, settings_path=settings_path).preferences() == saved

        # An older client omitting the new fields retains existing values.
        assert client.put(url, json={**PREFERENCES, "basemap": "osm"}).json() == {**saved, "basemap": "osm"}
        cleared = client.put(url, json={**saved, "carto_api_key": "", "tianditu_token": None}).json()
        assert {key: cleared[key] for key in EMPTY_CONFIG} == EMPTY_CONFIG
        assert client.get(url).json() == cleared
        assert client.put(url, json={**saved, "carto_api_key": 123}).status_code == 422
    assert json.loads(settings_path.read_text(encoding="utf-8"))["window"] == "main"


def test_basemap_labels_persist_and_legacy_clients_preserve_them(tmp_path):
    workspace = WorkspaceService(tmp_path, settings_path=tmp_path / "settings.json")
    figures = FigureService()
    app = create_app(workspace, SessionManager(workspace, figures), SpatialService(), figures, token="test")
    with TestClient(app, headers={"X-OpenGIS-Token": "test"}) as client:
        url = "/api/settings/preferences"
        labels_url = f"{url}/basemap-labels"
        assert client.get(url).json() is None
        first = client.patch(labels_url, json={"basemap_labels": False}).json()
        assert first["basemap_labels"] is False
        assert first["basemap"] == "offline"
        configured = client.put(url, json={
            **PREFERENCES, "basemap": "tianditu_ter", "carto_api_key": "example",
            "basemap_labels": False,
        }).json()
        assert configured["basemap"] == "tianditu_ter"
        legacy = client.put(url, json={**PREFERENCES, "basemap": "voyager"}).json()
        assert legacy["basemap_labels"] is False
        assert legacy["carto_api_key"] == "example"
        updated = client.patch(labels_url, json={"basemap_labels": True}).json()
        assert updated == {**legacy, "basemap_labels": True}
        assert WorkspaceService(tmp_path, settings_path=workspace.settings_path).preferences() == updated
        assert client.patch(labels_url, json={"basemap_labels": "invalid"}).status_code == 422


def test_basemap_application_opens_requested_page(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("gis_agent.server.app.webbrowser.open_new_tab", lambda url: opened.append(url) or True)
    workspace = WorkspaceService(tmp_path, settings_path=tmp_path / "settings.json")
    figures = FigureService()
    app = create_app(workspace, SessionManager(workspace, figures), SpatialService(), figures, token="test")
    with TestClient(app, headers={"X-OpenGIS-Token": "test"}) as client:
        for provider in ("carto", "tianditu"):
            assert client.post("/api/basemap/application", json={"provider": provider}).json() == {"ok": True}
        assert client.post("/api/basemap/application", json={"provider": "unknown"}).status_code == 422
    assert opened == ["https://carto.com/basemaps/apikey/", "http://lbs.tianditu.gov.cn/"]
