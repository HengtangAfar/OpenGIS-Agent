import os

import pytest

from gis_agent import config
from gis_agent.server.workspace_service import _resolve_qgis_launchers


@pytest.mark.parametrize("layout", ["Contents/MacOS", "Contents/MacOS/bin"])
def test_macos_qgis_app_launchers(tmp_path, monkeypatch, layout):
    app = tmp_path / "QGIS.app"
    directory = app / layout
    directory.mkdir(parents=True)
    process = directory / "qgis_process"
    python = directory / "python3.12"
    for executable in (process, python):
        executable.write_text("", encoding="utf-8")
        executable.chmod(0o755)

    monkeypatch.setattr(config.sys, "platform", "darwin")
    monkeypatch.delenv("GIS_AGENT_QGIS_DISABLE", raising=False)
    monkeypatch.delenv("GIS_AGENT_QGIS_PROCESS", raising=False)
    monkeypatch.delenv("GIS_AGENT_QGIS_PYTHON", raising=False)
    monkeypatch.setenv("GIS_AGENT_QGIS_DIR", str(app))
    assert config._qgis_launchers_in_dir(app) == (process, python)
    resolved = _resolve_qgis_launchers(app)
    assert resolved is not None
    assert (resolved.process_launcher, resolved.python_launcher) == (process, python)
    detected = config.detect_qgis(tmp_path)
    assert detected is not None
    assert (detected.process_launcher, detected.python_launcher) == (process, python)


@pytest.mark.skipif(os.name == "nt", reason="POSIX executable permissions")
def test_macos_qgis_rejects_non_executable_python(tmp_path, monkeypatch):
    directory = tmp_path / "QGIS.app/Contents/MacOS"
    directory.mkdir(parents=True)
    process = directory / "qgis_process"
    process.write_text("", encoding="utf-8")
    process.chmod(0o755)
    (directory / "python3.12").write_text("", encoding="utf-8")
    monkeypatch.setattr(config.sys, "platform", "darwin")
    assert _resolve_qgis_launchers(tmp_path / "QGIS.app") is None
