"""ArcGIS Pro (`arcpy`) 三工具契约：search_arcpy_tools、run_arcpy_tool 与 run_arcpy_script。"""
from __future__ import annotations

from pathlib import Path
from threading import Event
from typing import Any

from gis_agent.integrations.arcgis.catalog import ARCPY_CATALOG, search_catalog
from gis_agent.integrations.arcgis.client import ArcGISProClient
from gis_agent.tools.base import Tool

_OUTPUT_PARAM_KEYS = (
    "out_feature_class",
    "out_dataset",
    "out_raster",
    "out_table",
    "out_features",
    "out_polygon_features",
    "out_text_file",
    "save_raster_to",
)


def _is_protected(target_raw: str, resolved_protected: list[Path]) -> Path | None:
    clean = target_raw.split("|layername=", 1)[0]
    p = Path(clean).expanduser().resolve()
    for root in resolved_protected:
        if p == root or p.is_relative_to(root):
            return p
    return None


def run_arcpy_tool(
    client: ArcGISProClient,
    protected_paths: tuple[Path, ...],
    tool_name: str,
    parameters: dict[str, Any],
    *,
    workspace: str | None = None,
    extension: str | None = None,
    overwrite: bool = False,
    save_raster_to: str | None = None,
    timeout_sec: int = 300,
) -> dict[str, Any]:
    if not isinstance(tool_name, str) or not tool_name.strip():
        return {"ok": False, "status": "failed", "error": "必须提供非空 tool_name（如 arcpy.analysis.Buffer）。"}
    clean_tool = tool_name.strip()
    if not isinstance(parameters, dict):
        return {"ok": False, "status": "failed", "tool_name": clean_tool, "error": "parameters 必须是 JSON 对象。"}
    if not isinstance(timeout_sec, int) or not 10 <= timeout_sec <= 900:
        return {"ok": False, "status": "failed", "tool_name": clean_tool, "error": "timeout_sec 必须在 10 到 900 秒之间。"}

    resolved_protected = [p.expanduser().resolve() for p in protected_paths] if protected_paths else []
    if resolved_protected:
        for key in _OUTPUT_PARAM_KEYS:
            val = save_raster_to if key == "save_raster_to" else parameters.get(key)
            if isinstance(val, str) and val.strip():
                hit = _is_protected(val.strip(), resolved_protected)
                if hit is not None:
                    return {
                        "ok": False,
                        "status": "failed",
                        "tool_name": clean_tool,
                        "error": f"禁止将输出写入受保护输入路径：{hit}",
                    }
        # Also block mutating in_features-only tools (e.g. RepairGeometry / Near / BuildNetwork) if input is protected
        spec = next((s for s in ARCPY_CATALOG if s.tool_name.lower() == clean_tool.lower()), None)
        if spec and not any(k in _OUTPUT_PARAM_KEYS for k in spec.required_params):
            for k in ("in_features", "in_network_dataset", "in_dataset"):
                val = parameters.get(k)
                if isinstance(val, str) and val.strip():
                    hit = _is_protected(val.strip(), resolved_protected)
                    if hit is not None:
                        return {
                            "ok": False,
                            "status": "failed",
                            "tool_name": clean_tool,
                            "error": f"原地修改类工具禁止直接作用于受保护输入路径，请先复制到输出目录：{hit}",
                        }

    if extension is None:
        spec = next((s for s in ARCPY_CATALOG if s.tool_name.lower() == clean_tool.lower()), None)
        if spec is not None:
            extension = spec.extension

    # Ensure parent directory exists for explicit file outputs outside .gdb
    for key in _OUTPUT_PARAM_KEYS:
        val = save_raster_to if key == "save_raster_to" else parameters.get(key)
        if isinstance(val, str) and val.strip() and ".gdb" not in val.lower():
            parent = Path(val.strip()).expanduser().parent
            if str(parent) not in {"", "."}:
                parent.mkdir(parents=True, exist_ok=True)

    return client.run_tool(
        clean_tool,
        dict(parameters),
        workspace=workspace,
        extension=extension,
        overwrite=overwrite,
        save_raster_to=save_raster_to,
        timeout_sec=timeout_sec,
    )


def run_arcpy_script(
    client: ArcGISProClient,
    protected_paths: tuple[Path, ...],
    script_path: str,
    *,
    arguments: list[str] | None = None,
    extensions: list[str] | None = None,
    workspace: str | None = None,
    overwrite: bool = True,
    timeout_sec: int = 600,
) -> dict[str, Any]:
    if not isinstance(script_path, str) or not script_path.strip():
        return {"ok": False, "status": "failed", "error": "必须提供非空 script_path。"}
    target = Path(script_path.strip()).expanduser().resolve()
    if not target.is_file():
        return {"ok": False, "status": "failed", "script_path": str(target), "error": f"ArcPy 脚本文件不存在：{target}"}
    if not isinstance(timeout_sec, int) or isinstance(timeout_sec, bool) or not 10 <= timeout_sec <= 900:
        return {"ok": False, "status": "failed", "script_path": str(target), "error": "timeout_sec 必须在 10 到 900 秒之间。"}
    if arguments is not None and (not isinstance(arguments, list) or not all(isinstance(a, str) for a in arguments)):
        return {"ok": False, "status": "failed", "script_path": str(target), "error": "arguments 必须是字符串数组。"}
    if extensions is not None and (not isinstance(extensions, list) or not all(isinstance(e, str) for e in extensions)):
        return {"ok": False, "status": "failed", "script_path": str(target), "error": "extensions 必须是字符串数组。"}

    resolved_protected = [p.expanduser().resolve() for p in protected_paths] if protected_paths else []
    if any(target == root or target.is_relative_to(root) for root in resolved_protected):
        return {
            "ok": False,
            "status": "failed",
            "script_path": str(target),
            "error": f"禁止直接从受保护输入路径执行脚本：{target}",
        }

    return client.run_script(
        target,
        arguments=arguments,
        extensions=extensions,
        workspace=workspace,
        overwrite=overwrite,
        timeout_sec=timeout_sec,
        protected_paths=protected_paths,
    )


def make_arcgis_tools(
    client: ArcGISProClient,
    *,
    protected_paths: tuple[Path, ...] = (),
    cancel_event: Event | None = None,
) -> list[Tool]:
    effective_client = (
        ArcGISProClient(client.propy_launcher, timeout=client.timeout, cancel_event=cancel_event)
        if cancel_event is not None and cancel_event is not client.cancel_event
        else client
    )
    search_tool = Tool(
        name="search_arcpy_tools",
        description="按关键词检索 ArcGIS Pro 工具目录，返回 tool_name、扩展许可与参数。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "toolbox": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        function=lambda query, toolbox=None, limit=12: {
            "ok": True,
            "matches": search_catalog(query, toolbox=toolbox, limit=limit),
        },
    )
    run_tool = Tool(
        name="run_arcpy_tool",
        description="隔离执行单个 ArcPy 工具（先查 search_arcpy_tools；Raster 结果传 save_raster_to）。",
        parameters={
            "type": "object",
            "properties": {
                "tool_name": {"type": "string"},
                "parameters": {"type": "object", "additionalProperties": True},
                "workspace": {"type": "string"},
                "extension": {"type": "string"},
                "overwrite": {"type": "boolean"},
                "save_raster_to": {"type": "string"},
                "timeout_sec": {"type": "integer", "minimum": 10, "maximum": 900},
            },
            "required": ["tool_name", "parameters"],
            "additionalProperties": False,
        },
        function=lambda tool_name, parameters, workspace=None, extension=None, overwrite=False, save_raster_to=None, timeout_sec=300: run_arcpy_tool(
            effective_client,
            protected_paths,
            tool_name,
            parameters,
            workspace=workspace,
            extension=extension,
            overwrite=overwrite,
            save_raster_to=save_raster_to,
            timeout_sec=timeout_sec,
        ),
    )
    run_script_tool = Tool(
        name="run_arcpy_script",
        description="在单进程 propy.bat 中执行多步 ArcPy 脚本（FileGDB/NetworkDataset/ServiceArea/OD 等）。",
        parameters={
            "type": "object",
            "properties": {
                "script_path": {"type": "string"},
                "arguments": {"type": "array", "items": {"type": "string"}},
                "extensions": {"type": "array", "items": {"type": "string"}},
                "workspace": {"type": "string"},
                "overwrite": {"type": "boolean"},
                "timeout_sec": {"type": "integer", "minimum": 10, "maximum": 900},
            },
            "required": ["script_path"],
            "additionalProperties": False,
        },
        function=lambda script_path, arguments=None, extensions=None, workspace=None, overwrite=True, timeout_sec=600: run_arcpy_script(
            effective_client,
            protected_paths,
            script_path,
            arguments=arguments,
            extensions=extensions,
            workspace=workspace,
            overwrite=overwrite,
            timeout_sec=timeout_sec,
        ),
    )
    return [search_tool, run_tool, run_script_tool]
