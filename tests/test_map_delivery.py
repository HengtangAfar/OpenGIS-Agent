from dataclasses import replace
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from benchmarks.overnight_v10.evaluator import _hygiene_penalty, evaluate_task
from gis_agent.agent import Agent, _spinning_alert
from gis_agent.application import open_conversation
from gis_agent.config import AppConfig
from gis_agent.persistence.sessions import SessionStore
from gis_agent.runtime.runner import extract_explicit_paths
from gis_agent.tools.files import read_file
from gis_agent.tools.planning import finish_task


def test_skill_survives_storage_and_projection(tmp_path):
    store = SessionStore(tmp_path, "read")
    skill = Path("gis_agent/skills/gis-cartography/SKILL.md")
    for target in (skill, tmp_path / "SKILL.md"):
        if target != skill:
            target.write_text("abc" * 12000, encoding="utf-8")
        result = read_file(str(target))
        message = store.tool_message("read", "read_file", result, 8000)
        for view in (message, store.project([message], 2000)[0]):
            body = json.loads(view["content"])
            assert not body["truncated"] and body["content"] == target.read_bytes().decode()
        assert read_file(str(target), limit=10)["next_start"] == 10
    plain = tmp_path / "plain.md"
    plain.write_text("a" * 20000)
    assert read_file(str(plain))["next_start"] == 16000
    assert json.loads(store.tool_message("plain", "read_file", read_file(str(plain)), 8000)["content"])["truncated"]


@pytest.mark.parametrize("dedicated,explicit", [(True, False), (False, True), (False, False)])
def test_script_watch_scope(tmp_path, dedicated, explicit):
    config = replace(AppConfig.from_env(tmp_path), python_executable=Path(sys.executable), qgis=None,
                     output_root=tmp_path / "outputs", session_root=tmp_path / "sessions")
    root = config.output_root
    with open_conversation(config, "scope", api_key="offline", task_output_root=dedicated) as conversation:
        assert conversation.output_dir == (root if dedicated else root / "scope")
        conversation.messages.append({"role": "user", "content": f"请保存至 {root}" if explicit else "执行脚本"})
        targets = [root / "out.txt", conversation.output_dir / "local.txt"]
        if not dedicated:
            (root / "other").mkdir()
            targets.append(root / "other" / "unrelated.txt")
        code = "from pathlib import Path\n" + "\n".join(f"Path({str(path)!r}).write_text('ok')" for path in targets)
        result = conversation.agent.registry.execute("run_python_script", {"code": code})
        assert result["ok"], result
        outputs = {Path(item["path"]) for item in result["outputs"]}
        assert outputs == ({targets[0], targets[1]} if dedicated or explicit else {targets[1]})
    assert extract_explicit_paths({"manifest": "manifest.json"}) == ["manifest.json"]


def test_export_manifest_gate_and_text_diagnostics(tmp_path):
    from matplotlib import pyplot as plot
    from gis_agent.integrations.plotting.runtime import export_figure, parse_manifest_hygiene

    figure, axes = plot.subplots()
    axes.set_gid("legend")
    axes.text(0.2, 0.4, "Key\n数据：A\n底图：B", bbox={"facecolor": "white"})
    figure.text(0.2, 0.1, "Sources: C", bbox={"facecolor": "grey"})
    axes.text(0.1, 0.8, "Source: hidden", visible=False)
    try:
        result = export_figure(figure, tmp_path, dpi=80)
    finally:
        plot.close(figure)
    png = Path(result["files"]["png"])
    manifest = Path(result["manifest"])
    diagnostics = parse_manifest_hygiene(manifest)
    assert not diagnostics["passed"]
    assert len(diagnostics["details"]["boxed_annotations"]) == 2
    assert set(diagnostics["details"]["metadata_texts"]) == {"数据：A", "底图：B", "Sources: C"}
    assert _hygiene_penalty({"metadata_text_warning": True, "callout_box_warning": True})[0] == 10
    task = {"id": "T1_jiangsu_hospitals", "output_dir": str(tmp_path)}

    def evaluate():
        return evaluate_task(task, status="completed", final_text="", inputs_unmodified=True)

    assert finish_task("completed", "地图", [str(png)])["ok"]
    assert evaluate()["breakdown"]["hygiene"]["metadata_text_warning"]
    original = manifest.read_bytes()
    unrelated = tmp_path / "other"
    unrelated.mkdir()
    (unrelated / "manifest.json").write_bytes(original)
    data = json.loads(original)
    data["layout_diagnostics"]["hygiene"] = {}
    for invalid in (json.dumps(data), "{", "[]", None):
        if invalid is None:
            manifest.unlink()
        else:
            manifest.write_text(invalid)
        assert not finish_task("completed", "done", [str(png)])["ok"]
        assert not finish_task("completed", "地图", output_dir=tmp_path)["ok"]
        assert evaluate()["score"] == 0
    manifest.write_bytes(original)
    png.write_bytes(png.read_bytes() + b"changed")
    assert not finish_task("completed", "done", [str(png)], acknowledged_anomalies=["ALL"])["ok"]
    assert evaluate()["score"] == 0
    assert finish_task("partial", "待核查", [str(png)], unresolved=["体检"])["ok"]


def test_agent_catches_omitted_or_renamed_map(tmp_path):
    store = SessionStore(tmp_path, "artifact")
    png = tmp_path / "districts.png"
    png.write_bytes(b"standalone")
    messages = [{"role": "user", "content": "绘制地图"}, store.tool_message(
        "script", "run_python_script", {"ok": True, "outputs": [{"path": str(png)}]}, 8000)]
    agent = SimpleNamespace(store=store, messages=messages, plan=SimpleNamespace(unfinished=lambda: []))
    state = {"turn_start": 0, "memory_errors": []}
    for artifacts in ([], [str(png)]):
        result = Agent.accept_finish(agent, {"status": "completed", "summary": "完成", "artifacts": artifacts}, state)
        assert not result["ok"] and "manifest.json" in result["error"]
    assert not finish_task("completed", "地图", [str(tmp_path)])["ok"]
    assert finish_task("completed", "统计图", [str(png)])["ok"]


@pytest.mark.parametrize("layout,ready", [(None, False), ({"passed": False}, False),
                                          ({"passed": True, "warnings": ["metadata_text_warning"]}, False),
                                          ({"passed": True, "warnings": []}, True)])
def test_review_advice(tmp_path, layout, ready):
    store = SessionStore(tmp_path, "review")
    messages = [store.tool_message("run", "run_python_script", {"ok": True, "layout_summary": layout}, 8000)]
    messages.extend(store.tool_message(str(index), "read_image", {"ok": True, "image": "preview"}, 8000) for index in range(5))
    advice = _spinning_alert(store, messages)["advice"]
    assert "副标题" in advice and ("无需继续打磨" in advice) == ready


def test_sidebar_and_globe_geometry():
    from matplotlib import pyplot as plot
    from gis_agent.integrations.plotting import add_clean_legend, add_locator_inset, create_composite_layout

    layout = create_composite_layout(dpi=80)
    try:
        legend = add_clean_legend(layout.ax_legend, [("One", "red"), ("Two", "blue")], ncol=2)
        globe = add_locator_inset(layout.ax_map, [0, 0, 0.2, 0.2], shape="circle")
        layout.fig.canvas.draw()
        assert all(not spine.get_visible() for spine in globe.spines.values())
        assert globe.patches
        for axes in layout.stat_axes:
            assert legend.get_window_extent().intervalx == pytest.approx(axes.get_window_extent().intervalx)
        assert 0 < layout.ax_legend.get_position().x0 - layout.ax_map.get_position().x1 < 0.06
    finally:
        plot.close(layout.fig)
