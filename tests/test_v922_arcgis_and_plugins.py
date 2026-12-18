"""V9.2.2 离线单测：ArcGIS Pro 双工具边界、统一 MCP Server、多宿主安装器与 QGIS 桥接。"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from unittest.mock import patch

from gis_agent import config as configuration
from gis_agent.adapters.harness_mcp import MCPServer, build_harness_tools
from gis_agent.adapters.plugin_installer import install_for_host
from gis_agent.config import AppConfig, ArcGISProConfig, QGISConfig, detect_arcgis_pro, detect_qgis
from gis_agent.integrations.arcgis.catalog import search_catalog
from gis_agent.integrations.arcgis.client import ArcGISProClient
from gis_agent.prompts import render_prompt
from gis_agent.tools.arcgis_tool import make_arcgis_tools

ROOT = Path(__file__).resolve().parents[1]


def test_v922_arcgis_catalog_and_protected_path_guard(tmp_path: Path) -> None:
    matches = search_catalog("service area", toolbox="na")
    assert matches and matches[0]["tool_name"] == "arcpy.na.MakeServiceAreaAnalysisLayer"
    assert matches[0]["extension"] == "Network"

    topo = search_catalog("topo dem")
    assert any(m["tool_name"] == "arcpy.sa.TopoToRaster" and m["extension"] == "Spatial" for m in topo)

    fake_propy = tmp_path / "propy.bat"
    fake_propy.write_text("@echo off\n", encoding="utf-8")
    protected_dir = tmp_path / "inputs"
    protected_dir.mkdir()
    client = ArcGISProClient(fake_propy)
    search_tool, run_tool, run_script_tool = make_arcgis_tools(client, protected_paths=(protected_dir,))

    assert run_script_tool.name == "run_arcpy_script"
    missing_res = run_script_tool.run({"script_path": str(tmp_path / "does_not_exist.py")})
    assert missing_res["ok"] is False and "不存在" in missing_res["error"]

    script_in_protected = protected_dir / "bad.py"
    script_in_protected.write_text("import arcpy\n", encoding="utf-8")
    blocked_script = run_script_tool.run({"script_path": str(script_in_protected)})
    assert blocked_script["ok"] is False and "受保护输入路径" in blocked_script["error"]

    safe_script = tmp_path / "network_job.py"
    safe_script.write_text("print('ok')\n", encoding="utf-8")
    with patch.object(
        ArcGISProClient,
        "run_script",
        return_value={
            "ok": False,
            "status": "extension_unavailable",
            "error_code": "EXTENSION_UNAVAILABLE",
            "error": "扩展许可 Network 不可用",
        },
    ) as mocked_script:
        ext_script_res = run_script_tool.run({
            "script_path": str(safe_script),
            "extensions": ["Network"],
        })
        assert ext_script_res["ok"] is False and ext_script_res["error_code"] == "EXTENSION_UNAVAILABLE"
        assert mocked_script.call_args.kwargs["extensions"] == ["Network"]

    with patch.object(
        ArcGISProClient,
        "run_script",
        return_value={
            "ok": False,
            "status": "protected_input_modified",
            "tampered_inputs": [str(protected_dir / "roads.shp")],
            "error": "ArcPy 脚本执行期间修改了受保护输入路径",
        },
    ):
        tampered_res = run_script_tool.run({"script_path": str(safe_script)})
        assert tampered_res["ok"] is False and tampered_res["status"] == "protected_input_modified"

    s_res = search_tool.run({"query": "buffer"})
    assert s_res["ok"] and any(m["tool_name"] == "arcpy.analysis.Buffer" for m in s_res["matches"])

    # Protected output path must be blocked BEFORE calling propy.bat subprocess
    blocked = run_tool.run({
        "tool_name": "arcpy.analysis.Buffer",
        "parameters": {
            "in_features": str(protected_dir / "roads.shp"),
            "out_feature_class": str(protected_dir / "roads_buf.shp"),
            "buffer_distance_or_field": "100 Meters",
        },
    })
    assert blocked["ok"] is False and "受保护输入路径" in blocked["error"]

    # Mocked EXTENSION_UNAVAILABLE propagation
    with patch.object(
        ArcGISProClient,
        "run_tool",
        return_value={
            "ok": False,
            "status": "extension_unavailable",
            "error_code": "EXTENSION_UNAVAILABLE",
            "error": "扩展许可 Network 不可用",
        },
    ) as mocked:
        out_shp = tmp_path / "outputs" / "sa.shp"
        ext_res = run_tool.run({
            "tool_name": "arcpy.na.MakeServiceAreaAnalysisLayer",
            "parameters": {"network_data_source": str(tmp_path / "net.nd"), "out_feature_class": str(out_shp)},
        })
        assert ext_res["ok"] is False and ext_res["error_code"] == "EXTENSION_UNAVAILABLE"
        assert mocked.call_args.kwargs["extension"] == "Network"


def test_v922_mcp_server_tools_and_cartography_check(tmp_path: Path, monkeypatch) -> None:
    fake_propy = tmp_path / "propy.bat"
    fake_propy.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setenv("GIS_AGENT_ARCGIS_PROPY", str(fake_propy))
    monkeypatch.delenv("GIS_AGENT_ARCGIS_PRO_DISABLE", raising=False)

    cfg_arc = detect_arcgis_pro(ROOT)
    assert isinstance(cfg_arc, ArcGISProConfig) and cfg_arc.propy_launcher == fake_propy.resolve()

    tools = build_harness_tools(ROOT, enable_python=True)
    for expected in (
        "inspect_data",
        "summarize_fields",
        "check_spatial_relation",
        "probe_gis_environment",
        "list_gis_skills",
        "check_cartography_figure",
        "run_gis_python",
        "search_arcpy_tools",
        "run_arcpy_tool",
        "run_arcpy_script",
    ):
        assert expected in tools, expected

    server = MCPServer(tools)
    init_resp = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp["result"]["serverInfo"]["version"] == "9.2.2"

    skill_resp = server.handle_message({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "list_gis_skills", "arguments": {"name": "gis-cartography"}},
    })
    skill_data = json.loads(skill_resp["result"]["content"][0]["text"])
    assert skill_data["ok"] and "Thematic Cartography" in skill_data["content"]

    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({
            "figure": {"width_mm": 220, "height_mm": 140, "dpi": 300},
            "files": {"png": str(tmp_path / "map.png")},
            "layout_diagnostics": {
                "excessive_margin_warning": False,
                "hygiene": {"chrome_overlap_warning": True},
                "typography": {"small_text_warning": False},
                "fix_hints": ["Move scalebar via finalize_map_panel(..., loc='auto')."],
            },
        }),
        encoding="utf-8",
    )
    chk_resp = server.handle_message({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "check_cartography_figure", "arguments": {"manifest_path": str(manifest)}},
    })
    chk_data = json.loads(chk_resp["result"]["content"][0]["text"])
    assert chk_data["ok"] and chk_data["passed"] is False
    assert chk_data["active_warnings"] == ["chrome_overlap_warning"]
    assert len(chk_data["fix_hints"]) == 1


def test_v922_multi_host_plugin_installer_dry_run(tmp_path: Path) -> None:
    res_claude = install_for_host("claude", repo_root=ROOT, target_dir=tmp_path / ".claude", dry_run=True)
    res_codex = install_for_host("codex", repo_root=ROOT, target_dir=tmp_path / ".codex", dry_run=True)
    res_dsh = install_for_host("dsh", repo_root=ROOT, target_dir=tmp_path / ".dsh", dry_run=True)

    assert res_claude["ok"] and len(res_claude["actions"]) == 3
    assert res_codex["ok"] and "[mcp_servers.opengis]" in res_codex["config_snippet"]
    assert res_dsh["ok"] and "@deepseek-ai/dsh-mcp-client" in res_dsh["patch"]
    assert "@deepseek-ai/dsh-skill-filesystem" in res_dsh["patch"]
    assert (ROOT / "plugins/claude-code/.claude-plugin/plugin.json").is_file()
    assert (ROOT / "plugins/codex/mcp.config.toml").is_file()
    assert (ROOT / "plugins/dsh/cordis.patch.yml").is_file()

    skills_only_claude = install_for_host("claude", repo_root=ROOT, target_dir=tmp_path / ".claude", dry_run=True, skills_only=True)
    skills_only_codex = install_for_host("codex", repo_root=ROOT, target_dir=tmp_path / ".codex", dry_run=True, skills_only=True)
    skills_only_dsh = install_for_host("dsh", repo_root=ROOT, target_dir=tmp_path / ".dsh", dry_run=True, skills_only=True)
    assert skills_only_claude["skills_only"] and len(skills_only_claude["actions"]) == 9
    assert skills_only_codex["skills_only"] and not any("WRITE" in a for a in skills_only_codex["actions"])
    assert skills_only_dsh["skills_only"] and not any("WRITE" in a for a in skills_only_dsh["actions"])


def test_v922_qgis_plugin_bridge_headless() -> None:
    bridge_path = ROOT / "plugins/qgis_plugin/opengis_agent/bridge_client.py"
    dock_path = ROOT / "plugins/qgis_plugin/opengis_agent/dock_widget.py"
    assert bridge_path.is_file() and dock_path.is_file()

    spec = importlib.util.spec_from_file_location("opengis_qgis_bridge", bridge_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ctx = mod.build_qgis_workspace_context(
        selected_sources=["E:/data/roads.shp", " "],
        extent_wgs84=(108.5, 34.0, 110.2, 36.5),
        active_crs="EPSG:32649",
    )
    assert ctx["selected_layers"] == ["E:/data/roads.shp"]
    assert ctx["drawn_bbox_wgs84"] == [108.5, 34.0, 110.2, 36.5]

    events = mod.parse_sse_lines([
        "event: artifact_published\n",
        'data: {"role": "intermediate", "paths": ["tmp.gpkg"]}\n',
        "\n",
        "event: artifact_published\n",
        'data: {"role": "result", "paths": ["final_buf.gpkg"]}\n',
        "\n",
    ])
    assert len(events) == 2
    assert mod.extract_result_artifacts(events[0]) == []
    assert mod.extract_result_artifacts(events[1]) == ["final_buf.gpkg"]


def test_v922_detect_qgis_and_system_prompt_routing(tmp_path: Path, monkeypatch) -> None:
    bin_dir = tmp_path / "QGIS 3.34" / "bin"
    bin_dir.mkdir(parents=True)
    proc_bat = bin_dir / ("qgis_process-qgis-ltr.bat" if configuration.os.name == "nt" else "qgis_process")
    py_bat = bin_dir / ("python-qgis-ltr.bat" if configuration.os.name == "nt" else "python3")
    proc_bat.write_text("", encoding="utf-8")
    py_bat.write_text("", encoding="utf-8")
    if configuration.os.name != "nt":
        proc_bat.chmod(0o755)
        py_bat.chmod(0o755)

    monkeypatch.delenv("GIS_AGENT_QGIS_DIR", raising=False)
    monkeypatch.delenv("GIS_AGENT_QGIS_PROCESS", raising=False)
    monkeypatch.setenv("GIS_AGENT_QGIS_DISABLE", "1")
    assert detect_qgis(tmp_path) is None

    monkeypatch.delenv("GIS_AGENT_QGIS_DISABLE", raising=False)
    if configuration.os.name == "nt":
        found = configuration._qgis_launchers_in_dir(tmp_path / "QGIS 3.34")
        assert found == (proc_bat, py_bat)

    # Auto-detected QGIS preserves current Python/venv as python_launcher
    cfg = AppConfig.from_env(tmp_path)
    if cfg.qgis is not None and cfg.qgis.auto_detected:
        assert cfg.python_launcher == Path(sys.executable).absolute()
    manual_qgis = QGISConfig(proc_bat, py_bat, auto_detected=True)
    assert manual_qgis.auto_detected is True

    monkeypatch.setenv("PATH", str(bin_dir))
    qgis_via_path = detect_qgis(tmp_path)
    assert qgis_via_path is not None and qgis_via_path.process_launcher == proc_bat and qgis_via_path.auto_detected is True

    prompt_txt = render_prompt(
        "system.j2",
        output_dir=str(tmp_path / "out"),
        project=str(tmp_path),
        skills=[],
        supports_images=True,
        supports_memory=False,
    )
    assert "search_arcpy_tools" in prompt_txt and "run_arcpy_tool" in prompt_txt and "run_arcpy_script" in prompt_txt
    assert "search_qgis_tools" in prompt_txt and "run_qgis_algorithm" in prompt_txt

    ref_doc = ROOT / "gis_agent/skills/gis-vector-and-network/references/arcgis-network-analyst.md"
    assert ref_doc.is_file()
    ref_text = ref_doc.read_text(encoding="utf-8")
    assert "CreateTemplateFromNetworkDataset" in ref_text and "CreateNetworkDatasetFromTemplate" in ref_text
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in ref_text)
